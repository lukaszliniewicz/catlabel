"""Printers that pause, run out of paper or keep printing, on the real BLE session."""

from __future__ import annotations

import asyncio
import unittest
from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from catlabel import reporting
from catlabel.devices import get_ble_transport_profile
from catlabel.printing.errors import PrinterNotReadyError
from catlabel.printing.runtime.base import PreparedRuntimeContext, RuntimeController
from catlabel.printing.runtime.factory import runtime_controller_for_device
from catlabel.printing.runtime.funny_lx import FunnyLxRuntimeController
from catlabel.printing.runtime.v5c import _PHASE_LABELS
from catlabel.printing.runtime.v5g import V5GRuntimeController
from catlabel.printing.runtime.v5x import V5XRuntimeController
from catlabel.printing.send import send_prepared_job
from catlabel.protocol import (
    ProtocolFamily,
    ProtocolJob,
    ProtocolStep,
    ProtocolStepOperation,
)
from catlabel.protocol.families.v5c import V5C_NOTIFY_PAUSE
from catlabel.protocol.families.v5g import (
    V5G_CONNECT_QUERY_PACKET,
    V5G_TEMPERATURE_QUERY_PACKET,
)
from catlabel.protocol.families.v5x import (
    V5X_FINALIZE_PACKET,
    V5X_NOTIFY_PAUSE_PACKETS,
    V5X_NOTIFY_RESUME_PACKETS,
)
from catlabel.protocol.packet import make_packet
from catlabel.protocol.status import PrinterStatusCode
from catlabel.protocol.steps import ProtocolReplyMatcher, ProtocolWriteChannel
from catlabel.transport.bluetooth import DeviceInfo, SppBackend
from catlabel.transport.bluetooth.adapters.bleak_adapter_endpoint_resolver import (
    _BleWriteEndpointResolver,
)
from catlabel.transport.bluetooth.adapters.bleak_adapter_transport import (
    _BleakTransportSession,
)
from catlabel.transport.bluetooth.types import DeviceTransport
from catlabel.vendors.generic.client import _GenericBackendConnection
from tests.fake_bleak import ADDRESS, FakePrinter

V5X = ProtocolFamily.V5X
V5G = ProtocolFamily.V5G
PAUSE = next(iter(V5X_NOTIFY_PAUSE_PACKETS))
RESUME = next(iter(V5X_NOTIFY_RESUME_PACKETS))
RASTER = bytes(4800)
CONTROL = ProtocolWriteChannel.CONTROL
V5X_JOB = ProtocolJob(
    steps=(
        ProtocolStep.send(
            "density", make_packet(0xA2, b"\x5d", V5X), write_channel=CONTROL
        ),
        ProtocolStep.send(
            "start",
            bytes.fromhex("2221A9000400640030000000"),
            write_channel=CONTROL,
        ),
        ProtocolStep.send("raster", RASTER, write_channel=ProtocolWriteChannel.BULK),
        ProtocolStep.send("finalize", V5X_FINALIZE_PACKET, write_channel=CONTROL),
    ),
    wait_for_completion=True,
)


def v5x_status(task: int, code: int = 0) -> bytes:
    fault = bytes([1, code]) if code else bytes(2)
    return make_packet(0xA1, bytes([task, 0, 0, 90, 25, 0]) + fault, V5X)


def characteristic(name: str) -> SimpleNamespace:
    return SimpleNamespace(
        uuid=name,
        properties=["write-without-response"],
        max_write_without_response_size=244,
    )


class Printer:
    """A BLE client that answers as a printer would and can act while it prints."""

    def __init__(self, session: _BleakTransportSession) -> None:
        self.session = session
        self.received = 0
        self.writes: list[bytes] = []
        self.act: Callable[[], object] | None = None
        self.act_after = 500
        self.start_status = b"\x00"
        self.said_at_start = b""

    async def write_gatt_char(self, char, data, *, response: bool) -> None:
        _ = response
        self.writes.append(bytes(data))
        if data[:3] == b"\x22\x21\xa9":
            if self.said_at_start:
                self.say(self.said_at_start)
            self.say(make_packet(0xA9, self.start_status, V5X))
            return
        if char.uuid == "bulk" or data[:2] != b"\x22\x21":
            self.received += len(data)
        if self.act and self.received >= self.act_after:
            act, self.act = self.act, None
            act()

    def say(self, payload: bytes) -> None:
        self.session.handle_notification(payload)

    def fail_and_leave(self, fault: bytes) -> None:
        """Report a fault and drop the connection during the same write."""
        self.say(fault)
        raise ConnectionError("The connection was lost.")

    def say_later(self, seconds: float, payload: bytes) -> None:
        asyncio.get_running_loop().call_later(seconds, self.say, payload)


class FaultTestCase(unittest.IsolatedAsyncioTestCase):
    async def connect(
        self, family: str, controller: RuntimeController | None = None
    ) -> tuple[RuntimeController, Printer]:
        profile = replace(get_ble_transport_profile(family), standard_write_delay_ms=0)
        if profile.bulk_write:
            bulk = replace(profile.bulk_write, write_delay_ms=0)
            profile = replace(profile, bulk_write=bulk)
        session = _BleakTransportSession(
            profile,
            _BleWriteEndpointResolver(reporter=reporting.DUMMY_REPORTER),
            reporting.DUMMY_REPORTER,
        )
        session.bindings.write_char = characteristic("control")
        session.bindings.bulk_write_char = characteristic("bulk")
        session.bindings.write_selection_strategy = "preferred_uuid"
        session.notify_started = True
        printer = Printer(session)
        await session.initialize_connection(printer, mtu_size=244, timeout=1)
        controller = controller or runtime_controller_for_device(
            SimpleNamespace(), protocol_family=family
        )
        assert controller is not None
        with patch.object(
            V5XRuntimeController, "initialize_connection", new=AsyncMock()
        ):
            await session.attach_runtime_controller(
                controller, mtu_size=244, timeout=0.01
            )
        printer.received = 0
        printer.writes.clear()
        return controller, printer

    async def send(
        self, controller: RuntimeController, printer: Printer, job: ProtocolJob
    ) -> None:
        session = printer.session

        class Connection:
            """What the BLE adapter offers the printing layer."""

            async def attach_runtime_controller(self, controller, *, timeout) -> None:
                await session.attach_runtime_controller(
                    controller, mtu_size=244, timeout=timeout
                )

            async def send(self, job: ProtocolJob) -> None:
                await session.send(printer, job.payload, mtu_size=244, timeout=1.0)

            def __getattr__(self, name: str):
                return getattr(session, name)

        with patch.object(V5XRuntimeController, "_COMPLETION_GRACE_S", 0.0):
            await asyncio.wait_for(
                send_prepared_job(
                    SimpleNamespace(),
                    Connection(),
                    job,
                    runtime_context=PreparedRuntimeContext(
                        runtime_controller=controller
                    ),
                ),
                timeout=6,
            )

    async def fails(
        self, controller: RuntimeController, printer: Printer, job: ProtocolJob
    ) -> PrinterNotReadyError:
        with self.assertRaises(PrinterNotReadyError) as caught:
            await self.send(controller, printer, job)
        return caught.exception


class V5XFaultTests(FaultTestCase):
    async def test_a_pause_longer_than_a_command_does_not_stop_the_job(self) -> None:
        controller, printer = await self.connect("v5x")

        def pause() -> None:
            printer.say(PAUSE)
            printer.say_later(1.3, RESUME)
            printer.say_later(1.8, v5x_status(0))

        printer.act = pause
        await self.send(controller, printer, V5X_JOB)

        self.assertEqual(printer.received, len(RASTER))

    async def test_writes_are_as_large_as_the_link_allows(self) -> None:
        # Only a limit that the system does not know keeps five bytes free.
        for limit, largest in ((244, 244), (509, 480), (None, 239)):
            with self.subTest(limit=limit):
                controller, printer = await self.connect("v5x")
                bulk = printer.session.bindings.bulk_write_char
                bulk.max_write_without_response_size = limit
                printer.act_after = len(RASTER)
                printer.act = lambda printer=printer: printer.say_later(
                    0.05, v5x_status(0)
                )
                await self.send(controller, printer, V5X_JOB)
                self.assertEqual(max(map(len, printer.writes)), largest)

    async def test_a_fault_stops_the_job_and_names_the_reason(self) -> None:
        for code, reason in (
            (0x01, PrinterStatusCode.PAPER_OUT),
            (0x09, PrinterStatusCode.PAPER_OUT),
            (0x04, PrinterStatusCode.OVERHEATED),
            (0x08, PrinterStatusCode.LOW_BATTERY),
            (0x33, PrinterStatusCode.PRINTER_ERROR),
        ):
            with self.subTest(code=code):
                controller, printer = await self.connect("v5x")
                fault = v5x_status(1, code)
                printer.act = lambda printer=printer, fault=fault: printer.say(fault)

                error = await self.fails(controller, printer, V5X_JOB)

                self.assertEqual(error.reasons, (reason,))
                self.assertTrue(error.delivery_uncertain)
                self.assertLess(printer.received, len(RASTER))
                self.assertNotIn(V5X_FINALIZE_PACKET, printer.writes)

    async def test_a_paused_printer_that_runs_out_of_paper_does_not_hang(self) -> None:
        controller, printer = await self.connect("v5x")

        def pause_then_fail() -> None:
            printer.say(PAUSE)
            printer.say_later(0.1, v5x_status(1, 0x01))

        printer.act = pause_then_fail
        error = await self.fails(controller, printer, V5X_JOB)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))

    async def test_a_pause_after_a_fault_does_not_hold_the_job(self) -> None:
        controller, printer = await self.connect("v5x")
        fault = v5x_status(1, 0x01)
        printer.act = lambda: (printer.say(fault), printer.say(PAUSE))

        error = await self.fails(controller, printer, V5X_JOB)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))

    async def test_a_fault_is_named_even_if_the_connection_drops(self) -> None:
        controller, printer = await self.connect("v5x")
        printer.act = lambda: printer.fail_and_leave(v5x_status(1, 0x01))

        error = await self.fails(controller, printer, V5X_JOB)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))
        self.assertTrue(error.delivery_uncertain)

    async def test_a_refused_start_means_nothing_was_printed(self) -> None:
        controller, printer = await self.connect("v5x")
        printer.start_status = b"\x02"

        error = await self.fails(controller, printer, V5X_JOB)

        self.assertEqual(printer.received, 0)
        self.assertFalse(error.delivery_uncertain)

    async def test_a_refused_start_names_the_fault_behind_it(self) -> None:
        controller, printer = await self.connect("v5x")
        printer.start_status = b"\x02"
        printer.said_at_start = v5x_status(1, 0x01)

        error = await self.fails(controller, printer, V5X_JOB)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))
        self.assertEqual(printer.received, 0)
        self.assertFalse(error.delivery_uncertain)

    async def test_a_fault_while_the_label_is_coming_out_is_reported(self) -> None:
        controller, printer = await self.connect("v5x")
        printer.act_after = len(RASTER)
        printer.act = lambda: printer.say_later(0.1, v5x_status(1, 0x01))

        error = await self.fails(controller, printer, V5X_JOB)

        self.assertEqual(printer.received, len(RASTER))
        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))

    async def test_an_earlier_fault_does_not_block_the_next_job(self) -> None:
        controller, printer = await self.connect("v5x")
        printer.say(v5x_status(0, 0x01))
        printer.act_after = len(RASTER)
        printer.act = lambda: printer.say_later(0.1, v5x_status(0))

        await self.send(controller, printer, V5X_JOB)

        self.assertEqual(printer.received, len(RASTER))

    async def test_an_old_idle_status_does_not_end_the_wait(self) -> None:
        controller, printer = await self.connect("v5x")
        printer.say(v5x_status(0))
        loop = asyncio.get_running_loop()
        finished: list[float] = []

        def print_slowly() -> None:
            printer.say_later(0.2, v5x_status(1))
            printer.say_later(0.6, v5x_status(0))
            loop.call_later(0.6, lambda: finished.append(loop.time()))

        printer.act_after = len(RASTER)
        printer.act = print_slowly
        await self.send(controller, printer, V5X_JOB)

        self.assertTrue(finished, "the link was released while the label was printing")


class V5GFaultTests(FaultTestCase):
    job = ProtocolJob(payload=bytes(2000))

    @staticmethod
    def status(value: int) -> bytes:
        return make_packet(0xA3, bytes([value]), V5G)

    async def test_a_fault_stops_the_job_even_if_it_clears_at_once(self) -> None:
        controller, printer = await self.connect("v5g")
        printer.act = lambda: printer.say(self.status(0x01) + self.status(0x00))

        error = await self.fails(controller, printer, self.job)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))
        self.assertTrue(error.delivery_uncertain)
        self.assertLess(printer.received, 2000)

    async def test_the_first_fault_of_a_job_is_reported(self) -> None:
        controller, printer = await self.connect("v5g")
        printer.act = lambda: printer.say(self.status(0x01) + self.status(0x08))

        error = await self.fails(controller, printer, self.job)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))
        # The next job is stopped by what is wrong now.
        error = await self.fails(controller, printer, self.job)
        self.assertEqual(error.reasons, (PrinterStatusCode.LOW_BATTERY,))

    async def test_a_fault_that_has_passed_does_not_stop_the_next_job(self) -> None:
        controller, printer = await self.connect("v5g")
        printer.act = lambda: printer.say(self.status(0x01) + self.status(0x00))
        await self.fails(controller, printer, self.job)
        printer.received = 0

        await self.send(controller, printer, self.job)

        self.assertEqual(printer.received, 2000)

    async def test_a_fault_is_named_even_if_the_connection_drops(self) -> None:
        controller, printer = await self.connect("v5g")
        printer.act = lambda: printer.fail_and_leave(self.status(0x01))

        error = await self.fails(controller, printer, self.job)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))

    async def test_a_split_status_message_is_understood(self) -> None:
        controller, printer = await self.connect("v5g")
        message = self.status(0x04)
        printer.say(message[:5])
        printer.say(message[5:])

        error = await self.fails(controller, printer, self.job)

        self.assertEqual(error.reasons, (PrinterStatusCode.OVERHEATED,))

    async def test_a_fault_known_before_the_job_means_nothing_is_sent(self) -> None:
        controller, printer = await self.connect("v5g")
        printer.say(self.status(0x01))

        error = await self.fails(controller, printer, self.job)

        self.assertFalse(error.delivery_uncertain)
        self.assertEqual(printer.writes, [])

        printer.say(self.status(0x00))
        await self.send(controller, printer, self.job)
        self.assertEqual(printer.received, 2000)

    async def test_the_pd01_reports_its_lid_in_the_second_byte(self) -> None:
        # Answers of a PD01: the lid open, closed, and open without paper.
        opened, closed, empty = (
            make_packet(0xA3, bytes.fromhex(status), V5G)
            for status in ("0002cd", "000080", "0103f1")
        )
        controller, printer = await self.connect(
            "v5g", V5GRuntimeController(helper_kind="pd01")
        )
        printer.say(opened)
        error = await self.fails(controller, printer, self.job)
        self.assertEqual(error.reasons, (PrinterStatusCode.COVER_OPEN,))
        self.assertFalse(error.delivery_uncertain)
        self.assertEqual(printer.writes, [])

        printer.say(empty)
        error = await self.fails(controller, printer, self.job)
        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))

        # While the paper moves, a mark on it may look like an open lid.
        printer.say(closed)
        printer.act = lambda: printer.say(opened)
        await self.send(controller, printer, self.job)
        self.assertEqual(printer.received, 2000)

    async def test_the_second_byte_of_other_printers_is_not_read(self) -> None:
        controller, printer = await self.connect("v5g")
        printer.say(make_packet(0xA3, bytes.fromhex("0002cd"), V5G))

        await self.send(controller, printer, self.job)

        self.assertEqual(printer.received, 2000)


class WholeBackendFaultTests(unittest.IsolatedAsyncioTestCase):
    async def send(self, printer: FakePrinter, controller: RuntimeController) -> None:
        with printer.nearby():
            backend = SppBackend()
            await backend.connect(
                DeviceInfo(
                    name="Printer",
                    address=ADDRESS,
                    transport=DeviceTransport.BLE,
                    ble_profile=get_ble_transport_profile("v5g"),
                )
            )
            try:
                await send_prepared_job(
                    SimpleNamespace(protocol_family=V5G),
                    _GenericBackendConnection(backend, chunk_size=128, delay_ms=0),
                    ProtocolJob(payload=bytes(4000)),
                    runtime_context=PreparedRuntimeContext(
                        runtime_controller=controller
                    ),
                )
            finally:
                await backend.disconnect()

    async def test_the_reason_survives_the_adapter_and_its_thread(self) -> None:
        printer = FakePrinter()
        fault = V5GFaultTests.status(0x01)

        def run_out_of_paper(_data: bytes) -> None:
            if printer.received > 500:
                printer.say(fault)

        printer.on_write = run_out_of_paper
        controller = runtime_controller_for_device(SimpleNamespace(protocol_family=V5G))
        assert controller is not None

        with self.assertRaises(PrinterNotReadyError) as caught:
            await self.send(printer, controller)

        self.assertEqual(caught.exception.reasons, (PrinterStatusCode.PAPER_OUT,))
        self.assertLess(printer.received, 1000)

    async def test_a_late_answer_about_the_pd01_lid_still_stops_the_job(self) -> None:
        printer = FakePrinter()

        def answer(data: bytes) -> None:
            if data == V5G_TEMPERATURE_QUERY_PACKET:
                printer.say(make_packet(0xD3, b"\x17", V5G))
            elif data == V5G_CONNECT_QUERY_PACKET:
                opened = make_packet(0xA3, bytes.fromhex("0002cd"), V5G)
                asyncio.get_running_loop().call_later(0.1, printer.say, opened)

        printer.on_write = answer

        with self.assertRaises(PrinterNotReadyError) as caught:
            await self.send(printer, V5GRuntimeController(helper_kind="pd01"))

        self.assertEqual(caught.exception.reasons, (PrinterStatusCode.COVER_OPEN,))
        self.assertLess(printer.received, 100)

    async def test_a_pd01_that_gives_no_answers_still_prints(self) -> None:
        printer = FakePrinter()

        await self.send(printer, V5GRuntimeController(helper_kind="pd01"))

        self.assertGreaterEqual(printer.received, 4000)


class V5CFaultTests(FaultTestCase):
    async def test_a_fault_ends_a_pause_and_prevents_the_next(self) -> None:
        fault = make_packet(0xA1, b"\x01", ProtocolFamily.V5C)
        phases = (b"\x01", bytes(4000), b"\x02")
        steps = tuple(map(ProtocolStep.send, _PHASE_LABELS, phases))
        for messages in ((V5C_NOTIFY_PAUSE, fault), (fault, V5C_NOTIFY_PAUSE)):
            with self.subTest(first=messages[0]):
                controller, printer = await self.connect("v5c")

                def act(printer=printer, messages=messages) -> None:
                    printer.say(messages[0])
                    if messages[0] is fault:
                        printer.say(messages[1])
                    else:
                        printer.say_later(0.1, messages[1])

                printer.act = act
                error = await self.fails(controller, printer, ProtocolJob(steps=steps))

                self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))
                self.assertLess(printer.received, 4000)


class ToPrintFaultTests(FaultTestCase):
    job = ProtocolJob(payload=bytes(2000))

    async def test_paper_out_and_an_open_cover_stop_the_job(self) -> None:
        for status, reasons in (
            (0x01, (PrinterStatusCode.PAPER_OUT,)),
            (0x22, (PrinterStatusCode.COVER_OPEN,)),
            (0x05, (PrinterStatusCode.PAPER_OUT, PrinterStatusCode.LOW_BATTERY)),
        ):
            with self.subTest(status=status):
                controller, printer = await self.connect("toprint_tspl")
                printer.act = lambda printer=printer, status=status: printer.say(
                    bytes([status, 0x00])
                )

                error = await self.fails(controller, printer, self.job)

                self.assertEqual(error.reasons, reasons)
                self.assertLess(printer.received, 2000)

    async def test_a_fault_is_named_even_if_the_connection_drops(self) -> None:
        controller, printer = await self.connect("toprint_tspl")
        printer.act = lambda: printer.fail_and_leave(b"\x01\x00")

        error = await self.fails(controller, printer, self.job)

        self.assertEqual(error.reasons, (PrinterStatusCode.PAPER_OUT,))

    async def test_mode_replies_and_harmless_bits_are_not_faults(self) -> None:
        controller, printer = await self.connect("toprint_tspl")
        # AA 01 is a mode reply, here in two parts. 0x34 is paused, printing and bit 2.
        printer.act = lambda: (printer.say(b"\xaa"), printer.say(b"\x01\x34"))

        await self.send(controller, printer, self.job)

        self.assertEqual(printer.received, 2000)


class InstaPrintTests(FaultTestCase):
    async def test_the_link_stays_open_while_the_buffer_prints(self) -> None:
        controller, printer = await self.connect("instaprint_core")
        with patch(
            "catlabel.printing.runtime.session.asyncio.sleep", new=AsyncMock()
        ) as sleep:
            await self.send(controller, printer, ProtocolJob(payload=bytes(2048)))
            sleep.reset_mock()
            page = ProtocolJob(payload=bytes(2048), wait_for_completion=True)
            await self.send(controller, printer, page)
            waits = [call.args[0] for call in sleep.await_args_list if call.args[0]]

        # Both pages count: 4 KB at 2 KB a second, and one second to spare.
        self.assertEqual(waits, [3.0])

    def test_writes_are_slow_enough_for_a_printer_without_flow_control(self) -> None:
        profile = get_ble_transport_profile("instaprint_core")
        self.assertEqual(profile.standard_write_delay_ms, 70)


class FunnyLxRetryTests(FaultTestCase):
    async def test_a_served_resend_request_is_not_served_again(self) -> None:
        controller = FunnyLxRuntimeController(bluetooth_address="AA:BB:CC:DD:EE:FF")
        controller._verified = True
        controller._packet_delay_sec = 0
        controller, printer = await self.connect("funny_lx", controller)
        ready = b"\x5a\x06\x01"
        steps = (
            *(
                ProtocolStep.send(f"image {index}", bytes([0x55, 0, index, 0]))
                for index in range(8)
            ),
            ProtocolStep(
                label="ready",
                data=b"",
                operation=ProtocolStepOperation.WAIT,
                reply_matcher=ProtocolReplyMatcher(complete=lambda r: r == ready),
                timeout_sec=1.0,
                include_in_payload=False,
            ),
        )
        printer.act_after = 4 * 5
        printer.act = lambda: (
            printer.say(b"\x5a\x05\x00\x03"),
            printer.say_later(0.1, ready),
        )

        await controller.send_protocol_steps(printer.session, steps, timeout=1.0)

        # Packets 0 to 4, then again from the requested one to the end.
        self.assertEqual(
            [write[2] for write in printer.writes], [0, 1, 2, 3, 4, 2, 3, 4, 5, 6, 7]
        )


if __name__ == "__main__":
    unittest.main()
