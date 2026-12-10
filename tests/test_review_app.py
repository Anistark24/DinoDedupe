"""Tests of the review page, run with Streamlit's test tool (no browser needed)."""

import sys
from pathlib import Path

import numpy as np
import pytest
import torch
from PIL import Image
from streamlit.testing.v1 import AppTest

from dinodedupe import embedder, library, workflow
from dinodedupe.config import Settings
from dinodedupe.store import Store

APP = Path(workflow.__file__).with_name("review_app.py")

# Two groups: a1+a2 and b1+b2+b3; c is not a duplicate.
VECTORS = {"a1.jpg": [1, 0, 0], "a2.jpg": [0.99, 0.1, 0],
           "b1.jpg": [0, 1, 0], "b2.jpg": [0.05, 0.99, 0], "b3.jpg": [0.1, 0.98, 0], "c.jpg": [0, 0, 1]}


class FakeEmbedder:
    def __init__(self, settings):
        self.device = torch.device("cpu")

    def embed_photos(self, root, todo, save, progress=True):
        save([(image_id, np.array(VECTORS[rel], dtype=np.float32)) for image_id, rel in todo])
        return embedder.EmbedResult(embedded=len(todo))


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(embedder, "Embedder", FakeEmbedder)
    root = tmp_path / "Photos"
    root.mkdir()
    for name in VECTORS:
        Image.new("RGB", (64, 48), "gray").save(root / name)
    workflow.process_folder(root, Settings(threshold=0.9))
    found = library.get(root)
    monkeypatch.setattr(sys, "argv", [str(APP), found.id])
    return found


def start():
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.run()
    assert not at.exception
    return at


def decisions(lib):
    with Store(lib.db_path) as store:
        rows = store.conn.execute("SELECT i.rel_path, d.decision FROM decisions d "
                                  "JOIN images i ON i.id = d.image_id").fetchall()
    return {row["rel_path"]: row["decision"] for row in rows}


def test_opens_first_group_with_keep_selected(lib):
    at = start()
    assert at.subheader[0].value.startswith("Group 1 · 2 photos")
    assert [r.value for r in at.radio] == ["Keep", "Keep"]
    assert "0 of 2 groups reviewed" in at.markdown[0].value


def test_submit_saves_group_and_moves_on(lib):
    at = start()
    at.radio[1].set_value("Remove")
    at.button(key="submit_next").click()
    at.run()
    assert decisions(lib) == {"a1.jpg": "Keep", "a2.jpg": "Remove"}
    assert at.subheader[0].value.startswith("Group 2 · 3 photos")
    assert "1 photo(s) marked for removal" in at.markdown[0].value


def test_skip_saves_nothing(lib):
    at = start()
    at.radio[1].set_value("Remove")
    at.button(key="skip").click()
    at.run()
    assert decisions(lib) == {}
    assert at.subheader[0].value.startswith("Group 2")


def test_progress_is_kept_after_closing(lib):
    at = start()
    at.radio[0].set_value("Remove")
    at.button(key="submit_exit").click()
    at.run()
    assert "Your choices are saved" in at.success[0].value

    at = start()                                   # the page is opened again later
    assert at.subheader[0].value.startswith("Group 2")   # continues with the first unfinished group
    groups = {row["number"]: row["id"] for row in _overview(lib)}
    at.selectbox[0].set_value(groups[1]).run()     # reopen the reviewed group
    assert [r.value for r in at.radio] == ["Remove", "Keep"]


def test_all_reviewed_shows_apply_hint(lib):
    at = start()
    at.radio[1].set_value("Remove")
    at.button(key="submit_next").click()
    at.run()
    at.button(key="submit_next").click()
    at.run()
    assert "All groups are reviewed" in at.success[0].value
    assert "dinodedupe apply" in at.success[0].value
    assert not at.subheader and not at.radio             # only the messages, no group
    assert at.selectbox[0].value is None                 # the sidebar can still open any group
    at.selectbox[0].set_value(_overview(lib)[0]["id"]).run()
    assert at.subheader[0].value.startswith("Group 1")


def test_all_reviewed_without_removals_says_nothing_to_delete(lib):
    at = start()
    for _ in range(2):
        at.button(key="submit_next").click()
        at.run()
    assert "nothing to delete" in at.success[0].value and "dinodedupe apply" not in at.success[0].value


def test_reopened_page_shows_summary_when_all_reviewed(lib):
    at = start()
    for _ in range(2):
        at.button(key="submit_next").click()
        at.run()
    at = start()
    assert "All groups are reviewed" in at.success[0].value and not at.subheader


def test_skipping_the_last_pending_group_stays_on_it(lib):
    at = start()
    at.button(key="submit_next").click()           # group 1 done
    at.run()
    at.button(key="skip").click()                  # group 2 is the only one left
    at.run()
    assert "No other group is waiting for review" in at.info[0].value
    assert at.subheader[0].value.startswith("Group 2")


def test_photo_that_cannot_be_shown_is_explained_at_the_end(lib):
    (lib.root / "a2.jpg").write_bytes(b"broken")   # group 1 photo breaks after process
    at = start()
    assert "a2.jpg: cannot be shown" in at.warning[0].value
    assert at.selectbox[0].options[0] == "⚠️ Group 1"
    at.button(key="submit_next").click()
    at.run()
    assert at.subheader[0].value.startswith("Group 2")
    at.button(key="submit_next").click()           # the last group that can be finished
    at.run()
    assert not at.success and not at.info          # neither "all reviewed" nor "no other group"
    assert not at.subheader                         # only the messages, no group
    message = at.warning[0].value
    assert "Group 1 is still pending:** 1 photo could not be shown:\n\n- a2.jpg" in message
    assert "Fix or delete the file, then run:  \n`dinodedupe process" in message


def test_heic_photos_are_shown(tmp_path, monkeypatch):
    monkeypatch.setattr(embedder, "Embedder", FakeEmbedder)
    monkeypatch.setitem(VECTORS, "IMG_0001.heic", [1, 0, 0])
    monkeypatch.setitem(VECTORS, "IMG_0002.heic", [0.99, 0.1, 0])
    root = tmp_path / "iPhone"
    root.mkdir()
    for name in ["IMG_0001.heic", "IMG_0002.heic"]:
        Image.new("RGB", (64, 48), "gray").save(root / name)
    workflow.process_folder(root, Settings(threshold=0.9))
    monkeypatch.setattr(sys, "argv", [str(APP), library.get(root).id])
    # The review page runs in its own process, so it must enable HEIC itself: undo the
    # registration other modules already did in this test process.
    monkeypatch.setattr(Image, "ID", [name for name in Image.ID if name != "HEIF"])
    monkeypatch.delitem(Image.OPEN, "HEIF")
    at = start()
    assert not at.warning                                    # no "cannot be shown"
    captions = [c.value for c in at.caption]
    assert any(c.startswith("IMG_0001.heic · 64×48") for c in captions)


def _overview(lib):
    with Store(lib.db_path) as store:
        return store.group_overview()
