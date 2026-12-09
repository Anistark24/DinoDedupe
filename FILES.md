# DinoDedupe v3: files and tests

What each file does and why the tool needs it. Updated with each build step.

## Project files

| File | What it does |
|---|---|
| `pyproject.toml` | Defines the package: name, version, Python 3.12+, dependencies, and the `dinodedupe` command. `pip install -e .` and the installers read it. |
| `v3_architecture.md` | The agreed design of v3: commands, state, grouping, defaults, installers. The reference for the build. |
| `FILES.md` | This file: a short guide to every file and test. |
| `.gitignore` | Keeps the virtual environment, caches, editor settings and `CLAUDE.md` out of git. |
| `CLAUDE.md` | Personal instructions for Claude Code (code style, workflow). Not uploaded to GitHub. |
| `dinodedupe_env/` | The development virtual environment. Not uploaded. |

## Package: `src/dinodedupe/`

| File | What it does |
|---|---|
| `__init__.py` | Marks the folder as a Python package and provides `__version__`. |
| `__main__.py` | Lets `python -m dinodedupe` work like the `dinodedupe` command. |
| `cli.py` | The command line: defines every `dinodedupe` command and its options, then calls the other modules. Contains no processing logic itself. |
| `config.py` | Settings (model, threshold, image size, ...): built-in defaults, values saved with `config set`, and CLI options, checked for valid values. Also decides where DinoDedupe keeps its data (`%LOCALAPPDATA%\DinoDedupe`). |
| `library.py` | The registry of processed photo folders. Maps each folder to its own database file, and supports `relink` after a folder is moved. Never writes into the photo folder. |
| `scanner.py` | Finds the photos in a folder and its sub-folders, with their size and modification time, so new and changed photos can be detected. |
| `store.py` | The SQLite database of one photo folder: photos, embeddings, groups and their anchors, Keep/Remove decisions. All the state that lets you stop and continue later. |
| `models.py` | The small, base and large DINOv2 models: downloads only the two files needed into `<data dir>\models\<name>`, checks which are downloaded, and removes them. Used by `dinodedupe model ...` and by the embedder on first use. |
| `embedder.py` | Turns photos into embeddings: reads and resizes photos in background threads (squash or crop), runs DINOv2 in batches, and saves results every 64 photos so an interrupted run keeps its work. Also picks the device (GPU or CPU). |

Still to come: `grouping.py` (step 4), `review_app.py` (step 5), `remover.py` (step 6), installers (step 8).

## v2 files (kept for reference, removed at the end)

| File | What it did |
|---|---|
| `detector.ipynb` | Embedded photos, grouped them and copied groups into `group_N` folders. |
| `reviewer.py` | Streamlit page to choose Keep or Remove per group. |
| `remover.py` | Deleted the photos marked Remove and the copies. |
| `requirements.txt` | Full `pip freeze` of the v2 environment. Replaced by `pyproject.toml`. |
| `README.md` | v2 documentation. Rewritten at the end. |

## Tests: `tests/`

Run with `dinodedupe_env\Scripts\python.exe -m pytest -q`. They use small fake files and fake embeddings, so they need no model and run in about a second.

### `conftest.py`
Shared test setup. Gives every test its own empty data folder (so your real one is never touched) and a small sample photo folder.

### `test_config.py`: settings
| Test | Why it matters |
|---|---|
| `test_defaults` | The defaults are the agreed ones (base, 0.65, 336, squash). |
| `test_set_saves_and_default_restores` | `config set` saves a value, and `default` brings back the built-in value. |
| `test_cli_overrides_beat_saved` | An option typed on the command line wins over a saved setting; an option not given doesn't. |
| `test_invalid_values_rejected` | Bad values (threshold 1.5, image size 300, unknown model, ...) are refused with an error instead of causing problems later. Runs 10 cases. |
| `test_extensions_normalised` | `JPG, .png,heic` is cleaned up to `.jpg,.png,.heic`, so file types match however they were typed. |
| `test_bad_config_file_is_ignored` | A broken value in a hand-edited config file gives a warning instead of crashing the tool. |

### `test_library.py`: registry of processed folders
| Test | Why it matters |
|---|---|
| `test_register_and_find` | A folder is registered once and found again; a sub-folder counts as a different folder. |
| `test_nothing_written_into_photo_folder` | The database is created in the data folder, never inside your photo folder. |
| `test_get_unprocessed_folder_raises` | Using a folder that was never processed gives a clear message telling you to run `process`. |
| `test_relink_after_move` | After moving a folder, `relink` connects it to its existing data again. |
| `test_relink_onto_other_library_refused` | `relink` can't overwrite another folder's data by accident. |
| `test_overlapping` | A folder inside an already-processed folder is detected, so the tool can warn about it. |
| `test_unregister_deletes_database` | Removing a folder's data deletes its database but never the photos. |

### `test_scanner.py`: finding photos
| Test | Why it matters |
|---|---|
| `test_junction_loop_is_not_followed` | A folder link pointing back at its parent can't make the scan run forever (Windows only). |
| `test_finds_photos_recursively_case_insensitive` | Photos in sub-folders are found, `.JPG` counts as `.jpg`, and non-photos are ignored. |
| `test_extensions_respected` | Only the file types in the `extensions` setting are picked up. |

### `test_store.py`: the database
| Test | Why it matters |
|---|---|
| `test_first_scan_adds_everything` | The first scan records every photo. |
| `test_rescan_detects_new_changed_missing_returned` | Later scans correctly tell new, changed, missing and returned photos apart. This is what makes "process only new photos" work. |
| `test_embeddings_roundtrip_and_settings_key` | Embeddings are saved and loaded back exactly, in a fixed order, and photos embedded with other settings are embedded again. |
| `test_changed_photo_loses_embedding` | An edited photo is embedded again instead of keeping an outdated embedding. |
| `test_missing_photos_not_loaded` | Deleted photos are left out of grouping but their data is kept. |
| `test_meta_values` | Values such as the grouping threshold are saved and still there after reopening the database. |
| `test_failed_transaction_leaves_nothing` | If something fails halfway, none of the half-finished change is saved. This is what makes interrupted runs safe. |

### `test_embedder.py`: embeddings and models
These use a tiny DINOv2 with random weights, built on the spot, so no download is needed.

| Test | Why it matters |
|---|---|
| `test_load_image_shape_and_normalisation` | Photos become the exact input shape and colour scaling the model expects. |
| `test_crop_keeps_centre_squash_keeps_edges` | `crop` keeps only the centre and `squash` keeps the whole photo, as the settings promise. |
| `test_exif_rotation_applied` | Photos taken sideways are turned the right way up before embedding, as the camera intended. |
| `test_cpu_device` | The CPU can always be used, and `auto` always picks a valid device. |
| `test_cuda_request_without_gpu_fails_clearly` | Asking for `--device cuda` without a usable GPU gives a clear error instead of a crash. |
| `test_embed_photos_saves_all_and_reports_failures` | Every readable photo gets an embedding, and a broken file is reported instead of stopping the run. |
| `test_same_photo_same_embedding` | The same photo always gives the same embedding, so results are repeatable. |
| `test_interrupt_keeps_finished_work` | Pressing Ctrl+C still saves the photos already embedded, so the next run continues from there. |
| `test_models_not_downloaded_in_fresh_data_dir` | A new installation correctly reports no models downloaded. |
| `test_model_remove_deletes_folder` | `model remove` deletes the model's files and reports the space freed. |
