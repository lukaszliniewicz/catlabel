"""Bounded decoding shared by browser and API print inputs."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from contextlib import suppress
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from ..core.resource_limits import (
    MAX_IMAGE_BYTES,
    MAX_PRINT_JOBS,
    ResourceLimitError,
    validate_image_budget,
)

# Pillow also reads formats that run other programs, such as EPS.
PICTURE_FORMATS = ("PNG", "JPEG", "WEBP", "GIF", "BMP")


def flatten_on_white(picture: Image.Image) -> Image.Image:
    """Show a picture as paper would: upright, and white where it is transparent."""
    picture.load()
    with suppress(Exception):  # A damaged camera note should not cost the picture.
        ImageOps.exif_transpose(picture, in_place=True)
    if not picture.has_transparency_data:
        return picture.convert("RGB")
    with picture.convert("RGBA") as layer:
        paper = Image.new("RGB", layer.size, "white")
        paper.paste(layer, mask=layer)
        return paper


def decode_image_payloads(
    payloads: Sequence[object],
    *,
    rotate: bool = False,
    formats: Sequence[str] = PICTURE_FORMATS,
) -> list[Image.Image]:
    if len(payloads) > MAX_PRINT_JOBS:
        raise ResourceLimitError(f"At most {MAX_PRINT_JOBS} label images are allowed.")
    images: list[Image.Image] = []
    pixels = 0
    try:
        for payload in payloads:
            if not isinstance(payload, str):
                raise ValueError("Image payload must be a base64 string.")
            encoded = payload.split(",", 1)[1] if "," in payload else payload
            if len(encoded) > 4 * ((MAX_IMAGE_BYTES + 2) // 3):
                raise ResourceLimitError("An encoded image exceeds the byte limit.")
            decoded = base64.b64decode(encoded, validate=True)
            if len(decoded) > MAX_IMAGE_BYTES:
                raise ResourceLimitError("An image exceeds the byte limit.")
            try:
                source = Image.open(BytesIO(decoded), formats=list(formats))
            except UnidentifiedImageError as exc:
                raise ValueError(
                    f"The data is not a {' or '.join(formats)} picture."
                ) from exc
            with source:
                pixels = validate_image_budget(source.width, source.height, pixels)
                rendered = flatten_on_white(source)
            images.append(rendered)
            if rotate:
                rotated = rendered.rotate(90, expand=True)
                rendered.close()
                images[-1] = rotated
        return images
    except BaseException:
        for image in images:
            image.close()
        raise
