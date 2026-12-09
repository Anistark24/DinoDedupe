"""The `dinodedupe` command line.

This module is only the command-line layer: it reads the arguments and calls the
modules that do the work.

Options that default to None mean "use the saved default" (see `dinodedupe config`).
"""

from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Annotated, Optional

import click
import typer

from dinodedupe import __version__, config, models, workflow
from dinodedupe.errors import UserError

app = typer.Typer(
    name="dinodedupe",
    help="Find near-duplicate photos with DINOv2 and choose which ones to keep.",
    no_args_is_help=True,
    add_completion=False,
)
config_app = typer.Typer(help="Show or change the saved default settings.", no_args_is_help=True)
model_app = typer.Typer(help="List, download or remove the DINOv2 models.", no_args_is_help=True)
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
Threshold = Annotated[
    Optional[float],
    typer.Option("--threshold", "-t", min=0.0, max=1.0,
                 help="Minimum similarity (0-1) for photos to be grouped. Higher = stricter."),
]
ModelOpt = Annotated[Optional[ModelChoice], typer.Option(help="DINOv2 model size.")]
ImageSize = Annotated[
    Optional[int],
    typer.Option(min=14, help="Side length in pixels the model sees (multiple of 14). Not the photo quality."),
]
ResizeOpt = Annotated[
    Optional[ResizeMode],
    typer.Option(help="squash = whole photo, slightly stretched; crop = centre square only."),
]
DeviceOpt = Annotated[Optional[Device], typer.Option(help="Where the model runs.")]
BatchSize = Annotated[Optional[int], typer.Option(min=1, help="Photos the model processes at once.")]


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"dinodedupe {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[bool, typer.Option("--version", callback=_version_callback, is_eager=True,
                                          help="Show the version and exit.")] = False,
) -> None:
    """Find near-duplicate photos with DINOv2 and choose which ones to keep."""


# --------------------------------------------------------------------------- commands

@contextmanager
def _friendly_errors():
    """Show problems the user can fix as one line instead of a traceback."""
    try:
        yield
    except UserError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)
    except KeyboardInterrupt:
        typer.echo("\nStopped. Everything finished so far is saved; run the same command again to continue.",
                   err=True)
        raise typer.Exit(130)


@app.command()
def process(folder: ExistingFolder, threshold: Threshold = None, model: ModelOpt = None,
            image_size: ImageSize = None, resize_mode: ResizeOpt = None,
            device: DeviceOpt = None, batch_size: BatchSize = None) -> None:
    """Find new or changed photos, embed them and group similar photos."""
    with _friendly_errors():
        settings = config.resolve(threshold=threshold, model=model, image_size=image_size,
                                  resize_mode=resize_mode, device=device, batch_size=batch_size)
        workflow.process_folder(folder, settings, threshold)


@app.command()
def review(folder: OptionalFolder = None) -> None:
    """Open the review page in the browser to choose Keep or Remove for each group."""
    with _friendly_errors():
        workflow.open_review(folder or _choose_folder())


def _choose_folder() -> Path:
    """Ask which processed folder to use (or take the only one)."""
    choices = workflow.review_choices()
    if not choices:
        raise UserError("No folders have been processed yet. Run: dinodedupe process <folder>")
    if len(choices) == 1:
        return choices[0][0].root
    typer.echo("Processed folders:")
    for number, (lib, text) in enumerate(choices, start=1):
        typer.echo(f"  {number}. {lib.root}  ({text})")
    number = typer.prompt("Which folder", type=click.IntRange(1, len(choices)), default=1)
    return choices[number - 1][0].root


@app.command()
def run(folder: ExistingFolder, threshold: Threshold = None, model: ModelOpt = None,
        image_size: ImageSize = None, resize_mode: ResizeOpt = None,
        device: DeviceOpt = None, batch_size: BatchSize = None) -> None:
    """Run 'process' and then 'review' for a folder."""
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
    """Rebuild all groups from the stored embeddings (no model needed). Use it to tune the threshold."""
    with _friendly_errors():
        settings = config.resolve(threshold=threshold)
        workflow.regroup_folder(folder, threshold, settings, details)


@app.command()
def status(folder: OptionalFolder = None) -> None:
    """Show photos found, embedded and missing, groups reviewed, and photos marked for removal."""
    with _friendly_errors():
        workflow.print_status(folder, config.resolve())


@app.command()
def apply(
    folder: OptionalFolder = None,
    permanent: Annotated[bool, typer.Option("--permanent",
                                            help="Delete for good instead of sending to the Recycle Bin.")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation before deleting.")] = False,
    allow_whole_groups: Annotated[bool, typer.Option(
        "--allow-whole-groups",
        help="Also delete groups in which every photo is marked Remove without asking again. "
             "Not included in --yes.")] = False,
) -> None:
    """Delete the photos you marked Remove (to the Recycle Bin unless --permanent)."""
    with _friendly_errors():
        workflow.apply_folder(folder or _choose_folder(), permanent, yes, allow_whole_groups)


@app.command()
def reset(
    folder: Annotated[Path, typer.Argument(help="The photo folder whose stored data is cleared.",
                                           file_okay=False, resolve_path=True)],
    embeddings: Annotated[bool, typer.Option("--embeddings", help="Clear embeddings (re-embed on next process).")] = False,
    decisions: Annotated[bool, typer.Option("--decisions", help="Clear Keep/Remove choices.")] = False,
    all_: Annotated[bool, typer.Option("--all", help="Clear everything stored for this folder.")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")] = False,
) -> None:
    """Clear stored data for one folder. Your photos are never touched."""
    with _friendly_errors():
        workflow.reset_folder(folder, embeddings, decisions, all_, yes)


@app.command()
def relink(
    old: Annotated[Path, typer.Argument(help="The folder's previous location.", resolve_path=True)],
    new: Annotated[Path, typer.Argument(help="The folder's new location.", exists=True,
                                        file_okay=False, resolve_path=True)],
) -> None:
    """Point a processed folder at its new location after it was moved or renamed."""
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
    for name, value, source, help_text in rows:
        typer.echo(f"  {name:<{w_name}}  {value:<{w_value}}  {source:<7}  {help_text}")
    typer.echo(f"\nConfig file: {config.config_path()}")
    typer.echo("Change one with: dinodedupe config set <name> <value>   ('default' restores the default)")


@config_app.command("set")
def config_set(key: Annotated[str, typer.Argument(help="Setting name, e.g. threshold.")],
               value: Annotated[str, typer.Argument(help="New value, or 'default' to restore the default.")]) -> None:
    """Change a saved default setting."""
    try:
        new = config.set_value(key, value)
    except config.SettingsError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(2)
    typer.echo(f"{key} = {_fmt(new)}")
    if key in ("model", "image_size", "resize_mode"):
        typer.echo("Note: photos are embedded again (once) the next time each folder is processed.")


def _mb(n_bytes: int) -> str:
    return f"{n_bytes / 1_000_000:,.0f} MB"


@model_app.command("list")
def model_list() -> None:
    """Show the models and which ones are downloaded."""
    current = config.resolve().model
    for name, info in models.MODELS.items():
        if models.is_downloaded(name):
            state = f"downloaded ({_mb(models.size_on_disk(name))})"
        else:
            state = f"not downloaded (about {info.download_mb} MB)"
        marker = "  <- current setting" if name == current else ""
        typer.echo(f"  {name:<6} {info.repo_id:<22} {state}{marker}")
    typer.echo(f"\nModels folder: {models.models_dir()}")


@model_app.command("download")
def model_download(name: Annotated[ModelChoice, typer.Argument(help="Model to download.")]) -> None:
    """Download a model now, for offline use later."""
    if models.is_downloaded(name.value):
        typer.echo(f"The {name.value} model is already downloaded.")
        return
    typer.echo(f"Downloading the {name.value} model (about {models.MODELS[name.value].download_mb} MB)...")
    models.download(name.value)
    typer.echo("Done. It can now be used without an internet connection.")


@model_app.command("remove")
def model_remove(name: Annotated[ModelChoice, typer.Argument(help="Model to delete from disk.")]) -> None:
    """Delete a downloaded model to free disk space."""
    freed = models.remove(name.value)
    if freed:
        typer.echo(f"Removed the {name.value} model ({_mb(freed)} freed).")
    else:
        typer.echo(f"The {name.value} model is not downloaded.")
