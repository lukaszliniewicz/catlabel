from __future__ import annotations

import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from catlabel.rendering.converters.base import RasterConverter
from catlabel.rendering.converters.pdf import PdfConverter
from catlabel.rendering.converters.text import TextConverter
from catlabel.rendering.renderer import image_to_bw_pixels


class RenderingContractTests(unittest.TestCase):
    def test_dark_areas_print_black_without_dithering(self) -> None:
        for colour in ("#333333", "navy", "red"):
            with self.subTest(colour=colour):
                image = Image.new("RGB", (8, 8), colour)
                self.assertEqual(image_to_bw_pixels(image, dither=False), b"\x01" * 64)
        greys = Image.frombytes("L", (4, 1), bytes([0, 127, 128, 255]))
        self.assertEqual(image_to_bw_pixels(greys, dither=False), b"\x01\x01\x00\x00")

    def test_dithering_keeps_text_sharp_and_greys_grey(self) -> None:
        label = Image.new("L", (300, 120), 255)
        draw = ImageDraw.Draw(label)
        draw.text((8, 4), "Assam tea, 125 g", font=ImageFont.load_default(24), fill=0)
        draw.line((8, 40, 290, 52), fill=0, width=3)
        narrower = label.resize((270, 108), Image.Resampling.LANCZOS)
        for name, image, allowed in (("drawn", label, 0), ("shrunk", narrower, 2)):
            with self.subTest(name):
                sharp = image_to_bw_pixels(image, dither=False)
                dithered = image_to_bw_pixels(image, dither=True)
                differing = sum(a != b for a, b in zip(sharp, dithered, strict=True))
                self.assertLessEqual(differing, allowed)

        label.paste(Image.linear_gradient("L").resize((100, 60)), (100, 58))
        dots = image_to_bw_pixels(label, dither=True)
        above = slice(0, 54 * 300)
        self.assertEqual(dots[above], image_to_bw_pixels(label, dither=False)[above])
        picture = [
            dots[(58 + row) * 300 + 100 + column]
            for row in range(60)
            for column in range(100)
        ]
        self.assertAlmostEqual(sum(picture) / len(picture), 0.5, delta=0.02)

    def test_default_font_renders_text_and_uses_its_metrics(self) -> None:
        converter = TextConverter()
        with patch(
            "catlabel.rendering.converters.text.find_monospace_bold_font",
            return_value=None,
        ):
            image = converter._render_text_image("Default font", 96)

        font = ImageFont.load_default()
        if isinstance(font, ImageFont.FreeTypeFont):
            expected_line_height = sum(font.getmetrics())
        else:
            bbox = font.getbbox("Ag")
            expected_line_height = int(bbox[3] - bbox[1])
        lines = converter._wrap_text_lines("Default font", 96, font)

        self.assertEqual(image.mode, "1")
        self.assertEqual(image.width, 96)
        self.assertEqual(image.height, expected_line_height * len(lines))
        self.assertEqual(
            TextConverter._text_width(font, "Ag"), int(font.getlength("Ag"))
        )
        self.assertEqual(TextConverter._font_line_height(font), expected_line_height)

    def test_margin_threshold_remains_strictly_less_than(self) -> None:
        image = Image.new("L", (6, 5), 255)
        image.putpixel((2, 2), 244)
        image.putpixel((3, 2), 244)
        image.putpixel((4, 2), 245)
        converter = RasterConverter(
            trim_side_margins=True,
            trim_top_bottom_margins=False,
        )

        self.assertEqual(converter._trim_margins_image(image).size, (2, 5))

    def test_pdf_bitmap_to_pil_must_return_an_image(self) -> None:
        class MalformedBitmap:
            def __init__(self) -> None:
                self.close_calls = 0

            def to_pil(self) -> object:
                return object()

            def close(self) -> None:
                self.close_calls += 1

        bitmap = MalformedBitmap()

        class PdfPage:
            def render(self, *, scale: float) -> MalformedBitmap:
                del scale
                return bitmap

        with self.assertRaisesRegex(
            RuntimeError,
            "pypdfium2 render did not return a PIL image",
        ):
            PdfConverter._render_page_to_pil(PdfPage(), 1.0)
        self.assertEqual(bitmap.close_calls, 1)

        class FailingBitmap:
            def __init__(self) -> None:
                self.close_calls = 0

            def to_pil(self) -> object:
                raise RuntimeError("to_pil failed")

            def close(self) -> None:
                self.close_calls += 1

        failing_bitmap = FailingBitmap()

        class FailingPdfPage:
            def render(self, *, scale: float) -> FailingBitmap:
                del scale
                return failing_bitmap

        with self.assertRaisesRegex(RuntimeError, "to_pil failed"):
            PdfConverter._render_page_to_pil(FailingPdfPage(), 1.0)
        self.assertEqual(failing_bitmap.close_calls, 1)

    def test_pdf_bitmap_fallback_returns_detached_image_and_closes_sources(
        self,
    ) -> None:
        source = Image.new("RGB", (2, 1), (17, 34, 51))

        class Bitmap:
            def __init__(self) -> None:
                self.close_calls = 0

            def to_pil(self) -> Image.Image:
                return source

            def close(self) -> None:
                self.close_calls += 1

        bitmap = Bitmap()

        class PdfPage:
            def render(self, *, scale: float) -> Bitmap:
                del scale
                return bitmap

        closed_sources: list[Image.Image] = []
        original_close = Image.Image.close

        def track_close(image: Image.Image) -> None:
            if image is source:
                closed_sources.append(image)
            original_close(image)

        with patch.object(Image.Image, "close", track_close):
            rendered = PdfConverter._render_page_to_pil(PdfPage(), 1.0)

        self.addCleanup(rendered.close)
        self.assertIsNot(rendered, source)
        self.assertEqual(rendered.getpixel((0, 0)), (17, 34, 51))
        self.assertEqual(closed_sources, [source])
        self.assertEqual(bitmap.close_calls, 1)

    def test_pdf_bitmap_fallback_closes_sources_when_copy_fails(self) -> None:
        source = Image.new("RGB", (1, 1), (10, 20, 30))

        class Bitmap:
            def __init__(self) -> None:
                self.close_calls = 0

            def to_pil(self) -> Image.Image:
                return source

            def close(self) -> None:
                self.close_calls += 1

        bitmap = Bitmap()

        class PdfPage:
            def render(self, *, scale: float) -> Bitmap:
                del scale
                return bitmap

        closed_sources: list[Image.Image] = []
        original_close = Image.Image.close

        def track_close(image: Image.Image) -> None:
            if image is source:
                closed_sources.append(image)
            original_close(image)

        with (
            patch.object(Image.Image, "copy", side_effect=RuntimeError("copy failed")),
            patch.object(Image.Image, "close", track_close),
            self.assertRaisesRegex(RuntimeError, "copy failed"),
        ):
            PdfConverter._render_page_to_pil(PdfPage(), 1.0)

        self.assertEqual(closed_sources, [source])
        self.assertEqual(bitmap.close_calls, 1)

    def test_pdf_page_ranges_are_bounded_before_expansion_and_deduplicated(
        self,
    ) -> None:
        huge_range = PdfConverter(page_selection="1-1000000000")
        with self.assertRaisesRegex(ValueError, "out of range"):
            huge_range._select_page_indexes(2)

        ordered_selection = PdfConverter(page_selection="1,3-4,2,1")
        self.assertEqual(ordered_selection._select_page_indexes(4), [0, 2, 3, 1])


if __name__ == "__main__":
    unittest.main()
