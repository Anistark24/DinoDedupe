# DinoDedupe v3: architecture plan

Status: **plan agreed; implementation in progress** on the `v3` branch (steps 1–8 of 9 done: package skeleton; settings, registry, store and scanner; embedder and models; grouping with process, regroup and status; review page; apply, reset, relink and run; end-to-end and command-line tests; `uv.lock` and both installers, with `install.ps1` tested on Windows. Step 9 in progress: Apache 2.0 license, v2 files removed, README and CLI guide written, version 3.0.0, final Windows install (`install.ps1 -Cpu`) checked; left: merge into `main` and tag `v3.0`).

## Goal

Keep everything v2 does (DINOv2 embeddings, resumable incremental embedding, greedy cosine grouping, Keep/Remove review in the browser, safe deletion), but make it easier to use:

- one installable package with one CLI command, `dinodedupe`
- no settings edited in code: defaults come from a config file and can be overridden with CLI flags
- the user only ever gives the path of their **photo folder**, and the tool finds its own state
- a one-shot installer for new machines
- the photo folder is never written to, except by `apply` deleting photos the user marked Remove

## Changes from v2

- **No copy step.** There are no `group_N` folders and no copy log. The review UI shows the original photos directly.
- **No CSV or NPZ files.** All state is in one SQLite database per photo folder, stored centrally.
- **No `max_group_size`.** Every photo that matches a group's anchor goes into that group.
- **Incremental grouping.** `process` adds new photos to existing groups and keeps group numbers stable. A new threshold, or new model settings, rebuild all groups (asking first if there are review choices, which are then dropped).

## Package layout

```
DinoDedupe/
├── dinodedupe_env/           # dev environment (python -m venv), not committed
├── pyproject.toml            # direct dependencies + entry point: dinodedupe = dinodedupe.cli:start
├── uv.lock                   # exact, cross-platform pinned versions of every package; the installer installs exactly these
├── install.ps1               # Windows installer
├── install.sh                # macOS / Linux installer (written carefully, untested)
├── LICENSE                   # Apache License 2.0 (unchanged text)
├── NOTICE                    # copyright (Aniket Bhatia) and credit to DINOv2; must be kept by anyone redistributing
├── .gitattributes            # LF line endings for every text file on every machine (install.sh needs LF to run on macOS/Linux)
├── README.md                 # the project: what it solves, installing on a new device, history, license, credits
├── CLI_GUIDE.md              # using it: every command, option and default, the [y/n] questions, review, safety
├── FILES.md                  # what every file and test does
├── CLAUDE.md                 # instructions for Claude Code, not committed
├── tests/                    # pytest tests, no model needed (synthetic embeddings)
└── src/dinodedupe/
    ├── __init__.py           # the package version
    ├── __main__.py           # python -m dinodedupe
    ├── cli.py                # Typer commands, a thin layer over the modules below; start() is the entry point
    ├── config.py             # defaults <- user config file <- CLI flags
    ├── library.py            # registry: photo folder <-> its database; relink
    ├── store.py              # SQLite: images, embeddings, groups, decisions, meta
    ├── scanner.py            # file discovery (recursive, by file type, folder links not followed); the store compares the results for new, changed and missing photos
    ├── embedder.py           # DINOv2 loading + batched inference, parallel image loading
    ├── models.py             # list / download / remove the small, base and large models
    ├── grouping.py           # greedy anchor grouping (full) + matching new photos to anchors
    ├── workflow.py           # the steps of every command: process, regroup, review, run, status, apply, reset, relink
    ├── errors.py             # UserError: problems shown as a one-line message
    ├── output.py             # printing with the spacing rule: one empty line between points, two between topics
    ├── remover.py            # apply's checks (incl. the last-copy check) and the deleting
    └── review_app.py         # Streamlit review UI
```

## State

State is everything the tool remembers about a photo folder between commands. It's one SQLite file per photo folder.

| Table | Contents |
|---|---|
| `images` | relative path, size, mtime, embedding (blob), settings key (model + image_size + resize_mode), when it was embedded, present/missing |
| `groups` | group number, **anchor image**, and a copy of the anchor's embedding (still usable if the anchor photo is deleted or edited) |
| `group_members` | which images belong to which group |
| `decisions` | image, Keep/Remove, timestamp, and when `apply` carried out a Remove (`applied_at`) |
| `meta` | schema version, and the settings (threshold, embedding key) the current groups were built with |

**Location: central, never inside the photo folder.**

```
%LOCALAPPDATA%\DinoDedupe\            (macOS: ~/Library/Application Support/DinoDedupe, Linux: ~/.local/share/dinodedupe)
├── config.json                       # saved default settings (only the ones changed with `config set`)
├── libraries.json                    # registry: photo folder path -> database file
├── libraries/<id>.sqlite             # one database per photo folder
└── models/<small|base|large>/        # downloaded models: config.json + model.safetensors only
```

- Paths inside a database are stored **relative to the photo folder**, so a moved folder can be relinked.
- If a registered folder no longer exists, commands say "Folder not found: <path>" and suggest `dinodedupe relink <old path> <new location>`.
- Embeddings are committed in batches inside transactions, so an interrupted run loses at most the current batch and the database can't be left corrupt.
- If the model, image size or resize mode differs from an image's stored settings key, that image is re-embedded automatically, so there's no `reset_embeddings` setting.
- An image is re-embedded if its size or mtime changed. Its Keep/Remove decision is cleared too, because the file is no longer the photo that was reviewed (it was edited, or replaced by another photo with the same name). Unchanged photos keep their decisions.
- A photo restored after `apply` deleted it (e.g. from the Recycle Bin) comes back undecided, with Keep selected in review, and its group becomes pending again: restoring it shows the user wants it back.
- Size: about 3 KB per image with the base model (100k photos is about 300 MB).
- Whether a group is reviewed is not stored: a group is finished when every present photo in it has a decision. So a group that gets a new photo becomes pending again automatically.

### Review progress persists

Decisions are written to the database when a complete group is submitted, as in v2. The user can close the browser or stop the app at any time. Running `dinodedupe review` again:

- opens the first pending group
- shows ✅ for finished groups, ⏳ for pending ones and ⚠️ for ones with a photo that can't be shown
- pre-fills every saved decision, and any finished group can be reopened and changed

Choices made in a group that was never submitted are discarded, again as in v2.

**When nothing is left to review**, the page shows no group, only the progress and the messages, each on its own lines: "All groups are reviewed.", then the `apply` command to run (or "nothing to delete" if no photo is marked Remove), then that any group can still be opened from **Go to group**. The dropdown then shows "Choose a group to view". Skipping the last pending group stays on it, with the note "No other group is waiting for review."

**Photos that can't be shown.** If a photo in a group was deleted or broke after the last `process`, the page shows a warning for it, and it gets no decision when the group is submitted, so the group stays pending. The sidebar marks such a group ⚠️ instead of ⏳, and moving to the next group skips it. When only such groups are left, the page shows only the messages, for each such group: "Group N is still pending: 1 photo could not be shown:", the path(s), and "Fix or delete the file, then run: dinodedupe process <folder>", each on its own line. The next `process` marks a deleted photo missing, or re-embeds a fixed one, so the group can be finished.

The review page only listens on this computer (`localhost`), so other devices on the network can't open it and see the photos. Each photo shows its path, resolution and file size, to help pick the best one.

## Grouping

Similarity is the cosine similarity of DINOv2 CLS embeddings. Vectors are L2-normalised so the cosine is a plain dot product.

**Full grouping** (first `process`, a changed threshold in `process` or `regroup`, or a settings change that forces re-embedding): v2's greedy anchor algorithm.

1. Photos are taken in sorted path order. The first unassigned photo becomes an anchor.
2. Every unassigned photo with similarity ≥ threshold joins the anchor's group.
3. Repeat. There's no group size limit. The anchor is stored with each group.

**Incremental grouping** (`process` or `regroup` with the same threshold and settings; it places every photo that is in no group, i.e. new, changed or not yet grouped):

1. Each new photo is compared with all existing group anchors. If its best similarity is ≥ threshold, it joins that group. The group becomes pending again, with earlier decisions pre-filled and only the new photo undecided.
2. The photos that matched no anchor (new ones and old ungrouped ones) run through the greedy algorithm among themselves. In practice each new group contains a new photo, because old ungrouped photos are already below threshold with each other.
3. Existing group numbers never change. New groups get the next numbers.
4. If an anchor photo was deleted by `apply`, its stored embedding still serves as the group's reference.

**Which threshold is used:** `--threshold` if given; otherwise the threshold the folder was last grouped with (so a value chosen with `regroup` sticks); for a new folder, the `threshold` setting.

**Edited photos** leave their group, lose their decision, and are embedded, placed and reviewed again. **Groups with fewer than 2 present photos** (e.g. after `apply`) are hidden from review and status, but keep their anchor, so a new matching photo brings the group back.

**Changed threshold or model settings:** the threshold and embedding key the current groups were built with are stored in `meta`. If `process` or `regroup` runs with a different threshold, or `process` with a different model, image size or resize mode, all groups are rebuilt (a new threshold needs no re-embedding) and the output says why, e.g. "Threshold changed from 0.65 to 0.7: rebuilding all groups."

**Questions.** Every yes/no question of the command line works the same way: it ends with `[y/n]` and accepts only y or n (also yes or no, in any capitals). Anything else, also an empty answer, asks again ("Please type y or n."), so a slip of the Enter key never decides anything. With no input to read at all (the command runs in a script), the answer is no. The folder list of `review` and `apply` likewise needs a number: Enter alone asks again.

**Review choices and rebuilt groups.** A Keep/Remove choice was made while looking at a group; after a full rebuild the groups are different, so the old choices no longer fit. Therefore:
- If the folder has review choices (at least one group was submitted; choices already carried out by `apply` don't count) and the groups would be rebuilt, the command first explains why and asks: "Drop the choices and rebuild the groups? [y/n]". This is asked before anything else, so a no doesn't waste a scan or embedding.
- **Yes** drops every choice (also the records of photos already deleted by `apply`) and rebuilds the groups: every group is shown as new on the review page.
- **No** (or no input at all): nothing is done, groups and choices stay as they were, and `run` doesn't open the review page. There is no option to answer yes in advance.
- Without review choices nothing is asked; the groups are simply rebuilt.
- **The same threshold never drops choices:** `process` with new photos, or `regroup` with the same threshold, keeps the groups and choices and only places photos that are in no group yet; the groups they join become pending again.
- `reset --embeddings` clears the choices too (its confirmation says so), since the next `process` builds new groups.

**Missing photos:** `process` and `regroup` rescan the folder first. Photos that no longer exist, because `apply` deleted them or the user removed them, are marked missing and are never put in a group. `regroup` uses only stored embeddings. If it finds new photos that aren't embedded yet, it says so and suggests `process`.

## Commands

`<folder>` is always the **photo folder**, the same path for every command.

Every command's `--help` explains each argument and option with its possible values and its default (for options left out: the saved setting, see `config show`). The help uses the plain layout, which fits an 80-column terminal, with a blank line between options and two blank lines before and after each heading (Arguments, Options, Commands), for readability. All output follows one spacing rule, so it never looks congested: **one empty line between points** (a message with its indented lines, or a progress bar) and **two empty lines between topics** (for `process`: scanning, embedding, grouping, next step). The output starts and ends with an empty line, so it isn't squeezed against the terminal's command lines. Every message goes through `output.point()` (`output.topic()` starts a topic), so the rule is kept in one place. The installers' closing messages follow the same rule.

| Command | What it does |
|---|---|
| `dinodedupe process <folder> [--threshold --model small/base/large --image-size --resize-mode crop/squash --device auto/cpu/cuda/mps --batch-size]` | Scan; embed only new, changed or settings-mismatched photos; group (incrementally when possible); keep existing decisions, except when the groups are rebuilt (new threshold or model settings): then ask first and drop them (see "Review choices and rebuilt groups") |
| `dinodedupe review [<folder>]` | Start the Streamlit UI and open the browser. With no folder: list registered folders with their pending groups and let the user pick by number (opens directly if there's only one). Says so if the folder hasn't been processed |
| `dinodedupe run <folder> [same options as process]` | `process`, then `review` if there is at least one group (otherwise says there is nothing to review) |
| `dinodedupe regroup <folder> [--threshold X] [--details]` | Group again from stored embeddings, without running the model: a new threshold rebuilds all groups (asking first and dropping the review choices, if there are any); the same threshold keeps groups and choices and only places photos in no group yet. Prints the number of groups, photos in groups, photos that are not duplicates, the largest group and a group size distribution. `--details` lists the files in each group |
| `dinodedupe status [<folder>]` | Photos found, embedded, missing; groups, reviewed, pending; photos marked for removal; the device the next embedding would run on (CPU or GPU, from the `device` setting and the hardware). Which device made existing embeddings is not recorded: embeddings are float32 on every device, so they can be mixed |
| `dinodedupe apply [<folder>] [--permanent] [--yes] [--allow-whole-groups]` | Delete the photos marked Remove (Recycle Bin by default). Shows the counts and asks "Delete these N photo(s)? [y/n]" unless `--yes` is given. Only after a yes, groups in which no photo would be left are listed with a second question, which only `--allow-whole-groups` skips (e.g. for clearing out a gallery of unwanted photos); `--yes` does not. The only way to delete photos (see "Applying decisions" below) |
| `dinodedupe reset <folder> [--embeddings / --decisions / --all] [--yes]` | Clear the stored state for **that folder only**. Never touches photos. Asks for confirmation unless `--yes` is given. `--embeddings` also clears the groups and the Keep/Remove choices, so the next `process` embeds and groups from scratch (with the folder's last threshold) and everything is reviewed again; `--all` removes the folder from the registry. Works even if the photo folder no longer exists |
| `dinodedupe relink <old path> <new path>` | Point a registered library at its new location after the folder was moved or renamed |
| `dinodedupe config show` / `config set <key> <value>` | Saved default settings |
| `dinodedupe model list` / `model download <small/base/large>` / `model remove <name>` | Show which models are downloaded and their sizes; download ahead of time for offline use; free disk space |

### Applying decisions

`apply` deletes only photos marked Remove that are still present and not applied yet. Before deleting, each photo is checked; a photo that fails a check is skipped and listed with the reason:

- the file still exists;
- its size and modification time still match the database. If not, it was edited after review, and the user is told to run `process` and review it again;
- its path is inside the photo folder.

If no photo of a group would be left after `apply`, it asks about that group separately, because that deletes every copy of the scene. A group counts as such when none of its photos that are not being deleted (kept, undecided, or skipped) **still exists on disk**: this covers a group in which every photo is marked Remove, and also one whose kept photo was deleted or moved by hand, even before the next `process` and in groups of any size or ones the review page hides. The disk is checked at `apply` time, and the warning names the kept photos that are no longer found. Photos deleted earlier by `apply` itself are not listed as missing. The order keeps the two questions apart: first the number of photos and "Delete these N photo(s)? [y/n]"; only after a yes, the WARNING listing those groups and "Delete every photo of these groups too? [y/n]". `--yes` skips only the first question; the second is skipped only with `--allow-whole-groups`. Answering no to it keeps the photos of those groups (with a hint to review them) and still deletes the other photos the user agreed to; if every photo is in such a group, nothing is deleted.

After a successful deletion the photo is marked missing and the decision gets `applied_at`. A failed deletion is reported at the end and the photo is left as it was. Groups left with fewer than 2 photos disappear from review automatically.

## Defaults

| Setting | Default | Notes |
|---|---|---|
| `model` | `base` (`facebook/dinov2-base`) | `small` and `large` available; `embedding_dim` is read from the model |
| `threshold` | `0.65` | user-tested range 0.6–0.7; tune with `regroup` |
| `image_size` | `336` | must be a multiple of 14; base at 336 fits easily in 8 GB of RAM |
| `resize_mode` | `squash` | the model sees the whole photo |
| `device` | `auto` | CUDA, then MPS, then CPU |
| `batch_size` | `4` | photos the model processes at once |
| `extensions` | jpg, jpeg, png, bmp, tif, tiff, webp, heic, heif | HEIC/HEIF (iPhone photos) via pillow-heif, always installed (about 7 MB); RAW files are not supported |

Deleting is not a setting: `apply` uses the Recycle Bin (or Trash) unless `--permanent` is given. Settings removed from v2: `embedding_dim`, `checkpoint_chunk_size`, `embedding_dtype`, `reset_embeddings`, `clear_previous_output`, `copy_images_to_groups`, `max_group_size`, the CSV filenames, `output_parent_path`, `similarity_detector_files_path`, `copy_log_csv_path`, `progress_csv_path`, `status_csv_path`.

### Model handling

- Only the chosen model is downloaded, on first use. Nothing is pre-downloaded during installation.
- `model download` fetches a model ahead of time for offline use. Once a model's folder exists, it is loaded from there without any internet access.
- Models are stored in DinoDedupe's own data folder, not the shared Hugging Face cache, and only the two files needed are downloaded (the repositories also hold a duplicate copy of the weights in another format).
- Embeddings are computed in full precision (float32) on every device, so embeddings made on the GPU and on the CPU can be mixed in one folder.

## Installers

`install.ps1` (Windows) and `install.sh` (macOS/Linux) do the same steps:

1. Install `uv` if it's missing. It's a single program and doesn't need admin rights. An existing uv older than 0.13 is refused with a hint to run `uv self update`.
2. Let uv provide Python 3.12 (the tested version), so Python doesn't need to be installed beforehand.
3. Choose the PyTorch build:
   - NVIDIA GPU detected (`nvidia-smi -L` works): **ask** "GPU version (about 2.5 GB, much faster) or CPU version (about 200 MB)?" (Enter = GPU). GPU uses `--torch-backend auto`, which picks the CUDA build matching the driver (on the development machine: `torch 2.15.0+cu132` for CUDA 13.2).
   - no NVIDIA GPU: CPU build (`--torch-backend cpu`).
   - macOS: no choice and no `--torch-backend`; the standard build uses the Apple GPU automatically.
   - `-Gpu` / `-Cpu` (`--gpu` / `--cpu`) skip the question.
4. Install DinoDedupe from the cloned folder as an isolated uv tool, with exactly the versions in `uv.lock` (see "Dependencies"), and make sure uv's tools folder is on the PATH so `dinodedupe` can be run (the user may need to open a new terminal; a terminal inside an editor such as VS Code needs the editor restarted).
5. Check the install with `dinodedupe --version` and `dinodedupe status` (their whole output is read first, then searched), which shows the device embedding would run on. If the GPU build was chosen but the CPU is used, say so and suggest updating the NVIDIA driver or re-running with `-Cpu`.
6. Print the next steps, how to switch builds later (re-run the installer with `-Gpu` or `-Cpu`) and how to uninstall.

There's no fallback installer without uv.

`install.ps1` is plain ASCII (Windows PowerShell 5.1 misreads other characters in files without a BOM) and is started with `powershell -ExecutionPolicy Bypass -File install.ps1`, because Windows blocks scripts by default. `install.sh` avoids features missing from the bash 3.2 that macOS ships with.

## Dependencies

Direct dependencies are declared in `pyproject.toml` with version ranges, and `uv.lock` pins the exact version of every package (direct and indirect, for Windows, macOS and Linux), so every install is identical.

`uv tool install` reads only `pyproject.toml`, not `uv.lock`. So the installer first writes the locked versions to a temporary constraints file (`uv export --frozen --no-hashes --no-dev --no-emit-project`), then runs `uv tool install --constraints <file>`, which installs exactly those versions. GPU and CPU installs get the same torch version, only a different build (e.g. `+cpu` or `+cu128`). Versions change only when the lock is updated on purpose (`uv lock --upgrade`, run the tests, commit).

Direct dependencies: torch, transformers, huggingface-hub (used directly to download the models), numpy, pillow, pillow-heif (HEIC/HEIF photos; a normal dependency because it is small, so iPhone photos work without any setting), streamlit, send2trash, tqdm, typer.

## Testing

`tests/` holds pytest tests with small synthetic embeddings: full and incremental grouping, missing photos, store and resume, decisions, apply, relink. One extra test runs the real base model on generated photos, and is skipped automatically when that model isn't downloaded. Tests are written together with each build step, and `FILES.md` explains each one. No exploration notebook for now (it can be added later).

## Distribution

The user runs `git clone` (or downloads the ZIP), then the installer, following the README; `CLI_GUIDE.md` explains the usage. Publishing to PyPI later would need a few more `pyproject.toml` details (project URLs, classifiers) and real version numbers, then `uv build` and `uv publish`; the license (Apache 2.0, `LICENSE` and `NOTICE`) is already in place. On PyPI the CUDA or CPU torch choice would be left to the user.

## Development workflow

- Work happens on the `v3` branch; `main` keeps v2 (tagged `v2.0`) until v3 is merged.
- One commit per build step. Commits are pushed only after asking.

## Open decisions

None at the moment.
