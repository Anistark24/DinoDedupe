import pytest

from dinodedupe import output


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """Every test gets its own empty data folder, so the real one is never touched."""
    home = tmp_path / "dinodedupe_home"
    monkeypatch.setenv("DINODEDUPE_HOME", str(home))
    return home


@pytest.fixture(autouse=True)
def fresh_output(monkeypatch):
    """Every test's output starts as a new run of the program: no empty line before the first message."""
    monkeypatch.setattr(output, "_started", False)
    monkeypatch.setattr(output, "_new_topic", False)


@pytest.fixture
def photo_folder(tmp_path):
    """A small folder tree with photo-like files (contents don't matter for scanning)."""
    root = tmp_path / "Photos"
    (root / "2024" / "trip").mkdir(parents=True)
    (root / "a.jpg").write_bytes(b"a")
    (root / "B.JPG").write_bytes(b"bb")
    (root / "notes.txt").write_text("not a photo")
    (root / "2024" / "c.png").write_bytes(b"ccc")
    (root / "2024" / "trip" / "d.webp").write_bytes(b"dddd")
    return root
