from __future__ import annotations

from PIL import Image, ImageChops, ImageFilter

from ..raster import PixelFormat, RasterBuffer

# Grey values from 0 for black to 255 for white, turned into printer pixels.
_BLACK_BELOW_MIDDLE = b"\x01" * 128 + b"\x00" * 128
_WHITE_FROM_MIDDLE = [255 * (value >= 128) for value in range(256)]
_NEARLY_BLACK = [255 * (value < 64) for value in range(256)]
_SHADED = [255 * (16 < value < 240) for value in range(256)]
# A blurred mask tells whether all or any of the pixels around one are set.
_FULL = [0] * 255 + [255]
_ANY = [0] + [255] * 255


def _settle_edges(grey: Image.Image) -> Image.Image:
    """Make the smoothed edges of text, lines and codes black or white.

    Dithering would fray them. Pictures and grey areas are left as they are: there,
    whole blocks of pixels are grey, and not only those close to something black.
    """
    shaded = grey.point(_SHADED)
    grey_blocks = shaded.filter(ImageFilter.BoxBlur(1)).point(_FULL)
    pictures = grey_blocks.filter(ImageFilter.BoxBlur(3)).point(_ANY)
    near_black = grey.point(_NEARLY_BLACK).filter(ImageFilter.BoxBlur(2)).point(_ANY)
    edges = ImageChops.subtract(ImageChops.darker(shaded, near_black), pictures)
    return Image.composite(grey.point(_WHITE_FROM_MIDDLE), grey, edges)


def image_to_bw_pixels(img: Image.Image, dither: bool) -> bytes:
    grey = img.convert("L")
    if dither:
        grey = _settle_edges(grey).convert("1").convert("L")
    return grey.tobytes().translate(_BLACK_BELOW_MIDDLE)


def image_to_raster(image: Image.Image, *, dither: bool) -> RasterBuffer:
    return RasterBuffer(
        pixels=image_to_bw_pixels(image, dither=dither),
        width=image.width,
        pixel_format=PixelFormat.BW1,
    )
