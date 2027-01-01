from __future__ import annotations

import asyncio
import unittest
from typing import Any

from catlabel import reporting
from catlabel.devices.bluetooth_profiles import get_ble_transport_profile
from catlabel.printing.runtime.session import RuntimeConnectionSession
from catlabel.printing.send import send_prepared_job
from catlabel.printing.step_execution import execute_protocol_step
from catlabel.protocol.job import ProtocolJob
from catlabel.protocol.steps import (
    ProtocolReplyExpectation,
    ProtocolStep,
    ProtocolStepOperation,
)
from catlabel.transport.bluetooth.adapters.bleak_adapter_endpoint_resolver import (
    _BleWriteEndpointResolver,
)
from catlabel.transport.bluetooth.adapters.bleak_adapter_transport import (
    _BleakTransportSession,
)
from tests import test_luck_transaction_execution as luck

WRITE = "0000ff02-0000-1000-8000-00805f9b34fb"
REPLY = "0000ff01-0000-1000-8000-00805f9b34fb"
DEVICE = luck.LuckTransactionExecutionTests.device


class _Characteristic:
    max_write_without_response_size = 20

    def __init__(self, uuid: str, properties: list[str]) -> None:
        self.uuid = uuid
        self.properties = properties


class _Service:
    uuid = "0000ff00-0000-1000-8000-00805f9b34fb"

    def __init__(self, *characteristics: _Characteristic) -> None:
        self.characteristics = list(characteristics)


class _Printer:
    """Answer each query one byte per notification, before the write returns."""

    def __init__(self, replies: dict[bytes, bytes]) -> None:
        self.replies = replies
        self.written = bytearray()
        self.callbacks: dict[str, Any] = {}

    async def write_gatt_char(self, _char: Any, data: bytes, *, response: bool) -> None:
        self.written += data
        for byte in self.replies.get(bytes(data), b""):
            self.callbacks[REPLY](REPLY, bytearray([byte]))

    async def start_notify(self, endpoint: _Characteristic, callback: Any) -> None:
        self.callbacks[endpoint.uuid] = callback

    async def stop_notify(self, endpoint: _Characteristic) -> None:
        del self.callbacks[endpoint.uuid]


class _Connection:
    """The parts of the Bluetooth socket that a print job uses."""

    def __init__(self, transport: _BleakTransportSession, client: _Printer) -> None:
        self.transport = transport
        self.client = client

    def __getattr__(self, name: str) -> Any:
        return getattr(self.transport, name)

    async def send(self, _job: ProtocolJob) -> None:
        raise AssertionError("Luck replies must not be bypassed by a plain stream")


async def _connect(
    family: str, printer: _Printer, *, reply_properties: list[str]
) -> _Connection:
    resolver = _BleWriteEndpointResolver(reporter=reporting.DUMMY_REPORTER)
    transport = _BleakTransportSession(
        transport_profile=get_ble_transport_profile(family),
        write_resolver=resolver,
        reporter=reporting.DUMMY_REPORTER,
    )
    services = [
        _Service(
            _Characteristic(WRITE, ["write-without-response"]),
            _Characteristic(REPLY, reply_properties),
        )
    ]
    selection = resolver.resolve(services)
    assert selection is not None
    transport.apply_write_selection(selection)
    transport.configure_endpoints(services)
    await transport.start_notify_if_available(
        printer, lambda _sender, data: transport.handle_notification(bytes(data))
    )
    await transport.initialize_connection(printer, mtu_size=20, timeout=0.1)
    return _Connection(transport, printer)


class LuckBleReplyTests(unittest.IsolatedAsyncioTestCase):
    async def test_job_runs_when_replies_arrive_in_fragments(self) -> None:
        job = luck.a4_job()
        replies = {
            step.data: b"\x00" if step.label == "status" else b"OK"
            for step in job.steps
            if step.operation is ProtocolStepOperation.QUERY
        }
        for family in ("luck_normal", "luck_normal_a4"):
            for reply_property in ("notify", "indicate"):
                with self.subTest(family=family, reply_property=reply_property):
                    printer = _Printer(replies)
                    connection = await _connect(
                        family, printer, reply_properties=[reply_property]
                    )
                    await send_prepared_job(
                        DEVICE,
                        connection,
                        job,
                        timeout=0.25,
                    )
                    self.assertEqual(
                        bytes(printer.written),
                        b"".join(step.data for step in job.steps),
                    )

    async def test_an_endless_reply_ends_the_query_at_once(self) -> None:
        printer = _Printer({})
        connection = await _connect("luck_normal", printer, reply_properties=["notify"])
        session = RuntimeConnectionSession(
            connection, reporter=reporting.DUMMY_REPORTER
        )
        step = ProtocolStep.query(
            "density", b"query", expect=ProtocolReplyExpectation.OK
        )

        async def chatter() -> None:
            while REPLY in printer.callbacks:
                await asyncio.sleep(0)
                printer.callbacks[REPLY](REPLY, bytearray(b"X" * 4096))

        noise = asyncio.create_task(chatter())
        try:
            with self.assertRaisesRegex(RuntimeError, "size limit"):
                await asyncio.wait_for(
                    execute_protocol_step(session, step, timeout=60), timeout=20
                )
        finally:
            noise.cancel()

    async def test_nothing_is_sent_without_a_reply_characteristic(self) -> None:
        printer = _Printer({})
        connection = await _connect(
            "luck_normal_a4", printer, reply_properties=["read"]
        )
        with self.assertRaisesRegex(RuntimeError, "request/reply"):
            await send_prepared_job(DEVICE, connection, luck.a4_job())
        self.assertEqual(bytes(printer.written), b"")


class _FragmentSession:
    """Offer scripted fragments to the matcher, one list per query."""

    def __init__(self, *attempts: list[bytes]) -> None:
        self.attempts = iter(attempts)

    def can_query_control_packet(self) -> bool:
        return False

    def can_send_control_packet_wait_notification(self) -> bool:
        return True

    async def send_control_packet_wait_notification(
        self, _packet: bytes, *, match: Any, **_options: Any
    ) -> bytes | None:
        return next((part for part in next(self.attempts) if match(part)), None)

    def report_debug(self, _message: str) -> None:
        pass


class QueryReplyTests(unittest.IsolatedAsyncioTestCase):
    step = ProtocolStep.query(
        "density", b"query", expect=ProtocolReplyExpectation.OK, reply_required=False
    )

    async def query(self, session: _FragmentSession) -> bytes | None:
        return await execute_protocol_step(session, self.step, timeout=0.1)  # pyright: ignore[reportArgumentType]

    async def test_fragments_are_joined_and_a_new_query_starts_empty(self) -> None:
        session = _FragmentSession([b"O", b"K"], [b"O"], [b"OK"])
        self.assertEqual(await self.query(session), b"OK")
        self.assertEqual(await self.query(session), b"O")
        self.assertEqual(await self.query(session), b"OK")

    async def test_unmatched_replies_cannot_grow_without_limit(self) -> None:
        session = _FragmentSession([b"X" * 4096] * 17)
        with self.assertRaisesRegex(RuntimeError, "size limit"):
            await self.query(session)


if __name__ == "__main__":
    unittest.main()
