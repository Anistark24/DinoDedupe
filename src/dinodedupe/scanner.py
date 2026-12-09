"""Finds the photos in a folder (including sub-folders).

Each photo is identified by its path relative to the photo folder, written with
forward slashes (e.g. "2024/trip/IMG_0001.jpg"), so a moved folder can be relinked.
Size and modification time are recorded so changed photos can be detected.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from tqdm import tqdm


@dataclass(frozen=True)
class FileInfo:
    size: int
    mtime_ns: int


@dataclass
class ScanOutput:
    files: dict[str, FileInfo] = field(default_factory=dict)    # relative path -> info
    errors: list[tuple[str, str]] = field(default_factory=list)  # (path, error) for unreadable folders


_IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003   # Windows directory junction


def _is_junction(entry: os.DirEntry) -> bool:
    """True for a Windows directory junction (a link to another folder).

    Only junctions are skipped: OneDrive's cloud-placeholder folders are also
    "reparse points", but with a different tag, and must still be scanned.
    """
    tag = getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)  # 0 / missing off Windows
    return tag == _IO_REPARSE_TAG_MOUNT_POINT


def scan(root: Path, extensions, progress: bool = True) -> ScanOutput:
    """Recursively find files with one of `extensions` (case-insensitive) under `root`.

    Symbolic links and junctions to folders are not followed, so a link cannot make
    the scan loop forever or leave the photo folder.
    """
    root = Path(root)
    exts = {e.lower() for e in extensions}
    out = ScanOutput()
    stack = [root]
    with tqdm(desc="Scanning for photos", unit=" photo", disable=not progress) as bar:
        while stack:
            folder = stack.pop()
            try:
                with os.scandir(folder) as it:
                    entries = list(it)
            except OSError as exc:
                out.errors.append((str(folder), str(exc)))
                continue
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if not _is_junction(entry):
                            stack.append(Path(entry.path))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    if os.path.splitext(entry.name)[1].lower() not in exts:
                        continue
                    st = entry.stat(follow_symlinks=False)   # free on Windows: comes with the listing
                except OSError as exc:
                    out.errors.append((entry.path, str(exc)))
                    continue
                rel = Path(entry.path).relative_to(root).as_posix()
                out.files[rel] = FileInfo(size=st.st_size, mtime_ns=st.st_mtime_ns)
                bar.update(1)
    return out
