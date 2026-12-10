# DinoDedupe CLI guide

Everything you can do with the `dinodedupe` command. To install it, see the [README](README.md#installing-on-a-new-computer).

- [Quick start](#quick-start)
- [Answering questions](#answering-questions)
- [Commands](#commands)
- [Settings](#settings)
- [The review page](#the-review-page)
- [Choosing the threshold](#choosing-the-threshold)
- [Deleting safely](#deleting-safely)
- [Where DinoDedupe keeps its data](#where-dinodedupe-keeps-its-data)
- [Models, GPU and CPU](#models-gpu-and-cpu)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)

## Quick start

Put the path of your photo folder in quotes, especially if it contains spaces (in Windows File Explorer: right-click the folder → **Copy as path**). Sub-folders are included.

```
dinodedupe process "D:\Photos\Holiday"
```
Embeds every photo and groups the similar ones. The first run takes a while on the CPU; you can stop it with Ctrl+C and run the same command again to continue.

```
dinodedupe review "D:\Photos\Holiday"
```
Opens the review page in your browser. Mark each photo Keep or Remove and submit each group. Press Ctrl+C in the terminal when you are done.

```
dinodedupe apply "D:\Photos\Holiday"
```
Shows what will be deleted, asks you to confirm, and sends the photos marked Remove to the Recycle Bin.

`dinodedupe run "D:\Photos\Holiday"` does `process` and then `review` in one go. Later, after adding new photos to the folder, run `process` again: only the new photos are embedded, and they are added to the existing groups.

## Answering questions

Every yes/no question ends with `[y/n]`, for example `Delete these 5 photo(s)? [y/n]:`.

- Type **y** or **yes** to agree, **n** or **no** to decline. Capitals don't matter (`Y`, `YES`, `No` work too).
- Anything else, including pressing Enter without typing anything, is not accepted: you see "Please type y or n." and the question is asked again.
- When there is no keyboard input at all (for example when the command runs from a script), the answer counts as **no**.

When `review` or `apply` is run without a folder and more than one folder has been processed, it lists them and asks for the number of the folder; Enter alone asks again.

## Commands

`<folder>` is always your **photo folder**, the same path for every command. Every command explains itself with `--help`, e.g. `dinodedupe process --help`. Options that say "default: saved setting" use the value shown by `dinodedupe config show` (see [Settings](#settings)) unless you give them.

| Command | What it does |
|---|---|
| [`process`](#process) | Embed new or changed photos and group similar ones. |
| [`review`](#review) | Open the review page to choose Keep or Remove per photo. |
| [`run`](#run) | Run `process` and then `review` for a folder. |
| [`regroup`](#regroup) | Group again, e.g. with a new threshold, without running the model. |
| [`status`](#status) | Show photos, groups and review progress of processed folders. |
| [`apply`](#apply) | Delete the photos you marked Remove. |
| [`reset`](#reset) | Clear stored data for one folder. Your photos are never touched. |
| [`relink`](#relink) | Point a processed folder at its new location. |
| [`config show`](#config-show) | Show the settings in effect and where they are saved. |
| [`config set`](#config-set) | Change a saved default setting. |
| [`model list`](#model-list) | Show the models and which ones are downloaded. |
| [`model download`](#model-download) | Download a model now, for offline use later. |
| [`model remove`](#model-remove) | Delete a downloaded model to free disk space. |

Options for the whole program: `dinodedupe --version` shows the installed version, `dinodedupe --help` lists the commands.

### process

`dinodedupe process <folder> [options]`

Embeds the photos that are new, edited, or were embedded with other settings, then groups similar photos. New photos are added to the existing groups and your Keep/Remove choices are kept. If the threshold, model, image size or resize mode changed, all groups are rebuilt; if you have already reviewed groups, you are asked first, because your choices are dropped (see [Choosing the threshold](#choosing-the-threshold)).

| Argument / option | Values | Default |
|---|---|---|
| `<folder>` | your photo folder (required) | |
| `-t`, `--threshold` | number between 0 and 1 (e.g. 0.6–0.7); higher = stricter | the threshold this folder was last grouped with; for a new folder the saved setting (0.65) |
| `--model` | `small` (about 90 MB), `base` (350 MB), `large` (1.2 GB) | saved setting (`base`) |
| `--image-size` | pixels the model sees: a multiple of 14, e.g. 224, 336, 448, 518 (not the photo quality) | saved setting (336) |
| `--resize-mode` | `squash` (whole photo, slightly stretched) or `crop` (centre square only) | saved setting (`squash`) |
| `--device` | `auto` (NVIDIA GPU, then Apple GPU, then CPU), `cpu`, `cuda` (NVIDIA GPU), `mps` (Apple GPU) | saved setting (`auto`) |
| `--batch-size` | photos the model processes at once, 1 or more; higher can be faster but uses more memory | saved setting (4) |

### review

`dinodedupe review [<folder>]`

Opens the review page in your browser (see [The review page](#the-review-page)). Your choices are saved when you submit a group, so you can stop and continue later. Press Ctrl+C in the terminal to stop the page.

| Argument | Values | Default |
|---|---|---|
| `<folder>` | your photo folder | leave out to choose from the processed folders (opens directly if there is only one) |

### run

`dinodedupe run <folder> [options]`

Runs `process`, then opens the review page if duplicate groups were found. Takes the same argument and options as [`process`](#process), with the same defaults. If you answer no when asked whether to drop your review choices, nothing is done and the review page doesn't open.

### regroup

`dinodedupe regroup <folder> [options]`

Groups again from the stored embeddings, without running the model, so it takes seconds. It prints how many groups were found and how big they are; the threshold used is kept for this folder. With a new threshold all groups are rebuilt (if you have review choices, you are asked first, because they are dropped). With the same threshold the groups and choices are kept and only photos that are in no group yet are placed. Photos that are not embedded yet are left out: run `process` for them.

| Argument / option | Values | Default |
|---|---|---|
| `<folder>` | your photo folder (required) | |
| `-t`, `--threshold` | number between 0 and 1 | the threshold this folder was last grouped with |
| `--details` | on/off | off; when given, lists the photos in each group |

### status

`dinodedupe status [<folder>]`

Shows, per processed folder: photos (embedded, missing), groups (reviewed, pending) and the threshold, and how many photos are marked for removal. It also shows the device the next embedding would run on (CPU or GPU), from the `device` setting and this computer's hardware. A folder that no longer exists is marked, with the `relink` command to use.

| Argument | Values | Default |
|---|---|---|
| `<folder>` | your photo folder | leave out to show every processed folder |

### apply

`dinodedupe apply [<folder>] [options]`

Deletes the photos you marked Remove, after showing how many and asking `Delete these N photo(s)? [y/n]`. Photos go to the Recycle Bin (Trash on macOS/Linux) unless `--permanent` is given. Photos edited, moved or deleted since review are skipped and listed with the reason. Groups in which no photo would be left get a separate warning and question (see [Deleting safely](#deleting-safely)).

| Argument / option | Values | Default |
|---|---|---|
| `<folder>` | your photo folder | leave out to choose from the processed folders |
| `--permanent` | on/off | off: photos go to the Recycle Bin |
| `-y`, `--yes` | on/off | off; when given, skips the first question (`Delete these N photo(s)?`) |
| `--allow-whole-groups` | on/off | off; when given, skips the question about groups in which no photo would be left. Not included in `--yes` |

### reset

`dinodedupe reset <folder> [options]`

Clears what DinoDedupe stored for one folder; your photos are never touched. Give at least one of `--embeddings`, `--decisions` or `--all`. It says what will be cleared and asks `Continue? [y/n]`. Works even if the photo folder no longer exists.

| Argument / option | Values | Default |
|---|---|---|
| `<folder>` | the photo folder whose stored data is cleared (required) | |
| `--embeddings` | on/off | off; clears the embeddings, groups and Keep/Remove choices: the next `process` embeds and groups again, and every group is reviewed again |
| `--decisions` | on/off | off; clears only the Keep/Remove choices |
| `--all` | on/off | off; clears everything stored for the folder and removes it from the list of processed folders |
| `-y`, `--yes` | on/off | off; when given, doesn't ask for confirmation |

### relink

`dinodedupe relink <old> <new>`

Use it after a processed folder was moved or renamed: the stored embeddings, groups and Keep/Remove choices are kept and connected to the new location. Afterwards, run `process` on the new location to check the photos there.

| Argument | Values | Default |
|---|---|---|
| `<old>` | the folder's previous location (required) | |
| `<new>` | the folder's new location; must exist (required) | |

### config show

`dinodedupe config show`

Shows every setting with its current value, whether it is saved or the built-in default, and a short explanation, followed by the path of the config file.

### config set

`dinodedupe config set <key> <value>`

Changes a saved default setting (see [Settings](#settings)). Options given to a command override it for that run. Use `default` as the value to restore the built-in default, e.g. `dinodedupe config set threshold default`. Changing `model`, `image_size` or `resize_mode` means each folder's photos are embedded again (once) the next time it is processed; a folder with review choices asks first.

| Argument | Values | Default |
|---|---|---|
| `<key>` | the setting's name: `model`, `threshold`, `image_size`, `resize_mode`, `device`, `batch_size`, `extensions` (required) | |
| `<value>` | a new value, or `default` (required) | |

### model list

`dinodedupe model list`

Shows the three model sizes, which ones are downloaded and how much space they use, and which one is the current setting. Also shows the models folder.

### model download

`dinodedupe model download <name>`

Downloads a model now, so it can be used later without an internet connection. Without this, a model is downloaded automatically the first time it is used.

| Argument | Values | Default |
|---|---|---|
| `<name>` | `small`, `base` or `large` (required) | |

### model remove

`dinodedupe model remove <name>`

Deletes a downloaded model to free disk space. It is downloaded again if it is needed later.

| Argument | Values | Default |
|---|---|---|
| `<name>` | `small`, `base` or `large` (required) | |

## Settings

Saved with `dinodedupe config set <key> <value>` and shown with `dinodedupe config show`. A command option (e.g. `--model small`) overrides the saved setting for that run only.

| Setting | Values | Default |
|---|---|---|
| `model` | `small`, `base` or `large` (DINOv2 model size; larger is slower but can see finer differences) | `base` |
| `threshold` | minimum similarity (0–1) for photos to be grouped; used for folders processed for the first time | `0.65` |
| `image_size` | pixels the model sees, a multiple of 14 (not the photo quality) | `336` |
| `resize_mode` | `squash` (whole photo) or `crop` (centre square) | `squash` |
| `device` | `auto`, `cpu`, `cuda` (NVIDIA GPU) or `mps` (Apple GPU) | `auto` |
| `batch_size` | photos the model processes at once (1 or more) | `4` |
| `extensions` | file types to look for, comma separated, e.g. `.jpg,.png,.heic` | `.jpg,.jpeg,.png,.bmp,.tif,.tiff,.webp,.heic,.heif` |

## The review page

`dinodedupe review` opens the page in your browser. It only works on this computer; other devices on your network can't open it.

- Each group shows its photos with their path, resolution and file size. Choose **Keep** or **Remove** for each photo; every photo starts as Keep.
- **Submit and next group** saves the choices of the whole group and moves to the next group that is not finished.
- **Skip this group** moves on without saving anything for the group; it is shown again later.
- **Submit and exit** saves the group and lets you close the page.
- **Go to group** (sidebar) lists every group: ✅ reviewed, ⏳ not reviewed yet, ⚠️ a photo in the group can't be shown. You can reopen any group, see the choices you saved and change them.
- **Photos per row** (sidebar) changes how many photos are shown side by side.
- Choices are saved only when you submit a complete group. If you close the page in the middle of a group, that group's unsaved choices are lost and it is shown again next time.
- When every group is reviewed, the page shows only a summary with the `apply` command to run next.
- If a photo can't be shown (it was deleted or is damaged), its group can't be finished: fix or delete the file, then run `process` again. The page tells you which file it is.
- Press Ctrl+C in the terminal to stop the page.

## Choosing the threshold

The threshold decides how similar two photos must be to be grouped: higher values make smaller, stricter groups of almost identical shots; lower values also group photos of the same subject from different positions, but may mix up different scenes. Values around 0.6–0.7 work well for most photo collections.

- Try thresholds **before** you review, with `regroup`. It takes seconds because the model doesn't run again:
  ```
  dinodedupe regroup "D:\Photos\Holiday" --threshold 0.7
  dinodedupe regroup "D:\Photos\Holiday" --threshold 0.75 --details
  ```
- Each folder remembers the threshold it was last grouped with, so later commands without `--threshold` keep using it.
- **Changing the threshold after you have reviewed groups** rebuilds all groups, so your Keep/Remove choices no longer fit them. DinoDedupe tells you this and asks `Drop the choices and rebuild the groups? [y/n]`. Yes drops every choice and you review the new groups from the start; no changes nothing. The same applies to changing the model, image size or resize mode.

## Deleting safely

- Nothing is deleted except by `apply`, and only photos you marked Remove.
- By default photos go to the Recycle Bin, so they can be restored. A photo restored later comes back undecided (Keep), and its group has to be reviewed again.
- Before deleting, each photo is checked: it must still exist, be unchanged since you reviewed it, and be inside the photo folder. Otherwise it is skipped and listed with the reason.
- **The last copy of a scene is protected.** If no photo of a group would be left after `apply` (every photo marked Remove, or the photo you kept has since been deleted or moved), `apply` lists those groups after your first yes and asks `Delete every photo of these groups too? [y/n]`. No keeps the photos of those groups and still deletes the others you agreed to. This question is skipped only with `--allow-whole-groups` (for example when clearing out a folder of unwanted photos), never by `--yes`.

## Where DinoDedupe keeps its data

DinoDedupe never writes into your photo folder. Its data is in one folder per computer:

| System | Data folder |
|---|---|
| Windows | `%LOCALAPPDATA%\DinoDedupe` |
| macOS | `~/Library/Application Support/DinoDedupe` |
| Linux | `~/.local/share/dinodedupe` |

It holds `config.json` (your saved settings), `libraries.json` (the list of processed folders), one small database per processed photo folder in `libraries\`, and the downloaded models in `models\`.

- **Moved or renamed a folder?** Run `dinodedupe relink "<old path>" "<new path>"` so its embeddings, groups and choices are found again.
- **Done with a folder?** `dinodedupe reset "<folder>" --all` deletes what was stored for it.
- **Uninstalled DinoDedupe?** The data folder stays until you delete it yourself.
- A sub-folder of a folder you already processed counts as a separate folder: its photos are embedded again, and DinoDedupe says so.

## Models, GPU and CPU

- The default model is `base` (about 350 MB). It is downloaded the first time it is used, into the data folder, and works offline after that. `small` is faster, `large` can see finer differences but is slower.
- `dinodedupe status` shows whether embedding will run on the GPU or the CPU. An NVIDIA GPU needs the GPU version (choose it in the installer); on a Mac the Apple GPU is used automatically.
- To switch between the GPU and CPU version, run the installer again with `-Gpu` or `-Cpu` (`--gpu` / `--cpu` on Linux).

## Limitations

- **Grouping is greedy:** photos are taken in path order, and the first photo not yet in a group starts a new group with every remaining photo similar enough to it. Results therefore depend a little on the file order, and two photos in different groups can still be fairly similar.
- **RAW files** (e.g. `.cr2`, `.nef`, `.arw`) are not supported.
- **macOS and Linux:** the shell installer has not been tested on a real Mac or Linux machine yet.

## Troubleshooting

- **`dinodedupe` is not found after installing:** open a new terminal. In an editor such as VS Code, close the editor completely and open it again.
- **Processing was interrupted:** run the same command again; embeddings already made are kept.
- **A group stays ⏳ or ⚠️ although you submitted it:** one of its photos can't be shown. The review page names it; fix or delete the file, then run `process`.
- **`apply` skips a photo:** the reason is listed next to it, e.g. it was edited after review (run `process` and review it again) or it no longer exists.
- **The review page doesn't open in the browser:** the terminal shows the address (usually `http://localhost:8501`); open it yourself.
