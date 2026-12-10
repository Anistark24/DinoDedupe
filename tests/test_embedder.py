import numpy as np
import pytest
import torch
from PIL import Image
from transformers import Dinov2Config, Dinov2Model

from dinodedupe import embedder, models
from dinodedupe.config import Settings
from dinodedupe.embedder import DeviceError, Embedder, load_image, pick_device


@pytest.fixture(scope="module")
def tiny_model(tmp_path_factory):
    """A tiny DINOv2 with random weights, so the tests don't need to download a model."""
    torch.manual_seed(0)
    cfg = Dinov2Config(hidden_size=32, num_hidden_layers=1, num_attention_heads=2,
                       intermediate_size=64, image_size=28, patch_size=14)
    path = tmp_path_factory.mktemp("tiny_dinov2")
    Dinov2Model(cfg).save_pretrained(path)
    return path


def _settings(**kw):
    return Settings(image_size=28, device="cpu", batch_size=2, **kw)


def _photo(path, color, size=(60, 40)):
    Image.new("RGB", size, color).save(path)
    return path


# --------------------------------------------------------------------------- load_image

def test_load_image_shape_and_normalisation(tmp_path):
    arr = load_image(_photo(tmp_path / "w.jpg", "white"), 28, "squash")
    assert arr.shape == (3, 28, 28) and arr.dtype == np.float32
    np.testing.assert_allclose(arr[:, 0, 0], (1 - embedder.MEAN) / embedder.STD, atol=0.03)


def test_heic_photo_is_read(tmp_path):
    # iPhone photos are HEIC: they must be read like any other photo, not reported as broken.
    arr = load_image(_photo(tmp_path / "IMG_0001.heic", "white"), 28, "squash")
    assert arr.shape == (3, 28, 28)
    np.testing.assert_allclose(arr[:, 0, 0], (1 - embedder.MEAN) / embedder.STD, atol=0.03)

def test_crop_keeps_centre_squash_keeps_edges(tmp_path):
    img = Image.new("RGB", (300, 100), "black")
    img.paste((255, 255, 255), (100, 0, 200, 100))                # white centre band
    img.save(tmp_path / "band.png")
    crop = load_image(tmp_path / "band.png", 28, "crop")
    squash = load_image(tmp_path / "band.png", 28, "squash")
    assert crop[0].mean() > 1.5                                   # only the white centre is left
    assert squash[0, :, 0].mean() < -1.5                          # black left edge still there


def test_exif_rotation_applied(tmp_path):
    img = Image.new("RGB", (40, 20), "white")
    img.paste((0, 0, 0), (0, 10, 40, 20))                          # bottom half black
    exif = Image.Exif()
    exif[0x0112] = 6                                               # "rotate 90 degrees" flag
    img.save(tmp_path / "rot.jpg", exif=exif)
    arr = load_image(tmp_path / "rot.jpg", 28, "squash")[0]
    assert abs(arr[:, 2].mean() - arr[:, -3].mean()) > 2           # halves are now left and right
    assert abs(arr[2, :].mean() - arr[-3, :].mean()) < 0.5


# --------------------------------------------------------------------------- device

def test_cpu_device():
    assert pick_device("cpu").type == "cpu"
    assert pick_device("auto").type in ("cpu", "cuda", "mps")


@pytest.mark.skipif(torch.cuda.is_available(), reason="needs a computer without a usable NVIDIA GPU")
def test_cuda_request_without_gpu_fails_clearly():
    with pytest.raises(DeviceError):
        pick_device("cuda")


# --------------------------------------------------------------------------- embedding

def test_embed_photos_saves_all_and_reports_failures(tmp_path, tiny_model):
    for i, color in enumerate(["red", "green", "blue", "white", "black"]):
        _photo(tmp_path / f"p{i}.jpg", color)
    (tmp_path / "broken.jpg").write_bytes(b"not an image")
    todo = [(i + 1, f"p{i}.jpg") for i in range(5)] + [(99, "broken.jpg")]

    saved = []
    result = Embedder(_settings(), tiny_model).embed_photos(tmp_path, todo, saved.extend, progress=False)

    assert result.embedded == 5 and [rel for rel, _ in result.failed] == ["broken.jpg"]
    assert sorted(i for i, _ in saved) == [1, 2, 3, 4, 5]
    assert all(v.shape == (32,) for _, v in saved)


def test_same_photo_same_embedding(tmp_path, tiny_model):
    _photo(tmp_path / "a.jpg", "orange")
    e = Embedder(_settings(), tiny_model)
    arr = load_image(tmp_path / "a.jpg", 28, "squash")
    np.testing.assert_allclose(e.embed_arrays([arr]), e.embed_arrays([arr]), rtol=1e-6)


def test_interrupt_keeps_finished_work(tmp_path, tiny_model, monkeypatch):
    for i in range(6):
        _photo(tmp_path / f"p{i}.jpg", (i * 40, 0, 0))
    todo = [(i + 1, f"p{i}.jpg") for i in range(6)]
    e = Embedder(_settings(), tiny_model)
    real = e.embed_arrays
    calls = []

    def stop_on_second_batch(arrays):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(arrays)

    monkeypatch.setattr(e, "embed_arrays", stop_on_second_batch)
    saved = []
    with pytest.raises(KeyboardInterrupt):
        e.embed_photos(tmp_path, todo, saved.extend, progress=False)
    assert sorted(i for i, _ in saved) == [1, 2]                  # the first batch was saved


# --------------------------------------------------------------------------- models

def test_models_not_downloaded_in_fresh_data_dir():
    assert not models.is_downloaded("base")
    assert models.size_on_disk("base") == 0
    assert models.remove("base") == 0


def test_model_remove_deletes_folder():
    folder = models.model_dir("small")
    folder.mkdir(parents=True)
    for name in models.NEEDED_FILES:
        (folder / name).write_bytes(b"x" * 100)
    assert models.is_downloaded("small") and models.size_on_disk("small") == 200
    assert models.remove("small") == 200
    assert not folder.exists() and not models.is_downloaded("small")
