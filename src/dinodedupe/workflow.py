"""What the process, regroup and status commands do, step by step."""

import subprocess
import sys
from collections import Counter
from pathlib import Path

from dinodedupe import grouping, library
from dinodedupe.config import Settings
from dinodedupe.errors import UserError
from dinodedupe.scanner import scan
from dinodedupe.store import Store

# Keys in the store's meta table: the settings the current groups were built with.
GROUP_THRESHOLD = "group_threshold"
GROUP_EMBEDDING_KEY = "group_embedding_key"


class WorkflowError(UserError):
    """A command can't run, with a message for the user."""


# --------------------------------------------------------------------------- process

def process_folder(folder: Path, settings: Settings, threshold: float | None = None) -> None:
    """Scan, embed what is missing, group, and print a summary.

    `threshold` is the --threshold option. Without it, the folder keeps the threshold
    it was last grouped with (e.g. one chosen with regroup); a new folder uses the setting.
    """
    lib, created = library.get_or_create(folder)
    if created:
        for other in library.overlapping(lib.root):
            print(f"Note: {other.root} is processed separately, so photos in both folders are embedded twice.")

    with Store(lib.db_path) as store:
        _scan(store, lib.root, settings)
        key = settings.embedding_key
        old_key = store.get_meta(GROUP_EMBEDDING_KEY)
        if old_key and old_key != key:
            print(f"Model or image settings changed ({old_key} -> {key}): all photos are embedded again.")

        todo = store.needing_embedding(key)
        present = store.counts()["present"]
        print(f"{present} photos: {present - len(todo)} already embedded, {len(todo)} to embed.")
        if todo:
            _embed(store, lib.root, settings, todo)

        threshold = _threshold(store, threshold, settings)
        if _group(store, key, threshold):
            print_summary(store, threshold)
            print(f'\nNext: dinodedupe review "{lib.root}"')


def _scan(store: Store, root: Path, settings: Settings) -> None:
    found = scan(root, settings.extensions)
    for path, error in found.errors:
        print(f"WARNING: could not read {path}: {error}")
    changes = store.sync_scan(found.files)
    parts = [f"{len(changes.new)} new", f"{len(changes.changed)} changed",
             f"{len(changes.missing)} missing", f"{len(changes.returned)} back"]
    print(f"Found {len(found.files)} photos ({', '.join(parts)}).")


def _embed(store: Store, root: Path, settings: Settings, todo) -> None:
    from dinodedupe.embedder import Embedder, device_name   # imported here: loading PyTorch takes a few seconds

    embedder = Embedder(settings)
    print(f"Using the {settings.model} model on the {device_name(embedder.device)}.")
    result = embedder.embed_photos(root, todo, lambda items: store.save_embeddings(items, settings.embedding_key))
    if result.failed:
        print(f"WARNING: {len(result.failed)} photo(s) could not be read; they are tried again next time:")
        for rel, error in result.failed[:10]:
            print(f"  {rel}: {error}")
        if len(result.failed) > 10:
            print(f"  ... and {len(result.failed) - 10} more")


def _threshold(store: Store, given: float | None, settings: Settings) -> float:
    if given is not None:
        return given
    stored = store.get_meta(GROUP_THRESHOLD)
    return float(stored) if stored is not None else settings.threshold


def _group(store: Store, key: str, threshold: float) -> bool:
    """Full or incremental grouping, whichever applies. False if there are too few photos."""
    emb = store.load_embeddings(key)
    if len(emb) < 2:
        print("Need at least two embedded photos to look for duplicates.")
        return False

    old_threshold = store.get_meta(GROUP_THRESHOLD)
    if old_threshold is None or store.get_meta(GROUP_EMBEDDING_KEY) != key:
        _full_grouping(store, emb, threshold)
    elif float(old_threshold) != threshold:
        print(f"Threshold changed from {float(old_threshold)} to {threshold}: "
              "rebuilding all groups (your decisions are kept).")
        _full_grouping(store, emb, threshold)
    else:
        _incremental_grouping(store, emb, threshold)

    store.set_meta(GROUP_THRESHOLD, threshold)
    store.set_meta(GROUP_EMBEDDING_KEY, key)
    return True


def _full_grouping(store: Store, emb, threshold: float) -> None:
    groups = grouping.greedy_groups(emb.vectors, threshold)
    store.replace_groups([(emb.ids[g[0]], emb.vectors[g[0]], emb.ids[g]) for g in groups])


def _incremental_grouping(store: Store, emb, threshold: float) -> None:
    """Place photos that are in no group: first into an existing group whose anchor
    matches, then the rest into new groups among themselves."""
    grouped = store.grouped_ids()
    free = [row for row, image_id in enumerate(emb.ids) if image_id not in grouped]   # sorted path order
    group_ids, anchors = store.group_anchors()

    best = grouping.best_anchor(emb.vectors[free], anchors, threshold)
    joins = [(emb.ids[row], group_ids[b]) for row, b in zip(free, best) if b >= 0]
    rest = [row for row, b in zip(free, best) if b < 0]

    new_groups = []
    for g in grouping.greedy_groups(emb.vectors[rest], threshold):
        rows = [rest[i] for i in g]
        new_groups.append((emb.ids[rows[0]], emb.vectors[rows[0]], emb.ids[rows]))
    store.extend_groups(joins, new_groups)
    if joins or new_groups:
        print(f"{len(joins)} photo(s) joined existing groups, {len(new_groups)} new group(s).")


# --------------------------------------------------------------------------- regroup

def regroup_folder(folder: Path, threshold: float | None, settings: Settings, details: bool = False) -> None:
    """Rebuild all groups from stored embeddings, without running the model."""
    lib = _existing_library(folder)
    with Store(lib.db_path) as store:
        key = store.get_meta(GROUP_EMBEDDING_KEY)
        if key is None:
            raise WorkflowError(f'{lib.root} has no embeddings yet. Run: dinodedupe process "{lib.root}"')
        _scan(store, lib.root, settings)
        waiting = len(store.needing_embedding(key))
        if waiting:
            print(f"{waiting} photo(s) are not embedded yet and are left out. "
                  "Run 'dinodedupe process' to include them.")

        threshold = _threshold(store, threshold, settings)
        emb = store.load_embeddings(key)
        if len(emb) < 2:
            raise WorkflowError("Need at least two embedded photos to look for duplicates.")
        _full_grouping(store, emb, threshold)
        store.set_meta(GROUP_THRESHOLD, threshold)
        print_summary(store, threshold, details)


# --------------------------------------------------------------------------- review

def review_choices() -> list[tuple[library.Library, str]]:
    """Every processed folder with a one-line description, for the `review` folder list."""
    choices = []
    for lib in library.all_libraries():
        with Store(lib.db_path) as store:
            overview = store.group_overview()
        pending = sum(row["decided"] < row["present"] for row in overview)
        if not lib.exists:
            text = "folder not found"
        elif not overview:
            text = "no duplicate groups"
        elif pending:
            text = f"{pending} of {len(overview)} groups pending"
        else:
            text = f"all {len(overview)} groups reviewed"
        choices.append((lib, text))
    return choices


def open_review(folder: Path) -> None:
    """Start the review page for a processed folder and open it in the browser.
    Runs until the user presses Ctrl+C."""
    lib = _existing_library(folder)
    with Store(lib.db_path) as store:
        if store.get_meta(GROUP_THRESHOLD) is None:
            raise WorkflowError(f'{lib.root} has not been grouped yet. Run: dinodedupe process "{lib.root}"')

    app = Path(__file__).with_name("review_app.py")
    print(f"Opening the review page for {lib.root} in your browser.")
    print("Press Ctrl+C here when you are done.")
    subprocess.run([sys.executable, "-m", "streamlit", "run", str(app),
                    "--server.address=localhost",   # only this computer can open the page, not the network
                    "--server.showEmailPrompt=false", "--browser.gatherUsageStats=false",
                    "--server.fileWatcherType=none", "--client.toolbarMode=minimal",
                    "--server.headless=false", "--", lib.id])


# --------------------------------------------------------------------------- status

def print_summary(store: Store, threshold: float, details: bool = False) -> None:
    overview = store.group_overview()
    in_groups = sum(row["present"] for row in overview)
    others = store.counts()["embedded"] - in_groups
    largest = max((row["present"] for row in overview), default=0)
    print(f"\nThreshold {threshold}: {len(overview)} groups with {in_groups} photos "
          f"(largest: {largest}), {others} photos not duplicates.")

    sizes = Counter(row["present"] for row in overview)
    if sizes:
        print("Group sizes: " + ", ".join(f"{sizes[n]} x {n} photos" for n in sorted(sizes)))

    if details:
        for row in overview:
            print(f"\nGroup {row['number']} ({row['present']} photos)")
            for photo in store.group_photos(row["id"]):
                print(f"  {photo['rel_path']}")


def print_status(folder: Path | None, settings: Settings) -> None:
    from dinodedupe.embedder import device_name, pick_device   # imported here: loading PyTorch takes a few seconds

    print(f"Embedding device: {device_name(pick_device(settings.device))}")
    libs = [library.get(folder)] if folder else library.all_libraries()
    if not libs:
        print("No folders have been processed yet. Run: dinodedupe process <folder>")
        return
    for lib in libs:
        with Store(lib.db_path) as store:
            counts = store.counts()
            overview = store.group_overview()
            threshold = store.get_meta(GROUP_THRESHOLD)
        reviewed = sum(row["decided"] == row["present"] for row in overview)
        print(f"\n{lib.root}")
        if not lib.exists:
            print(f'  Folder not found. If it was moved: dinodedupe relink "{lib.root}" <new location>')
        print(f"  Photos: {counts['present']} ({counts['embedded']} embedded, {counts['missing']} missing)")
        print(f"  Groups: {len(overview)} ({reviewed} reviewed, {len(overview) - reviewed} pending)"
              + (f" at threshold {float(threshold)}" if threshold else ""))
        print(f"  Marked for removal: {counts['to_remove']}")


def _existing_library(folder: Path) -> library.Library:
    lib = library.get(folder)
    if not lib.exists:
        raise WorkflowError(f'Folder not found: {lib.root}. If it was moved: dinodedupe relink "{lib.root}" <new location>')
    return lib
