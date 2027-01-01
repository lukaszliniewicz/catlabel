from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum, StrEnum


class PixelFormat(StrEnum):
    BW1 = "bw1"
    GRAY4 = "gray4"
    GRAY8 = "gray8"

    def __str__(self) -> str:
        return Enum.__str__(self)

    def __format__(self, format_spec: str) -> str:
        return Enum.__format__(self, format_spec)


_HIGHEST_VALUE = {PixelFormat.BW1: 1, PixelFormat.GRAY4: 15, PixelFormat.GRAY8: 255}


@dataclass(frozen=True)
class RasterBuffer:
    pixels: Sequence[int]
    width: int
    pixel_format: PixelFormat = PixelFormat.BW1
    _is_valid: bool = field(default=False, init=False, repr=False, compare=False)

    def validate(self) -> None:
        """Check the pixels once, and keep them as bytes so that they stay valid."""
        if self._is_valid:
            return
        if self.width <= 0:
            raise ValueError("Width must be greater than zero")
        if len(self.pixels) % self.width != 0:
            raise ValueError("Pixels length must be a multiple of width")
        highest = _HIGHEST_VALUE[self.pixel_format]
        plain = isinstance(self.pixels, (bytes, bytearray))
        try:
            # bytes() would copy the raw storage of an array or a memoryview.
            pixels = bytes(self.pixels if plain else iter(self.pixels))
        except ValueError:  # Not even a byte.
            pixels = None
        if pixels is None or pixels.translate(None, bytes(range(highest + 1))):
            raise ValueError(
                f"{self.pixel_format.value} raster values must fit in 0..{highest}"
            )
        object.__setattr__(self, "pixels", pixels)
        object.__setattr__(self, "_is_valid", True)

    @property
    def height(self) -> int:
        self.validate()
        return len(self.pixels) // self.width

    def slice_rows(self, start_row: int, row_count: int) -> RasterBuffer:
        if start_row < 0 or row_count < 0:
            raise ValueError("Row offsets must be non-negative")
        start = start_row * self.width
        end = start + (row_count * self.width)
        return RasterBuffer(
            pixels=self.pixels[start:end],
            width=self.width,
            pixel_format=self.pixel_format,
        )

    def packed_bytes(self) -> bytes:
        self.validate()
        if self.pixel_format == PixelFormat.GRAY8:
            return bytes(self.pixels)
        if self.pixel_format == PixelFormat.GRAY4:
            packed = bytearray()
            pixels = list(self.pixels)
            if len(pixels) % 2 != 0:
                raise ValueError("GRAY4 raster length must be even")
            for idx in range(0, len(pixels), 2):
                packed.append((pixels[idx] << 4) | pixels[idx + 1])
            return bytes(packed)
        raise ValueError("Only grayscale rasters can be packed into bytes")


@dataclass(frozen=True)
class RasterSet:
    rasters: Mapping[PixelFormat, RasterBuffer]

    def validate(self) -> None:
        if not self.rasters:
            raise ValueError("Raster set must not be empty")

        width = None
        height = None
        for pixel_format, raster in self.rasters.items():
            raster.validate()
            if pixel_format != raster.pixel_format:
                raise ValueError("Raster set keys must match raster pixel formats")
            if width is None:
                width = raster.width
                height = raster.height
                continue
            if raster.width != width or raster.height != height:
                raise ValueError(
                    "All rasters in a raster set must have matching dimensions"
                )

    @property
    def width(self) -> int:
        self.validate()
        return next(iter(self.rasters.values())).width

    @property
    def height(self) -> int:
        self.validate()
        return next(iter(self.rasters.values())).height

    def get(self, pixel_format: PixelFormat) -> RasterBuffer | None:
        return self.rasters.get(pixel_format)

    def require(self, pixel_format: PixelFormat) -> RasterBuffer:
        raster = self.get(pixel_format)
        if raster is None:
            raise ValueError(f"Missing {pixel_format.value} raster in raster set")
        return raster

    @classmethod
    def from_single(cls, raster: RasterBuffer) -> RasterSet:
        raster.validate()
        return cls(rasters={raster.pixel_format: raster})
