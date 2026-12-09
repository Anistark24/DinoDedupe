"""Settings: built-in defaults, overridden by the saved config file, overridden by CLI flags.

The saved config file only holds the settings the user changed with
`dinodedupe config set`; everything else comes from DEFAULTS.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

APP_NAME = "DinoDedupe"

MODEL_CHOICES = ("small", "base", "large")
RESIZE_CHOICES = ("squash", "crop")
DEVICE_CHOICES = ("auto", "cpu", "cuda", "mps")


@dataclass(frozen=True)
class Settings:
    model: str = "base"
    threshold: float = 0.65
    image_size: int = 336
    resize_mode: str = "squash"
    device: str = "auto"
    batch_size: int = 4
    extensions: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp")

    @property
    def embedding_key(self) -> str:
        """Identifies how an embedding was made. Embeddings with different keys
        cannot be compared, so a photo whose key differs is embedded again."""
        return f"{self.model}|{self.image_size}|{self.resize_mode}"


DEFAULTS = Settings()
SETTING_NAMES = tuple(f.name for f in fields(Settings))

HELP = {
    "model": "DINOv2 model size: small, base or large",
    "threshold": "minimum similarity (0-1) for photos to be grouped",
    "image_size": "pixels the model sees, a multiple of 14 (not the photo quality)",
    "resize_mode": "squash (whole photo) or crop (centre square)",
    "device": "auto, cpu, cuda (NVIDIA GPU) or mps (Apple GPU)",
    "batch_size": "photos the model processes at once",
    "extensions": "file types to look for, comma separated, e.g. .jpg,.png,.heic",
}


class SettingsError(ValueError):
    """A setting has an invalid name or value."""


# --------------------------------------------------------------------------- locations

def data_dir() -> Path:
    """Folder that holds the config file, the folder registry and the databases.

    The DINODEDUPE_HOME environment variable overrides it (used by the tests).
    """
    override = os.environ.get("DINODEDUPE_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_NAME.lower()


def config_path() -> Path:
    return data_dir() / "config.json"


# --------------------------------------------------------------------------- validation

def parse_value(name: str, value) -> object:
    """Convert `value` (a string from the command line, or a JSON value) to the
    right type for setting `name`, and check it. Raises SettingsError."""
    if name not in SETTING_NAMES:
        raise SettingsError(f"Unknown setting '{name}'. Settings: {', '.join(SETTING_NAMES)}.")
    try:
        if name == "model":
            value = str(value).strip().lower()
            if value not in MODEL_CHOICES:
                raise SettingsError(f"model must be one of {', '.join(MODEL_CHOICES)}.")
        elif name == "resize_mode":
            value = str(value).strip().lower()
            if value not in RESIZE_CHOICES:
                raise SettingsError(f"resize_mode must be one of {', '.join(RESIZE_CHOICES)}.")
        elif name == "device":
            value = str(value).strip().lower()
            if value not in DEVICE_CHOICES:
                raise SettingsError(f"device must be one of {', '.join(DEVICE_CHOICES)}.")
        elif name == "threshold":
            value = float(value)
            if not 0.0 < value <= 1.0:
                raise SettingsError("threshold must be greater than 0 and at most 1.")
        elif name == "image_size":
            value = int(value)
            if value < 14 or value % 14:
                raise SettingsError("image_size must be a multiple of 14, e.g. 224, 336, 448 or 518.")
        elif name == "batch_size":
            value = int(value)
            if value < 1:
                raise SettingsError("batch_size must be at least 1.")
        elif name == "extensions":
            items = value.split(",") if isinstance(value, str) else list(value)
            exts = []
            for item in items:
                item = str(item).strip().lower()
                if not item:
                    continue
                if not item.startswith("."):
                    item = "." + item
                if item not in exts:
                    exts.append(item)
            if not exts:
                raise SettingsError("extensions needs at least one file type, e.g. .jpg")
            value = tuple(exts)
    except (TypeError, ValueError) as exc:
        if isinstance(exc, SettingsError):
            raise
        raise SettingsError(f"Invalid value for {name}: {value!r}.") from None
    return value


# --------------------------------------------------------------------------- saved config

def load_saved() -> dict:
    """The settings saved by `dinodedupe config set` (only the changed ones).
    Invalid entries in a hand-edited file are ignored with a warning."""
    path = config_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as exc:
        print(f"WARNING: ignoring unreadable config file {path}: {exc}", file=sys.stderr)
        return {}
    saved = {}
    for name, value in raw.items():
        try:
            saved[name] = parse_value(name, value)
        except SettingsError as exc:
            print(f"WARNING: ignoring '{name}' in {path}: {exc}", file=sys.stderr)
    return saved


def _write_saved(saved: dict) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {k: list(v) if isinstance(v, tuple) else v for k, v in saved.items()}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def set_value(name: str, value: str) -> object:
    """Save one setting. The value 'default' removes the saved value, so the
    built-in default applies again. Returns the value now in effect."""
    saved = load_saved()
    if str(value).strip().lower() == "default":
        if name not in SETTING_NAMES:
            parse_value(name, value)  # raises the "unknown setting" error
        saved.pop(name, None)
        _write_saved(saved)
        return getattr(DEFAULTS, name)
    saved[name] = parse_value(name, value)
    _write_saved(saved)
    return saved[name]


def resolve(**overrides) -> Settings:
    """Defaults <- saved config <- overrides. Overrides that are None are ignored
    (a CLI option that was not given)."""
    values = load_saved()
    for name, value in overrides.items():
        if value is not None:
            values[name] = parse_value(name, getattr(value, "value", value))  # accepts Enum members
    return replace(DEFAULTS, **values)


def describe() -> list[tuple[str, object, bool, str]]:
    """(name, value in effect, is_saved, help) for every setting, for `config show`."""
    saved = load_saved()
    current = replace(DEFAULTS, **saved)
    return [(name, getattr(current, name), name in saved, HELP[name]) for name in SETTING_NAMES]


def as_dict(settings: Settings) -> dict:
    d = asdict(settings)
    d["extensions"] = list(settings.extensions)
    return d
