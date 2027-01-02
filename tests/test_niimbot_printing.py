"""Niimbot prints, run against a simulated printer behind the Bluetooth connection."""

from __future__ import annotations

import asyncio
import unittest
from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

from bleak import BleakClient
from PIL import Image

from catlabel.printing.errors import PrinterNotReadyError
from catlabel.protocol.status import PrinterStatusCode
from catlabel.vendors.niimbot import client as client_module
from catlabel.vendors.niimbot.client import (
    NiimbotClient,
    NiimbotPacket,
    NiimbotPrintError,
    RequestCodeEnum,
)
from catlabel.vendors.niimbot.recipes import KNOWN_MODELS, RECIPES

_ACCEPTED = {
    RequestCodeEnum.SET_LABEL_TYPE: 0x33,
    RequestCodeEnum.SET_LABEL_DENSITY: 0x31,
    RequestCodeEnum.START_PRINT: 0x02,
    RequestCodeEnum.END_PRINT: 0xF4,
    RequestCodeEnum.START_PAGE_PRINT: 0x04,
    RequestCodeEnum.END_PAGE_PRINT: 0xE4,
    RequestCodeEnum.ALLOW_PRINT_CLEAR: 0x30,
    RequestCodeEnum.SET_DIMENSION: 0x14,
    RequestCodeEnum.SET_QUANTITY: 0x16,
}
_ROWS = {0x83, 0x84, 0x85}
_BUSY = (0x00,)
_NO_REPLY = NiimbotPacket(0xFF, b"no reply")
_UNSUPPORTED = NiimbotPacket(0x00, b"\x01")
_DONE = bytes.fromhex("0001 64 64")


def _fault(code: int) -> NiimbotPacket:
    return NiimbotPacket(0xDB, bytes((code,)))


def _status_data(major: int, minor: int) -> bytes:
    return bytes(11) + bytes((major, minor))


class _Printer:
    """Accepts every command. ``replies`` holds other answers, used in turn."""

    def __init__(
        self,
        *,
        connect: bytes | None = b"\x01",
        status_data: bytes | None = None,
        model_id: int | None = None,
        largest_write: int = 20,
    ) -> None:
        self.connect = connect
        self.status_data = status_data
        self.model_id = model_id
        self.replies: dict[int, list[NiimbotPacket]] = {}
        self.on_row: Callable[[int], None] = lambda _number: None
        self.sends_page_events = True
        self.writes: list[bytes] = []
        self.received: list[NiimbotPacket] = []
        self.is_connected = True
        self.services = [
            SimpleNamespace(
                characteristics=[
                    SimpleNamespace(
                        uuid="write",
                        properties=["write-without-response"],
                        max_write_without_response_size=largest_write,
                    )
                ]
            )
        ]
        self.notify: Callable[[Any, bytearray], None] = lambda *_: None
        self._buffer = b""

    async def write_gatt_char(
        self, _uuid: str, data: bytes, *, response: bool = False
    ) -> None:
        self.writes.append(bytes(data))
        self._buffer += bytes(data)
        while len(self._buffer) > 4:
            start = self._buffer.index(b"\x55\x55")
            end = start + self._buffer[start + 3] + 7
            if len(self._buffer) < end:
                return
            packet = NiimbotPacket.from_bytes(self._buffer[start:end])
            self._buffer = self._buffer[end:]
            assert packet is not None
            self.received.append(packet)
            if packet.type in _ROWS:
                self.on_row(len(self.rows))
            else:
                self._answer(packet)

    def send(self, packet: NiimbotPacket) -> None:
        self.notify(None, bytearray(packet.to_bytes()))

    def _answer(self, request: NiimbotPacket) -> None:
        if request.type == RequestCodeEnum.END_PAGE_PRINT and self.sends_page_events:
            self.send(NiimbotPacket(0xE0, b"\x00\x01"))
        waiting = self.replies.get(request.type)
        reply = waiting.pop(0) if waiting else self._usual_answer(request)
        if reply is not None and reply is not _NO_REPLY:
            self.send(reply)

    def _usual_answer(self, request: NiimbotPacket) -> NiimbotPacket | None:
        facts = {
            RequestCodeEnum.CONNECT: (0xC2, self.connect),
            RequestCodeEnum.GET_STATUS_DATA: (0xB5, self.status_data),
            RequestCodeEnum.GET_INFO: (
                0x48,
                None if self.model_id is None else self.model_id.to_bytes(2, "big"),
            ),
            RequestCodeEnum.GET_PRINT_STATUS: (0xB3, _DONE),
        }
        code = RequestCodeEnum(request.type)
        if code in facts:
            reply_code, data = facts[code]
            return None if data is None else NiimbotPacket(reply_code, data)
        return NiimbotPacket(_ACCEPTED[code], b"\x01")

    def refuse(self, code: RequestCodeEnum, *data: int) -> None:
        """Answer the next requests of this kind with these values instead of 01."""
        self.replies[code] = [
            NiimbotPacket(_ACCEPTED[code], bytes((value,))) for value in data
        ]

    @property
    def rows(self) -> list[NiimbotPacket]:
        return [packet for packet in self.received if packet.type in _ROWS]

    @property
    def commands(self) -> list[tuple[int, str]]:
        """Everything but the questions before the print and the rows in it."""
        asked = {
            RequestCodeEnum.CONNECT,
            RequestCodeEnum.GET_INFO,
            RequestCodeEnum.GET_STATUS_DATA,
        }
        return [
            (packet.type, packet.data.hex())
            for packet in self.received
            if packet.type not in asked | _ROWS
        ]

    def count(self, code: RequestCodeEnum) -> int:
        return sum(packet.type == code for packet in self.received)


class _QuickClient(NiimbotClient):
    """Does not wait long for a simulated printer that stays silent."""

    async def send_command(
        self, req_code: int, data: bytes = b"", timeout: float = 5.0
    ) -> NiimbotPacket | None:
        return await super().send_command(req_code, data, timeout=timeout / 50)


def _client(printer: _Printer, variant: str = "d11_v1", **facts: Any) -> NiimbotClient:
    hardware = {
        "width_px": 96,
        "dpi": 203,
        "default_energy": 2,
        "max_density": 3,
        "protocol_variant": variant,
        **facts,
    }
    client = _QuickClient(SimpleNamespace(address="test"), hardware, None, None)
    client.client = cast(BleakClient, printer)
    client.write_uuid = "write"
    client._selected = client._write_characteristic()
    client._ble_profile = replace(client._ble_profile, standard_write_delay_ms=0)
    client._completion_timeout = 0.05
    client._completion_poll_interval = 0.001
    printer.notify = client._on_notify
    return client


def _label(height: int = 2, shade: str = "black") -> Image.Image:
    return Image.new("RGB", (96, height), shade)


class NiimbotRecipeTests(unittest.IsolatedAsyncioTestCase):
    async def test_each_recipe_sends_its_own_sequence(self) -> None:
        before = [(0x21, "02"), (0x23, "01")]
        clear, page = (0x20, "01"), (0x03, "01")
        end_page, status, end = (0xE3, "01"), (0xA3, "01"), (0xF3, "01")
        sequences = {
            "d11_v1": [
                *(end, clear, *before, (0x01, "01"), clear, page),
                *((0x13, "0002"), (0x15, "0001"), end_page, end),
            ],
            "d110": [
                *(end, clear, *before, (0x01, "01"), clear, page),
                *((0x13, "00020060"), (0x15, "0001"), end_page, status, end),
            ],
            "b21_v1": [
                *(end, *before, (0x01, "01"), page),
                *((0x13, "00020060"), end_page, end),
            ],
            "b1": [
                *(end, *before, (0x01, "00010000000000"), page),
                *((0x13, "000200600001"), end_page, status, end),
            ],
            "d110m_v4": [
                *(end, *before, (0x01, "000100000000000100"), status),
                *((0x13, "00020060000100000000000000"), end_page, status, end),
            ],
        }
        self.assertEqual(sequences.keys(), RECIPES.keys())
        for variant, sequence in sequences.items():
            with self.subTest(variant=variant):
                printer = _Printer()
                await _client(printer, variant).print_images([_label()])
                self.assertEqual(printer.commands, sequence)
                # Both rows are alike, so one frame holds them. It counts the black
                # dots of a row in one sum, or by thirds of the print head.
                counts = "006000" if variant == "b21_v1" else "202020"
                (row,) = printer.rows
                self.assertEqual(row.data.hex(), f"0000{counts}02{'ff' * 12}")

    async def test_the_printer_decides_what_its_name_leaves_open(self) -> None:
        cases: tuple[tuple[str, dict[str, Any], str], ...] = (
            # A D11 settles its protocol by version, and the oldest one is the default.
            ("d11_auto", {"connect": b"\x01"}, "d11_v1"),
            ("d11_auto", {"connect": b"\x02"}, "d110"),
            ("d11_auto", {"connect": None}, "d11_v1"),
            ("d11_auto", {"connect": b"\x00"}, "d11_v1"),
            (
                "d11_auto",
                {"connect": b"\x03", "status_data": _status_data(2, 4)},
                "d11_v1",
            ),
            (
                "d11_auto",
                {"connect": b"\x03", "status_data": _status_data(1, 0)},
                "d110",
            ),
            ("d11_auto", {"connect": b"\x03", "status_data": bytes(12)}, "d110"),
            ("d11_auto", {"connect": b"\x03"}, "d110"),
            # A model number says more than the Bluetooth name.
            ("d11_auto", {"model_id": 2304}, "d110"),
            ("d110", {"model_id": 512, "connect": b"\x01"}, "d11_v1"),
            ("b21_v1", {"model_id": 771}, "b1"),
            ("b21_v1", {"model_id": 777}, "d110"),
            ("b1", {"model_id": 0x1234}, "b1"),
            ("d110m_auto", {"model_id": 2320, "connect": b"\x02"}, "b1"),
            (
                "d110m_auto",
                {"connect": b"\x03", "status_data": _status_data(3, 0)},
                "d110m_v4",
            ),
        )
        for variant, facts, expected in cases:
            with self.subTest(variant=variant, **facts):
                client = _client(_Printer(**facts), variant)
                await client.print_images([_label()])
                self.assertEqual(client._resolved_protocol_variant, expected)

    async def test_a_chosen_model_overrides_what_the_printer_says(self) -> None:
        for model, variant, says, expected in (
            ("D11_V1", "d11_v1", 2304, "d11_v1"),
            ("B1", "b1", 768, "b1"),
            # Both of these are names of the chosen model, so the printer may decide.
            ("D110", "d110", 512, "d11_v1"),
            ("B21", "b21_v1", 771, "b1"),
        ):
            with self.subTest(model=model, says=says):
                client = _client(
                    _Printer(model_id=says, connect=b"\x01"),
                    variant,
                    model_id=model,
                    detection_status="chosen",
                )
                await client.print_images([_label()])
                self.assertEqual(client._resolved_protocol_variant, expected)

    async def test_an_unknown_question_does_not_stop_the_print(self) -> None:
        for question in (
            RequestCodeEnum.CONNECT,
            RequestCodeEnum.GET_INFO,
            RequestCodeEnum.GET_STATUS_DATA,
        ):
            with self.subTest(question=question.name):
                printer = _Printer(connect=b"\x03", model_id=2304)
                printer.replies[question] = [_UNSUPPORTED]
                await _client(printer, "d110").print_images([_label()])
                self.assertEqual(len(printer.rows), 1)

    async def test_a_printer_of_another_resolution_is_refused(self) -> None:
        printer = _Printer(model_id=528)
        with self.assertRaisesRegex(NiimbotPrintError, "D11_H .* 300") as raised:
            await _client(printer, "d11_auto").print_images([_label()])
        self.assertFalse(raised.exception.delivery_uncertain)
        self.assertEqual(printer.count(RequestCodeEnum.START_PRINT), 0)

        printer = _Printer(model_id=528)
        await _client(printer, "d110m_v4", dpi=300).print_images([_label()])
        self.assertEqual(len(printer.rows), 1)

    async def test_an_unknown_recipe_is_refused(self) -> None:
        with self.assertRaisesRegex(NiimbotPrintError, "d11_maybe") as raised:
            await _client(_Printer(), "d11_maybe").print_images([_label()])
        self.assertFalse(raised.exception.delivery_uncertain)

    def test_every_known_model_has_a_recipe(self) -> None:
        for model in KNOWN_MODELS.values():
            self.assertIn(model.variant, client_module.VARIANTS)


class NiimbotPrintTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        quiet = patch.object(client_module, "logger")
        quiet.start()
        self.addCleanup(quiet.stop)

    async def _fail(
        self, client: NiimbotClient, labels: int = 1
    ) -> NiimbotPrintError | PrinterNotReadyError:
        """Print, and return the error after checking what every failure must do."""
        with self.assertRaises((NiimbotPrintError, PrinterNotReadyError)) as raised:
            await client.print_images([_label() for _ in range(labels)])
        printer = cast(_Printer, client.client)
        self.assertEqual(printer.commands[-1], (RequestCodeEnum.END_PRINT, "01"))
        self.assertFalse(client._print_active)
        self.assertIsNone(client._completion_waiter)
        error = raised.exception
        assert isinstance(error, (NiimbotPrintError, PrinterNotReadyError))
        return error

    async def test_a_refused_setup_command_stops_before_the_label(self) -> None:
        stages = {
            RequestCodeEnum.SET_LABEL_DENSITY: "set_label_density",
            RequestCodeEnum.SET_LABEL_TYPE: "set_label_type",
            RequestCodeEnum.START_PRINT: "start_print",
            RequestCodeEnum.START_PAGE_PRINT: "start_page_print",
            RequestCodeEnum.SET_DIMENSION: "set_dimension",
            RequestCodeEnum.SET_QUANTITY: "set_quantity",
        }
        for code, stage in stages.items():
            bad_replies = [
                _NO_REPLY,
                _UNSUPPORTED,
                *(
                    NiimbotPacket(_ACCEPTED[code], data)
                    for data in (b"", b"\x00", b"\x02", b"\x01\x00")
                ),
            ]
            for reply in bad_replies:
                with self.subTest(stage=stage, reply=reply.data):
                    printer = _Printer()
                    printer.replies[code] = [reply]
                    error = await self._fail(_client(printer))
                    assert isinstance(error, NiimbotPrintError)
                    self.assertEqual(error.stage, stage)
                    self.assertFalse(error.delivery_uncertain)
                    self.assertEqual(printer.rows, [])

    async def test_a_printer_may_ignore_or_not_know_the_reset(self) -> None:
        for code in (RequestCodeEnum.END_PRINT, RequestCodeEnum.ALLOW_PRINT_CLEAR):
            refusal = NiimbotPacket(_ACCEPTED[code], b"\x00")
            for reply in (_NO_REPLY, _UNSUPPORTED, refusal):
                with self.subTest(code=code.name, reply=reply.type):
                    printer = _Printer()
                    printer.replies[code] = [reply]
                    await _client(printer).print_images([_label()])
                    self.assertEqual(len(printer.rows), 1)

    async def test_a_fault_reported_to_a_question_is_named(self) -> None:
        for code in (RequestCodeEnum.CONNECT, RequestCodeEnum.GET_INFO):
            with self.subTest(code=code.name):
                printer = _Printer()
                printer.replies[code] = [NiimbotPacket(0xDB, b"\x02")]
                with self.assertRaises(PrinterNotReadyError) as raised:
                    await _client(printer).print_images([_label()])
                self.assertEqual(
                    raised.exception.reasons, (PrinterStatusCode.PAPER_OUT,)
                )
                self.assertEqual(printer.rows, [])
                # Firmware that does not know the question may answer with any error.
                printer = _Printer()
                printer.replies[code] = [NiimbotPacket(0xDB, b"\x7f")]
                await _client(printer).print_images([_label()])
                self.assertEqual(len(printer.rows), 1)

    async def test_a_batch_waits_while_the_printer_is_still_printing(self) -> None:
        printer = _Printer()
        printer.refuse(RequestCodeEnum.END_PAGE_PRINT, 0, 1, 0)
        # The first reset, then two refusals for the first label.
        printer.refuse(RequestCodeEnum.END_PRINT, 1, 0, 0)
        await _client(printer).print_images([_label(), _label()])
        self.assertEqual(len(printer.rows), 2)
        self.assertEqual(printer.count(RequestCodeEnum.END_PAGE_PRINT), 4)
        # A reset and an end for each label and the two refusals. Nothing follows.
        self.assertEqual(printer.count(RequestCodeEnum.END_PRINT), 6)

    async def test_a_printer_that_stays_busy_stops_the_batch(self) -> None:
        printer = _Printer()
        printer.refuse(RequestCodeEnum.END_PRINT, 1, *[0] * 1000)
        with patch.object(client_module, "_END_PRINT_SECONDS", 0.05):
            error = await self._fail(_client(printer), labels=2)
        self.assertIn("still busy", str(error))
        self.assertTrue(error.delivery_uncertain)
        self.assertEqual(len(printer.rows), 1)

    async def test_a_long_label_gets_the_time_it_needs(self) -> None:
        for variant in ("d11_v1", "d110"):
            with self.subTest(variant=variant):
                printer = _Printer()
                printer.sends_page_events = False
                waiting = NiimbotPacket(0xB3, bytes(4))
                printer.replies[RequestCodeEnum.GET_PRINT_STATUS] = [waiting] * 10_000
                client = _client(printer, variant)
                client._completion_timeout = 0

                def finish(
                    printer: _Printer = printer,
                ) -> None:
                    printer.replies.clear()
                    printer.send(NiimbotPacket(0xE0, b"\x00\x01"))

                asyncio.get_running_loop().call_later(0.3, finish)
                # 80 alike rows travel in one frame, and may take a second to print.
                await client.print_images([_label(height=80)])
                self.assertEqual(len(printer.rows), 1)

    async def test_a_label_without_confirmation_is_not_repeated(self) -> None:
        for variant in ("d11_v1", "d110"):
            with self.subTest(variant=variant):
                printer = _Printer()
                printer.sends_page_events = False
                waiting = NiimbotPacket(0xB3, bytes(4))
                printer.replies[RequestCodeEnum.GET_PRINT_STATUS] = [waiting] * 10_000
                error = await self._fail(_client(printer, variant), labels=2)
                assert isinstance(error, NiimbotPrintError)
                self.assertEqual(error.stage, "completion")
                self.assertTrue(error.delivery_uncertain)
                self.assertEqual(len(printer.rows), 1)

    async def test_an_unclear_end_of_the_page_stops_the_batch(self) -> None:
        for reply in (_NO_REPLY, NiimbotPacket(0xE4, b"\x02")):
            with self.subTest(reply=reply.data):
                printer = _Printer()
                printer.replies[RequestCodeEnum.END_PAGE_PRINT] = [reply]
                error = await self._fail(_client(printer), labels=2)
                assert isinstance(error, NiimbotPrintError)
                self.assertEqual(error.stage, "end_page")
                self.assertTrue(error.delivery_uncertain)
                self.assertEqual(len(printer.rows), 1)

    async def test_a_fault_names_its_cause_and_ends_the_print(self) -> None:
        for code, reason in (
            (1, PrinterStatusCode.COVER_OPEN),
            (2, PrinterStatusCode.PAPER_OUT),
            (3, PrinterStatusCode.LOW_BATTERY),
            (7, PrinterStatusCode.OVERHEATED),
            (13, PrinterStatusCode.RIBBON),
            (6, PrinterStatusCode.PRINTER_ERROR),
        ):
            with self.subTest(code=code):
                printer = _Printer()

                def report(
                    number: int, printer: _Printer = printer, code: int = code
                ) -> None:
                    if number == 1:
                        printer.send(_fault(code))

                printer.on_row = report
                client = _client(printer)
                with self.assertRaises(PrinterNotReadyError) as raised:
                    label = _label(height=4, shade="white")
                    label.paste("black", (0, 2, 96, 4))  # Two frames.
                    await client.print_images([label, _label()])
                self.assertEqual(raised.exception.reasons, (reason,))
                self.assertTrue(raised.exception.delivery_uncertain)
                self.assertEqual(len(printer.rows), 1)
                # The printer hears that the print is over.
                self.assertEqual(printer.commands[-1], (0xF3, "01"))

    async def test_a_fault_before_the_first_label_is_certain(self) -> None:
        for code in (RequestCodeEnum.END_PRINT, RequestCodeEnum.START_PRINT):
            with self.subTest(code=code.name):
                printer = _Printer()
                printer.replies[code] = [_fault(1)]
                error = await self._fail(_client(printer))
                assert isinstance(error, PrinterNotReadyError)
                self.assertEqual(error.reasons, (PrinterStatusCode.COVER_OPEN,))
                self.assertFalse(error.delivery_uncertain)

        printer = _Printer()
        accepted = NiimbotPacket(0x02, b"\x01")
        printer.replies[RequestCodeEnum.START_PRINT] = [accepted, _fault(1)]
        error = await self._fail(_client(printer), labels=2)
        self.assertTrue(error.delivery_uncertain, "the first label was sent")

    async def test_the_status_reply_reports_faults_too(self) -> None:
        printer = _Printer()
        printer.replies[RequestCodeEnum.GET_PRINT_STATUS] = [
            NiimbotPacket(0xB3, bytes.fromhex("0000 00 00 0000 02 000000"))
        ]
        error = await self._fail(_client(printer, "d110"))
        assert isinstance(error, PrinterNotReadyError)
        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))

        printer = _Printer()
        printer.replies[RequestCodeEnum.GET_PRINT_STATUS] = [
            NiimbotPacket(0xB3, bytes.fromhex("0001 64 64 0000 02 00"))
        ]
        await _client(printer, "d110").print_images([_label()])

    async def test_an_old_fault_does_not_stop_the_next_print(self) -> None:
        printer = _Printer()
        client = _client(printer)
        printer.send(_fault(6))
        await client.print_images([_label()])
        self.assertEqual(len(printer.rows), 1)

    async def test_a_failed_write_is_reported_and_not_repeated(self) -> None:
        printer = _Printer()

        def lose_connection(_number: int) -> None:
            printer.is_connected = False
            raise OSError("write failed")

        printer.on_row = lose_connection
        with self.assertRaisesRegex(NiimbotPrintError, "write failed") as raised:
            await _client(printer).print_images([_label(), _label()])
        self.assertEqual(raised.exception.stage, "raster_write")
        self.assertTrue(raised.exception.delivery_uncertain)
        self.assertEqual(len(printer.rows), 1)

    async def test_a_cancelled_print_is_ended(self) -> None:
        printer = _Printer()
        client = _client(printer)
        printer.replies[RequestCodeEnum.END_PAGE_PRINT] = [_NO_REPLY]
        job = asyncio.create_task(client.print_images([_label()]))
        while not printer.count(RequestCodeEnum.END_PAGE_PRINT):
            await asyncio.sleep(0.001)
        job.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await job
        self.assertEqual(printer.commands[-1], (0xF3, "01"))
        self.assertFalse(client._print_active)

    async def test_a_label_that_cannot_be_encoded_never_starts(self) -> None:
        printer = _Printer()
        label = _label()
        with (
            patch.object(
                client_module, "encode_d_rows", side_effect=ValueError("bad raster")
            ),
            self.assertRaisesRegex(NiimbotPrintError, "bad raster") as raised,
        ):
            await _client(printer).print_images([label])
        self.assertEqual(raised.exception.stage, "raster_prepare")
        self.assertFalse(raised.exception.delivery_uncertain)
        self.assertEqual(printer.count(RequestCodeEnum.START_PRINT), 0)
        self.assertEqual(label.getpixel((0, 0)), (0, 0, 0), "the caller keeps it")

    async def test_a_frame_travels_in_one_write_where_the_connection_allows(
        self,
    ) -> None:
        for largest_write, row_writes in ((20, 2), (182, 1)):
            with self.subTest(largest_write=largest_write):
                printer = _Printer(largest_write=largest_write)
                await _client(printer).print_images([_label()])
                row = next(
                    index
                    for index, data in enumerate(printer.writes)
                    if data[2] == 0x85
                )
                sent = printer.writes[row : row + row_writes]
                self.assertEqual(b"".join(sent), printer.rows[0].to_bytes())


if __name__ == "__main__":
    unittest.main()
