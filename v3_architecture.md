# How DinoDedupe works (v3)

This document explains how DinoDedupe works inside: what happens at each step, where it keeps its data, and why it is built this way. It is for anyone who wants to understand the tool or work on it. To use the tool, see the [CLI guide](CLI_GUIDE.md). To install it, see the [README](README.md).

Status: **version 3.0.0**, released as `v3.0`. The Windows installer is tested. The macOS/Linux installer has not been tested on a real machine yet.

## The idea in short

DinoDedupe finds photos that show the same scene and lets you decide which ones to keep. It works in three steps:

```
 your photo folder
        │
        ▼
 1. process ── scan the folder ─► embed new photos ─► group similar photos
        │
        ▼
 2. review ─── a page in your browser: Keep or Remove for each photo
        │
        ▼
 3. apply ──── delete the photos marked Remove (Recycle Bin by default)
```

A few rules shape the whole design:

- **The photo folder is never written to.** DinoDedupe only reads your photos. The one exception is `apply`, which deletes the photos you marked Remove, after you confirm.
- **You only ever give the path of your photo folder.** DinoDedupe keeps everything it knows about that folder in its own data folder and finds it again from the path.
- **Nothing is done twice.** Embeddings and review choices are saved as they are made. You can stop at any time and continue later, and new photos are added without redoing the old ones.
- **One command.** Everything is done with `dinodedupe` and its sub-commands. Settings are changed with `dinodedupe config` or with command options, never in the code.

## The code

The program is a Python package in `src/dinodedupe/`:

| File | Its job |
|---|---|
| `cli.py` | The `dinodedupe` command: reads the options and calls the modules below. `start()` is where the program begins. |
| `workflow.py` | What each command does, step by step. |
| `scanner.py` | Finds the photos in a folder and its sub-folders. |
| `embedder.py` | Turns photos into embeddings with DINOv2, and picks the GPU or CPU. |
| `models.py` | Downloads, lists and removes the DINOv2 models. |
| `grouping.py` | The grouping maths: putting similar photos together. |
| `store.py` | The database of one photo folder. |
| `library.py` | The list of processed folders, and which database belongs to which folder. |
| `remover.py` | The safety checks and the deleting for `apply`. |
| `review_app.py` | The review page (a Streamlit app). |
| `config.py` | The settings and their defaults, and where the data folder is. |
| `output.py` | Prints every message with the same spacing. |
| `errors.py` | Errors that are shown to the user as one clear line instead of a crash report. |

`FILES.md` describes every file and every test in more detail.

## Where the data is kept

Everything DinoDedupe remembers is in one data folder per computer, never inside the photo folder:

```
%LOCALAPPDATA%\DinoDedupe\        (macOS: ~/Library/Application Support/DinoDedupe,
│                                  Linux:  ~/.local/share/dinodedupe)
├── config.json                   your saved settings (only the ones you changed)
├── libraries.json                the processed folders, and the database of each
├── libraries\<id>.sqlite         one database per processed photo folder
└── models\<small|base|large>\    the downloaded DINOv2 models
```

**There is one database per photo folder.** It is a single SQLite file with five tables:

| Table | What it holds |
|---|---|
| `images` | every photo: its path inside the folder, its size and modification time, its embedding, the settings the embedding was made with, and whether the photo is still there |
| `groups` | every group: its number, its *anchor* photo, and a copy of the anchor's embedding |
| `group_members` | which photo is in which group |
| `decisions` | your Keep/Remove choice for each photo, when you made it, and when `apply` carried out a Remove |
| `meta` | the threshold and model settings the current groups were built with |

Paths are stored relative to the photo folder. So if you move the folder, you can connect it again with `dinodedupe relink`. Changes are written in transactions, so an interrupted command can't leave the database half-updated. With the default model a photo takes about 3 KB, so 100,000 photos need about 300 MB.

## Step 1: process

`dinodedupe process <folder>` scans the folder, embeds the photos and groups them.

### Scanning

DinoDedupe walks through the folder and all its sub-folders and lists the photos by file type (`.jpg`, `.png`, `.heic` and others, in any capitals). Links to other folders are not followed, so a link can't make the scan run forever. The list is then compared with the database:

- **New photos** are added.
- **Changed photos** (a different size or modification time) lose their embedding and their Keep/Remove choice, because they are no longer the photo you reviewed. They are embedded and reviewed again.
- **Missing photos** are marked missing and left out of the groups. Their data is kept in case they come back.
- **Returning photos** are marked present again. If `apply` deleted a photo and you restored it, it comes back undecided, so it is reviewed again.

### Embedding

An *embedding* is a list of numbers that describes what a photo shows. Photos of the same scene get similar numbers. DinoDedupe uses Meta's DINOv2 model for this (the model's summary output, its "CLS token").

- Only photos without an up-to-date embedding are embedded: new and changed photos, and photos embedded with other settings (another model, image size or resize mode).
- Each photo is turned upright (using the camera's orientation tag) and resized for the model. `squash` keeps the whole photo, slightly stretched. `crop` keeps the centre square. The photos go to the model in small batches, and the next photos are loaded in the background while the model works.
- Embeddings are saved every 64 photos. If you press Ctrl+C, the photos already done are kept and the next run continues from there. A photo that can't be read is reported and tried again next time.
- Embeddings are made the same way on the CPU and the GPU, so both can be used for one folder.
- The model is downloaded the first time it is needed, into DinoDedupe's own `models` folder (only the two files it needs). After that it works offline.

### Grouping

Two photos are compared by the *cosine similarity* of their embeddings. 1 means identical, and lower means less alike. Photos at or above the **threshold** (default 0.65) count as similar.

**Full grouping** is used the first time a folder is processed, and whenever the groups have to be rebuilt (see below):

1. The photos are taken in order of their path.
2. The first photo that is not in a group yet becomes the *anchor* of a new group. Every other photo not in a group yet that is similar enough to the anchor joins that group.
3. This repeats until every photo has been considered. Photos that match nothing stay alone and are not shown for review.

This is the same method as v2, and a test checks that it finds exactly the same groups. The method is *greedy*: the result depends a little on the order of the files.

**Adding new photos** with the same threshold and settings as before keeps the existing groups and their numbers:

1. Each photo that is in no group is compared with every group's anchor. If it is similar enough to one, it joins the most similar one. That group becomes pending again: your earlier choices stay, and only the new photo needs a decision.
2. The photos that matched no anchor are grouped among themselves with the full method, and their groups get the next numbers.

The anchor's embedding is stored with the group, so a group still attracts new photos after its anchor photo was deleted. A group with fewer than 2 photos left (for example after `apply`) is hidden from review and status. A new matching photo brings it back.

**Which threshold is used:** the `--threshold` option if given. Otherwise, the threshold the folder was grouped with last time, so a value you chose with `regroup` sticks. For a new folder, the saved `threshold` setting.

### When the groups are rebuilt

A new threshold, or a new model, image size or resize mode, changes the groups, so all groups are rebuilt with the full method. A new threshold needs no new embeddings; new model settings do.

Your Keep/Remove choices were made for the old groups, so they no longer fit the new ones. So if you have already reviewed at least one group, DinoDedupe first says what changed and asks `Drop the choices and rebuild the groups? [y/n]`. This is asked before anything is scanned or embedded.

- **Yes:** every choice is dropped and the groups are rebuilt. All groups are new on the review page.
- **No:** nothing is done at all.

If nothing has been reviewed yet, the groups are simply rebuilt without asking. `dinodedupe reset --embeddings` also clears the choices, for the same reason.

`dinodedupe regroup` groups again from the stored embeddings without running the model, so trying another threshold takes seconds. With a new threshold it rebuilds the groups as described above. With the same threshold it only places photos that are in no group yet, like `process` does.

## Step 2: review

`dinodedupe review` starts the review page (a Streamlit app) and opens it in your browser. The page only accepts connections from the same computer, so nobody else on the network can see your photos.

- The page shows one group at a time. Each photo shows its path, resolution and file size, and has a Keep/Remove choice (Keep to start with).
- Choices are saved **only when you submit the whole group**. If you leave a group without submitting, its choices are discarded. Skipping a group saves nothing.
- Whether a group is reviewed is not stored separately: a group is finished when every photo in it has a choice. So a group that gets a new photo automatically becomes pending again.
- The sidebar lists every group: ✅ reviewed, ⏳ pending, ⚠️ a photo in it can't be shown. Any group can be opened again and changed.
- When you open the page again, it continues with the first pending group.
- A photo that was deleted or damaged since the last `process` can't be shown. Its group can't be finished and is marked ⚠️ until you fix or delete the file and run `process`.
- When nothing is left to review, the page shows only a summary: that all groups are reviewed and the `apply` command to run, or which groups are stuck and why.

## Step 3: apply

`dinodedupe apply` deletes the photos marked Remove. It is the only part of DinoDedupe that changes your photo folder, so it is careful:

1. **Every photo is checked first.** It must still exist, be inside the photo folder, and have the same size and modification time as when you reviewed it. A photo that fails a check is skipped and listed with the reason.
2. **You confirm.** It shows how many photos will be deleted, and their total size, and asks `Delete these N photo(s)? [y/n]`.
3. **The last copy of a scene is protected.** For every group, it checks on disk that at least one photo that is not being deleted still exists. If none would be left (every photo is marked Remove, or the photo you kept has since been deleted or moved), it lists those groups and asks `Delete every photo of these groups too? [y/n]`. No keeps the photos of those groups and still deletes the others.
4. **It deletes** to the Recycle Bin (Trash on macOS/Linux), unless `--permanent` is given. Each deletion is recorded in the database straight away. A photo that can't be deleted (for example because it is open in another program) is reported and stays as it was.

`--yes` skips only the question in step 2. The question in step 3 is skipped only with `--allow-whole-groups`, so a script using `--yes` can't delete every copy of a scene by accident.

## The other commands

- **`run`:** `process`, then `review` if any groups were found.
- **`status`:** for each folder, the photos (embedded, missing), the groups (reviewed, pending), the threshold and how many photos are marked Remove. It also shows the device the next embedding would use.
- **`reset`:** clears what was stored for one folder: `--decisions` (the choices), `--embeddings` (the embeddings, groups and choices) or `--all` (everything, and the folder is forgotten). Photos are never touched.
- **`relink`:** connects a folder's data to its new location after the folder was moved or renamed.
- **`config show` / `config set`:** show and change the saved settings.
- **`model list` / `download` / `remove`:** the DINOv2 models on disk.

A folder inside a processed folder, or one that contains it, is processed separately with its own database. DinoDedupe points out that photos in both are embedded twice.

## Talking to the user

- **Questions:** every yes/no question ends with `[y/n]` and accepts only y, n, yes or no, in any capitals. Anything else, including Enter alone, is asked again, so nothing is decided by accident. When there is no keyboard input (in a script), the answer is no. Choosing a folder by number works the same way.
- **Errors** that the user can fix (a folder that doesn't exist, a wrong setting, no GPU) are shown as one clear line that says what to do, not as a crash report.
- **Spacing:** all output follows one rule so it never looks crowded. There is one empty line between messages, two between topics (for `process`: scanning, embedding, grouping, next step), and an empty line before and after the whole output. Every message goes through `output.py`, so the rule is kept in one place.
- **Help:** `--help` on every command explains each argument and option, with its possible values and default.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `model` | `base` | DINOv2 size: `small` (fast), `base`, `large` (slow, finer) |
| `threshold` | `0.65` | how similar photos must be to be grouped; 0.6–0.7 suits most collections |
| `image_size` | `336` | pixels the model sees (a multiple of 14) |
| `resize_mode` | `squash` | `squash` (whole photo) or `crop` (centre square) |
| `device` | `auto` | NVIDIA GPU, then Apple GPU, then CPU |
| `batch_size` | `4` | photos the model processes at once |
| `extensions` | `.jpg,.jpeg,.png,.bmp,.tif,.tiff,.webp,.heic,.heif` | file types to look for (HEIC/HEIF: iPhone photos; RAW is not supported) |

`dinodedupe config set` saves a setting in `config.json`. A command option overrides the saved setting for one run.

## Installing

The installers (`install.ps1` for Windows, `install.sh` for macOS and Linux) do the same steps:

1. Install [uv](https://docs.astral.sh/uv/) if it is missing. uv installs Python programs. It also provides Python 3.12, so Python doesn't need to be installed first.
2. Choose the PyTorch build. With an NVIDIA card, ask: GPU (about 2.5 GB, much faster) or CPU (about 200 MB). Without one, use CPU. On a Mac, the standard build is used, which uses the Apple GPU. `-Gpu` / `-Cpu` (`--gpu` / `--cpu`) skip the question.
3. Install DinoDedupe as its own separate program, with **exactly the package versions in `uv.lock`**, and put the `dinodedupe` command on the PATH.
4. Check that it runs (`dinodedupe --version` and `status`), and say whether embedding will use the GPU or the CPU.
5. Print the next steps, how to switch between GPU and CPU (run the installer again), and how to uninstall.

**Exact versions.** `pyproject.toml` lists the packages DinoDedupe needs, with version ranges. `uv.lock` records the exact version of every package, including the packages those depend on, for Windows, macOS and Linux. The installer turns the lock into a list of exact versions and installs only those, so every install matches the tested one. The versions change only when someone updates the lock on purpose.

DinoDedupe uses these packages directly: PyTorch and Transformers (the model), huggingface-hub (downloading it), NumPy, Pillow and pillow-heif (reading photos, including iPhone ones), Streamlit (the review page), Send2Trash (the Recycle Bin), tqdm (progress bars) and Typer (the command line).

## Tests

The tests in `tests/` check every part of the tool: settings, the folder list, the database, scanning, embedding, grouping, every command, the review page, the questions, the output spacing, and a full run from `process` to `apply` and back. They use small generated files and fake embeddings, so they don't need a model. One more test runs the real base model on generated pictures and is skipped if that model isn't downloaded. Every test uses its own temporary data folder, so your real data and photos are never touched. `FILES.md` says what each test checks and why.

## Working on DinoDedupe

- **Set up:** `python -m venv dinodedupe_env`, activate it, then `pip install -e ".[dev]"`. Run the tests with `python -m pytest -q`. They should all pass before and after a change.
- **Try commands safely:** set the `DINODEDUPE_HOME` environment variable to a temporary folder, so your real data folder isn't used. To avoid a download, copy a model into its `models` folder.
- **Test photos:** never use real photos in tests. Generated pictures work: draw random coloured shapes for each "scene" and save a few slightly shifted or brightened versions of each. The base model groups these correctly at a threshold of 0.95. At lower thresholds all generated pictures look alike, which is expected.
- **Updating packages:** run `uv lock --upgrade`, run all tests (including the real-model test), then commit the new `uv.lock`.
- **Keep the documents current:** this file and `FILES.md` describe the code as it is, and a test checks that `CLI_GUIDE.md` covers every command, option and setting. Update them with every change.

## Changes from v2

- **No copies:** v2 copied every group into `group_N` folders. v3 shows the original photos on the review page.
- **No CSV files or settings in the code:** v2 kept its progress in CSV and NPZ files, and its settings at the top of each script. v3 uses one database per folder and `dinodedupe config`.
- **No group size limit:** every photo that matches a group's anchor goes into that group.
- **New photos join the existing groups** instead of everything being grouped again.
- **Safer deleting:** a photo changed since review is never deleted, the last copy of a scene is protected, and every question needs a clear yes.
- **One installer and one command** instead of a notebook and two scripts.

## Possible future work

- Test `install.sh` on a real Mac and a real Linux machine.
- Publish on PyPI, so it can be installed with one `uv tool install dinodedupe`. The GPU or CPU choice would then be up to the user.
- Support RAW photo files.
