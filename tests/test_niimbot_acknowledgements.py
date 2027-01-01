from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

from bleak import BleakClient
from bleak.exc import BleakError

from catlabel.printing.errors import PrinterNotReadyError
from catlabel.transport.bluetooth import DeviceInfo
from catlabel.vendors.niimbot.client import (
    InfoEnum,
    NiimbotClient,
    NiimbotPacket,
    RequestCodeEnum,
)

_INFO_RESPONSE_CODES = {
    InfoEnum.DENSITY: 0x41,
    InfoEnum.PRINTSPEED: 0x42,
    InfoEnum.LABELTYPE: 0x43,
    InfoEnum.SOFTVERSION: 0x49,
    InfoEnum.BATTERY: 0x4A,
    InfoEnum.DEVICESERIAL: 0x4B,
    InfoEnum.HARDVERSION: 0x4C,
}


def _frame(type_: int, data: bytes = b"\x01") -> bytes:
    return NiimbotPacket(type_, data).to_bytes()


def _client() -> NiimbotClient:
    return NiimbotClient(
        DeviceInfo("D110", "AA:BB:CC:DD:EE:FF"),
        {"width_px": 8, "default_energy": 3, "max_density": 5},
        SimpleNamespace(energy=3),
        None,
    )


async def _no_sleep(_delay: float) -> None:
    return None


class NiimbotNotificationRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_fragmented_and_coalesced_frames_require_exact_response_code(
        self,
    ) -> None:
        client = _client()
        write_started = asyncio.Event()

        async def fake_write_raw(_data: bytes) -> None:
            write_started.set()
            for wrong_code in (0x21, 0x22, 0xE0, 0xD3, 0xC6):
                client._on_notify(None, bytearray(_frame(wrong_code)))

        with patch.object(client, "write_raw", new=fake_write_raw):
            command = asyncio.create_task(
                client.send_command(
                    RequestCodeEnum.SET_LABEL_DENSITY, b"\x03", timeout=1.0
                )
            )
            await write_started.wait()
            await asyncio.sleep(0.01)
            self.assertFalse(
                command.done(), "wrong or unsolicited response woke the waiter"
            )

            expected_and_unsolicited = _frame(0x31, b"\x01") + _frame(0xC6, b"\x00")
            client._on_notify(None, bytearray(expected_and_unsolicited[:3]))
            client._on_notify(None, bytearray(expected_and_unsolicited[3:]))
            response = await command

        self.assertIsNotNone(response)
        assert response is not None
        self.assertEqual((response.type, response.data), (0x31, b"\x01"))

    async def test_parser_handles_one_byte_fragments_and_invalid_frames(self) -> None:
        client = _client()
        write_started = asyncio.Event()

        async def fake_write_raw(_data: bytes) -> None:
            write_started.set()

        with patch.object(client, "write_raw", new=fake_write_raw):
            command = asyncio.create_task(
                client.send_command(RequestCodeEnum.START_PRINT, b"\x01", timeout=1.0)
            )
            await write_started.wait()

            bad_checksum = bytearray(_frame(0x02))
            bad_checksum[-3] ^= 0x01
            bad_trailer = bytearray(_frame(0x02))
            bad_trailer[-1] = 0x00
            client._on_notify(None, bad_checksum)
            client._on_notify(None, bad_trailer)
            self.assertLessEqual(len(client._buffer), 1)
            await asyncio.sleep(0.01)
            self.assertFalse(command.done(), "an invalid packet woke the waiter")

            client._on_notify(None, bytearray(b"\x44" * 4096 + b"\x55"))
            self.assertEqual(client._buffer, b"\x55")
            client._on_notify(None, bytearray(b"\x44"))
            self.assertFalse(client._buffer)
            for value in _frame(0x02):
                client._on_notify(None, bytearray([value]))
            response = await command

        self.assertIsNotNone(response)
        assert response is not None
        self.assertEqual((response.type, response.data), (0x02, b"\x01"))

    async def test_error_response_frames_wake_active_waiter(self) -> None:
        for error_packet in (
            NiimbotPacket(0xDB, b"\x00"),
            NiimbotPacket(0xDB, b"\x06"),
            NiimbotPacket(0xDB, b""),
            NiimbotPacket(0x00, b""),
            NiimbotPacket(0x00, b"\x01"),
        ):
            client = _client()

            async def fake_write_raw(
                _data: bytes,
                *,
                response_packet=error_packet,
                notify_client=client,
            ) -> None:
                notify_client._on_notify(
                    None,
                    bytearray(_frame(response_packet.type, response_packet.data)),
                )

            with patch.object(client, "write_raw", new=fake_write_raw):
                response = await client.send_command(
                    RequestCodeEnum.START_PRINT, b"\x01", timeout=1.0
                )

            self.assertIsNotNone(response)
            assert response is not None
            self.assertEqual(
                (response.type, response.data),
                (error_packet.type, error_packet.data),
            )

    async def test_coalesced_device_error_takes_precedence_in_either_order(
        self,
    ) -> None:
        error_packet = _frame(0xDB, b"\x06")
        positive_ack = _frame(0x02, b"\x01")
        for frames in (error_packet + positive_ack, positive_ack + error_packet):
            client = _client()

            async def fake_write_raw(
                _data: bytes,
                *,
                notifications=frames,
                notify_client=client,
            ) -> None:
                notify_client._on_notify(None, bytearray(notifications))

            with patch.object(client, "write_raw", new=fake_write_raw):
                response = await client.send_command(
                    RequestCodeEnum.START_PRINT, b"\x01", timeout=1.0
                )

            self.assertIsNotNone(response)
            assert response is not None
            self.assertEqual((response.type, response.data), (0xDB, b"\x06"))

    async def test_commands_are_serialized_until_each_response_arrives(self) -> None:
        client = _client()
        writes: list[int] = []
        first_written = asyncio.Event()
        second_written = asyncio.Event()

        async def fake_write_raw(data: bytes) -> None:
            packet = NiimbotPacket.from_bytes(data)
            self.assertIsNotNone(packet)
            assert packet is not None
            writes.append(packet.type)
            (first_written if len(writes) == 1 else second_written).set()

        with patch.object(client, "write_raw", new=fake_write_raw):
            first = asyncio.create_task(
                client.send_command(RequestCodeEnum.START_PRINT, b"\x01", timeout=1.0)
            )
            await first_written.wait()
            second = asyncio.create_task(
                client.send_command(
                    RequestCodeEnum.START_PAGE_PRINT, b"\x01", timeout=1.0
                )
            )
            await asyncio.sleep(0.01)
            self.assertEqual(writes, [RequestCodeEnum.START_PRINT])

            client._on_notify(None, bytearray(_frame(0x02)))
            first_response = await first
            await second_written.wait()
            self.assertEqual(
                writes, [RequestCodeEnum.START_PRINT, RequestCodeEnum.START_PAGE_PRINT]
            )
            client._on_notify(None, bytearray(_frame(0x04)))
            second_response = await second

        assert first_response is not None
        assert second_response is not None
        self.assertEqual(first_response.type, 0x02)
        self.assertEqual(second_response.type, 0x04)

    async def test_info_subtypes_route_by_their_response_code(self) -> None:
        for subtype, response_code in _INFO_RESPONSE_CODES.items():
            client = _client()

            async def fake_write_raw(
                _data: bytes,
                *,
                expected_response=response_code,
                notify_client=client,
            ) -> None:
                notify_client._on_notify(None, bytearray(_frame(expected_response)))

            with patch.object(client, "write_raw", new=fake_write_raw):
                response = await client.send_command(
                    RequestCodeEnum.GET_INFO, bytes([subtype])
                )

            self.assertIsNotNone(response)
            assert response is not None
            self.assertEqual(response.type, response_code)

    async def test_heartbeat_accepts_only_its_defined_response_codes(self) -> None:
        for response_code in (0xDE, 0xDF, 0xDD, 0xD9):
            client = _client()

            async def fake_write_raw(
                _data: bytes,
                *,
                expected_response=response_code,
                notify_client=client,
            ) -> None:
                notify_client._on_notify(None, bytearray(_frame(expected_response)))

            with patch.object(client, "write_raw", new=fake_write_raw):
                response = await client.send_command(RequestCodeEnum.HEARTBEAT, b"\x01")

            self.assertIsNotNone(response)
            assert response is not None
            self.assertEqual(response.type, response_code)

    async def test_unsupported_requests_and_info_payloads_raise_value_error(
        self,
    ) -> None:
        client = _client()
        write_raw = AsyncMock()

        with patch.object(client, "write_raw", new=write_raw):
            with self.assertRaises(ValueError):
                await client.send_command(RequestCodeEnum.GET_RFID)
            with self.assertRaises(ValueError):
                await client.send_command(RequestCodeEnum.GET_INFO)
            for invalid_payload in (
                b"\x00",
                b"\x04",
                b"\x05",
                b"\x10",
                b"\x01\x02",
            ):
                with (
                    self.subTest(payload=invalid_payload),
                    self.assertRaises(ValueError),
                ):
                    await client.send_command(RequestCodeEnum.GET_INFO, invalid_payload)

        write_raw.assert_not_awaited()

    async def test_selected_write_mode_matches_final_characteristic_properties(
        self,
    ) -> None:
        for properties, expected in (
            (["write"], True),
            (["write-without-response"], False),
            (["write", "write-without-response"], False),
        ):
            client = _client()
            characteristic = SimpleNamespace(uuid="write-char", properties=properties)
            service = SimpleNamespace(characteristics=[characteristic])
            client.client = cast(
                BleakClient, SimpleNamespace(services=[service], is_connected=True)
            )
            client.write_uuid = "write-char"

            with self.subTest(properties=properties):
                self.assertEqual(client._selected_write_requires_response(), expected)

    async def test_connect_sets_mode_from_the_selected_characteristic(self) -> None:
        client = _client()
        write_characteristic = SimpleNamespace(uuid="write-char", properties=["write"])
        notify_characteristic = SimpleNamespace(
            uuid="notify-char", properties=["notify"]
        )
        services = [
            SimpleNamespace(
                uuid="unpreferred-service",
                characteristics=[write_characteristic, notify_characteristic],
            )
        ]
        fake_ble_client = SimpleNamespace(
            services=services,
            is_connected=True,
            connect=AsyncMock(),
            start_notify=AsyncMock(),
            disconnect=AsyncMock(),
        )
        handshake = AsyncMock(return_value=None)

        with (
            patch(
                "catlabel.vendors.niimbot.client.BleakClient",
                return_value=fake_ble_client,
            ),
            patch.object(client, "send_command", new=handshake),
            patch("catlabel.vendors.niimbot.client.asyncio.sleep", new=_no_sleep),
        ):
            self.assertTrue(await client.connect())

        self.assertEqual(client.write_uuid, "write-char")
        self.assertEqual(client.notify_uuid, "notify-char")
        self.assertTrue(client._write_with_response)
        fake_ble_client.connect.assert_awaited_once_with(timeout=10.0)
        fake_ble_client.start_notify.assert_awaited_once()
        self.assertEqual(handshake.await_count, 2)

    async def test_bleak_write_error_is_not_replayed(self) -> None:
        client = _client()
        gatt_write = AsyncMock(side_effect=BleakError("write failed"))
        client.client = cast(
            BleakClient,
            SimpleNamespace(is_connected=True, write_gatt_char=gatt_write),
        )
        client.write_uuid = "write-char"
        client._write_with_response = False

        with (
            patch("catlabel.vendors.niimbot.client.asyncio.sleep", new=_no_sleep),
            self.assertRaisesRegex(BleakError, "write failed"),
        ):
            await client.write_raw(b"raster")

        gatt_write.assert_awaited_once_with("write-char", b"raster", response=False)

    async def test_disconnect_clears_print_error_state(self) -> None:
        client = _client()
        client._print_active = True
        client._print_device_error = NiimbotPacket(0xDB, b"\x06")

        await client.disconnect()

        self.assertFalse(client._print_active)
        self.assertIsNone(client._print_device_error)

    async def test_timeout_returns_none_and_write_errors_propagate(self) -> None:
        client = _client()

        async def silent_write(_data: bytes) -> None:
            return None

        with patch.object(client, "write_raw", new=silent_write):
            result = await client.send_command(
                RequestCodeEnum.START_PRINT, b"\x01", timeout=0.001
            )
        self.assertIsNone(result)

        async def failed_write(_data: bytes) -> None:
            raise OSError("BLE write failed")

        with (
            patch.object(client, "write_raw", new=failed_write),
            self.assertRaisesRegex(OSError, "BLE write failed"),
        ):
            await client.send_command(RequestCodeEnum.START_PRINT, b"\x01", timeout=1.0)


class NiimbotCompletionTests(unittest.IsolatedAsyncioTestCase):
    async def test_connect_request_uses_transport_marker_and_packet_parser_stays_plain(
        self,
    ) -> None:
        request = NiimbotPacket(RequestCodeEnum.CONNECT, b"\x01")
        self.assertEqual(request.to_bytes(), bytes.fromhex("035555c10101c1aaaa"))
        parsed = NiimbotPacket.from_bytes(_frame(0xC2, b"\x01"))
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual((parsed.type, parsed.data), (0xC2, b"\x01"))

    async def test_probe_fields_reset_on_connect_and_disconnect(self) -> None:
        client = _client()
        client._connect_result = 3
        client._protocol_version = 5
        client._model_id = 0x1234
        client._resolved_protocol_variant = "d110"
        client._arm_page_index_waiter()
        write_characteristic = SimpleNamespace(
            uuid="write-char",
            properties=["write"],
        )
        notify_characteristic = SimpleNamespace(
            uuid="notify-char",
            properties=["notify"],
        )
        fake_ble_client = SimpleNamespace(
            services=[
                SimpleNamespace(
                    uuid="unpreferred-service",
                    characteristics=[write_characteristic, notify_characteristic],
                )
            ],
            is_connected=True,
            connect=AsyncMock(),
            start_notify=AsyncMock(),
            stop_notify=AsyncMock(),
            disconnect=AsyncMock(),
        )
        with (
            patch(
                "catlabel.vendors.niimbot.client.BleakClient",
                return_value=fake_ble_client,
            ),
            patch.object(client, "send_command", new=AsyncMock(return_value=None)),
            patch("catlabel.vendors.niimbot.client.asyncio.sleep", new=_no_sleep),
        ):
            self.assertTrue(await client.connect())

        self.assertIsNone(client._completion_waiter)
        self.assertIsNone(client._connect_result)
        self.assertIsNone(client._protocol_version)
        self.assertIsNone(client._model_id)
        self.assertIsNone(client._resolved_protocol_variant)

        client._connect_result = 3
        client._protocol_version = 5
        client._model_id = 0x1234
        client._resolved_protocol_variant = "d110"
        client._arm_page_index_waiter()
        await client.disconnect()
        self.assertIsNone(client._completion_waiter)
        self.assertIsNone(client._connect_result)
        self.assertIsNone(client._protocol_version)
        self.assertIsNone(client._model_id)
        self.assertIsNone(client._resolved_protocol_variant)

    async def test_page_completion_ignores_prearm_wrong_page_and_stale_callbacks(
        self,
    ) -> None:
        client = _client()
        client._begin_print()
        page_one = _frame(0xE0, b"\x00\x01")
        client._on_notify(None, bytearray(page_one))
        await asyncio.sleep(0)
        waiter = client._arm_page_index_waiter()
        for payload in (b"", b"\x00", b"\x00\x00", b"\x00\x02"):
            client._on_notify(None, bytearray(_frame(0xE0, payload)))
        await asyncio.sleep(0)
        self.assertFalse(waiter.event.is_set())

        client._on_notify(None, bytearray(page_one[:3]))
        client._on_notify(None, bytearray(page_one[3:] + _frame(0xC6, b"\x01")))
        await asyncio.wait_for(waiter.event.wait(), timeout=0.1)

        old_waiter = waiter
        client._on_notify(None, bytearray(page_one))
        client._disarm_page_index_waiter(old_waiter)
        new_waiter = client._arm_page_index_waiter()
        await asyncio.sleep(0)
        self.assertFalse(new_waiter.event.is_set())
        client._clear_completion_state()
        client._finish_print()

    async def test_prearm_fragmented_page_event_cannot_complete_new_waiter(
        self,
    ) -> None:
        client = _client()
        client._begin_print()
        page_one = _frame(0xE0, b"\x00\x01")
        client._on_notify(None, bytearray(page_one[:7]))
        waiter = client._arm_page_index_waiter()

        client._on_notify(None, bytearray(page_one[7:]))
        await asyncio.sleep(0)

        self.assertFalse(waiter.event.is_set())
        self.assertEqual(client._received_byte_count, len(page_one))
        client._clear_completion_state()
        client._finish_print()

    async def test_fresh_event_after_prearm_fragment_tail_completes_waiter(
        self,
    ) -> None:
        client = _client()
        client._begin_print()
        old_page = _frame(0xE0, b"\x00\x01")
        fresh_page = _frame(0xE0, b"\x00\x01")
        client._on_notify(None, bytearray(old_page[:7]))
        waiter = client._arm_page_index_waiter()

        # The old frame's tail and a complete new frame may share one notify.
        client._on_notify(None, bytearray(old_page[7:] + fresh_page))
        await asyncio.wait_for(waiter.event.wait(), timeout=0.1)
        client._clear_completion_state()
        client._finish_print()

    async def test_prearm_fragmented_device_error_still_wakes_and_fails(self) -> None:
        client = _client()
        client._begin_print()
        error = _frame(0xDB, b"\x06")
        client._on_notify(None, bytearray(error[:7]))
        waiter = client._arm_page_index_waiter()

        client._on_notify(None, bytearray(error[7:]))
        await asyncio.wait_for(waiter.event.wait(), timeout=0.1)
        with self.assertRaisesRegex(PrinterNotReadyError, "0x06"):
            client._raise_for_print_device_error("completion")
        client._clear_completion_state()
        client._finish_print()

    async def test_device_error_wakes_active_completion_waiter_and_sticky_error_wins(
        self,
    ) -> None:
        client = _client()
        client._begin_print()
        waiter = client._arm_page_index_waiter()
        client._on_notify(None, bytearray(_frame(0xDB, b"\x06")))
        await asyncio.wait_for(waiter.event.wait(), timeout=0.1)
        with self.assertRaisesRegex(PrinterNotReadyError, "0x06"):
            client._raise_for_print_device_error("completion")
        client._clear_completion_state()
        client._finish_print()


if __name__ == "__main__":
    unittest.main()
