# DinoDedupe: near-duplicate photo finder

Phones and cameras make it easy to take ten shots of the same moment: burst shots, a few attempts at the same picture, the same scene from a slightly different angle. Over time a photo library fills up with near-duplicates, and finding them by scrolling through thousands of photos takes hours.

DinoDedupe finds them for you. It looks at every photo in a folder (including its sub-folders), groups the photos that show the same scene, and lets you choose in your browser which ones to keep. Only after you confirm does it delete the ones you rejected, to the Recycle Bin by default.

- **Finds real near-duplicates**, not only identical files: photos that were shifted, cropped, brightened or taken a moment apart still end up in the same group.
- **Safe:** your photos are never moved, copied or changed. Nothing is deleted until you have reviewed a group and confirmed, and DinoDedupe warns you before it would delete every copy of a scene.
- **Resumable:** you can stop at any point (while embedding or reviewing) and continue later. When you add new photos, only those are processed.
- **Private:** everything runs on your own computer. The review page can only be opened from that computer.
- **Works with** JPG, PNG, BMP, TIFF, WEBP and iPhone photos (HEIC/HEIF). RAW files are not supported.

## How it works

1. **Process:** DinoDedupe turns every photo into an *embedding*, a list of numbers that describes what the photo shows, using Meta's [DINOv2](https://github.com/facebookresearch/dinov2) image model. Photos whose embeddings are similar enough (above a *threshold* you can tune) are put into the same group.
2. **Review:** a page opens in your browser and shows one group at a time. You mark each photo **Keep** or **Remove**.
3. **Apply:** DinoDedupe deletes the photos you marked Remove, after showing what it will delete and asking you to confirm.

Everything is done with one command, `dinodedupe`, for example:

```
dinodedupe process "C:\Users\You\Pictures\Holiday"
dinodedupe review "C:\Users\You\Pictures\Holiday"
dinodedupe apply "C:\Users\You\Pictures\Holiday"
```

Every command, option and default is explained in the **[CLI guide](CLI_GUIDE.md)** (see [Using DinoDedupe](#using-dinodedupe) below).

## Installing on a new computer

You need about 2 GB of free disk space for the CPU version (about 6 GB for the GPU version), including the model, and an internet connection during the installation. You don't need to install Python: the installer takes care of it.

### Windows 10 / 11

1. **Get the project.** Either install [Git](https://git-scm.com/download/win) and run in a terminal:
   ```
   git clone https://github.com/Anistark24/DinoDedupe.git
   cd DinoDedupe
   ```
   or, without Git, click **Code → Download ZIP** on this page, unzip it, and open a terminal in the unzipped folder.
2. **Run the installer** in that folder:
   ```
   powershell -ExecutionPolicy Bypass -File install.ps1
   ```
   - It installs [uv](https://docs.astral.sh/uv/) (a small tool that installs Python programs) if needed, then DinoDedupe with exactly the tested versions of everything it uses.
   - If your computer has an NVIDIA graphics card, it asks whether to install the **GPU version** (about 2.5 GB, much faster) or the **CPU version** (about 200 MB). Press Enter for the GPU version. To skip the question, add `-Gpu` or `-Cpu`.
   - At the end it shows the installed version and whether embedding will run on the GPU or the CPU.
3. **Open a new terminal** and check that it works:
   ```
   dinodedupe --help
   ```
   If `dinodedupe` is not found: a terminal inside an editor such as VS Code only finds it after the editor is closed completely and opened again.
4. **Start using it** with the quick start in the **[CLI guide](CLI_GUIDE.md#quick-start)**.

The first time you process photos, DinoDedupe downloads the DINOv2 model (about 350 MB for the default size). After that it works without an internet connection.

### macOS and Linux

The same steps, with the shell installer:

```
git clone https://github.com/Anistark24/DinoDedupe.git
cd DinoDedupe
bash install.sh
```

On Linux with an NVIDIA card it asks GPU or CPU (`--gpu` / `--cpu` skip the question). On a Mac the standard version is installed, which uses the Apple GPU automatically. Note: the shell installer has not yet been tested on a real Mac or Linux machine.

### Updating, switching and uninstalling

- **Update:** in the project folder run `git pull` (or download the ZIP again), then run the installer again.
- **Switch between GPU and CPU:** run the installer again with `-Gpu` or `-Cpu` (`--gpu` / `--cpu` on Linux).
- **Uninstall:** `uv tool uninstall dinodedupe`. This removes the program only. What DinoDedupe stored (the downloaded models and the data about your photo folders, never your photos) stays in its data folder until you delete it: `%LOCALAPPDATA%\DinoDedupe` on Windows, `~/Library/Application Support/DinoDedupe` on macOS, `~/.local/share/dinodedupe` on Linux. uv also keeps the downloaded packages in its cache so reinstalling is fast; `uv cache clean` frees that space (it can be several GB).

## Using DinoDedupe

The **[CLI guide](CLI_GUIDE.md)** is the place to explore everything DinoDedupe can do:

- a quick start for your first folder;
- every command (including `config` and `model`) with its options and their defaults;
- how to use the review page, tune the threshold and delete safely;
- the saved settings, where data is stored, moving a folder, and troubleshooting.

You can also run `dinodedupe --help`, or `dinodedupe <command> --help` for one command.

## Project history

- **Version 1:** duplicate photos were moved into group folders, you deleted the unwanted ones by hand, and a second script moved the remaining photos back to where they came from.
- **Version 2:** a notebook copied each group into its own folder, a Streamlit page let you choose Keep or Remove, and a script deleted the rejected photos and the copies. Settings were edited in the code, and progress was kept in CSV files. Version 2 is still available under the tag [`v2.0`](https://github.com/Anistark24/DinoDedupe/tree/v2.0).
- **Version 3 (this version):** one installable command, `dinodedupe`, with a one-step installer. No copies are made: the review page shows your original photos. All progress is kept in a small database per photo folder, outside the folder itself, so new photos are added to the existing groups and nothing is processed twice. Settings are changed with `dinodedupe config` or command options instead of in the code.

## License

DinoDedupe is licensed under the [Apache License 2.0](LICENSE). Copyright 2026 Aniket Bhatia. If you share or build on it, keep the [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE) files with it.

## Acknowledgements

DinoDedupe is built on **DINOv2** by Meta AI Research:

> Maxime Oquab, Timothée Darcet, Théo Moutakanni, et al. *DINOv2: Learning Robust Visual Features without Supervision.* 2023. [arXiv:2304.07193](https://arxiv.org/abs/2304.07193)

- Code and models: [github.com/facebookresearch/dinov2](https://github.com/facebookresearch/dinov2), licensed under the Apache License 2.0.
- DinoDedupe downloads the models from Hugging Face ([facebook/dinov2-small](https://huggingface.co/facebook/dinov2-small), [-base](https://huggingface.co/facebook/dinov2-base), [-large](https://huggingface.co/facebook/dinov2-large)) when they are first used; they are not included in this project.

It also uses [PyTorch](https://pytorch.org), [Hugging Face Transformers](https://github.com/huggingface/transformers), [Streamlit](https://streamlit.io), [Typer](https://typer.tiangolo.com), [Pillow](https://python-pillow.org) with [pillow-heif](https://github.com/bigcat88/pillow_heif), and [uv](https://docs.astral.sh/uv/).
