import os
import sqlite3

import numpy as np
import pytest

from dinodedupe.config import DEFAULTS
from dinodedupe.scanner import scan
from dinodedupe.store import Store

KEY = "base|336|squash"


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "lib.sqlite")
    yield s
    s.close()


def _scan(folder):
    return scan(folder, DEFAULTS.extensions, progress=False).files


def test_first_scan_adds_everything(store, photo_folder):
    r = store.sync_scan(_scan(photo_folder))
    assert len(r.new) == 4 and not (r.changed or r.missing or r.returned)
    assert store.counts()["present"] == 4


def test_rescan_detects_new_changed_missing_returned(store, photo_folder):
    store.sync_scan(_scan(photo_folder))
    (photo_folder / "e.jpg").write_bytes(b"e")                           # new
    (photo_folder / "a.jpg").write_bytes(b"changed")                     # changed size
    moved_out = photo_folder.parent / "c_backup.png"
    os.replace(photo_folder / "2024" / "c.png", moved_out)              # missing
    r = store.sync_scan(_scan(photo_folder))
    assert (r.new, r.changed, r.missing, r.unchanged) == (["e.jpg"], ["a.jpg"], ["2024/c.png"], 2)
    os.replace(moved_out, photo_folder / "2024" / "c.png")              # comes back
    r = store.sync_scan(_scan(photo_folder))
    assert r.returned == ["2024/c.png"]


def test_embeddings_roundtrip_and_settings_key(store, photo_folder):
    store.sync_scan(_scan(photo_folder))
    todo = store.needing_embedding(KEY)
    assert len(todo) == 4
    vecs = np.random.default_rng(0).normal(size=(4, 8)).astype(np.float32)
    store.save_embeddings(zip([i for i, _ in todo], vecs), KEY)
    assert store.needing_embedding(KEY) == []
    loaded = store.load_embeddings(KEY)
    assert loaded.rel_paths == sorted(p for _, p in todo)
    np.testing.assert_array_equal(loaded.vectors, vecs)                 # same (sorted) order
    assert len(store.needing_embedding("large|336|squash")) == 4         # other settings: embed again


def test_changed_photo_loses_embedding(store, photo_folder):
    store.sync_scan(_scan(photo_folder))
    todo = store.needing_embedding(KEY)
    store.save_embeddings([(i, np.ones(8)) for i, _ in todo], KEY)
    (photo_folder / "a.jpg").write_bytes(b"different size")
    store.sync_scan(_scan(photo_folder))
    assert [p for _, p in store.needing_embedding(KEY)] == ["a.jpg"]


def test_replaced_photo_loses_its_decision(store, photo_folder):
    store.sync_scan(_scan(photo_folder))
    store.save_decisions([(i, "Remove") for i, _ in store.needing_embedding(KEY)])
    (photo_folder / "a.jpg").unlink()                                   # deleted ...
    store.sync_scan(_scan(photo_folder))
    (photo_folder / "a.jpg").write_bytes(b"another photo, same name")   # ... and replaced
    r = store.sync_scan(_scan(photo_folder))
    assert r.changed == ["a.jpg"] and r.returned == []
    decided = {row["rel_path"] for row in store.conn.execute(
        "SELECT rel_path FROM images JOIN decisions ON decisions.image_id = images.id")}
    assert decided == {"B.JPG", "2024/c.png", "2024/trip/d.webp"}     # the new a.jpg is not marked Remove
    assert store.counts()["to_remove"] == 3


def test_missing_photos_not_loaded(store, photo_folder):
    store.sync_scan(_scan(photo_folder))
    store.save_embeddings([(i, np.ones(8)) for i, _ in store.needing_embedding(KEY)], KEY)
    (photo_folder / "a.jpg").unlink()
    store.sync_scan(_scan(photo_folder))
    assert "a.jpg" not in store.load_embeddings(KEY).rel_paths
    assert "a.jpg" in store.load_embeddings(KEY, present_only=False).rel_paths
    assert store.counts()["missing"] == 1


def test_meta_values(store, tmp_path):
    assert store.get_meta("schema_version") == "1"
    assert store.get_meta("group_threshold") is None
    store.set_meta("group_threshold", 0.65)
    store.close()
    with Store(tmp_path / "lib.sqlite") as reopened:                    # saved on disk
        assert reopened.get_meta("group_threshold") == "0.65"


def test_failed_transaction_leaves_nothing(store, photo_folder):
    store.sync_scan(_scan(photo_folder))
    ids = [i for i, _ in store.needing_embedding(KEY)]
    with pytest.raises(sqlite3.Error):
        with store.transaction() as c:
            c.execute("UPDATE images SET embedding = x'00', embedding_key = ? WHERE id = ?", (KEY, ids[0]))
            c.execute("INSERT INTO nonexistent_table VALUES (1)")
    assert len(store.needing_embedding(KEY)) == 4                       # first update rolled back
