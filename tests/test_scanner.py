import subprocess
import sys

import pytest

from dinodedupe.config import DEFAULTS
from dinodedupe.scanner import scan


@pytest.mark.skipif(sys.platform != "win32", reason="directory junctions are a Windows feature")
def test_junction_loop_is_not_followed(photo_folder):
    # A junction inside the folder that points back at the folder itself: following it would loop forever.
    link = photo_folder / "2024" / "loop"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(photo_folder)],
                   check=True, capture_output=True)
    out = scan(photo_folder, DEFAULTS.extensions, progress=False)
    assert sorted(out.files) == ["2024/c.png", "2024/trip/d.webp", "B.JPG", "a.jpg"]


def test_finds_photos_recursively_case_insensitive(photo_folder):
    out = scan(photo_folder, DEFAULTS.extensions, progress=False)
    assert sorted(out.files) == ["2024/c.png", "2024/trip/d.webp", "B.JPG", "a.jpg"]
    assert out.files["2024/c.png"].size == 3
    assert out.errors == []


def test_extensions_respected(photo_folder):
    out = scan(photo_folder, (".png",), progress=False)
    assert list(out.files) == ["2024/c.png"]


def test_iphone_photos_found_by_default(photo_folder):
    (photo_folder / "IMG_0001.HEIC").write_bytes(b"h")
    (photo_folder / "2024" / "IMG_0002.heif").write_bytes(b"h")
    out = scan(photo_folder, DEFAULTS.extensions, progress=False)
    assert "IMG_0001.HEIC" in out.files and "2024/IMG_0002.heif" in out.files
