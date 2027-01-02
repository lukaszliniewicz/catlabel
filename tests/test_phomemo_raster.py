from __future__ import annotations

import unittest
from unittest.mock import patch

from PIL import Image

from catlabel.protocol.encoding import pack_line
from catlabel.raster import PixelFormat, RasterBuffer
from catlabel.vendors.phomemo.client import PhomemoClient


def _expected_row_bytes(row: list[int]) -> bytes:
    packed = bytearray()
    for start in range(0, len(row), 8):
        value = 0
        for offset, pixel in enumerate(row[start : start + 8]):
            value |= pixel << (7 - offset)
        packed.append(value)
    return bytes(packed)


class PhomemoRasterTests(unittest.TestCase):
    def test_partial_width_rows_are_packed_independently_msb_first(self) -> None:
        for width in (1, 7, 8, 9, 15, 16):
            with self.subTest(width=width):
                rows = [
                    [int(index % 2 == 0) for index in range(width)],
                    [int(index % 3 == 0) for index in range(width)],
                    [int(index % 2 == 1) for index in range(width)],
                ]
                pixels = [pixel for row in rows for pixel in row]
                raster = RasterBuffer(pixels=pixels, width=width)
                image = Image.new("L", (width, len(rows)))

                with patch(
                    "catlabel.vendors.phomemo.client.image_to_raster",
                    return_value=raster,
                ) as render:
                    result = PhomemoClient._pack(image, dither=False)

                expected_width_bytes = (width + 7) // 8
                expected_data = b"".join(_expected_row_bytes(row) for row in rows)
                self.assertEqual(
                    result,
                    (expected_data, expected_width_bytes, len(rows)),
                )
                self.assertEqual(len(result[0]), expected_width_bytes * len(rows))
                render.assert_called_once()
                rendered_image, pixel_format = render.call_args.args
                self.assertIs(rendered_image, image)
                self.assertIs(pixel_format, PixelFormat.BW1)
                self.assertFalse(render.call_args.kwargs["dither"])

                remainder = width % 8
                if remainder:
                    padding_mask = (1 << (8 - remainder)) - 1
                    for row_index in range(len(rows)):
                        final_byte = result[0][
                            row_index * expected_width_bytes + expected_width_bytes - 1
                        ]
                        self.assertEqual(final_byte & padding_mask, 0)

    def test_divisible_widths_match_the_original_flat_pack(self) -> None:
        for width in (8, 16):
            with self.subTest(width=width):
                height = 3
                pixels = [
                    int((index * 7 + index // width) % 5 < 2)
                    for index in range(width * height)
                ]
                raster = RasterBuffer(pixels=pixels, width=width)
                image = Image.new("L", (width, height))

                with patch(
                    "catlabel.vendors.phomemo.client.image_to_raster",
                    return_value=raster,
                ):
                    packed, width_bytes, result_height = PhomemoClient._pack(
                        image, dither=True
                    )

                self.assertEqual(
                    packed, pack_line(list(raster.pixels), lsb_first=False)
                )
                self.assertEqual(width_bytes, width // 8)
                self.assertEqual(result_height, height)


if __name__ == "__main__":
    unittest.main()
