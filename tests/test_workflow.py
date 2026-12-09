"""End-to-end tests of process, regroup and status, with a fake embedder.

Each test "photo" is a text file holding its own embedding, e.g. "1,0,0", so a test
decides exactly which photos are similar.
"""

import numpy as np
import pytest
import torch

from dinodedupe import embedder, library, workflow
from dinodedupe.config import Settings
from dinodedupe.store import Store

SETTINGS = Settings(threshold=0.9)


class FakeEmbedder:
    def __init__(self, settings):
        self.device = torch.device("cpu")

    def embed_photos(self, root, todo, save, progress=True):
        items = [(image_id, np.array((root / rel).read_text().split(","), dtype=np.float32))
                 for image_id, rel in todo]
        save(items)
        return embedder.EmbedResult(embedded=len(items))


@pytest.fixture(autouse=True)
def fake_embedder(monkeypatch):
    monkeypatch.setattr(embedder, "Embedder", FakeEmbedder)


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "Photos"
    root.mkdir()
    return root


def add(folder, name, vector):
    (folder / name).write_text(",".join(str(v) for v in vector))


def groups(folder):
    """{group number: [photos]} as the review page would see it."""
    with Store(library.get(folder).db_path) as store:
        return {row["number"]: [p["rel_path"] for p in store.group_photos(row["id"])]
                for row in store.group_overview()}


def process(folder, threshold=None, settings=SETTINGS):
    workflow.process_folder(folder, settings, threshold)


def test_first_process_groups_similar_photos(folder):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.99, 0.1, 0])
    add(folder, "b.jpg", [0, 1, 0])
    add(folder, "c.jpg", [0, 0, 1])
    process(folder)
    assert groups(folder) == {1: ["a1.jpg", "a2.jpg"]}


def test_new_photos_join_existing_groups_or_form_new_ones(folder, capsys):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.99, 0.1, 0])
    add(folder, "b.jpg", [0, 1, 0])
    process(folder)

    add(folder, "a3.jpg", [0.98, 0.05, 0])     # matches group 1's anchor
    add(folder, "b2.jpg", [0.05, 0.99, 0])     # matches the old ungrouped b.jpg
    process(folder)
    assert groups(folder) == {1: ["a1.jpg", "a2.jpg", "a3.jpg"], 2: ["b.jpg", "b2.jpg"]}
    assert "1 photo(s) joined existing groups, 1 new group(s)" in capsys.readouterr().out


def test_decisions_survive_regrouping(folder):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.99, 0.1, 0])
    process(folder)
    with Store(library.get(folder).db_path) as store:
        with store.transaction() as c:
            c.execute("INSERT INTO decisions (image_id, decision, decided_at) "
                      "SELECT id, 'Keep', 'now' FROM images")
    process(folder, threshold=0.95)
    with Store(library.get(folder).db_path) as store:
        assert store.counts()["decided"] == 2


def test_changed_threshold_rebuilds_with_message(folder, capsys):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.9, 0.3, 0])        # similarity about 0.95
    process(folder, threshold=0.9)
    assert groups(folder) == {1: ["a1.jpg", "a2.jpg"]}
    process(folder, threshold=0.97)
    assert "Threshold changed from 0.9 to 0.97: rebuilding all groups" in capsys.readouterr().out
    assert groups(folder) == {}


def test_regroup_threshold_is_kept_by_next_process(folder, capsys):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.9, 0.3, 0])
    process(folder, threshold=0.9)
    workflow.regroup_folder(folder, 0.97, SETTINGS)
    assert groups(folder) == {}
    capsys.readouterr()
    process(folder)                              # no --threshold: keeps 0.97
    assert "Threshold changed" not in capsys.readouterr().out
    assert groups(folder) == {}


def test_edited_photo_is_embedded_and_grouped_again(folder):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.99, 0.1, 0])
    add(folder, "b.jpg", [0, 1, 0])
    process(folder)
    add(folder, "a2.jpg", [0.0, 0.99, 0.1])     # edited: now looks like b.jpg (different size)
    process(folder)
    assert groups(folder) == {2: ["a2.jpg", "b.jpg"]}   # group 1 has one photo left, so it is hidden


def test_edited_photo_must_be_reviewed_again(folder):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.99, 0.1, 0])
    process(folder)
    with Store(library.get(folder).db_path) as store:
        store.save_decisions([(p["id"], "Remove" if p["rel_path"] == "a2.jpg" else "Keep")
                              for p in store.group_photos(store.group_overview()[0]["id"])])
    add(folder, "a2.jpg", [0.99, 0.1, 0.0])      # edited: still similar, but the file changed
    process(folder)
    with Store(library.get(folder).db_path) as store:
        row = store.group_overview()[0]
        assert (row["present"], row["decided"]) == (2, 1)   # pending again: only a1.jpg is decided
        assert store.counts()["to_remove"] == 0             # the old Remove no longer applies


def test_deleted_anchor_still_attracts_new_photos(folder):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.99, 0.1, 0])
    process(folder)
    (folder / "a1.jpg").unlink()                 # the anchor is gone ...
    process(folder)
    assert groups(folder) == {}                  # ... leaving one photo, so no group to show
    add(folder, "a3.jpg", [0.98, 0.05, 0])
    process(folder)
    assert groups(folder) == {1: ["a2.jpg", "a3.jpg"]}   # matched the stored anchor embedding


def test_changed_model_embeds_everything_again(folder, capsys):
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.99, 0.1, 0])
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
    add(folder, "a1.jpg", [1, 0, 0])
    add(folder, "a2.jpg", [0.99, 0.1, 0])
    add(folder, "b.jpg", [0, 1, 0])
    process(folder)
    workflow.regroup_folder(folder, None, SETTINGS, details=True)
    out = capsys.readouterr().out
    assert "1 groups with 2 photos (largest: 2), 1 photos not duplicates" in out
    assert "Group 1 (2 photos)\n  a1.jpg\n  a2.jpg" in out
    workflow.print_status(folder, SETTINGS)
    out = capsys.readouterr().out
    assert "Photos: 3 (3 embedded, 0 missing)" in out and "Groups: 1 (0 reviewed, 1 pending) at threshold 0.9" in out
