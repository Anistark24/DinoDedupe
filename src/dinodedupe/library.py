"""The registry of processed photo folders ("libraries").

Each photo folder the user processes gets its own SQLite database in the data
folder. libraries.json maps the photo folder's path to that database:

    <data dir>/libraries.json
    <data dir>/libraries/<id>.sqlite

Nothing is ever written into the photo folder itself.
"""

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dinodedupe.config import data_dir
from dinodedupe.errors import UserError


class LibraryError(UserError):
    """A folder is not registered, or a registry operation is not possible."""


@dataclass(frozen=True)
class Library:
    id: str
    root: Path            # the photo folder
    created_at: str

    @property
    def db_path(self) -> Path:
        return libraries_dir() / f"{self.id}.sqlite"

    @property
    def exists(self) -> bool:
        return self.root.is_dir()


def registry_path() -> Path:
    return data_dir() / "libraries.json"


def libraries_dir() -> Path:
    return data_dir() / "libraries"


def normalise(folder) -> Path:
    """Absolute path with symlinks and '..' resolved, the form stored in the registry."""
    return Path(folder).expanduser().resolve()


def _same(a: Path, b: Path) -> bool:
    # Windows paths are case-insensitive: C:\Photos and c:\photos are the same folder.
    return os.path.normcase(str(a)) == os.path.normcase(str(b))


def _inside(child: Path, parent: Path) -> bool:
    """True if `child` is a sub-folder of `parent` (ignoring case on Windows)."""
    child, parent = Path(os.path.normcase(child)), Path(os.path.normcase(parent))
    return child != parent and child.is_relative_to(parent)


# --------------------------------------------------------------------------- registry file

def _read() -> list[dict]:
    path = registry_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LibraryError(f"The folder registry {path} cannot be read: {exc}") from None
    return data.get("libraries", []) if isinstance(data, dict) else []


def _write(entries: list[dict]) -> None:
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"libraries": entries}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _to_library(entry: dict) -> Library:
    return Library(id=entry["id"], root=Path(entry["path"]), created_at=entry.get("created_at", ""))


# --------------------------------------------------------------------------- public API

def all_libraries() -> list[Library]:
    return [_to_library(e) for e in _read()]


def find(folder) -> Library | None:
    """The library registered for `folder`, or None."""
    folder = normalise(folder)
    for entry in _read():
        if _same(Path(entry["path"]), folder):
            return _to_library(entry)
    return None


def get(folder) -> Library:
    """Like find(), but raises a LibraryError with a helpful message."""
    lib = find(folder)
    if lib is None:
        raise LibraryError(f"{normalise(folder)} has not been processed yet. "
                           "Run: dinodedupe process <folder>")
    return lib


def get_or_create(folder) -> tuple[Library, bool]:
    """(library, created). Registers the folder if it is new."""
    lib = find(folder)
    if lib is not None:
        return lib, False
    folder = normalise(folder)
    if not folder.is_dir():
        raise LibraryError(f"Folder not found: {folder}")
    entries = _read()
    entry = {"id": uuid.uuid4().hex[:12], "path": str(folder),
             "created_at": datetime.now().isoformat(timespec="seconds")}
    entries.append(entry)
    libraries_dir().mkdir(parents=True, exist_ok=True)
    _write(entries)
    return _to_library(entry), True


def overlapping(folder) -> list[Library]:
    """Registered libraries that contain `folder` or are inside it. Their data is
    kept separately, so processing an overlapping folder embeds photos again."""
    folder = normalise(folder)
    return [lib for lib in all_libraries()
            if _inside(folder, lib.root) or _inside(lib.root, folder)]


def relink(old, new) -> Library:
    """Point the library registered at `old` to `new` (the folder was moved or renamed).
    Photo paths are stored relative to the folder, so nothing else has to change."""
    new = normalise(new)
    if not new.is_dir():
        raise LibraryError(f"Folder not found: {new}")
    old_lib = get(old)
    other = find(new)
    if other is not None and other.id != old_lib.id:
        raise LibraryError(f"{new} is already registered as its own processed folder. "
                           f"Run 'dinodedupe reset \"{new}\" --all' first if you want to replace it.")
    entries = _read()
    for entry in entries:
        if entry["id"] == old_lib.id:
            entry["path"] = str(new)
    _write(entries)
    return Library(id=old_lib.id, root=new, created_at=old_lib.created_at)


def unregister(folder) -> Library:
    """Remove a library from the registry and delete its database. Photos are never touched."""
    lib = get(folder)
    _write([e for e in _read() if e["id"] != lib.id])
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = lib.db_path.with_name(lib.db_path.name + suffix)
        if p.exists():
            p.unlink()
    return lib
