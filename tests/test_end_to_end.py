"""Whole runs of the tool, as a user would do them.

The first test uses the fake embedder. The second uses the real DINOv2 base model on
generated pictures; it is skipped when that model isn't downloaded on this computer.
"""

import os
import random

import pytest
from helpers import use_fake_embedder, write_photo
from PIL import Image, ImageDraw, ImageEnhance
from typer.testing import CliRunner

from dinodedupe import cli, library, models, remover, workflow
from dinodedupe.config import Settings
from dinodedupe.store import Store

# Read when this file is loaded, before the tests switch to an empty data folder.
REAL_BASE_MODEL = models.model_dir("base")
HAVE_BASE_MODEL = models.is_downloaded("base")


def run(*args, input=None):
    result = CliRunner().invoke(cli.app, [str(a) for a in args], input=input)
    assert result.exit_code == 0, result.output
    return result.output


def save_review(folder, **choices):
    """Submit groups the way the review page does: a decision for every photo of each group.
    `choices` maps file names (dots written as _) to Keep or Remove."""
    choices = {name.replace("_", "."): d for name, d in choices.items()}
    with Store(library.get(folder).db_path) as store:
        store.save_decisions([(p["id"], choices[p["rel_path"]])
                              for row in store.group_overview() for p in store.group_photos(row["id"])
                              if p["rel_path"] in choices])


def test_process_review_apply_add_photos_process_again(tmp_path, monkeypatch):
    use_fake_embedder(monkeypatch)
    trashed = []
    monkeypatch.setattr(remover, "send2trash", lambda path: (trashed.append(os.path.basename(path)),
                                                             os.remove(path)))
    folder = tmp_path / "Photos"
    (folder / "2024").mkdir(parents=True)
    for name, vector in {"a1.jpg": [1, 0, 0], "2024/a2.jpg": [0.99, 0.1, 0], "b1.jpg": [0, 1, 0],
                         "2024/b2.jpg": [0.05, 0.99, 0], "c.jpg": [0, 0, 1]}.items():
        write_photo(folder, name, vector)

    # 1. first process: two groups, found in the sub-folder too
    assert "2 groups with 4 photos" in run("process", folder)

    # 2. review both groups, 3. apply
    save_review(folder, a1_jpg="Keep", **{"2024/a2.jpg": "Remove"}, b1_jpg="Keep", **{"2024/b2.jpg": "Keep"})
    out = run("status", folder)
    assert "Groups: 2 (2 reviewed, 0 pending)" in out and "Marked for removal: 1" in out
    run("apply", folder, "--yes")
    assert trashed == ["a2.jpg"]
    assert "Photos: 4 (4 embedded, 1 missing)" in run("status", folder)

    # 4. new photos: a3 matches group 1 (whose other photo was deleted); d1 and d2 are
    #    similar to each other and to the old, ungrouped c.jpg (similarity 0.8)
    write_photo(folder, "a3.jpg", [0.98, 0.05, 0])
    write_photo(folder, "d1.jpg", [0.6, 0, 0.8])
    write_photo(folder, "d2.jpg", [0.6, 0.05, 0.8])
    out = run("process", folder)
    assert "3 new" in out and "3 to embed" in out              # only the new photos are embedded
    assert "1 photo(s) joined existing groups, 1 new group(s)" in out

    # 5. the result: group 1 is back with only the new photo to decide, group 2 is still
    #    done, and the new group 3 also took in c.jpg
    with Store(library.get(folder).db_path) as store:
        overview = {row["number"]: (row["present"], row["decided"]) for row in store.group_overview()}
        group_3 = [p["rel_path"] for p in store.group_photos(store.group_overview()[2]["id"])]
    assert overview == {1: (2, 1), 2: (2, 2), 3: (3, 0)}
    assert group_3 == ["c.jpg", "d1.jpg", "d2.jpg"]
    assert workflow.review_choices()[0][1] == "2 of 3 groups pending"
    out = run("status", folder)
    assert "Groups: 3 (1 reviewed, 2 pending)" in out and "Marked for removal: 0" in out


# --------------------------------------------------------------------------- real model

def draw_scene(seed: int) -> Image.Image:
    """A 1600x1200 picture of random coloured shapes; every seed gives a different scene."""
    rng = random.Random(seed)
    colour = lambda: tuple(rng.randrange(256) for _ in range(3))
    img = Image.new("RGB", (1600, 1200), colour())
    draw = ImageDraw.Draw(img)
    for _ in range(12):
        x, y = rng.randrange(1400), rng.randrange(1000)
        box = (x, y, x + rng.randrange(100, 500), y + rng.randrange(100, 500))
        (draw.ellipse if rng.random() < 0.5 else draw.rectangle)(box, fill=colour())
    return img


@pytest.mark.skipif(not HAVE_BASE_MODEL, reason="the base model is not downloaded (dinodedupe model download base)")
def test_real_model_groups_near_duplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "local_path", lambda name: REAL_BASE_MODEL)
    folder = tmp_path / "Photos"
    folder.mkdir()
    expected = []
    for scene in range(3):                                     # 3 scenes, 3 near-duplicate shots each
        img = draw_scene(scene)
        shots = []
        for shot in range(3):
            shift = 30 * shot                                  # the camera moved a little ...
            variant = img.crop((shift, shift, 1400 + shift, 1050 + shift))
            variant = ImageEnhance.Brightness(variant).enhance(1 + 0.08 * shot)   # ... and the light changed
            name = f"scene{scene}_shot{shot}.jpg"
            variant.save(folder / name, quality=90)
            shots.append(name)
        expected.append(shots)
    for other in range(3):                                     # unrelated pictures
        draw_scene(100 + other).save(folder / f"other{other}.jpg", quality=90)

    workflow.process_folder(folder, Settings(threshold=0.95, device="cpu"))
    with Store(library.get(folder).db_path) as store:
        found = [[p["rel_path"] for p in store.group_photos(row["id"])] for row in store.group_overview()]
    assert sorted(found) == expected
