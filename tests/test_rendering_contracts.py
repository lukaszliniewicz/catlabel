from __future__ import annotations

import unittest

from PIL import Image, ImageDraw, ImageFont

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


if __name__ == "__main__":
    unittest.main()
