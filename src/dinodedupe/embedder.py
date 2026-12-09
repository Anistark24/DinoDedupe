"""Turns photos into DINOv2 embeddings.

Photos are read and resized in background threads while the model works on the
previous batch, so the model is not kept waiting for image decoding.
"""

import math
import os
import sys
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from tqdm import tqdm
from transformers import AutoModel
from transformers.utils import logging as hf_logging

from dinodedupe import models
from dinodedupe.config import Settings
from dinodedupe.errors import UserError

hf_logging.set_verbosity_error()      # hide transformers' info messages
hf_logging.disable_progress_bar()     # and its "Loading weights" bar

try:  # optional HEIC/HEIF support: pip install pillow-heif
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

# The colour normalisation DINOv2 was trained with (ImageNet mean and std).
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

SAVE_EVERY = 64   # embeddings are written to the database in groups of this many photos


class DeviceError(UserError):
    """The requested device can't be used."""


@dataclass
class EmbedResult:
    embedded: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)   # (relative path, error)


# --------------------------------------------------------------------------- device

def pick_device(requested: str) -> torch.device:
    """'auto' picks an NVIDIA GPU, then an Apple GPU, then the CPU."""
    if requested == "cuda" and not torch.cuda.is_available():
        raise DeviceError(_no_cuda_reason())
    if requested == "mps" and not torch.backends.mps.is_available():
        raise DeviceError("The Apple GPU (mps) is not available on this computer.")
    if requested != "auto":
        return torch.device(requested)

    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.version.cuda is not None:   # GPU build installed, but the GPU can't be used
        print(f"WARNING: {_no_cuda_reason()} Running on the CPU.", file=sys.stderr)
    return torch.device("cpu")


def _no_cuda_reason() -> str:
    if torch.version.cuda is None:
        return ("The CPU version of PyTorch is installed. "
                "Re-run the installer with -Gpu (--gpu) to use an NVIDIA GPU.")
    return ("The GPU version of PyTorch is installed, but no usable NVIDIA GPU was found "
            "(is the NVIDIA driver up to date?).")


def device_name(device: torch.device) -> str:
    if device.type == "cuda":
        return f"GPU ({torch.cuda.get_device_name(device)})"
    if device.type == "mps":
        return "Apple GPU"
    return "CPU"


# --------------------------------------------------------------------------- images

def load_image(path: Path, size: int, resize_mode: str) -> np.ndarray:
    """Read a photo and turn it into the model's input: a normalised (3, size, size) array.

    "squash" resizes the whole photo to a square. "crop" resizes the short side,
    then cuts out the centre square (the same 256:224 ratio DINOv2 uses).
    """
    with Image.open(path) as img:
        img.draft("RGB", (2 * size, 2 * size))      # JPEGs are decoded at a reduced size: much faster
        img = ImageOps.exif_transpose(img).convert("RGB")

    if resize_mode == "squash":
        img = img.resize((size, size), Image.Resampling.BICUBIC)
    else:
        scale = round(size * 256 / 224) / min(img.size)
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.BICUBIC)
        left, top = (img.width - size) // 2, (img.height - size) // 2
        img = img.crop((left, top, left + size, top + size))

    pixels = np.asarray(img, dtype=np.float32) / 255.0
    return ((pixels - MEAN) / STD).transpose(2, 0, 1)


# --------------------------------------------------------------------------- model

class Embedder:
    def __init__(self, settings: Settings, model_path: Path | None = None):
        """Load the model. `model_path` is only given by tests; normally the chosen
        model is downloaded on first use."""
        self.settings = settings
        self.device = pick_device(settings.device)
        path = model_path or models.local_path(settings.model)
        self.model = AutoModel.from_pretrained(path, local_files_only=True).to(self.device).eval()

    def embed_arrays(self, arrays: list[np.ndarray]) -> np.ndarray:
        """Embeddings (one row per image) of already-loaded images: the model's CLS token."""
        batch = torch.from_numpy(np.stack(arrays)).to(self.device)
        with torch.inference_mode():
            output = self.model(pixel_values=batch)
        return output.last_hidden_state[:, 0].float().cpu().numpy()

    def embed_photos(self, root: Path, todo: list[tuple[int, str]], save, progress: bool = True) -> EmbedResult:
        """Embed the photos in `todo` ([(image_id, relative path), ...]).

        `save([(image_id, vector), ...])` is called every SAVE_EVERY photos and at the
        end, also when the run is interrupted with Ctrl+C, so finished work is kept.
        """
        s = self.settings
        result = EmbedResult()
        batches = [todo[i:i + s.batch_size] for i in range(0, len(todo), s.batch_size)]
        workers = min(8, os.cpu_count() or 1)
        ahead = max(2, math.ceil(2 * workers / s.batch_size))   # batches being loaded in advance
        unsaved = []

        def start_loading(batch):
            return [(image_id, rel, pool.submit(load_image, root / rel, s.image_size, s.resize_mode))
                    for image_id, rel in batch]

        with (ThreadPoolExecutor(workers) as pool,
              tqdm(total=len(todo), desc="Embedding photos", unit=" photo", disable=not progress) as bar):
            queue = deque(start_loading(b) for b in batches[:ahead])
            next_batch = ahead
            try:
                while queue:
                    loading = queue.popleft()
                    if next_batch < len(batches):
                        queue.append(start_loading(batches[next_batch]))
                        next_batch += 1

                    ids, arrays = [], []
                    for image_id, rel, future in loading:
                        try:
                            arrays.append(future.result())
                            ids.append(image_id)
                        except Exception as exc:          # unreadable or corrupt photo
                            result.failed.append((rel, str(exc)))
                    if arrays:
                        unsaved.extend(zip(ids, self.embed_arrays(arrays)))
                    bar.update(len(loading))

                    if len(unsaved) >= SAVE_EVERY:
                        save(unsaved)
                        result.embedded += len(unsaved)
                        unsaved = []
            finally:
                if unsaved:
                    save(unsaved)
                    result.embedded += len(unsaved)
                for loading in queue:                      # don't wait for photos nobody needs any more
                    for *_, future in loading:
                        future.cancel()
        return result
