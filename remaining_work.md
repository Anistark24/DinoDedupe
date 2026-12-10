# DinoDedupe v3: progress and remaining work

Read together with `v3_architecture.md` (the agreed design) and `FILES.md` (what every file and test does).

## How to resume in a new session

1. Read `CLAUDE.md` (code style, workflow rules, machine-specific notes), then this file, `v3_architecture.md` and `FILES.md`.
2. Check the state: `git log --oneline` on the `v3` branch, and run the tests (`dinodedupe_env\Scripts\python.exe -m pytest -q`). All tests should pass before starting.
3. Continue with the first unfinished step below. Ask the user before starting each step.

### Working rules agreed with the user
- **Code style:** simple, efficient, easy to read for anyone who knows Python. Short docstrings; comments only where the reason isn't obvious. No clever tricks. Ask before refactoring existing code for style.
- Unused code may stay if a later step will use it.
- **Explain, then ask:** describe the plan and any design decision, and wait for approval before building something not yet agreed. Record agreed decisions in `v3_architecture.md`.
- **`v3_architecture.md` and `FILES.md` must always be up to date** with every agreed decision and every file change. This file is only a working reference and is deleted when v3 is finished.
- **After each step:** add tests for the new code, update `FILES.md` (2–3 lines per new file, one line per test saying why it matters), update the status line in `v3_architecture.md`, then commit.
- **Git:** one commit per step on the `v3` branch. **No `Co-Authored-By` line** in commit messages. **Never push without asking.**
- Never touch the user's real photos or real data folder in tests. Tests use `DINODEDUPE_HOME` (set automatically by `tests/conftest.py`). For manual CLI tries, set `DINODEDUPE_HOME` to a temporary folder and copy the base model into its `models\base`, so the real registry stays clean.

## Done (steps 1–7)

| Step | What was built |
|---|---|
| 1. Package skeleton | `pyproject.toml` (Python 3.12+, `dinodedupe` command), Typer CLI with every planned command, editable install in `dinodedupe_env`. |
| 2. Settings, registry, store, scanner | `config.py` (defaults ← `config.json` ← CLI flags, validation, `config show/set`), `library.py` (central registry of processed folders, relink support), `store.py` (SQLite: images, embeddings, groups, decisions, meta), `scanner.py` (recursive scan, change detection, skips folder junctions). |
| 3. Embedder and models | `embedder.py` (same embeddings as v2, verified to cosine 1.00000; photos load in background threads; saves every 64 photos; Ctrl+C keeps finished work; device choice with clear GPU errors), `models.py` (only `config.json` + `model.safetensors` downloaded into `<data dir>\models\<name>`), `model list/download/remove`. |
| 4. Grouping | `grouping.py` (v2's greedy anchor grouping, verified identical to v2; anchor matching), `workflow.py` (`process`, `regroup`, `status`), `errors.py` (`UserError`). Full vs incremental grouping, per-folder sticky threshold, rebuild with a message on threshold change, edited photos regrouped, groups with < 2 present photos hidden but anchors kept. |
| 5. Review page | `review_app.py` (Streamlit, same behaviour as v2's reviewer plus resolution/size per photo; listens on localhost only), `review [folder]` with a numbered folder list when no folder is given. |
| Fixes before step 6 | Changed or replaced photos lose their old decision; review page marks groups with a photo that can't be shown (⚠️) and explains them at the end; `huggingface-hub` declared. |
| 6. apply, reset, relink, run | `remover.py` (checks and deletion), the four commands in `workflow.py` / `cli.py`, `reset --yes`, `tests/test_remover.py`. `reset --embeddings` keeps the folder's threshold. `review` now checks the grouping key (cleared by `reset --embeddings`) instead of the threshold. A photo restored after `apply` comes back undecided. `--yes` skips only the first `apply` question; whole groups need `--allow-whole-groups`. |
| Line endings | `.gitattributes` added early: LF for every text file on every machine, so no more LF/CRLF warnings. |
| Help texts | Every option's `--help` gives its possible values and default; plain help layout (no misleading `<bool>`), fits 80 columns; `config set --help` lists every setting. `tests/test_cli.py` started (3 help tests). |
| 7. End-to-end and CLI tests | `tests/test_cli.py` (help, errors for wrong input, config, model, folder choice), `tests/test_end_to_end.py` (full scenario; real base model, skipped if not downloaded), `tests/helpers.py` (shared fake embedder). Bug found and fixed: choosing a folder by number crashed (`click.IntRange` doesn't work with the Typer version's own copy of Click); `cli.py` no longer imports `click`. |

104 tests pass (about 20 s). Every command is implemented.

## Remaining work

### Step 6 (done, kept for reference): `apply`, `reset`, `relink`, `run`

Done before step 6, in its own commit: `huggingface-hub` added to the dependencies, outdated `cli.py` docstring fixed, broken table in `FILES.md` fixed, `.gitattributes` added to the architecture layout. Bug fixed: a changed or replaced photo kept its old decision (`store.sync_scan` now clears it; 2 tests). Review page: ⚠️ for groups with a photo that can't be shown, and a message naming them when only those are left (1 test). 65 tests pass.

`apply` tests should also cover: a replaced photo (same name, different file) is not deleted, because its decision was cleared by `process`.

**New file `src/dinodedupe/remover.py`** (the logic), called from `workflow.py` / `cli.py`.

`dinodedupe apply [folder] [--permanent] [--yes]`
- Without a folder: use the same numbered folder chooser as `review` (`_choose_folder` in `cli.py`).
- Folder must exist (`workflow._existing_library`), otherwise suggest `relink`.
- Select photos with decision `Remove`, `applied_at IS NULL`, `present = 1`.
- **Safety checks before deleting** (each skipped photo is listed with the reason):
  - the file still exists;
  - its size and mtime still match the database (it was not edited after review) – otherwise skip and say "changed since review, run process and review it again";
  - the resolved path is inside the photo folder.
- Show a summary: number of photos, total size, Recycle Bin vs permanent. Ask the user to type `YES` (as in v2) unless `--yes`.
- **Agreed:** warn (and require a separate confirmation) when every present photo of a group is marked Remove, since that deletes all copies of that scene.
- Delete with `send2trash` (default) or `os.remove` (`--permanent`). For each success, in the database: `present = 0` and `decisions.applied_at = now`. Collect failures and print them at the end; a failed photo stays as it was.
- Afterwards, print what happened, and that groups left with one photo disappear from review automatically.
- Nothing else is deleted: there are no copies or group folders in v3.

`dinodedupe reset <folder> [--embeddings] [--decisions] [--all]`
- At least one flag required; otherwise print the options.
- Ask for confirmation (`typer.confirm`). **Agreed:** `--yes` skips it, like `apply`.
- `--embeddings`: `store.clear_embeddings()`, delete all groups (`replace_groups([])`) and the `group_threshold` / `group_embedding_key` meta values, so the next `process` re-embeds and does a full grouping. Decisions are kept.
- `--decisions`: `store.clear_decisions()`.
- `--all`: `library.unregister(folder)` (deletes the folder's database and registry entry).
- Works even if the photo folder no longer exists (folder argument has no `exists=True`). Never touches photos.

`dinodedupe relink <old> <new>`
- Call `library.relink(old, new)` and print the result. Errors are `LibraryError` (shown by `_friendly_errors`). Suggest running `process` on the new path to check the photos.

`dinodedupe run <folder> [same options as process]`
- `workflow.process_folder(...)`, then `workflow.open_review(folder)` if the folder now has at least one group; otherwise say there is nothing to review.

**Tests (`tests/test_remover.py`, plus CLI tests):**
- trash mode calls `send2trash` (monkeypatch it) and marks photos applied; permanent mode deletes files in a temp folder;
- edited-after-review and already-missing photos are skipped with a reason;
- answering anything other than `YES` deletes nothing; `--yes` skips the question;
- after `apply`, `status` counts and the review overview are updated; a group left with one photo is hidden;
- `reset` each flag; `--all` removes the registry entry and database but not the photos;
- `relink` via the CLI;
- `run` calls process then review (monkeypatch `open_review`).
Use `typer.testing.CliRunner` for CLI tests.

### Step 7 (done, kept for reference): end-to-end and CLI tests

- Extend `tests/test_cli.py` (it already has the help-text tests) with `CliRunner`: every command's happy path and its main error message (unknown folder, unprocessed folder, bad option values, `--version`, `config show/set`, `model list`).
- One full scenario with the fake embedder: process → save decisions → apply → add photos → process (incremental) → review folder list text → status.
- Optional slow test with the real base model, skipped automatically when the model isn't downloaded (`pytest.mark.skipif(not models.is_downloaded("base"))`): embed a few generated near-duplicate photos and check they group at 0.95 (see "Useful test photos" below).
- Update `FILES.md` with every new test.

### Step 8: installers

**Progress:** `uv.lock` generated (92 packages; every Windows version equals the dev env, torch 2.15.0). Verified in a temporary tools folder (`UV_TOOL_DIR` / `UV_TOOL_BIN_DIR`): `uv export --frozen --no-hashes --no-dev --no-emit-project` + `uv tool install --constraints ... --torch-backend cpu` installs exactly the locked versions (67 packages + dinodedupe), and `--torch-backend auto` resolves `torch 2.15.0+cu132` on this machine (dry run). `install.ps1` (ASCII, parses) and `install.sh` (bash 3.2 compatible, `bash -n` OK, option handling tested) written. HEIC decided: `pillow-heif` is a normal dependency (about 7 MB) and `.heic`/`.heif` are default file types, so no installer option is needed. **Done:** `install.ps1 -Cpu` run on this machine; `dinodedupe --help` and `status` work from the installed copy. Found: a terminal inside VS Code only sees the new PATH after VS Code is restarted, so both installers' closing message now says so. `install.sh` is still untested on a real Mac or Linux machine.

Files: `install.ps1` (Windows), `install.sh` (macOS/Linux, written carefully but untested). (`.gitattributes` is already done: `* text=auto eol=lf` plus `*.sh text eol=lf`.)

Both installers:
1. Install `uv` if missing (`irm https://astral.sh/uv/install.ps1 | iex` / `curl -LsSf https://astral.sh/uv/install.sh | sh`), and make it usable in the same session.
2. Choose the PyTorch build: if `nvidia-smi` works, **ask** "GPU version (about 2.5 GB, much faster) or CPU version (about 200 MB)?"; otherwise CPU. Switches `-Gpu` / `-Cpu` (`--gpu` / `--cpu`) skip the question. On macOS use the default build (it uses the Apple GPU).
3. `uv tool install --python 3.12 --torch-backend auto|cpu --reinstall <repo folder>` (verified that `uv tool install` accepts `--torch-backend`; uv 0.13). (HEIC is now a normal dependency: nothing to offer.)
4. Make sure the uv tools folder is on PATH (`uv tool update-shell`), and tell the user to open a new terminal if needed.
5. Check the install: `dinodedupe --version`, and `dinodedupe status` (shows the device embedding would run on). If the GPU build was chosen but the device is the CPU, say so and suggest updating the NVIDIA driver or re-running with `-Cpu`.
6. Print the next steps (`dinodedupe process "<folder>"`), how to switch builds (re-run with `-Gpu`/`-Cpu`), and how to uninstall (`uv tool uninstall dinodedupe`, then delete the data folder).

**Agreed: exact versions from `uv.lock`** (see "Dependencies" in `v3_architecture.md`). Generate `uv.lock` with `uv lock` and commit it. The installers run `uv export --frozen --no-hashes --no-dev -o <temp file>` in the repo folder, then `uv tool install --constraints <temp file> --torch-backend ...`. uv 0.13.13 on this machine has `--constraints`; still verify that it works together with `--torch-backend` (CPU run on this machine) and that the installed versions match the lock (`uv tool list --show-version-specifiers` or `pip list` in the tool environment).

To check during this step:
- Running `install.ps1` may need `powershell -ExecutionPolicy Bypass -File install.ps1`; document it in the README.
- Test `install.ps1` on the user's machine with `-Cpu` (the user does not want the CUDA download for now).

### Step 9: README, clean-up, merge

1. **Done:** `README.md` and `CLI_GUIDE.md` written (a test checks the guide covers every command, option and setting). **User's decision: split the docs in two.** `README.md` holds only: what the project is and what problem it solves, how to install it on a new device, and a short project history. Everything else goes into a separate **CLI guide** (e.g. `CLI_GUIDE.md`): both user requirements below, and all other usage help listed here. Start only after the user has gone through the remaining step 9 points.
   Content to place (README or CLI guide): what DinoDedupe does; how it works (embed → group → review → apply); install step by step (git clone, run the installer, GPU/CPU choice); quick start (`process`, `review`, `apply`, or `run`); every command with examples; **user's requirement: list every CLI command (including `config` and `model` sub-commands) with its short description, and every argument and option with its default value**; **user's requirement: a line explaining the yes/no questions: every `[y/n]` question accepts y, n, yes or no in any capitals, anything else (also Enter alone) is asked again, and with no input at all (a script) the answer is no**; tuning the threshold with `regroup`; where data and models are stored; moving a folder (`relink`); uninstalling; limitations (greedy grouping, formats: HEIC works out of the box, RAW doesn't); project history (v1: copy/move workflow; v2: Streamlit review with CSV files; v3: one CLI, SQLite, incremental); **user's requirement: credit the DINOv2 creators in the README** (Meta AI Research; Oquab et al., 2023, "DINOv2: Learning Robust Visual Features without Supervision", with links to the paper and https://github.com/facebookresearch/dinov2; models under Apache 2.0, downloaded from Hugging Face).
2. **Done (user's choice):** removed the v2 files: `detector.ipynb`, `reviewer.py`, `remover.py`, `requirements.txt` (v2 stays available on `main` / tag `v2.0` on GitHub).
3. ~~License~~ **Done:** Apache 2.0 (user's choice), `LICENSE` (official text) and `NOTICE` (Copyright 2026 Aniket Bhatia, DINOv2 credit), `license = "Apache-2.0"` and author in `pyproject.toml`. The README says the project is Apache 2.0 licensed.
4. Set the version in `pyproject.toml` to `3.0.0`.
5. Final pass: update `FILES.md` and `v3_architecture.md`, delete this file (`remaining_work.md`) and its rows in `FILES.md`, run all tests, commit.
6. **User's decision: keep the full commit history** (no squash, no rewriting); `remaining_work.md` is simply deleted in the final commit. **Ask the user** before pushing `v3` and merging into `main` (on GitHub via a pull request, or locally then push). Tag the merge `v3.0`.

## Useful test photos

Real photos must not be used for testing. Generated images work: draw ~12 random coloured shapes on a 1600×1200 canvas per "scene", save 3 variants per scene (crop shifted by 20–40 px, brightness +8% each), plus a few unrelated scenes. With the base model at 336 px these group correctly at threshold **0.95** (all generated scenes look alike to DINOv2 at 0.65–0.8, which is expected for synthetic images, not a bug).
