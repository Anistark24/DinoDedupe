"""DinoDedupe: find near-duplicate photos with DINOv2 and choose which ones to keep."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("dinodedupe")
except PackageNotFoundError:  # running from a source checkout that is not installed
    __version__ = "0.0.0"
