"""The fonts that come with CatLabel, next to those that people upload."""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

from PIL import ImageFont

from ..core.paths import (
    BUNDLED_FONTS_DIRECTORY,
    FONTS_DIRECTORY,
    LEGACY_FONTS_DIRECTORY,
)

logger = logging.getLogger(__name__)


def _font_files(directory: Path) -> Iterator[Path]:
    if directory.is_dir():
        for path in directory.iterdir():
            if path.is_file() and path.suffix.lower() in (".ttf", ".otf"):
                yield path


def _is_readable(path: Path) -> bool:
    try:
        # Given a name, Pillow would also accept a font of the system that has the same one.
        with path.open("rb") as file:
            ImageFont.truetype(file, 12)
    except OSError:
        return False
    return True


def install_fonts() -> None:
    """Copy the bundled fonts, and those of very old versions, to the user's fonts."""
    FONTS_DIRECTORY.mkdir(parents=True, exist_ok=True)
    for source in _font_files(LEGACY_FONTS_DIRECTORY):
        target = FONTS_DIRECTORY / source.name
        if not target.exists():
            _install(source, target)
    for source in _font_files(BUNDLED_FONTS_DIRECTORY):
        target = FONTS_DIRECTORY / source.name
        # Versions up to 0.3 downloaded these and could keep a broken download.
        if not _is_readable(target):
            _install(source, target)


def _install(source: Path, target: Path) -> None:
    copy = target.with_name(f"{target.name}.new")
    try:
        shutil.copyfile(source, copy)
        os.replace(copy, target)
    except OSError as error:  # CatLabel can do without a font.
        logger.warning("The font %s could not be installed: %s", source.name, error)
