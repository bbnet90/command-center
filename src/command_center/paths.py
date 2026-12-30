import os
from pathlib import Path
import sys


def _dir(variable: str, default: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / default) / "command-center"


def config_dir() -> Path:
    return _dir("XDG_CONFIG_HOME", ".config")


def cache_dir() -> Path:
    return _dir("XDG_CACHE_HOME", ".cache")


def state_dir() -> Path:
    return _dir("XDG_STATE_HOME", ".local/state")


def data_dir() -> Path:
    return _dir("XDG_DATA_HOME", ".local/share")


def is_android() -> bool:
    """Whether this runs on Android (Termux). Older Pythons there report plain "linux"."""
    return sys.platform == "android" or "com.termux" in os.environ.get("PREFIX", "")
