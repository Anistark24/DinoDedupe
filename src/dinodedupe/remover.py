"""Deletes the photos marked Remove, after checking that each one is still the
photo that was reviewed. Used by `dinodedupe apply`; `workflow.py` does the talking.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from send2trash import send2trash
from tqdm import tqdm

from dinodedupe.store import Store


@dataclass
class RemovalPlan:
    photos: list = field(default_factory=list)                    # rows that passed the checks
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (relative path, reason)
    whole_groups: list["WholeGroup"] = field(default_factory=list)  # groups no photo of which would be left

    @property
    def total_bytes(self) -> int:
        return sum(photo["size"] for photo in self.photos)


@dataclass
class WholeGroup:
    """A group in which no photo would be left after apply."""
    number: int
    deleting: list[str]    # its photos that would be deleted
    missing: list[str]     # its other photos (kept or undecided), which are no longer on disk


@dataclass
class RemovalResult:
    deleted: int = 0
    freed_bytes: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)   # (relative path, error)


def plan_removal(store: Store, root: Path) -> RemovalPlan:
    """Which photos marked Remove can be deleted, which are skipped and why, and the
    groups in which no photo would be left (so no copy of that scene is kept)."""
    plan = RemovalPlan()
    for photo in store.removal_candidates():
        reason = _problem(root, photo)
        if reason:
            plan.skipped.append((photo["rel_path"], reason))
        else:
            plan.photos.append(photo)

    # A group is safe if at least one photo that is not deleted still exists on disk. The disk
    # is checked, not the database, so a kept photo deleted by hand since the last scan counts.
    deleting = {photo["id"] for photo in plan.photos}
    for group in store.groups_with_removals():
        members = store.group_members(group["id"])
        staying = [m for m in members if m["id"] not in deleting]
        if not any((root / m["rel_path"]).is_file() for m in staying):
            plan.whole_groups.append(WholeGroup(
                number=group["number"],
                deleting=[m["rel_path"] for m in members if m["id"] in deleting],
                missing=[m["rel_path"] for m in staying if not m["applied"]]))   # not counting earlier deletions
    return plan


def _problem(root: Path, photo) -> str | None:
    """Why a photo must not be deleted, or None if it is safe to delete."""
    path = root / photo["rel_path"]
    try:
        info = path.stat()
    except FileNotFoundError:
        return "file not found (run 'dinodedupe process' to update the folder)"
    except OSError as exc:
        return f"cannot be read: {exc}"
    if not _inside(path.resolve(), root):
        return "it is outside the photo folder (reached through a folder link)"
    if (info.st_size, info.st_mtime_ns) != (photo["size"], photo["mtime_ns"]):
        return "changed since it was reviewed (run 'dinodedupe process' and review it again)"
    return None


def _inside(path: Path, root: Path) -> bool:
    # normcase: Windows paths are case-insensitive
    return Path(os.path.normcase(path)).is_relative_to(os.path.normcase(root.resolve()))


def delete_photos(store: Store, root: Path, photos, permanent: bool) -> RemovalResult:
    """Delete `photos` (to the Recycle Bin unless `permanent`). Each deletion is recorded
    straight away, so stopping halfway keeps the database correct."""
    result = RemovalResult()
    for photo in tqdm(photos, desc="Deleting photos", unit=" photo"):
        path = root / photo["rel_path"]
        try:
            if permanent:
                os.remove(path)
            else:
                send2trash(str(path))
        except OSError as exc:
            result.failed.append((photo["rel_path"], str(exc)))
            continue
        store.mark_applied(photo["id"])
        result.deleted += 1
        result.freed_bytes += photo["size"]
    return result
