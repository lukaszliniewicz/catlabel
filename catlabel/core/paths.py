"""Application and data paths shared by the backend."""

from __future__ import annotations

import os
from pathlib import Path

APPLICATION_ROOT = Path(__file__).resolve().parents[2]

_configured_data_directory = os.environ.get("CATLABEL_DATA_DIR")
DATA_DIRECTORY = (
    Path.cwd() / "data"
    if _configured_data_directory is None
    else Path(_configured_data_directory).expanduser()
)
if not DATA_DIRECTORY.is_absolute():
    raise ValueError("CATLABEL_DATA_DIR must be an absolute path")

FONTS_DIRECTORY = DATA_DIRECTORY / "fonts"
_configured_frontend_directory = os.environ.get("CATLABEL_FRONTEND_DIR")
FRONTEND_DIRECTORY = (
    APPLICATION_ROOT / "frontend" / "dist"
    if _configured_frontend_directory is None
    else Path(_configured_frontend_directory).expanduser()
)
if not FRONTEND_DIRECTORY.is_absolute():
    raise ValueError("CATLABEL_FRONTEND_DIR must be an absolute path")
LEGACY_FONTS_DIRECTORY = APPLICATION_ROOT / "fonts"
BUNDLED_FONTS_DIRECTORY = APPLICATION_ROOT / "catlabel" / "assets" / "fonts"
