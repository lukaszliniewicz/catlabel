"""The XEasyLabel HP6-C: its frames, its two papers and how it reports faults."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from catlabel.printing import build_raster_job
from catlabel.printing.runtime.base import RuntimeController
from catlabel.printing.runtime.factory import runtime_controller_for_device
from catlabel.protocol import ProtocolJob
from catlabel.protocol.families.yk_common import YkFrame, iter_yk_frames, pack_yk_frame
from catlabel.protocol.status import PrinterStatusCode
from catlabel.protocol.types import PaperMode
from catlabel.raster import PixelFormat, RasterBuffer, RasterSet
from catlabel.vendors import VendorRegistry
from catlabel.vendors.generic.models import PrinterModelRegistry
from tests.test_printer_faults import FaultTestCase, Printer

MODEL = "xeasylabel_hp6_c"
# The printer is ready when its cutter is, which the lowest bit says.
READY, PRINTING, PAPER_OUT, COVER_OPEN = 0x0001, 0x0009, 0x0801, 0x0101


def label(height: int, paper_mode: str, page: int = 1, pages: int = 1) -> ProtocolJob:
    """Print a label with a black first row and a black last row."""
    model = PrinterModelRegistry.load().get(MODEL)
    assert model is not None
    rows = [[int(row in (0, height - 1))] * 88 for row in range(height)]
    raster = RasterBuffer(
        pixels=[dot for row in rows for dot in row],
        width=88,
        pixel_format=PixelFormat.BW1,
    )
    return build_raster_job(
        model=model,
        raster_set=RasterSet.from_single(raster),
        image_pipeline=model.image_pipeline,
        is_text=False,
        speed=25,
        energy=0,
        density=7,
        blackening=3,
        feed_padding=None,
        paper_mode=PaperMode(paper_mode),
        left_padding_pixels=5,
        page_index=page,
        page_count=pages,
    )


def frames(job: ProtocolJob) -> list[YkFrame]:
    return [frame for step in job.steps for frame in iter_yk_frames(step.data)]


def commands(job: ProtocolJob) -> list[tuple[int, str]]:
    """Return every command but the picture, with its payload."""
    return [(f.command, f.payload.hex()) for f in frames(job) if f.command != 0]


def picture(job: ProtocolJob) -> bytes:
    return b"".join(frame.payload for frame in frames(job) if frame.command == 0)


def status(bits: int, command: int = 0x80) -> bytes:
    payload = b"\x34\x12" + bits.to_bytes(2, "little") + bytes((7, 6, 25, 72))
    return pack_yk_frame(command, payload)


class HP6CFrameTests(unittest.TestCase):
    def test_the_printer_is_known_by_its_name_and_offers_two_papers(self) -> None:
        hardware = VendorRegistry.identify_device("HP6-C", None, "00:11:22:33:44:55")
        self.assertEqual(hardware["model_id"], MODEL)
        self.assertEqual((hardware["width_px"], hardware["dpi"]), (88, 203))
        self.assertEqual(
            [mode["value"] for mode in hardware["supported_paper_modes"]],
            ["plain", "tag"],
        )

    def test_a_roll_is_set_up_for_every_label_and_cut_after_the_last(self) -> None:
        setup = [(0x0A, "19"), (0x09, "07")]
        first, last = label(30, "plain", 1, 2), label(30, "plain", 2, 2)
        self.assertEqual(commands(first), [*setup, (0x03, "122000"), (0x02, "5000")])
        self.assertEqual(commands(last), [*setup, (0x03, "112000"), (0x02, "0800")])
        self.assertEqual([frame.sequence for frame in frames(first)], [*range(1, 7)])
        # 24 rows in a frame. Five dots stay blank on the left and three on the right.
        black = bytes.fromhex("07fffffffffffffffffffff8")
        self.assertEqual(picture(first), black + bytes(12 * 28) + black)

    def test_a_gap_label_leaves_out_the_rows_that_have_passed_the_head(self) -> None:
        job = label(320, "tag")
        self.assertEqual(
            commands(job),
            [(0x0A, "19"), (0x09, "07"), (0x03, "022003"), (0x03, "012003")],
        )
        # 4 rows and 1.5% of 320.
        self.assertEqual(len(picture(job)), (320 - 8) * 12)
        self.assertEqual(picture(job)[:12], bytes(12))
        self.assertNotEqual(picture(job)[-12:], bytes(12))
        self.assertEqual(commands(label(320, "tag", 1, 2))[-1], (0x03, "002003"))
        self.assertEqual(len(picture(label(1, "tag"))), 12)


class HP6CSessionTests(FaultTestCase):
    job = label(600, "plain")

    async def ready(self) -> tuple[RuntimeController, Printer]:
        device = SimpleNamespace(protocol_variant=MODEL)
        controller = runtime_controller_for_device(
            device, protocol_family="yk_astra_p1"
        )
        return await self.connect("yk_astra_p1", controller)

    async def test_frames_are_numbered_through_all_jobs(self) -> None:
        controller, printer = await self.ready()
        for _ in range(3):
            printer.received = 0
            printer.act = lambda: printer.say(status(PRINTING) + status(READY, 0x81))
            await self.send(controller, printer, self.job)
        sent = list(iter_yk_frames(b"".join(printer.writes)))
        self.assertEqual(
            [frame.sequence for frame in sent],
            [number % 64 for number in range(1, len(sent) + 1)],
        )
        self.assertGreater(len(sent), 64)

    async def test_a_fault_stops_the_job_and_names_the_reason(self) -> None:
        controller, printer = await self.ready()
        printer.act = lambda: printer.say(status(PAPER_OUT) + status(READY))

        error = await self.fails(controller, printer, self.job)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))
        self.assertTrue(error.delivery_uncertain)
        self.assertLess(printer.received, 3000)

        printer.received = 0
        printer.act = lambda: printer.say(status(READY, 0x81))
        await self.send(controller, printer, self.job)
        self.assertGreater(printer.received, 7000)

    async def test_an_open_cover_is_noticed_before_anything_is_sent(self) -> None:
        controller, printer = await self.ready()
        printer.say(status(COVER_OPEN))

        error = await self.fails(controller, printer, self.job)

        self.assertEqual(error.reasons, (PrinterStatusCode.COVER_OPEN,))
        self.assertFalse(error.delivery_uncertain)
        self.assertEqual(printer.writes, [])

    async def test_a_cutter_out_of_its_place_is_named(self) -> None:
        controller, printer = await self.ready()
        printer.say(status(0))
        error = await self.fails(controller, printer, self.job)
        self.assertEqual(error.reasons, (PrinterStatusCode.CUTTER,))
        self.assertIn("cutter", error.message)


if __name__ == "__main__":
    unittest.main()
