"""Shared test helpers: a fake embedder and fake photos, so tests need no model.

Each fake "photo" is a small text file holding its own embedding, e.g. "1,0,0",
so a test decides exactly which photos are similar.
"""

import numpy as np
import torch

from dinodedupe import embedder


class FakeEmbedder:
    """Stands in for embedder.Embedder: reads each photo's embedding from the file."""

    def __init__(self, settings):
        self.device = torch.device("cpu")

    def embed_photos(self, root, todo, save, progress=True):
        items = [(image_id, np.array((root / rel).read_text().split(","), dtype=np.float32))
                 for image_id, rel in todo]
        save(items)
        return embedder.EmbedResult(embedded=len(items))


def use_fake_embedder(monkeypatch):
    monkeypatch.setattr(embedder, "Embedder", FakeEmbedder)


def write_photo(folder, name, vector):
    (folder / name).write_text(",".join(str(v) for v in vector))
