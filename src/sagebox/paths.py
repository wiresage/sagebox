"""Where SageBox keeps its files."""

from __future__ import annotations

import os
from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "SageBox"
APP_AUTHOR = "WireSage"
ENV_DATA_DIR = "SAGEBOX_DATA_DIR"


def data_dir() -> Path:
    """The per-user data directory. ``SAGEBOX_DATA_DIR`` overrides it (tests, portable runs)."""
    override = os.environ.get(ENV_DATA_DIR)
    path = Path(override).expanduser() if override else Path(user_data_dir(APP_NAME, APP_AUTHOR))
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_dir() / "sagebox.db"


def _subdir(name: str) -> Path:
    path = data_dir() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def copilot_home() -> Path:
    """The Copilot runtime's own state, kept apart from the user's ``~/.copilot``."""
    return _subdir("copilot")


def runtime_cache_dir() -> Path:
    """Where the downloaded Copilot runtime lives."""
    return _subdir("runtime")
