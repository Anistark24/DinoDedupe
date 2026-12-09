"""The `dinodedupe` command line.

This module is only the command-line layer: it reads the arguments and calls the
modules that do the work. In this skeleton every command only prints which build
step will implement it.

Options that default to None mean "use the saved default" (see `dinodedupe config`).
"""

from enum import Enum
from pathlib import Path
from typing import Annotated, Optional

import typer

from dinodedupe import __version__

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


def _todo(step: int, what: str) -> None:
    typer.echo(f"'{what}' is not implemented yet (build step {step}).")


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

@app.command()
def process(folder: ExistingFolder, threshold: Threshold = None, model: ModelOpt = None,
            image_size: ImageSize = None, resize_mode: ResizeOpt = None,
            device: DeviceOpt = None, batch_size: BatchSize = None) -> None:
    """Find new or changed photos, embed them and group similar photos."""
    _todo(4, "process")


@app.command()
def review(folder: OptionalFolder = None) -> None:
    """Open the review page in the browser to choose Keep or Remove for each group."""
    _todo(5, "review")


@app.command()
def run(folder: ExistingFolder, threshold: Threshold = None, model: ModelOpt = None,
        image_size: ImageSize = None, resize_mode: ResizeOpt = None,
        device: DeviceOpt = None, batch_size: BatchSize = None) -> None:
    """Run 'process' and then 'review' for a folder."""
    _todo(6, "run")


@app.command()
def regroup(
    folder: ExistingFolder,
    threshold: Threshold = None,
    details: Annotated[bool, typer.Option("--details", help="List the photos in each group.")] = False,
) -> None:
    """Rebuild all groups from the stored embeddings (no model needed). Use it to tune the threshold."""
    _todo(4, "regroup")


@app.command()
def status(folder: OptionalFolder = None) -> None:
    """Show photos found, embedded and missing, groups reviewed, and photos marked for removal."""
    _todo(4, "status")


@app.command()
def apply(
    folder: OptionalFolder = None,
    permanent: Annotated[bool, typer.Option("--permanent",
                                            help="Delete for good instead of sending to the Recycle Bin.")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")] = False,
) -> None:
    """Delete the photos you marked Remove (to the Recycle Bin unless --permanent)."""
    _todo(6, "apply")


@app.command()
def reset(
    folder: Annotated[Path, typer.Argument(help="The photo folder whose stored data is cleared.",
                                           file_okay=False, resolve_path=True)],
    embeddings: Annotated[bool, typer.Option("--embeddings", help="Clear embeddings (re-embed on next process).")] = False,
    decisions: Annotated[bool, typer.Option("--decisions", help="Clear Keep/Remove choices.")] = False,
    all_: Annotated[bool, typer.Option("--all", help="Clear everything stored for this folder.")] = False,
) -> None:
    """Clear stored data for one folder. Your photos are never touched."""
    _todo(6, "reset")


@app.command()
def relink(
    old: Annotated[Path, typer.Argument(help="The folder's previous location.", resolve_path=True)],
    new: Annotated[Path, typer.Argument(help="The folder's new location.", exists=True,
                                        file_okay=False, resolve_path=True)],
) -> None:
    """Point a processed folder at its new location after it was moved or renamed."""
    _todo(6, "relink")


@config_app.command("show")
def config_show() -> None:
    """Show the saved default settings."""
    _todo(2, "config show")


@config_app.command("set")
def config_set(key: Annotated[str, typer.Argument(help="Setting name, e.g. threshold.")],
               value: Annotated[str, typer.Argument(help="New value.")]) -> None:
    """Change a saved default setting."""
    _todo(2, "config set")


@model_app.command("list")
def model_list() -> None:
    """Show the models and which ones are downloaded."""
    _todo(3, "model list")


@model_app.command("download")
def model_download(name: Annotated[ModelChoice, typer.Argument(help="Model to download.")]) -> None:
    """Download a model now, for offline use later."""
    _todo(3, "model download")


@model_app.command("remove")
def model_remove(name: Annotated[ModelChoice, typer.Argument(help="Model to delete from disk.")]) -> None:
    """Delete a downloaded model to free disk space."""
    _todo(3, "model remove")
