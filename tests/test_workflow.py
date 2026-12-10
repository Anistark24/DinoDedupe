"""End-to-end tests of process, regroup and status, with the fake embedder from
helpers.py: each test "photo" is a text file holding its own embedding, e.g. "1,0,0",
so a test decides exactly which photos are similar.
"""

import pytest
from helpers import use_fake_embedder, write_photo

from dinodedupe import library, workflow
from dinodedupe.config import Settings
from dinodedupe.store import Store

SETTINGS = Settings(threshold=0.9)


@pytest.fixture(autouse=True)
def fake_embedder(monkeypatch):
    use_fake_embedder(monkeypatch)


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "Photos"
    root.mkdir()
    return root


def groups(folder):
    """{group number: [photos]} as the review page would see it."""
    with Store(library.get(folder).db_path) as store:
        return {row["number"]: [p["rel_path"] for p in store.group_photos(row["id"])]
                for row in store.group_overview()}


def process(folder, threshold=None, settings=SETTINGS):
    workflow.process_folder(folder, settings, threshold)


def test_first_process_groups_similar_photos(folder):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0])
    write_photo(folder, "b.jpg", [0, 1, 0])
    write_photo(folder, "c.jpg", [0, 0, 1])
    process(folder)
    assert groups(folder) == {1: ["a1.jpg", "a2.jpg"]}


def test_new_photos_join_existing_groups_or_form_new_ones(folder, capsys):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0])
    write_photo(folder, "b.jpg", [0, 1, 0])
    process(folder)

    write_photo(folder, "a3.jpg", [0.98, 0.05, 0])     # matches group 1's anchor
    write_photo(folder, "b2.jpg", [0.05, 0.99, 0])     # matches the old ungrouped b.jpg
    process(folder)
    assert groups(folder) == {1: ["a1.jpg", "a2.jpg", "a3.jpg"], 2: ["b.jpg", "b2.jpg"]}
    assert "1 photo(s) joined existing groups, 1 new group(s)" in capsys.readouterr().out


def review_all(folder):
    """Mark every photo Keep, as if every group was reviewed."""
    with Store(library.get(folder).db_path) as store:
        store.save_decisions([(row["id"], "Keep") for row in store.conn.execute("SELECT id FROM images")])


def answer(monkeypatch, reply):
    """Answer the yes/no question with `reply` (True or False); records the questions asked."""
    asked = []
    monkeypatch.setattr(workflow, "confirm", lambda question: asked.append(question) or reply)
    return asked


def choices(folder):
    with Store(library.get(folder).db_path) as store:
        return store.counts()["choices"]


@pytest.fixture
def reviewed(folder):
    """A grouped folder (a1+a2 at 0.9) whose group has been reviewed."""
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.9, 0.3, 0])        # similarity about 0.95
    process(folder, threshold=0.9)
    review_all(folder)
    return folder


def test_new_threshold_after_review_asks_and_yes_drops_choices(reviewed, monkeypatch, capsys):
    asked = answer(monkeypatch, True)
    process(reviewed, threshold=0.97)
    out = capsys.readouterr().out
    assert len(asked) == 1 and "The threshold changes from 0.9 to 0.97." in out
    assert "choices for 2 photo(s) are dropped" in out
    assert choices(reviewed) == 0 and groups(reviewed) == {}


def test_no_leaves_everything_unchanged(reviewed, monkeypatch, capsys):
    answer(monkeypatch, False)
    write_photo(reviewed, "a3.jpg", [1, 0.01, 0])        # not even scanned when the answer is no
    process(reviewed, threshold=0.97)
    assert "Nothing done" in capsys.readouterr().out
    assert choices(reviewed) == 2 and groups(reviewed) == {1: ["a1.jpg", "a2.jpg"]}
    with Store(library.get(reviewed).db_path) as store:
        assert store.counts()["present"] == 2 and store.get_meta(workflow.GROUP_THRESHOLD) == "0.9"


def test_regroup_answered_no_changes_nothing(reviewed, monkeypatch):
    answer(monkeypatch, False)
    workflow.regroup_folder(reviewed, 0.97, SETTINGS)
    assert choices(reviewed) == 2 and groups(reviewed) == {1: ["a1.jpg", "a2.jpg"]}


def test_regroup_with_new_threshold_asks_too(reviewed, monkeypatch):
    asked = answer(monkeypatch, True)
    workflow.regroup_folder(reviewed, 0.97, SETTINGS)
    assert len(asked) == 1 and choices(reviewed) == 0 and groups(reviewed) == {}


def test_new_model_after_review_asks(reviewed, monkeypatch, capsys):
    asked = answer(monkeypatch, True)
    process(reviewed, settings=Settings(threshold=0.9, model="small"))
    assert len(asked) == 1 and "The model or image settings change" in capsys.readouterr().out
    assert choices(reviewed) == 0 and groups(reviewed) == {1: ["a1.jpg", "a2.jpg"]}


def test_same_threshold_keeps_choices_and_adds_new_photos(reviewed, monkeypatch):
    asked = answer(monkeypatch, True)
    write_photo(reviewed, "a3.jpg", [1, 0.01, 0])
    process(reviewed)                                    # no --threshold: the folder's own 0.9
    workflow.regroup_folder(reviewed, 0.9, SETTINGS)
    assert asked == [] and choices(reviewed) == 2
    with Store(library.get(reviewed).db_path) as store:
        row = store.group_overview()[0]
        assert (row["present"], row["decided"]) == (3, 2)   # pending again: only a3.jpg is new


def test_no_question_without_review_choices(folder, monkeypatch):
    asked = answer(monkeypatch, False)
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.9, 0.3, 0])
    process(folder, threshold=0.9)
    process(folder, threshold=0.97)                      # nothing reviewed yet: just regroups
    assert asked == [] and groups(folder) == {}


def test_changed_threshold_rebuilds_with_message(folder, capsys):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.9, 0.3, 0])        # similarity about 0.95
    process(folder, threshold=0.9)
    assert groups(folder) == {1: ["a1.jpg", "a2.jpg"]}
    process(folder, threshold=0.97)
    assert "Threshold changed from 0.9 to 0.97: rebuilding all groups" in capsys.readouterr().out
    assert groups(folder) == {}


def test_regroup_threshold_is_kept_by_next_process(folder, capsys):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.9, 0.3, 0])
    process(folder, threshold=0.9)
    workflow.regroup_folder(folder, 0.97, SETTINGS)
    assert groups(folder) == {}
    capsys.readouterr()
    process(folder)                              # no --threshold: keeps 0.97
    assert "Threshold changed" not in capsys.readouterr().out
    assert groups(folder) == {}


def test_edited_photo_is_embedded_and_grouped_again(folder):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0])
    write_photo(folder, "b.jpg", [0, 1, 0])
    process(folder)
    write_photo(folder, "a2.jpg", [0.0, 0.99, 0.1])     # edited: now looks like b.jpg (different size)
    process(folder)
    assert groups(folder) == {2: ["a2.jpg", "b.jpg"]}   # group 1 has one photo left, so it is hidden


def test_edited_photo_must_be_reviewed_again(folder):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0])
    process(folder)
    with Store(library.get(folder).db_path) as store:
        store.save_decisions([(p["id"], "Remove" if p["rel_path"] == "a2.jpg" else "Keep")
                              for p in store.group_photos(store.group_overview()[0]["id"])])
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0.0])      # edited: still similar, but the file changed
    process(folder)
    with Store(library.get(folder).db_path) as store:
        row = store.group_overview()[0]
        assert (row["present"], row["decided"]) == (2, 1)   # pending again: only a1.jpg is decided
        assert store.counts()["to_remove"] == 0             # the old Remove no longer applies


def test_deleted_anchor_still_attracts_new_photos(folder):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0])
    process(folder)
    (folder / "a1.jpg").unlink()                 # the anchor is gone ...
    process(folder)
    assert groups(folder) == {}                  # ... leaving one photo, so no group to show
    write_photo(folder, "a3.jpg", [0.98, 0.05, 0])
    process(folder)
    assert groups(folder) == {1: ["a2.jpg", "a3.jpg"]}   # matched the stored anchor embedding


def test_changed_model_embeds_everything_again(folder, capsys):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0])
    process(folder)
    capsys.readouterr()
    process(folder, settings=Settings(threshold=0.9, model="small"))
    out = capsys.readouterr().out
    assert "Model or image settings changed" in out and "0 already embedded, 2 to embed" in out
    assert groups(folder) == {1: ["a1.jpg", "a2.jpg"]}


def test_regroup_before_process_fails_clearly(folder):
    library.get_or_create(folder)
    with pytest.raises(workflow.WorkflowError, match="no embeddings yet"):
        workflow.regroup_folder(folder, None, SETTINGS)


def test_status_and_details(folder, capsys):
    write_photo(folder, "a1.jpg", [1, 0, 0])
    write_photo(folder, "a2.jpg", [0.99, 0.1, 0])
    write_photo(folder, "b.jpg", [0, 1, 0])
    process(folder)
    workflow.regroup_folder(folder, None, SETTINGS, details=True)
    out = capsys.readouterr().out
    assert "1 groups with 2 photos (largest: 2), 1 photos not duplicates" in out
    assert "Group 1 (2 photos)\n  a1.jpg\n  a2.jpg" in out
    workflow.print_status(folder, SETTINGS)
    out = capsys.readouterr().out
    assert "Photos: 3 (3 embedded, 0 missing)" in out and "Groups: 1 (0 reviewed, 1 pending) at threshold 0.9" in out
