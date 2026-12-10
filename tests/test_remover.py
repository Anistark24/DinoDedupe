"""Tests of apply, reset, relink and run, through the real command line (CliRunner).

With the fake embedder from helpers.py, each test "photo" is a text file holding its
own embedding.
"""

import os

import pytest
from helpers import use_fake_embedder, write_photo
from typer.testing import CliRunner

from dinodedupe import cli, library, remover, workflow
from dinodedupe.config import Settings
from dinodedupe.store import Store

VECTORS = {"a1.jpg": [1, 0, 0], "a2.jpg": [0.99, 0.1, 0],
           "b1.jpg": [0, 1, 0], "b2.jpg": [0.05, 0.99, 0], "c.jpg": [0, 0, 1]}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A processed folder with two groups: a1+a2 and b1+b2."""
    use_fake_embedder(monkeypatch)
    root = tmp_path / "Photos"
    root.mkdir()
    for name, vector in VECTORS.items():
        write_photo(root, name, vector)
    workflow.process_folder(root, Settings())
    return root


@pytest.fixture
def trash(tmp_path, monkeypatch):
    """Replaces the Recycle Bin: records the names and moves the files to tmp_path/Trash
    (keeping their modification time, like the real Recycle Bin)."""
    sent = []
    (tmp_path / "Trash").mkdir()

    def fake_send2trash(path):
        sent.append(os.path.basename(path))
        os.replace(path, tmp_path / "Trash" / os.path.basename(path))

    monkeypatch.setattr(remover, "send2trash", fake_send2trash)
    return sent


def mark(folder, **decisions):
    """mark(folder, a2_jpg="Remove") saves decisions by file name (dots written as _)."""
    with Store(library.get(folder).db_path) as store:
        ids = {row["rel_path"]: row["id"] for row in store.conn.execute("SELECT id, rel_path FROM images")}
        store.save_decisions([(ids[name.replace("_", ".")], d) for name, d in decisions.items()])


def run(*args, input=None):
    result = CliRunner().invoke(cli.app, [str(a) for a in args], input=input)
    return result.exit_code, result.output


def store_of(folder):
    return Store(library.get(folder).db_path)


# --------------------------------------------------------------------------- apply

def test_apply_sends_to_trash_and_updates_status(folder, trash):
    mark(folder, a1_jpg="Keep", a2_jpg="Remove")
    code, out = run("apply", folder, input="y\n")
    assert code == 0 and "1 photo(s)" in out and "to the Recycle Bin" in out
    assert trash == ["a2.jpg"] and not (folder / "a2.jpg").exists()
    with store_of(folder) as store:
        counts = store.counts()
        assert (counts["to_remove"], counts["missing"]) == (0, 1)
        assert [row["number"] for row in store.group_overview()] == [2]   # group 1 has one photo left
        assert store.conn.execute("SELECT applied_at FROM decisions WHERE decision = 'Remove'").fetchone()[0]
    code, out = run("status", folder)
    assert "Marked for removal: 0" in out and "1 missing" in out


def test_permanent_deletes_without_trash_and_folder_can_be_left_out(folder, monkeypatch):
    monkeypatch.setattr(remover, "send2trash", lambda path: pytest.fail("trash used with --permanent"))
    mark(folder, b2_jpg="Remove")
    code, out = run("apply", "--permanent", "--yes")   # the only processed folder is used
    assert code == 0 and "permanently" in out
    assert not (folder / "b2.jpg").exists()


def test_no_or_no_input_deletes_nothing(folder, trash):
    mark(folder, a2_jpg="Remove")
    for answer in ["n\n", "NO\n", None]:                 # None: no input at all (e.g. a script)
        code, out = run("apply", folder, input=answer)
        assert "Delete these 1 photo(s)? [y/n]" in out and "Nothing deleted" in out
    assert trash == [] and (folder / "a2.jpg").exists()


def test_only_y_or_n_is_accepted(folder, trash):
    mark(folder, a2_jpg="Remove")
    code, out = run("apply", folder, input="\nmaybe\nYES\n")   # empty and "maybe" are asked again
    assert out.count("Please type y or n.") == 2 and trash == ["a2.jpg"]


def test_edited_and_missing_photos_are_skipped(folder, trash):
    mark(folder, a2_jpg="Remove", b2_jpg="Remove")
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0.0])   # edited after review (not processed again)
    (folder / "b2.jpg").unlink()                 # deleted by hand
    code, out = run("apply", folder, "--yes")
    assert "a2.jpg: changed since it was reviewed" in out
    assert "b2.jpg: file not found" in out
    assert "Nothing to delete" in out and trash == []


def test_whole_group_needs_a_second_yes(folder, trash):
    mark(folder, a1_jpg="Remove", a2_jpg="Remove")
    code, out = run("apply", folder, input="y\nn\n")
    assert "Group 1: a1.jpg, a2.jpg" in out and "Nothing deleted" in out and trash == []
    code, out = run("apply", folder, input="y\ny\n")
    assert sorted(trash) == ["a1.jpg", "a2.jpg"]


def test_whole_groups_are_shown_only_after_the_first_yes(folder, trash):
    mark(folder, a1_jpg="Remove", a2_jpg="Remove")
    code, out = run("apply", folder, input="n\n")
    assert "Delete these 2 photo(s)? [y/n]" in out and "WARNING" not in out and trash == []
    code, out = run("apply", folder, input="y\nn\n")
    assert out.index("Delete these 2 photo(s)?") < out.index("WARNING") < out.index("Delete every photo of these groups too?")


def test_no_to_whole_groups_still_deletes_the_other_photos(folder, trash):
    mark(folder, a1_jpg="Remove", a2_jpg="Remove", b1_jpg="Keep", b2_jpg="Remove")
    code, out = run("apply", folder, input="y\nn\n")
    assert "The photos of these groups are kept" in out
    assert trash == ["b2.jpg"] and (folder / "a1.jpg").exists() and (folder / "a2.jpg").exists()


def test_yes_does_not_skip_the_whole_group_question(folder, trash):
    mark(folder, a1_jpg="Remove", a2_jpg="Remove")
    for answer in ["n\n", None]:
        code, out = run("apply", folder, "--yes", input=answer)
        assert "Delete these" not in out                         # the first question is skipped ...
        assert "Delete every photo of these groups too?" in out and "Nothing deleted" in out   # ... the second is not
    assert trash == []
    code, out = run("apply", folder, "--yes", "--allow-whole-groups")
    assert "[y/n]" not in out and sorted(trash) == ["a1.jpg", "a2.jpg"]


def test_replaced_photo_is_not_deleted(folder, trash):
    mark(folder, a2_jpg="Remove")
    (folder / "a2.jpg").unlink()
    workflow.process_folder(folder, Settings())
    write_photo(folder, "a2.jpg", [0.5, 0.5, 0.7])     # a different photo with the same name
    workflow.process_folder(folder, Settings())
    code, out = run("apply", folder, "--yes")
    assert "No photos are marked Remove" in out
    assert trash == [] and (folder / "a2.jpg").exists()


def test_photo_restored_from_trash_comes_back_undecided(folder, trash, tmp_path):
    mark(folder, a1_jpg="Keep", a2_jpg="Remove")
    run("apply", folder, "--yes")
    os.replace(tmp_path / "Trash" / "a2.jpg", folder / "a2.jpg")   # the user restores it
    workflow.process_folder(folder, Settings())
    with store_of(folder) as store:
        row = store.group_overview()[0]
        assert (row["number"], row["present"], row["decided"]) == (1, 2, 1)   # group 1 is back, pending
        assert store.counts()["to_remove"] == 0


def test_failed_deletion_is_reported_and_photo_kept(folder, monkeypatch):
    def refuse(path):
        raise PermissionError("in use by another program")

    monkeypatch.setattr(remover, "send2trash", refuse)
    mark(folder, a2_jpg="Remove")
    code, out = run("apply", folder, "--yes")
    assert "could not be deleted" in out and "a2.jpg: in use by another program" in out
    with store_of(folder) as store:
        assert store.counts()["to_remove"] == 1                 # still marked, can be tried again


# --------------------------------------------------------------------------- reset

def test_reset_needs_a_choice(folder):
    code, out = run("reset", folder)
    assert code == 1 and "--embeddings, --decisions or --all" in out


def test_reset_asks_first(folder):
    code, out = run("reset", folder, "--decisions", input="n\n")
    assert "Nothing cleared" in out


def test_reset_embeddings_clears_choices_too(folder):
    mark(folder, a2_jpg="Remove")
    code, out = run("reset", folder, "--embeddings", input="y\n")
    assert code == 0 and "Keep/Remove choices" in out and "Cleared" in out
    with store_of(folder) as store:
        assert store.counts()["embedded"] == 0 and store.group_overview() == []
        assert store.counts()["decided"] == 0
    workflow.process_folder(folder, Settings())                 # embeds and groups from scratch
    with store_of(folder) as store:
        assert len(store.group_overview()) == 2 and store.counts()["decided"] == 0


def test_reset_decisions(folder):
    mark(folder, a2_jpg="Remove")
    run("reset", folder, "--decisions", "--yes")
    with store_of(folder) as store:
        assert store.counts()["decided"] == 0 and store.counts()["embedded"] == 5


def test_reset_all_forgets_folder_but_keeps_photos(folder, tmp_path):
    db = library.get(folder).db_path
    os.rename(folder, tmp_path / "Moved")                        # also works when the folder is gone
    code, out = run("reset", folder, "--all", "--yes")
    assert code == 0 and library.find(folder) is None and not db.exists()
    assert len(list((tmp_path / "Moved").iterdir())) == 5


# --------------------------------------------------------------------------- relink and run

def test_relink_after_moving_folder(folder, tmp_path):
    mark(folder, a2_jpg="Remove")
    moved = tmp_path / "Moved"
    os.rename(folder, moved)
    code, out = run("status", folder)
    assert "Folder not found" in out and "relink" in out
    code, out = run("relink", folder, moved)
    assert code == 0 and "is now linked to" in out
    code, out = run("status", moved)
    assert "Marked for removal: 1" in out                         # the stored choices came along


def test_relink_unknown_folder(tmp_path):
    (tmp_path / "New").mkdir()
    code, out = run("relink", tmp_path / "Old", tmp_path / "New")
    assert code == 1 and "has not been processed yet" in out


def test_run_processes_then_reviews(tmp_path, monkeypatch):
    use_fake_embedder(monkeypatch)
    opened = []
    monkeypatch.setattr(workflow, "open_review", opened.append)
    root = tmp_path / "Photos"
    root.mkdir()
    write_photo(root, "x.jpg", [1, 0, 0])
    write_photo(root, "y.jpg", [0, 1, 0])
    code, out = run("run", root)
    assert code == 0 and "nothing to review" in out and opened == []
    write_photo(root, "x2.jpg", [0.99, 0.1, 0])
    code, out = run("run", root)
    assert code == 0 and opened == [root]


def test_run_stops_when_choices_are_not_dropped(folder, monkeypatch):
    opened = []
    monkeypatch.setattr(workflow, "open_review", opened.append)
    mark(folder, a1_jpg="Keep", a2_jpg="Remove")
    code, out = run("run", folder, "--threshold", "0.99", input="n\n")
    assert code == 0 and "Drop the choices and rebuild the groups? [y/n]" in out and "Nothing done" in out
    assert opened == []
    with store_of(folder) as store:
        assert store.counts()["choices"] == 2


# --------------------------------------------------------------------------- the last copy of a scene

def test_kept_photo_deleted_by_hand_protects_the_last_copy(folder, trash):
    mark(folder, a1_jpg="Keep", a2_jpg="Remove")
    (folder / "a1.jpg").unlink()                   # the kept photo is deleted by hand, not processed again
    code, out = run("apply", folder, input="y\nn\n")
    assert "Group 1: a2.jpg" in out and "no longer found: a1.jpg" in out
    assert trash == [] and (folder / "a2.jpg").exists()
    code, out = run("apply", folder, input="y\ny\n")   # the user can still delete it on purpose
    assert trash == ["a2.jpg"]


def test_last_copy_is_protected_after_process_too(folder, trash):
    mark(folder, a1_jpg="Keep", a2_jpg="Remove")
    (folder / "a1.jpg").unlink()
    workflow.process_folder(folder, Settings())    # group 1 now has one photo, so review hides it
    code, out = run("apply", folder, input="y\nn\n")
    assert "Group 1: a2.jpg" in out and trash == []


def test_larger_group_with_its_kept_photo_gone(folder, trash):
    write_photo(folder, "b3.jpg", [0.1, 0.98, 0])
    workflow.process_folder(folder, Settings())    # group 2: b1, b2, b3
    mark(folder, b1_jpg="Keep", b2_jpg="Remove", b3_jpg="Remove")
    (folder / "b1.jpg").unlink()
    code, out = run("apply", folder, input="y\nn\n")
    assert "Group 2: b2.jpg, b3.jpg" in out and "no longer found: b1.jpg" in out and trash == []


def test_photo_deleted_earlier_by_apply_is_not_reported_as_missing(folder, trash):
    mark(folder, a1_jpg="Keep", a2_jpg="Remove")
    run("apply", folder, input="y\n")              # a2.jpg goes to the Recycle Bin
    mark(folder, a1_jpg="Remove")                  # later the last photo is marked Remove too
    code, out = run("apply", folder, input="y\nn\n")
    assert "Group 1: a1.jpg" in out and "no longer found" not in out
    assert trash == ["a2.jpg"] and (folder / "a1.jpg").exists()
