"""The three DINOv2 models: where they are stored, and downloading or removing them.

Each model is downloaded into its own plain folder, <data dir>/models/<name>,
so `model remove` and uninstalling leave nothing behind.
"""

import shutil
from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import snapshot_download
from huggingface_hub.utils import logging as hf_logging

from dinodedupe.config import data_dir
from dinodedupe.output import point

hf_logging.set_verbosity_error()   # hide "unauthenticated requests" notices; the models are public

# Only these files are needed. The repositories also hold a second copy of the
# weights in another format, which would double the download.
NEEDED_FILES = ["config.json", "model.safetensors"]


@dataclass(frozen=True)
class ModelInfo:
    name: str          # small, base or large
    repo_id: str       # Hugging Face repository
    download_mb: int   # approximate download size


MODELS = {
    "small": ModelInfo("small", "facebook/dinov2-small", 90),
    "base": ModelInfo("base", "facebook/dinov2-base", 350),
    "large": ModelInfo("large", "facebook/dinov2-large", 1220),
}


def models_dir() -> Path:
    return data_dir() / "models"


def model_dir(name: str) -> Path:
    return models_dir() / name


def is_downloaded(name: str) -> bool:
    return all((model_dir(name) / f).is_file() for f in NEEDED_FILES)


def download(name: str) -> Path:
    """Download a model into its folder and return the folder."""
    snapshot_download(MODELS[name].repo_id, local_dir=model_dir(name), allow_patterns=NEEDED_FILES)
    return model_dir(name)


def local_path(name: str) -> Path:
    """Folder of a model, downloading it first if needed."""
    if not is_downloaded(name):
        point(f"Downloading the {name} model (about {MODELS[name].download_mb} MB, only needed once)...")
        download(name)
    return model_dir(name)


def size_on_disk(name: str) -> int:
    """Bytes used by a model's folder (0 if not downloaded)."""
    folder = model_dir(name)
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) if folder.is_dir() else 0


def remove(name: str) -> int:
    """Delete a downloaded model. Returns the bytes freed (0 if it was not downloaded)."""
    freed = size_on_disk(name)
    if model_dir(name).is_dir():
        shutil.rmtree(model_dir(name))
    return freed
