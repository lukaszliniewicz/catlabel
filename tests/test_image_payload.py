from __future__ import annotations

import base64
import unittest
from io import BytesIO
from typing import Any
from unittest.mock import patch

from PIL import Image, ImageOps

from catlabel.rendering.image_payload import decode_image_payloads


def _decode(image: Image.Image, kind: str = "PNG", **options: Any) -> Image.Image:
    encoded = BytesIO()
    image.save(encoded, kind, **options)
    return decode_image_payloads([base64.b64encode(encoded.getvalue()).decode()])[0]


class PicturePayloadTests(unittest.TestCase):
    def test_transparent_areas_become_white_paper(self) -> None:
        palette = Image.new("P", (2, 1), 0)
        palette.putpalette([0, 0, 0, 0, 0, 0])
        palette.putpixel((1, 0), 1)
        cases: dict[str, tuple[Image.Image, dict[str, Any]]] = {
            "RGBA": (Image.new("RGBA", (2, 1), (0, 0, 0, 0)), {}),
            "LA": (Image.new("LA", (2, 1), (0, 0)), {}),
            "palette": (palette, {"transparency": 0}),
            "RGB": (Image.new("RGB", (2, 1), (0, 0, 0)), {"transparency": (0, 0, 0)}),
        }
        for name, (image, options) in cases.items():
            with self.subTest(mode=name):
                decoded = _decode(image, **options)
                self.assertEqual(decoded.mode, "RGB")
                self.assertEqual(decoded.getpixel((0, 0)), (255, 255, 255))
        self.assertEqual(
            _decode(palette, transparency=0).getpixel((1, 0)), (0, 0, 0), "opaque entry"
        )

    def test_formats_that_run_other_programs_are_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "not a PNG or JPEG or WEBP"):
            _decode(Image.new("RGB", (4, 4), "black"), "EPS")
        for kind in ("JPEG", "WEBP", "GIF", "BMP"):
            with self.subTest(kind=kind):
                self.assertEqual(
                    _decode(Image.new("RGB", (4, 2), "white"), kind).size, (4, 2)
                )

    def test_half_transparent_ink_becomes_grey(self) -> None:
        decoded = _decode(Image.new("RGBA", (1, 1), (0, 0, 0, 128)))
        self.assertEqual(decoded.getpixel((0, 0)), (127, 127, 127))

    def test_phone_photos_are_turned_upright(self) -> None:
        photo = Image.new("RGB", (40, 20), "white")
        photo.paste("black", (0, 0, 20, 20))
        exif = Image.Exif()
        exif[0x0112] = 6  # The camera was turned a quarter to the right.
        decoded = _decode(photo, "JPEG", exif=exif)
        self.assertEqual(decoded.size, (20, 40))
        self.assertEqual(decoded.convert("1").getpixel((10, 5)), 0)
        self.assertEqual(decoded.convert("1").getpixel((10, 35)), 255)

    def test_a_damaged_camera_note_does_not_cost_the_picture(self) -> None:
        damaged = b"Exif\x00\x00MM\x00*\x00\x00\x00\x08\xff\xff\x01"
        photo = Image.new("RGB", (4, 2), "red")
        self.assertEqual(
            _decode(photo, "JPEG", exif=damaged, dpi=(72, 72)).size, (4, 2)
        )
        with patch.object(ImageOps, "exif_transpose", side_effect=SyntaxError):
            self.assertEqual(_decode(photo).size, (4, 2))


if __name__ == "__main__":
    unittest.main()
