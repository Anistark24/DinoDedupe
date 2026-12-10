"""The `dinodedupe` command line.

This module is only the command-line layer: it reads the arguments and calls the
modules that do the work.

Options that default to None mean "use the saved default" (see `dinodedupe config`).
"""

from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Annotated, Optional

import typer

from dinodedupe import __version__, config, models, workflow
from dinodedupe.errors import UserError
from dinodedupe.output import point

# Typer uses its own copy of Click, which is not public, so its help formatter is imported from there.
from typer._click import Context, HelpFormatter


class SpacedHelpFormatter(HelpFormatter):
    """Help layout with a blank line between options and two blank lines around headings."""

    def write_heading(self, heading: str) -> None:
        self.write("\n")              # one more than Click's own blank line before a heading
        super().write_heading(heading)
        self.write("\n\n")

    def write_dl(self, rows, col_max: int = 30, col_spacing: int = 2) -> None:
        rows = list(rows)
        # Each row is written on its own, so pad the first column to keep the rows aligned.
        width = min(max(len(first) for first, _ in rows), col_max)
        for number, (first, second) in enumerate(rows):
            if number > 0:
                self.write("\n")
            if second:
                first = first.ljust(width)
            super().write_dl([(first, second)], col_max, col_spacing)


Context.formatter_class = SpacedHelpFormatter   # every help page of this program uses it

# rich_markup_mode=None: plain help text. The boxed (rich) layout shows "<bool>" after
# on/off options such as --yes, as if they took a value.
app = typer.Typer(
    name="dinodedupe",
    help="Find near-duplicate photos with DINOv2 and choose which ones to keep.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode=None,
    context_settings={"max_content_width": 120},   # use the width of wide terminals (default: 80)
)
config_app = typer.Typer(help="Show or change the saved default settings.", no_args_is_help=True,
                         rich_markup_mode=None)
model_app = typer.Typer(help="List, download or remove the DINOv2 models.", no_args_is_help=True,
                        rich_markup_mode=None)
app.add_typer(config_app, name="config")
app.add_typer(model_app, name="model")


# --------------------------------------------------------------------------- choices

class ModelChoice(str, Enum):
    small = "small"
    base = "base"
    large = "large"


class ResizeMode(str, Enum):
    squash = "squash"
    crop = "crop"


class Device(str, Enum):
    auto = "auto"
    cpu = "cpu"
    cuda = "cuda"
    mps = "mps"


# --------------------------------------------------------------------------- shared arguments

ExistingFolder = Annotated[
    Path,
    typer.Argument(help="Your photo folder (searched including sub-folders).",
                   exists=True, file_okay=False, dir_okay=True, resolve_path=True),
]
OptionalFolder = Annotated[
    Optional[Path],
    typer.Argument(help="Your photo folder. Leave out to choose from the processed folders.",
                   file_okay=False, resolve_path=True),
]
SAVED = " Default: the saved setting (see 'dinodedupe config show')."
Threshold = Annotated[
    Optional[float],
    typer.Option("--threshold", "-t", min=0.0, max=1.0,
                 help="Minimum similarity (0-1) for photos to be grouped. Higher = stricter, e.g. 0.6-0.7. "
                      "Default: the threshold the folder was last grouped with, else the saved setting."),
]
ModelOpt = Annotated[
    Optional[ModelChoice],
    typer.Option(help="DINOv2 model size: small (about 90 MB), base (350 MB) or large (1.2 GB). "
                      "Downloaded the first time it is used." + SAVED),
]
ImageSize = Annotated[
    Optional[int],
    typer.Option(min=14, help="Side length in pixels the model sees: a multiple of 14, e.g. 224, 336, 448 "
                              "or 518. Not the photo quality." + SAVED),
]
ResizeOpt = Annotated[
    Optional[ResizeMode],
    typer.Option(help="squash = whole photo, slightly stretched; crop = centre square only." + SAVED),
]
DeviceOpt = Annotated[
    Optional[Device],
    typer.Option(help="Where the model runs: auto (NVIDIA GPU, then Apple GPU, then CPU), cpu, "
                      "cuda (NVIDIA GPU) or mps (Apple GPU)." + SAVED),
]
BatchSize = Annotated[
    Optional[int],
    typer.Option(min=1, help="Photos the model processes at once (1 or more). Higher can be faster "
                             "but uses more memory." + SAVED),
]


def _version_callback(value: bool) -> None:
    if value:
        point(f"dinodedupe {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[bool, typer.Option("--version", callback=_version_callback, is_eager=True,
                                          help="Show the version and exit.")] = False,
) -> None:
    """Find near-duplicate photos with DINOv2 and choose which ones to keep."""


def start() -> None:
    """Start the program (the `dinodedupe` command): runs `app` with an empty line before
    and after the output, so it is not squeezed against the terminal's command lines."""
    print()
    try:
        app()
    finally:
        print()


# --------------------------------------------------------------------------- commands

@contextmanager
def _friendly_errors():
    """Show problems the user can fix as one line instead of a traceback."""
    try:
        yield
    except UserError as exc:
        point(f"Error: {exc}", err=True)
        raise typer.Exit(1)
    except KeyboardInterrupt:
        point("Stopped. Everything finished so far is saved; run the same command again to continue.", err=True)
        raise typer.Exit(130)


@app.command()
def process(folder: ExistingFolder, threshold: Threshold = None, model: ModelOpt = None,
            image_size: ImageSize = None, resize_mode: ResizeOpt = None,
            device: DeviceOpt = None, batch_size: BatchSize = None) -> None:
    """Embed new or changed photos and group similar ones.

    Only photos that are new, edited or embedded with other settings are embedded.
    New photos are added to the existing groups, and your Keep/Remove choices are kept.
    If the threshold, model, image size or resize mode changed, all groups are rebuilt:
    if you have review choices, you are asked first, because they are dropped.
    """
    with _friendly_errors():
        settings = config.resolve(threshold=threshold, model=model, image_size=image_size,
                                  resize_mode=resize_mode, device=device, batch_size=batch_size)
        workflow.process_folder(folder, settings, threshold)


@app.command()
def review(folder: OptionalFolder = None) -> None:
    """Open the review page to choose Keep or Remove per photo.

    The page opens in your browser and shows one group at a time. Choices are saved
    when you submit a group, so you can stop and continue later.
    """
    with _friendly_errors():
        workflow.open_review(folder or _choose_folder())


def _choose_folder() -> Path:
    """Ask which processed folder to use (or take the only one)."""
    choices = workflow.review_choices()
    if not choices:
        raise UserError("No folders have been processed yet. Run: dinodedupe process <folder>")
    if len(choices) == 1:
        return choices[0][0].root
    point("Processed folders:")
    for number, (lib, text) in enumerate(choices, start=1):
        print(f"  {number}. {lib.root}  ({text})")
    while True:
        print()
        number = typer.prompt("Which folder (type its number)", type=int)   # no default: Enter asks again
        if 1 <= number <= len(choices):
            return choices[number - 1][0].root
        point(f"Please type a number from 1 to {len(choices)}.")


@app.command()
def run(folder: ExistingFolder, threshold: Threshold = None, model: ModelOpt = None,
        image_size: ImageSize = None, resize_mode: ResizeOpt = None,
        device: DeviceOpt = None, batch_size: BatchSize = None) -> None:
    """Run 'process' and then 'review' for a folder.

    The review page is opened only if duplicate groups were found.
    """
    with _friendly_errors():
        settings = config.resolve(threshold=threshold, model=model, image_size=image_size,
                                  resize_mode=resize_mode, device=device, batch_size=batch_size)
        workflow.run_folder(folder, settings, threshold)


@app.command()
def regroup(
    folder: ExistingFolder,
    threshold: Threshold = None,
    details: Annotated[bool, typer.Option("--details", help="List the photos in each group.")] = False,
) -> None:
    """Group again, e.g. with a new threshold, without running the model.

    Uses the stored embeddings, so it is fast. Prints how many groups were found; the
    threshold used is kept for this folder. A new threshold rebuilds all groups: if you
    have review choices, you are asked first, because they are dropped. The same
    threshold keeps the groups and choices and only places photos not in a group yet.
    """
    with _friendly_errors():
        settings = config.resolve(threshold=threshold)
        workflow.regroup_folder(folder, threshold, settings, details)


@app.command()
def status(
    folder: Annotated[Optional[Path], typer.Argument(help="Your photo folder. Leave out to show every processed folder.",
                                                     file_okay=False, resolve_path=True)] = None,
) -> None:
    """Show photos, groups and review progress of processed folders.

    Per folder: photos found, embedded and missing; groups reviewed and pending;
    photos marked for removal. Also shows the device the next embedding would run on
    (CPU or GPU), from the device setting and this computer's hardware.
    """
    with _friendly_errors():
        workflow.print_status(folder, config.resolve())


@app.command()
def apply(
    folder: OptionalFolder = None,
    permanent: Annotated[bool, typer.Option(
        "--permanent", help="Delete for good instead of sending to the Recycle Bin.")] = False,
    yes: Annotated[bool, typer.Option(
        "--yes", "-y", help="Don't ask 'Delete these photos? [y/n]' before deleting.")] = False,
    allow_whole_groups: Annotated[bool, typer.Option(
        "--allow-whole-groups",
        help="Don't ask again before deleting groups in which no photo would be left "
             "(every photo marked Remove, or the kept photo no longer found). Not included in --yes.")] = False,
) -> None:
    """Delete the photos you marked Remove.

    They go to the Recycle Bin unless --permanent is given. Photos that were edited
    or deleted since review are skipped. If no photo of a group would be left (every
    photo marked Remove, or the kept photo no longer found), a second question is asked.
    """
    with _friendly_errors():
        workflow.apply_folder(folder or _choose_folder(), permanent, yes, allow_whole_groups)


@app.command()
def reset(
    folder: Annotated[Path, typer.Argument(help="The photo folder whose stored data is cleared.",
                                           file_okay=False, resolve_path=True)],
    embeddings: Annotated[bool, typer.Option(
        "--embeddings", help="Clear the embeddings, groups and Keep/Remove choices: the next process "
                             "embeds and groups again, and every group is reviewed again.")] = False,
    decisions: Annotated[bool, typer.Option("--decisions", help="Clear the Keep/Remove choices.")] = False,
    all_: Annotated[bool, typer.Option(
        "--all", help="Clear everything stored for this folder and remove it from "
                      "the list of processed folders.")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Don't ask for confirmation.")] = False,
) -> None:
    """Clear stored data for one folder. Your photos are never touched.

    Give at least one of --embeddings, --decisions or --all.
    """
    with _friendly_errors():
        workflow.reset_folder(folder, embeddings, decisions, all_, yes)


@app.command()
def relink(
    old: Annotated[Path, typer.Argument(help="The folder's previous location.", resolve_path=True)],
    new: Annotated[Path, typer.Argument(help="The folder's new location.", exists=True,
                                        file_okay=False, resolve_path=True)],
) -> None:
    """Point a processed folder at its new location.

    Use it after the folder was moved or renamed: the stored embeddings, groups and
    Keep/Remove choices are kept.
    """
    with _friendly_errors():
        workflow.relink_folder(old, new)


def _fmt(value) -> str:
    return ",".join(value) if isinstance(value, tuple) else str(value)


@config_app.command("show")
def config_show() -> None:
    """Show the settings in effect and where they are saved."""
    rows = [(name, _fmt(value), "saved" if is_saved else "default", help_text)
            for name, value, is_saved, help_text in config.describe()]
    w_name = max(len(r[0]) for r in rows)
    w_value = max(len(r[1]) for r in rows)
    point("Settings:")
    for name, value, source, help_text in rows:
        print(f"  {name:<{w_name}}  {value:<{w_value}}  {source:<7}  {help_text}")
    point(f"Config file: {config.config_path()}")
    point("Change one with: dinodedupe config set <name> <value>   ('default' restores the default)")


def _config_set_help() -> str:
    # "\b" keeps the line breaks of the list below in the help output.
    lines = []
    for name in config.SETTING_NAMES:
        lines.append(f"  {name:<12} {config.HELP[name]}")
        lines.append(f"  {'':<12} default: {_fmt(getattr(config.DEFAULTS, name))}")
    return ("Change a saved default setting. Options given to a command override it for that run.\n\n"
            "Settings and their values:\n\n\b\n" + "\n".join(lines) + "\n\n"
            "Example: dinodedupe config set threshold 0.7")


@config_app.command("set", help=_config_set_help())
def config_set(key: Annotated[str, typer.Argument(help="Setting name: " + ", ".join(config.SETTING_NAMES) + ".")],
               value: Annotated[str, typer.Argument(help="New value, or 'default' to restore the default.")]) -> None:
    try:
        new = config.set_value(key, value)
    except config.SettingsError as exc:
        point(f"Error: {exc}", err=True)
        raise typer.Exit(2)
    point(f"{key} = {_fmt(new)}")
    if key in ("model", "image_size", "resize_mode"):
        point("Note: photos are embedded again (once) the next time each folder is processed. "
              "Folders with review choices ask first, because the groups are rebuilt and the choices dropped.")


def _mb(n_bytes: int) -> str:
    return f"{n_bytes / 1_000_000:,.0f} MB"


@model_app.command("list")
def model_list() -> None:
    """Show the models and which ones are downloaded."""
    current = config.resolve().model
    point("Models:")
    for name, info in models.MODELS.items():
        if models.is_downloaded(name):
            state = f"downloaded ({_mb(models.size_on_disk(name))})"
        else:
            state = f"not downloaded (about {info.download_mb} MB)"
        marker = "  <- current setting" if name == current else ""
        print(f"  {name:<6} {info.repo_id:<22} {state}{marker}")
    point(f"Models folder: {models.models_dir()}")


@model_app.command("download")
def model_download(name: Annotated[ModelChoice, typer.Argument(help="Model to download.")]) -> None:
    """Download a model now, for offline use later."""
    if models.is_downloaded(name.value):
        point(f"The {name.value} model is already downloaded.")
        return
    point(f"Downloading the {name.value} model (about {models.MODELS[name.value].download_mb} MB)...")
    models.download(name.value)
    point("Done. It can now be used without an internet connection.")


@model_app.command("remove")
def model_remove(name: Annotated[ModelChoice, typer.Argument(help="Model to delete from disk.")]) -> None:
    """Delete a downloaded model to free disk space."""
    freed = models.remove(name.value)
    if freed:
        point(f"Removed the {name.value} model ({_mb(freed)} freed).")
    else:
        point(f"The {name.value} model is not downloaded.")
