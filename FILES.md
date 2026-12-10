# DinoDedupe v3: files and tests

What each file does and why the tool needs it. Updated with each build step.

## Project files

| File | What it does |
|---|---|
| `README.md` | For people who find the project: what problem it solves and how it works, installing on a new computer (Windows, macOS, Linux), updating and uninstalling, project history, license and the credit to DINOv2. Points to the CLI guide for usage. |
| `CLI_GUIDE.md` | For people using the tool: a quick start, every command (also `config` and `model`) with its arguments, options and defaults, the `[y/n]` rule, the settings, the review page, choosing the threshold, deleting safely, where data is kept, models and GPU, limitations and troubleshooting. A test checks that it covers every command, option and setting. |
| `pyproject.toml` | Defines the package: name, version, author, license (Apache-2.0), Python 3.12+, dependencies (as version ranges), and the `dinodedupe` command. `pip install -e .` and the installers read it. |
| `LICENSE` | The Apache License 2.0, unchanged from apache.org: anyone may use, change and share DinoDedupe, also commercially, if they keep the license and the `NOTICE` and mark changed files. |
| `NOTICE` | The copyright line (Aniket Bhatia, 2026) and the credit to DINOv2 by Meta AI Research. Apache 2.0 requires anyone who redistributes DinoDedupe to pass this file on, so the credit can't be dropped quietly. |
| `uv.lock` | The exact version of every package DinoDedupe uses, directly or indirectly, for Windows, macOS and Linux. The installers install exactly these versions, so every install is the same as the tested one. Updated only on purpose: `uv lock --upgrade`, run the tests, commit. |
| `install.ps1` | Windows installer: installs uv if needed, asks GPU or CPU version of PyTorch when an NVIDIA card is found (`-Gpu` / `-Cpu` skip the question), installs DinoDedupe with the versions from `uv.lock`, puts `dinodedupe` on the PATH and checks that it runs. Its closing messages use the program's spacing (one empty line between points, two between topics). Run with `powershell -ExecutionPolicy Bypass -File install.ps1`. |
| `install.sh` | The same for macOS and Linux (`--gpu` / `--cpu`). On macOS the standard PyTorch is installed, which uses the Apple GPU. Same spacing in its closing messages. Written to work with the old bash 3.2 of macOS; not tested on a Mac or Linux yet. |
| `v3_architecture.md` | The agreed design of v3: commands, state, grouping, defaults, installers. The reference for the build, kept in step with the code. |
| `FILES.md` | This file: a short guide to every file and test. |
| `remaining_work.md` | What is done, the working rules, and a detailed description of the remaining build steps, so a new session can resume the work. |
| `.gitignore` | Keeps the virtual environment, caches, editor settings and `CLAUDE.md` out of git. |
| `.gitattributes` | Makes Git keep every text file with LF line endings on every machine, so files are identical on Windows, macOS and Linux and Git doesn't warn about converting them. `install.sh` needs this: with Windows (CRLF) endings it wouldn't run on macOS or Linux. |
| `CLAUDE.md` | Personal instructions for Claude Code (code style, workflow). Not uploaded to GitHub. |
| `dinodedupe_env/` | The development virtual environment. Not uploaded. |

## Package: `src/dinodedupe/`

| File | What it does |
|---|---|
| `__init__.py` | Marks the folder as a Python package and provides `__version__`. |
| `__main__.py` | Lets `python -m dinodedupe` work like the `dinodedupe` command (both start at `cli.start()`). |
| `cli.py` | The command line: defines every `dinodedupe` command and its options, with the help text shown by `--help` (possible values and defaults of every option, with a blank line between options and two around headings for readability), then calls the other modules. The command starts at `start()`, which runs the commands with an empty line before and after the output, so it isn't squeezed against the terminal's command lines. Contains no processing logic itself. |
| `config.py` | Settings (model, threshold, image size, ...): built-in defaults, values saved with `config set`, and CLI options, checked for valid values. Also decides where DinoDedupe keeps its data (`%LOCALAPPDATA%\DinoDedupe`). |
| `library.py` | The registry of processed photo folders. Maps each folder to its own database file, and supports `relink` after a folder is moved. Never writes into the photo folder. |
| `scanner.py` | Finds the photos in a folder and its sub-folders (by file type, case-insensitive; links and junctions to other folders are not followed, so a link can't make the scan run forever), with their size and modification time, so the store can tell new, changed and missing photos apart. |
| `store.py` | The SQLite database of one photo folder: photos, embeddings, groups and their anchors (with every member, also missing ones, for `apply`'s last-copy check), Keep/Remove decisions. All the state that lets you stop and continue later. |
| `output.py` | Prints messages with the spacing rule: one empty line between points (`point()`), two between topics (`topic()` starts one), and `space()` for the empty lines before a progress bar. Every message of the program goes through it. |
| `models.py` | The small, base and large DINOv2 models: downloads only the two files needed into `<data dir>\models\<name>`, checks which are downloaded, and removes them. Used by `dinodedupe model ...` and by the embedder on first use. |
| `embedder.py` | Turns photos into embeddings: reads and resizes photos in background threads (squash or crop), runs DINOv2 in batches, and saves results every 64 photos so an interrupted run keeps its work. Also picks the device (GPU or CPU). |
| `grouping.py` | The grouping maths on plain arrays: v2's greedy anchor grouping, and matching new photos to existing group anchors. No database code. |
| `workflow.py` | What each command does, step by step: `process` (scan, embed what is missing, full or incremental grouping, summary), `regroup`, `review`, `run`, `status`, `apply` (summary and its questions), the shared yes/no question (`confirm`: only y or n, asked again otherwise), `reset` and `relink`. Keeps `cli.py` thin. |
| `remover.py` | The deleting part of `apply`: checks every photo marked Remove (still there, unchanged since review, inside the photo folder), finds groups in which no photo would be left (checking on disk that a kept photo still exists), and deletes to the Recycle Bin or permanently, recording each deletion straight away. |
| `errors.py` | `UserError`: the base class for problems the user can fix (bad setting, unknown folder, no GPU; subclasses in `config.py`, `library.py`, `embedder.py` and `workflow.py`). The CLI shows these as one line instead of a traceback. |
| `review_app.py` | The Streamlit review page: one group at a time with a Keep/Remove choice per photo, a sidebar to jump to any group (✅ reviewed, ⏳ pending, ⚠️ a photo can't be shown), and progress. Saves a group's choices to the database only when the whole group is submitted. `dinodedupe review` starts it, reachable only from this computer. |

## v2 files

The v2 files (`detector.ipynb`, `reviewer.py`, `remover.py`, `requirements.txt`) were removed from the `v3` branch. They stay available on GitHub on `main` and under the tag `v2.0`.

## Tests: `tests/`

Run with `dinodedupe_env\Scripts\python.exe -m pytest -q`. They use small fake files and fake embeddings, so they need no model; the whole run (130 tests) takes about 25 seconds. One test uses the real base model if it is downloaded, and is skipped otherwise.

### `conftest.py`
Shared test setup. Gives every test its own empty data folder (so your real one is never touched) and a small sample photo folder, and resets the output spacing so every test's output starts like a new run of the program.

### `helpers.py`
Shared test helpers: a fake embedder that reads each fake "photo"'s embedding from the file itself, and a function that writes such a photo. Used by `test_workflow.py`, `test_remover.py`, `test_cli.py` and `test_end_to_end.py`. (`test_review_app.py` has its own fake embedder, because its photos must be real images that the review page can show.)

### `test_cli.py`: the command line
| Test | Why it matters |
|---|---|
| `test_every_argument_and_option_is_explained` | Every argument and option of every command has a help text, so `--help` never leaves an option unexplained. |
| `test_help_is_complete_and_readable` | Every option appears in its command's `--help`, on/off options don't show a misleading `<bool>`, and the command list isn't cut off in an 80-column terminal. |
| `test_help_has_space_between_options_and_headings` | `--help` has a blank line between options and two blank lines before and after each heading, and the option descriptions stay aligned. This uses Typer's private copy of Click, so the test catches a Typer update that breaks it. |
| `test_cli_guide_covers_every_command_option_and_setting` | `CLI_GUIDE.md` has a section for every command and mentions every one of its options, and lists every setting, so the guide can't silently fall behind the program. |
| `test_config_set_lists_every_setting` | `config set --help` lists every setting with its values, so users can find what to type without reading the docs. |
| `test_output_has_an_empty_line_before_and_after` | The real `dinodedupe` start function prints an empty line before and after the output, also after an error. |
| `test_version_and_no_arguments` | `--version` shows the installed version, and `dinodedupe` alone shows the help instead of an error. |
| `test_process_prints_summary_and_next_step` | `process` reports what it found and grouped, and tells the user the next command to run. |
| `test_folder_errors` | A missing folder, a folder never processed, or no processed folders at all each give a clear one-line message instead of a crash. |
| `test_review_of_folder_without_groups` | A folder with too few photos to compare says so, and `review` explains it hasn't been grouped. |
| `test_bad_option_values` | Wrong option values (threshold 1.5 or 0, image size 300, unknown model, ...) are refused with a clear message before anything is processed. Runs 8 cases. |
| `test_config_show_and_set` | `config set` saves a value that `config show` then shows as saved, `default` restores it, and bad names or values are refused. |
| `test_saved_setting_is_used_by_process` | A setting saved with `config set` is really used by `process`. |
| `test_model_list_and_remove` | `model list` shows all three models and which one is the current setting; removing a model that isn't downloaded says so. |
| `test_review_lists_folders_and_opens_the_chosen_one` | With one processed folder `review` opens it directly; with several it lists them with their pending groups, asks again after an empty answer or a wrong number, and opens the chosen one. This test found a crash in the folder choice, now fixed. |
| `test_apply_with_several_folders_asks_which` | `apply` without a folder uses the same folder choice as `review`. |

### `test_end_to_end.py`: whole runs
| Test | Why it matters |
|---|---|
| `test_process_review_apply_add_photos_process_again` | The full life of a folder through the real commands: process (photos in sub-folders too) → review → apply → status → new photos → process again. Checks that only new photos are embedded, a new photo rejoins its old group, finished groups stay finished, an old ungrouped photo can join a new group, and the counts are right at every step. |
| `test_real_model_groups_near_duplicates` | The real DINOv2 base model groups generated near-duplicate pictures (shifted and brightened shots of the same scene) and leaves unrelated pictures alone. The only test that would notice if a new version of a library broke the real model. Skipped if the model isn't downloaded. |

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
| `test_iphone_photos_found_by_default` | `.HEIC` and `.heif` photos from an iPhone are found without changing any setting. |

### `test_store.py`: the database
| Test | Why it matters |
|---|---|
| `test_first_scan_adds_everything` | The first scan records every photo. |
| `test_rescan_detects_new_changed_missing_returned` | Later scans correctly tell new, changed, missing and returned photos apart. This is what makes "process only new photos" work. |
| `test_embeddings_roundtrip_and_settings_key` | Embeddings are saved and loaded back exactly, in a fixed order, and photos embedded with other settings are embedded again. |
| `test_changed_photo_loses_embedding` | An edited photo is embedded again instead of keeping an outdated embedding. |
| `test_replaced_photo_loses_its_decision` | A different photo saved under the name of a deleted one doesn't take over its Remove choice, so it can't be deleted without being reviewed. |
| `test_missing_photos_not_loaded` | Deleted photos are left out of grouping but their data is kept. |
| `test_meta_values` | Values such as the grouping threshold are saved and still there after reopening the database. |
| `test_failed_transaction_leaves_nothing` | If something fails halfway, none of the half-finished change is saved. This is what makes interrupted runs safe. |

### `test_embedder.py`: embeddings and models
These use a tiny DINOv2 with random weights, built on the spot, so no download is needed.

| Test | Why it matters |
|---|---|
| `test_load_image_shape_and_normalisation` | Photos become the exact input shape and colour scaling the model expects. |
| `test_heic_photo_is_read` | iPhone (HEIC) photos are read and embedded like any other photo instead of being reported as broken. |
| `test_crop_keeps_centre_squash_keeps_edges` | `crop` keeps only the centre and `squash` keeps the whole photo, as the settings promise. |
| `test_exif_rotation_applied` | Photos taken sideways are turned the right way up before embedding, as the camera intended. |
| `test_cpu_device` | The CPU can always be used, and `auto` always picks a valid device. |
| `test_cuda_request_without_gpu_fails_clearly` | Asking for `--device cuda` without a usable GPU gives a clear error instead of a crash. |
| `test_embed_photos_saves_all_and_reports_failures` | Every readable photo gets an embedding, and a broken file is reported instead of stopping the run. |
| `test_same_photo_same_embedding` | The same photo always gives the same embedding, so results are repeatable. |
| `test_interrupt_keeps_finished_work` | Pressing Ctrl+C still saves the photos already embedded, so the next run continues from there. |
| `test_models_not_downloaded_in_fresh_data_dir` | A new installation correctly reports no models downloaded. |
| `test_model_remove_deletes_folder` | `model remove` deletes the model's files and reports the space freed. |

### `test_output.py`: spacing of messages
| Test | Why it matters |
|---|---|
| `test_points_and_topics_are_spaced` | One empty line between points, two between topics, none before the first message, and indented lines stay with their point. |
| `test_errors_go_to_stderr_with_the_same_spacing` | Error messages go to stderr but keep the same spacing. |
| `test_progress_bar_gets_the_same_space` | A progress bar gets the empty lines a message would get, so it is spaced like the rest. |

### `test_grouping.py`: grouping maths
| Test | Why it matters |
|---|---|
| `test_same_groups_as_v2` | The new grouping gives exactly the same groups as v2's code (copied into the test) on random data at three thresholds, so v3 finds the same duplicates v2 did. |
| `test_anchor_first_and_unmatched_left_out` | Each group lists its anchor first, and photos with no match are not put in a group. |
| `test_no_photos` | An empty folder doesn't cause an error. |
| `test_normalise_handles_zero_vector` | Vectors are scaled to length 1 correctly, and an all-zero vector doesn't cause a division by zero. |
| `test_best_anchor` | A new photo is matched to the most similar group anchor, or to none if all are below the threshold. |

### `test_workflow.py`: process, regroup, status and the rebuild question
These use a fake embedder: each test "photo" is a small text file holding its own embedding, so the test decides which photos are similar.

| Test | Why it matters |
|---|---|
| `test_first_process_groups_similar_photos` | The first `process` groups similar photos and leaves the others out. |
| `test_new_photos_join_existing_groups_or_form_new_ones` | Incremental grouping: a new photo joins the group whose anchor it matches, another forms a new group with an old ungrouped photo, and group numbers stay the same. |
| `test_new_threshold_after_review_asks_and_yes_drops_choices` | After review, a new threshold asks first; yes drops every choice and rebuilds the groups. |
| `test_no_leaves_everything_unchanged` | Answering no does nothing at all: not even new photos are scanned, and groups, choices and threshold stay as they were. |
| `test_regroup_answered_no_changes_nothing` | Answering no to `regroup` with a new threshold keeps the groups and choices. |
| `test_regroup_with_new_threshold_asks_too` | `regroup` with a new threshold asks the same question. |
| `test_new_model_after_review_asks` | A new model (or image settings) after review asks too, because all groups are rebuilt. |
| `test_same_threshold_keeps_choices_and_adds_new_photos` | With the same threshold nothing is asked: new photos join their group, the choices stay, and the group becomes pending again. |
| `test_no_question_without_review_choices` | Before any review, a new threshold just regroups without asking. |
| `test_changed_threshold_rebuilds_with_message` | A different `--threshold` rebuilds all groups and tells the user why. |
| `test_regroup_threshold_is_kept_by_next_process` | After tuning with `regroup`, a plain `process` keeps that threshold instead of going back to the default. |
| `test_edited_photo_is_embedded_and_grouped_again` | An edited photo is embedded again and moves to the group it now matches. |
| `test_edited_photo_must_be_reviewed_again` | An edited photo loses its old Keep/Remove choice and its group becomes pending again, so the edited version is reviewed before anything is deleted. |
| `test_deleted_anchor_still_attracts_new_photos` | A group whose anchor photo was deleted still pulls in new matching photos, using the stored anchor embedding. |
| `test_changed_model_embeds_everything_again` | Changing the model re-embeds every photo, with a message, and regroups. |
| `test_regroup_before_process_fails_clearly` | `regroup` on a folder with no embeddings gives a clear message instead of a crash. |
| `test_status_and_details` | The summary, `--details` list and `status` output show the right numbers. |

### `test_review_app.py`: the review page
These run the real page with Streamlit's test tool, without a browser, on small generated photos.

| Test | Why it matters |
|---|---|
| `test_opens_first_group_with_keep_selected` | The page opens on the first group with every photo set to Keep, so nothing is marked for removal by accident. |
| `test_submit_saves_group_and_moves_on` | Submitting saves every choice of the group and moves to the next unfinished group. |
| `test_skip_saves_nothing` | Skipping leaves the group for later without saving half-made choices. |
| `test_progress_is_kept_after_closing` | After closing and reopening, the page continues with the first unfinished group, and a reviewed group shows its saved choices. |
| `test_heic_photos_are_shown` | The review page shows iPhone (HEIC) photos with their resolution. It switches HEIC support off first, so it checks that the page enables it itself, as it must when it runs on its own. |
| `test_all_reviewed_shows_apply_hint` | When every group is done, the page shows only the messages (no group) with the `apply` command to run next, and any group can still be opened from the sidebar. |
| `test_all_reviewed_without_removals_says_nothing_to_delete` | If nothing is marked Remove, the final message says there is nothing to delete instead of suggesting `apply`. |
| `test_reopened_page_shows_summary_when_all_reviewed` | Opening the page again for a fully reviewed folder shows the summary, not the first group. |
| `test_skipping_the_last_pending_group_stays_on_it` | Skipping the only pending group keeps it on screen with "No other group is waiting for review", instead of the summary. |
| `test_photo_that_cannot_be_shown_is_explained_at_the_end` | A group with a broken photo is marked ⚠️ and skipped, and at the end the page shows only the messages, saying which photo blocks it and what to do, so the user isn't left wondering why a group stays pending. |

### `test_remover.py`: apply, reset, relink and run
These run the real `dinodedupe` command line (Typer's `CliRunner`) with the same fake embedder as `test_workflow.py`. The Recycle Bin is replaced by a stand-in that records which files were sent to it and moves them to a test trash folder, so a test can also restore them.

| Test | Why it matters |
|---|---|
| `test_apply_sends_to_trash_and_updates_status` | `apply` sends exactly the photos marked Remove to the Recycle Bin, records it, and `status` and review show the result (a group left with one photo disappears). |
| `test_permanent_deletes_without_trash_and_folder_can_be_left_out` | `--permanent` really deletes instead of using the Recycle Bin, and with one processed folder the folder argument can be left out. |
| `test_no_or_no_input_deletes_nothing` | Answering n or no, or giving no input at all (a script), deletes nothing. |
| `test_only_y_or_n_is_accepted` | An empty answer or any other text is asked again ("Please type y or n."), so nothing is decided by accident; capitals don't matter. |
| `test_edited_and_missing_photos_are_skipped` | A photo edited after review, or already deleted, is skipped with the reason, so `apply` never deletes something you didn't review. |
| `test_whole_group_needs_a_second_yes` | Deleting every photo of a group needs a second confirmation, so a whole scene can't be lost by one slip. |
| `test_whole_groups_are_shown_only_after_the_first_yes` | The warning about whole groups and its question come only after the user agreed to delete, so the two questions don't get mixed up. |
| `test_no_to_whole_groups_still_deletes_the_other_photos` | Answering no to the whole-group question keeps those groups' photos but still deletes the other photos the user agreed to. |
| `test_yes_does_not_skip_the_whole_group_question` | `--yes` skips only the first question: deleting whole groups is still asked unless `--allow-whole-groups` is given, so a scripted `--yes` can't wipe out a scene by accident. |
| `test_replaced_photo_is_not_deleted` | A different photo saved under the name of a removed one is not deleted, because it was never reviewed. |
| `test_photo_restored_from_trash_comes_back_undecided` | A photo restored after `apply` is shown again with Keep selected instead of its old Remove, so it isn't deleted a second time by accident. |
| `test_failed_deletion_is_reported_and_photo_kept` | A photo that can't be deleted (e.g. open in another program) is reported and stays marked, so the next `apply` tries again. |
| `test_reset_needs_a_choice` | `reset` without a flag explains the options instead of clearing anything. |
| `test_reset_asks_first` | `reset` clears nothing unless the user confirms. |
| `test_reset_embeddings_clears_choices_too` | `--embeddings` clears embeddings, groups and choices (and says so before asking), and the next `process` rebuilds the groups with nothing decided. |
| `test_reset_decisions` | `--decisions` clears only the Keep/Remove choices. |
| `test_reset_all_forgets_folder_but_keeps_photos` | `--all` deletes the folder's database and registry entry, even after the folder was moved, and never touches the photos. |
| `test_relink_after_moving_folder` | After moving a folder, `status` suggests `relink`, and after `relink` the stored choices are found again at the new place. |
| `test_relink_unknown_folder` | `relink` of a folder that was never processed gives a clear message. |
| `test_run_processes_then_reviews` | `run` processes the folder and opens the review page only when there are groups to review. |
| `test_kept_photo_deleted_by_hand_protects_the_last_copy` | If the photo kept in a group was deleted by hand, deleting the others would lose the scene: `apply` warns, names the missing photo and asks first; the user can still go ahead. |
| `test_last_copy_is_protected_after_process_too` | The same after `process`, when the group has one photo left and review hides it. |
| `test_larger_group_with_its_kept_photo_gone` | The check works for groups of any size, not only pairs. |
| `test_photo_deleted_earlier_by_apply_is_not_reported_as_missing` | A photo `apply` already deleted is not reported as "no longer found", so the warning only names photos the user didn't expect to be gone. |
| `test_run_stops_when_choices_are_not_dropped` | If the user answers no to dropping the review choices, `run` stops and doesn't open the review page. |
