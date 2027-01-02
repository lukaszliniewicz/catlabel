"""What each printer receives for a label of a given size."""

from __future__ import annotations

import base64
import io
import struct
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from PIL import Image
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from catlabel.api.main import seed_default_presets
from catlabel.core.models import LabelPreset
from catlabel.rendering.image_payload import decode_image_payloads
from catlabel.rendering.paper_layout import LabelLayoutError
from catlabel.services.harness import _fit_warnings, _require_printer_resolution
from catlabel.vendors import VendorRegistry
from catlabel.vendors.niimbot.client import NiimbotClient
from catlabel.vendors.phomemo import client as phomemo
from catlabel.vendors.phomemo.client import PhomemoClient

_RASTER = b"\x1dv0\x00"


def _model(name: str) -> dict[str, Any]:
    return VendorRegistry.identify_device(name, None, "AA:BB:CC:DD:EE:FF")


def _pixels(millimetres: float, dpi: int) -> int:
    return round(millimetres * dpi / 25.4)


def _design(width: int, height: int, *dots: tuple[int, int]) -> Image.Image:
    design = Image.new("RGB", (width, height), "white")
    for dot in dots:
        design.putpixel(dot, (0, 0, 0))
    return design


def _printed(design: Image.Image, *, is_rotated: bool) -> list[Image.Image]:
    """Turn a design for the print head, as every way to print does."""
    with io.BytesIO() as output:
        design.save(output, "PNG")
        payload = base64.b64encode(output.getvalue()).decode("ascii")
    return decode_image_payloads([payload], rotate=is_rotated)


async def _phomemo_packets(
    model: dict[str, Any], images: list[Image.Image], *, split_mode: bool = False
) -> list[bytes]:
    client = PhomemoClient(
        SimpleNamespace(address="AA:BB:CC:DD:EE:FF"),
        model,
        SimpleNamespace(paper_mode=None, energy=None, feed_lines=None),
        None,
    )
    send = AsyncMock()
    with (
        patch.object(client, "_send", new=send),
        patch.object(phomemo.asyncio, "sleep", new=AsyncMock()),
    ):
        await client.print_images(images, split_mode, dither=False)
    return [call.args[0] for call in send.await_args_list]


def _raster_sizes(packets: list[bytes]) -> list[tuple[int, int]]:
    """Return the bytes per row and the rows of every raster that was sent."""
    data = b"".join(packets)
    sizes: list[tuple[int, int]] = []
    start = data.find(_RASTER)
    while start >= 0:
        width, rows = struct.unpack_from("<HH", data, start + len(_RASTER))
        sizes.append((width, rows))
        start = data.find(_RASTER, start + len(_RASTER) + 4 + width * rows)
    return sizes


class PhomemoGeometryTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_40x12_label_reaches_every_narrow_printer_lengthways(self) -> None:
        for name in ("D30", "D35", "D50", "Q30", "P12", "A30"):
            with self.subTest(name=name), _design(320, 96, (0, 0)) as design:
                model = _model(name)
                self.assertTrue(model["default_label"]["is_rotated"])
                packets = await _phomemo_packets(
                    model, _printed(design, is_rotated=True)
                )
                self.assertEqual(_raster_sizes(packets), [(12, 320)])
                # The start of the text leaves the printer last, and on the left.
                raster = next(packet for packet in packets if len(packet) == 12 * 320)
                self.assertEqual(raster[-12:], b"\x80" + bytes(11))
                self.assertEqual(raster[:-12], bytes(12 * 319))

    async def test_300_dpi_labels_are_printed_dot_for_dot(self) -> None:
        for name, width_bytes in (("M02 Pro", 576 // 8), ("M04S", 59)):
            with self.subTest(name=name), _design(472, 354) as design:
                packets = await _phomemo_packets(_model(name), [design])
                ((width, rows),) = _raster_sizes(packets)
                self.assertEqual(width, width_bytes)
                self.assertIn(rows, (354, 358))  # The M02 recipe adds four rows.

    async def test_wide_labels_print_as_strips_no_wider_than_the_head(self) -> None:
        for name in ("M02 Pro", "M03", "M04S", "M200", "P12", "A30", "PM-241"):
            model = _model(name)
            head = model["width_px"]
            with self.subTest(name=name), _design(head * 2 + 8, 40) as design:
                packets = await _phomemo_packets(model, [design], split_mode=True)
                if name == "PM-241":
                    bitmaps = [p for p in packets if p.startswith(b"BITMAP")]
                    self.assertEqual(
                        bitmaps, [f"BITMAP 0,0,{head // 8},40,0,".encode()] * 3
                    )
                else:
                    widths = [width for width, _rows in _raster_sizes(packets)]
                    self.assertEqual(widths, [head // 8] * 3)

    async def test_a_narrow_label_is_centred_on_a_wide_roll(self) -> None:
        with _design(400, 2, (0, 0), (399, 0)) as design:
            packets = await _phomemo_packets(_model("M200"), [design])
        self.assertEqual(_raster_sizes(packets), [(76, 2)])
        row = next(packet for packet in packets if len(packet) == 152)[:76]
        ink = [index for index, value in enumerate(row) if value]
        self.assertEqual(ink, [13, 62])  # 104 blank dots on either side.

    async def test_shipping_labels_have_no_line_along_the_edge(self) -> None:
        model = _model("PM-241")
        width = _pixels(model["default_label"]["width_mm"], model["dpi"])
        self.assertNotEqual(width % 8, 0)
        with _design(width, 3, (0, 1)) as design:
            packets = await _phomemo_packets(model, [design])
        (raster,) = [packet for packet in packets if len(packet) == 102 * 3]
        blank = b"\xff" * 102
        self.assertEqual(raster, blank + b"\x7f" + blank[1:] + blank)


class NiimbotGeometryTests(unittest.TestCase):
    def _client(self, name: str) -> NiimbotClient:
        return NiimbotClient(SimpleNamespace(address="test"), _model(name), None, None)

    def _raster_size(self, name: str, width_mm: float, height_mm: float, turned: bool):
        design = _design(_pixels(width_mm, 203), _pixels(height_mm, 203))
        with design:
            (image,) = _printed(design, is_rotated=turned)
        with image, self._client(name)._prepare_print_image(image) as prepared:
            return prepared.size

    def test_labels_are_as_wide_as_the_head_and_keep_their_length(self) -> None:
        for name, width_mm, height_mm, turned, expected in (
            ("D11", 40, 12, True, (96, 320)),
            ("D110", 30, 15, True, (96, 240)),
            ("D110", 50, 14, True, (96, 400)),
            ("D110", 109, 12.5, True, (96, 871)),
            ("D101", 50, 25, True, (192, 400)),
            ("B18", 120, 14, True, (96, 959)),
            ("B1", 50, 30, False, (384, 240)),
            ("B3S", 70, 40, False, (560, 320)),
        ):
            with self.subTest(name=name, width_mm=width_mm):
                self.assertEqual(
                    self._raster_size(name, width_mm, height_mm, turned), expected
                )

    def test_every_default_label_fits_its_printer(self) -> None:
        for model in VendorRegistry.get_all_models():
            label = model.get("default_label")
            if label is None:
                continue
            with self.subTest(model=model["name"]):
                side = label["height_mm" if label["is_rotated"] else "width_mm"]
                widest = model.get("label_width_px") or model["width_px"]
                self.assertLessEqual(_pixels(side, model["dpi"]), widest)

    def test_strips_are_refused_for_pre_cut_labels(self) -> None:
        client = self._client("D110")
        with _design(384, 40) as wide, _design(120, 320) as fits:
            with self.assertRaisesRegex(LabelLayoutError, "Pre-cut labels"):
                client.validate_images([wide], split_mode=True)
            self.assertEqual(client.validate_images([fits], split_mode=True), 1)
        d30 = PhomemoClient(
            SimpleNamespace(address="AA:BB:CC:DD:EE:FF"), _model("D30"), None, None
        )
        with _design(240, 40) as wide, _design(96, 320) as fits:
            with self.assertRaisesRegex(LabelLayoutError, "Pre-cut labels"):
                d30.validate_images([wide], split_mode=True)
            self.assertEqual(d30.validate_images([wide]), 1)
            self.assertEqual(d30.validate_images([fits], split_mode=True), 1)


class PresetTests(unittest.TestCase):
    def test_turned_presets_are_replaced_and_others_kept(self) -> None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(engine)
        old = {"media_type": "pre-cut", "is_rotated": True}
        with Session(engine) as session:
            for name, width_mm, height_mm in (
                ("Phomemo D-Series (12x40mm)", 12, 40),
                ("Pre-cut: Niimbot B1/B21 50x30mm", 50, 30),
                ("My own label", 50, 30),
            ):
                session.add(
                    LabelPreset(
                        name=name, width_mm=width_mm, height_mm=height_mm, **old
                    )
                )
            session.add(
                LabelPreset(
                    name="Phomemo M-Series (40x30mm)",
                    width_mm=40,
                    height_mm=30,
                    border="box",
                    **old,
                )
            )
            session.commit()

        for _start in range(2):
            seed_default_presets(engine)
            with Session(engine) as session:
                presets = session.exec(select(LabelPreset)).all()
                stored = {preset.name: preset for preset in presets}
                self.assertEqual(len(stored), len(presets))
                self.assertNotIn("Phomemo D-Series (12x40mm)", stored)
                small = stored["Phomemo D-Series (40x12mm)"]
                self.assertEqual((small.width_mm, small.height_mm), (40, 12))
                self.assertTrue(small.is_rotated)
                self.assertFalse(stored["Pre-cut: Niimbot B1/B21 50x30mm"].is_rotated)
                self.assertTrue(stored["My own label"].is_rotated)
                # Somebody has added a border to this one.
                changed = stored["Phomemo M-Series (40x30mm)"]
                self.assertEqual((changed.is_rotated, changed.border), (False, "box"))


class PlanWarningTests(unittest.TestCase):
    def _document(
        self, width_mm: float, height_mm: float, **changes: Any
    ) -> dict[str, Any]:
        document = {
            "width": _pixels(width_mm, 203),
            "height": _pixels(height_mm, 203),
            "dpi": 203,
            "isRotated": False,
            "splitMode": False,
        }
        return {**document, **changes}

    def test_a_label_that_does_not_fit_is_explained(self) -> None:
        d110, m200 = _model("D110"), _model("M200")
        fits = self._document(40, 12, isRotated=True)
        self.assertEqual(_fit_warnings(fits, d110, None), [])

        (shrunk,) = _fit_warnings(self._document(40, 12), d110, None)
        self.assertIn("40.0 mm across, and the printer prints 12.0 mm", shrunk)
        self.assertIn("30% of its size", shrunk)

        (margins,) = _fit_warnings(self._document(30, 15, isRotated=True), d110, None)
        self.assertIn("margins along both edges stay blank", margins)

        (strips,) = _fit_warnings(self._document(105, 148, splitMode=True), m200, None)
        self.assertIn("2 strips", strips)
        with self.assertRaisesRegex(ValueError, "cannot be printed in strips"):
            _fit_warnings(self._document(40, 12, splitMode=True), d110, None)

    def test_the_chosen_paper_sets_the_printed_width(self) -> None:
        wide = {"key": "wide", "paper_mode": "plain", "width_px": 1600}
        small = {"key": "small", "paper_mode": "tag", "width_px": 400}
        printer = {"width_px": 1600, "papers": [wide, small]}
        document = self._document(100, 50)
        self.assertEqual(_fit_warnings(document, printer, None), [])
        self.assertEqual(len(_fit_warnings(document, printer, "small")), 1)
        self.assertEqual(len(_fit_warnings(document, printer, None, "tag")), 1)

    def test_a_sheet_is_measured_both_ways(self) -> None:
        printer = _model("APA49_123")
        sheet = "luck_a4_folder_a5"
        paper = next(paper for paper in printer["papers"] if paper["key"] == sheet)
        design = {
            "width": paper["width_px"],
            "height": paper["height_px"],
            "dpi": printer["dpi"],
            "isRotated": False,
            "splitMode": False,
        }
        self.assertEqual(_fit_warnings(design, printer, sheet), [])
        longer = {**design, "height": 2 * paper["height_px"]}
        (shrunk,) = _fit_warnings(longer, printer, sheet)
        self.assertIn("this paper takes", shrunk)
        self.assertIn("50% of its size", shrunk)
        with self.assertRaisesRegex(ValueError, "cannot be printed in strips"):
            wider = {**design, "width": 4000, "splitMode": True}
            _fit_warnings(wider, printer, sheet)

    def test_a_paper_that_turns_the_label_is_counted(self) -> None:
        printer = _model("S001")
        roll = "yk_snap_catalog_plain_15"
        document = {
            "width": 280,
            "height": printer["width_px"],
            "dpi": 203,
            "isRotated": False,
            "splitMode": False,
        }
        self.assertEqual(_fit_warnings(document, printer, roll), [])
        (shrunk,) = _fit_warnings({**document, "isRotated": True}, printer, roll)
        self.assertIn("will shrink", shrunk)

    def test_a_design_for_another_resolution_is_refused(self) -> None:
        document = self._document(40, 30)
        _require_printer_resolution(document, {"dpi": 203})
        _require_printer_resolution(document, {"dpi": 200})
        with self.assertRaisesRegex(ValueError, "68% of its size.*dpi=300"):
            _require_printer_resolution(document, {"dpi": 300})


if __name__ == "__main__":
    unittest.main()
