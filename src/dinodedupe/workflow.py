"""What the commands do, step by step: process, regroup, review, run, status,
apply, reset and relink."""

import subprocess
import sys
from collections import Counter
from pathlib import Path

from dinodedupe import grouping, library, remover
from dinodedupe.config import Settings
from dinodedupe.errors import UserError
from dinodedupe.output import point, space, topic
from dinodedupe.scanner import scan
from dinodedupe.store import Store

# Keys in the store's meta table: the settings the current groups were built with.
GROUP_THRESHOLD = "group_threshold"
GROUP_EMBEDDING_KEY = "group_embedding_key"


class WorkflowError(UserError):
    """A command can't run, with a message for the user."""


# --------------------------------------------------------------------------- process

def process_folder(folder: Path, settings: Settings, threshold: float | None = None) -> bool:
    """Scan, embed what is missing, group, and print a summary.

    `threshold` is the --threshold option. Without it, the folder keeps the threshold
    it was last grouped with (e.g. one chosen with regroup); a new folder uses the setting.
    Returns False if the user chose not to drop their review choices, so nothing was done.
    """
    lib, created = library.get_or_create(folder)
    if created:
        for other in library.overlapping(lib.root):
            point(f"Note: {other.root} is processed separately, so photos in both folders are embedded twice.")

    with Store(lib.db_path) as store:
        key = settings.embedding_key
        old_key = store.get_meta(GROUP_EMBEDDING_KEY)
        threshold = _threshold(store, threshold, settings)
        if not _may_rebuild(store, threshold, key):
            return False

        _scan(store, lib.root, settings)
        todo = store.needing_embedding(key)
        present = store.counts()["present"]
        topic()
        point(f"{present} photos: {present - len(todo)} already embedded, {len(todo)} to embed.")
        if old_key and old_key != key:
            point(f"Model or image settings changed ({old_key} -> {key}): all photos are embedded again.")
        if todo:
            _embed(store, lib.root, settings, todo)

        topic()
        if _group(store, key, threshold):
            print_summary(store, threshold)
            topic()
            point(f'Next: dinodedupe review "{lib.root}"')
    return True


def _may_rebuild(store: Store, threshold: float, key: str) -> bool:
    """If all groups are about to be rebuilt (new threshold, or new model or image settings)
    and the folder has review choices, ask whether to drop them. The groups change, so the
    choices made for the old groups no longer fit. True if nothing needs asking or the user
    answered yes (the choices are then dropped); False if the user answered no."""
    old_threshold = store.get_meta(GROUP_THRESHOLD)
    old_key = store.get_meta(GROUP_EMBEDDING_KEY)
    choices = store.counts()["choices"]
    reasons = []
    if old_threshold is not None and float(old_threshold) != threshold:
        reasons.append(f"The threshold changes from {float(old_threshold)} to {threshold}.")
    if old_key is not None and old_key != key:
        reasons.append(f"The model or image settings change ({old_key} -> {key}).")
    if not reasons or not choices:
        return True

    point(" ".join(reasons))
    point(f"All groups will be rebuilt and your Keep/Remove choices for {choices} photo(s) are dropped, "
          "so every group has to be reviewed again.")
    if not confirm("Drop the choices and rebuild the groups?"):
        point("Nothing done. Your groups and choices are unchanged.")
        return False
    store.clear_decisions()
    return True


def _scan(store: Store, root: Path, settings: Settings) -> None:
    space()                                     # for the progress bar
    found = scan(root, settings.extensions)
    for path, error in found.errors:
        point(f"WARNING: could not read {path}: {error}")
    changes = store.sync_scan(found.files)
    parts = [f"{len(changes.new)} new", f"{len(changes.changed)} changed",
             f"{len(changes.missing)} missing", f"{len(changes.returned)} back"]
    point(f"Found {len(found.files)} photos ({', '.join(parts)}).")


def _embed(store: Store, root: Path, settings: Settings, todo) -> None:
    from dinodedupe.embedder import Embedder, device_name   # imported here: loading PyTorch takes a few seconds

    embedder = Embedder(settings)
    point(f"Using the {settings.model} model on the {device_name(embedder.device)}.")
    space()
    result = embedder.embed_photos(root, todo, lambda items: store.save_embeddings(items, settings.embedding_key))
    if result.failed:
        point(f"WARNING: {len(result.failed)} photo(s) could not be read; they are tried again next time:")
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
        point("Need at least two embedded photos to look for duplicates.")
        return False

    old_threshold = store.get_meta(GROUP_THRESHOLD)
    if old_threshold is None or store.get_meta(GROUP_EMBEDDING_KEY) != key:
        _full_grouping(store, emb, threshold)
    elif float(old_threshold) != threshold:
        point(f"Threshold changed from {float(old_threshold)} to {threshold}: rebuilding all groups.")
        _full_grouping(store, emb, threshold)
    else:
        _incremental_grouping(store, emb, threshold)

    store.set_meta(GROUP_THRESHOLD, threshold)
    store.set_meta(GROUP_EMBEDDING_KEY, key)
    return True


def _full_grouping(store: Store, emb, threshold: float) -> None:
    space()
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
    space()
    for g in grouping.greedy_groups(emb.vectors[rest], threshold):
        rows = [rest[i] for i in g]
        new_groups.append((emb.ids[rows[0]], emb.vectors[rows[0]], emb.ids[rows]))
    store.extend_groups(joins, new_groups)
    if joins or new_groups:
        point(f"{len(joins)} photo(s) joined existing groups, {len(new_groups)} new group(s).")


# --------------------------------------------------------------------------- regroup

def regroup_folder(folder: Path, threshold: float | None, settings: Settings, details: bool = False) -> None:
    """Group again from stored embeddings, without running the model.

    A new threshold rebuilds all groups (asking first if there are review choices, which
    are then dropped). The same threshold keeps the groups and choices and only places
    embedded photos that are in no group yet.
    """
    lib = _existing_library(folder)
    with Store(lib.db_path) as store:
        key = store.get_meta(GROUP_EMBEDDING_KEY)
        if key is None:
            raise WorkflowError(f'{lib.root} has no embeddings yet. Run: dinodedupe process "{lib.root}"')
        threshold = _threshold(store, threshold, settings)
        if not _may_rebuild(store, threshold, key):
            return

        _scan(store, lib.root, settings)
        waiting = len(store.needing_embedding(key))
        if waiting:
            point(f"{waiting} photo(s) are not embedded yet and are left out. "
                  "Run 'dinodedupe process' to include them.")
        if float(store.get_meta(GROUP_THRESHOLD)) == threshold:
            point(f"Same threshold as before ({threshold}): the groups and your choices are kept, "
                  "and only photos that are in no group yet are placed.")

        topic()
        if _group(store, key, threshold):            # prints why if there are too few photos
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
        if store.get_meta(GROUP_EMBEDDING_KEY) is None:
            raise WorkflowError(f'{lib.root} has not been grouped yet. Run: dinodedupe process "{lib.root}"')

    app = Path(__file__).with_name("review_app.py")
    point(f"Opening the review page for {lib.root} in your browser.")
    point("Press Ctrl+C here when you are done.")
    subprocess.run([sys.executable, "-m", "streamlit", "run", str(app),
                    "--server.address=localhost",   # only this computer can open the page, not the network
                    "--server.showEmailPrompt=false", "--browser.gatherUsageStats=false",
                    "--server.fileWatcherType=none", "--client.toolbarMode=minimal",
                    "--server.headless=false", "--", lib.id])


def run_folder(folder: Path, settings: Settings, threshold: float | None = None) -> None:
    """`process`, then `review` if there is anything to review."""
    if not process_folder(folder, settings, threshold):
        return
    with Store(library.get(folder).db_path) as store:
        has_groups = bool(store.group_overview())
    topic()
    if has_groups:
        open_review(folder)
    else:
        point("No duplicate groups, so there is nothing to review.")


# --------------------------------------------------------------------------- status

def print_summary(store: Store, threshold: float, details: bool = False) -> None:
    overview = store.group_overview()
    in_groups = sum(row["present"] for row in overview)
    others = store.counts()["embedded"] - in_groups
    largest = max((row["present"] for row in overview), default=0)
    point(f"Threshold {threshold}: {len(overview)} groups with {in_groups} photos "
          f"(largest: {largest}), {others} photos not duplicates.")

    sizes = Counter(row["present"] for row in overview)
    if sizes:
        print("Group sizes: " + ", ".join(f"{sizes[n]} x {n} photos" for n in sorted(sizes)))

    if details:
        for row in overview:
            point(f"Group {row['number']} ({row['present']} photos)")
            for photo in store.group_photos(row["id"]):
                print(f"  {photo['rel_path']}")


def print_status(folder: Path | None, settings: Settings) -> None:
    from dinodedupe.embedder import device_name, pick_device   # imported here: loading PyTorch takes a few seconds

    point(f"Embedding device: {device_name(pick_device(settings.device))}")
    libs = [library.get(folder)] if folder else library.all_libraries()
    if not libs:
        point("No folders have been processed yet. Run: dinodedupe process <folder>")
        return
    for lib in libs:
        with Store(lib.db_path) as store:
            counts = store.counts()
            overview = store.group_overview()
            threshold = store.get_meta(GROUP_THRESHOLD)
        reviewed = sum(row["decided"] == row["present"] for row in overview)
        topic()
        point(str(lib.root))
        if not lib.exists:
            print(f'  Folder not found. If it was moved: dinodedupe relink "{lib.root}" <new location>')
        print(f"  Photos: {counts['present']} ({counts['embedded']} embedded, {counts['missing']} missing)")
        print(f"  Groups: {len(overview)} ({reviewed} reviewed, {len(overview) - reviewed} pending)"
              + (f" at threshold {float(threshold)}" if threshold else ""))
        print(f"  Marked for removal: {counts['to_remove']}")


# --------------------------------------------------------------------------- apply

def apply_folder(folder: Path, permanent: bool, yes: bool, allow_whole_groups: bool = False) -> None:
    """Delete the photos marked Remove, after showing what will happen and asking.

    `yes` skips the first question. Groups in which every photo would be deleted are shown
    after it, with a second question, which only `allow_whole_groups` skips. Answering no
    there keeps the photos of those groups and deletes the others.
    """
    lib = _existing_library(folder)
    with Store(lib.db_path) as store:
        plan = remover.plan_removal(store, lib.root)
        if plan.skipped:
            point(f"{len(plan.skipped)} photo(s) marked Remove are skipped:")
            for rel, reason in plan.skipped:
                print(f"  {rel}: {reason}")
        if not plan.photos:
            point("Nothing to delete." if plan.skipped else "No photos are marked Remove, so nothing is deleted.")
            return

        where = "permanently" if permanent else "to the Recycle Bin"
        point(f"{len(plan.photos)} photo(s) ({_size(plan.total_bytes)}) will be deleted {where} from {lib.root}.")
        if not yes and not confirm(f"Delete these {len(plan.photos)} photo(s)?"):
            point("Nothing deleted.")
            return

        photos = plan.photos
        if plan.whole_groups:
            point("WARNING: no photo would be left in these groups, so no copy of the scene would be kept:")
            for group in plan.whole_groups:
                print(f"  Group {group.number}: {', '.join(group.deleting)}")
                if group.missing:
                    print(f"    (the other photos of this group are no longer found: {', '.join(group.missing)})")
            if not allow_whole_groups and not confirm("Delete every photo of these groups too?"):
                in_whole_groups = {path for group in plan.whole_groups for path in group.deleting}
                photos = [photo for photo in photos if photo["rel_path"] not in in_whole_groups]
                point(f'The photos of these groups are kept. To keep one photo of each: dinodedupe review "{lib.root}"\n'
                      "To delete whole groups without this question: dinodedupe apply --allow-whole-groups")
                if not photos:
                    point("Nothing deleted.")
                    return

        topic()
        space()
        result = remover.delete_photos(store, lib.root, photos, permanent)

    point(f"Deleted {result.deleted} photo(s), {_size(result.freed_bytes)}"
          + ("." if permanent else " (they can still be restored from the Recycle Bin)."))
    if result.failed:
        point(f"WARNING: {len(result.failed)} photo(s) could not be deleted and are left as they were:")
        for rel, error in result.failed:
            print(f"  {rel}: {error}")
    point("Groups left with fewer than 2 photos no longer appear in review.")


def confirm(question: str) -> bool:
    """Ask a yes/no question. Only y or n (also yes or no, in any capitals) are accepted:
    anything else, also an empty answer, asks again. With no input to read (e.g. the
    command runs in a script), the answer is no."""
    while True:
        try:
            answer = input(f"\n{question} [y/n]: ").strip().lower()
        except EOFError:
            print()
            return False
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        point("Please type y or n.")


def _size(n_bytes: int) -> str:
    if n_bytes >= 1_000_000_000:
        return f"{n_bytes / 1_000_000_000:.1f} GB"
    return f"{n_bytes / 1_000_000:.1f} MB"


# --------------------------------------------------------------------------- reset and relink

def reset_folder(folder: Path, embeddings: bool, decisions: bool, everything: bool, yes: bool) -> None:
    """Clear stored data of one folder. Photos are never touched."""
    if not (embeddings or decisions or everything):
        raise WorkflowError("Choose what to clear: --embeddings, --decisions or --all.")
    lib = library.get(folder)          # works even if the photo folder no longer exists
    if embeddings:
        decisions = True   # new embeddings mean new groups, so the old choices no longer fit
    if everything:
        what = "everything stored for this folder (embeddings, groups and Keep/Remove choices)"
    else:
        what = "the embeddings, groups and Keep/Remove choices" if embeddings else "the Keep/Remove choices"
    point(f"This clears {what} of {lib.root}. Your photos are not touched.")
    if not yes and not confirm("Continue?"):
        point("Nothing cleared.")
        return

    if everything:
        library.unregister(lib.root)
        point("Cleared. The folder is no longer in the list of processed folders.")
        return
    with Store(lib.db_path) as store:
        if embeddings:
            store.clear_embeddings()
            store.replace_groups([])
            store.delete_meta(GROUP_EMBEDDING_KEY)   # the next process embeds and groups from scratch
        if decisions:
            store.clear_decisions()
    point(f'Cleared. Next: dinodedupe process "{lib.root}"' if embeddings else "Cleared.")


def relink_folder(old: Path, new: Path) -> None:
    lib = library.relink(old, new)
    point(f"{library.normalise(old)} is now linked to {lib.root}.")
    point(f'Run: dinodedupe process "{lib.root}" to check the photos there.')


def _existing_library(folder: Path) -> library.Library:
    lib = library.get(folder)
    if not lib.exists:
        raise WorkflowError(f'Folder not found: {lib.root}. If it was moved: dinodedupe relink "{lib.root}" <new location>')
    return lib
