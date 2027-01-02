"""A link that is slow to open, drops or has to close must never hold up the app."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

from catlabel.devices import get_ble_transport_profile
from catlabel.devices.bluetooth_profiles import _PROFILES
from catlabel.transport.bluetooth import DeviceInfo, SppBackend
from catlabel.transport.bluetooth import backend as backend_module
from catlabel.transport.bluetooth.adapters.bleak_adapter import _BleakSocket
from catlabel.transport.bluetooth.adapters.linux_cmd import LinuxCommandTools
from catlabel.transport.bluetooth.types import DeviceTransport
from tests.fake_bleak import ADDRESS, FakePrinter

LOST = "The Bluetooth connection to the printer was lost."


def ble_device(family: str = "legacy") -> DeviceInfo:
    return DeviceInfo(
        name="Printer",
        address=ADDRESS,
        transport=DeviceTransport.BLE,
        ble_profile=get_ble_transport_profile(family),
    )


class LinkTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.printer = FakePrinter()
        self.enterContext(self.printer.nearby())
        self.backend = SppBackend()
        self.addAsyncCleanup(self.backend.disconnect)

    async def fails_soon(self, operation: Any, error: type[Exception]) -> str:
        """Every wait below would last for minutes if nothing ended it."""
        with self.assertRaises(error) as caught:
            await asyncio.wait_for(operation, timeout=5)
        return str(caught.exception)


class LostLinkTests(LinkTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.backend.connect(ble_device())

    def pause_then(self, action: Any = None) -> None:
        """Stop the printer's buffer on the first write, as a full one does."""

        def pause(_data: bytes) -> None:
            self.printer.client.owner._transport.set_flow_paused(True)
            if action is not None:
                asyncio.get_running_loop().call_later(0.05, action)

        self.printer.on_write = pause

    async def test_a_paused_job_ends_when_the_printer_is_switched_off(self) -> None:
        self.pause_then(self.printer.switch_off)
        message = await self.fails_soon(
            self.backend.write(bytes(2000), 128), ConnectionError
        )
        self.assertEqual(message, LOST)
        await self.fails_soon(self.backend.write(b"more", 128), ConnectionError)
        await self.backend.disconnect()
        self.assertFalse(self.backend.is_connected())

    async def test_waiting_for_a_reply_ends_when_the_printer_is_switched_off(
        self,
    ) -> None:
        def ask(_data: bytes) -> None:
            asyncio.get_running_loop().call_later(0.05, self.printer.switch_off)

        self.printer.on_write = ask
        await self.fails_soon(
            self.backend.send_control_packet_wait_notification(
                b"?", label="status", match=bool, timeout=60, required=False
            ),
            ConnectionError,
        )

    async def test_disconnecting_ends_a_paused_job(self) -> None:
        self.pause_then()
        job = asyncio.create_task(self.backend.write(bytes(2000), 128))
        async with asyncio.timeout(5):
            while not self.printer.received:
                if job.done():
                    await job  # Raise what ended it.
                    self.fail("The job ended before anything was sent")
                await asyncio.sleep(0.01)
        await asyncio.wait_for(self.backend.disconnect(), timeout=5)
        await self.fails_soon(job, ConnectionError)

    async def test_a_held_link_ends_when_the_printer_is_switched_off(self) -> None:
        self.assertIsNone(await self.backend.hold(0.01))

        def leave(_data: bytes) -> None:
            # After the write, which ends with a pause of its own.
            asyncio.get_running_loop().call_later(0.5, self.printer.switch_off)

        self.printer.on_write = leave
        await self.backend.write(b"label", 128)
        message = await self.fails_soon(self.backend.hold(60), ConnectionError)
        self.assertEqual(message, LOST)


class ConnectTests(LinkTestCase):
    async def test_a_printer_the_computer_has_forgotten_is_looked_up_again(
        self,
    ) -> None:
        forgotten = SimpleNamespace(name="Printer", address=ADDRESS)
        self.printer.adapter._device_cache[ADDRESS] = forgotten

        async def refuse_the_forgotten(target: Any) -> None:
            if target is forgotten:
                raise RuntimeError("It may have been removed from BlueZ")

        self.printer.on_connect = refuse_the_forgotten
        # A Mac finds printers by their address and keeps no such list.
        module = "catlabel.transport.bluetooth.adapters.bleak_adapter"
        with patch(f"{module}.IS_MACOS", False):
            await self.backend.connect(ble_device())
        self.assertEqual(self.printer.targets, [forgotten, self.printer.device])
        self.assertIs(self.printer.adapter._device_cache[ADDRESS], self.printer.device)

    async def test_finding_and_setting_up_has_more_time_than_a_write(self) -> None:
        limits = []

        def limit() -> float:
            return cast("_BleakSocket", self.backend._sock)._timeout

        async def note_limit(_target: Any) -> None:
            limits.append(limit())

        self.printer.on_connect = note_limit
        await self.backend.connect(ble_device())
        self.assertEqual((limits, limit()), ([12.0], 8.0))

    async def test_disconnecting_stops_every_further_attempt(self) -> None:
        connecting = asyncio.Event()
        loop = asyncio.get_running_loop()

        async def hang(_target: Any) -> None:
            loop.call_soon_threadsafe(connecting.set)
            await asyncio.sleep(60)

        self.printer.on_connect = hang
        fallback = DeviceInfo(
            name="Printer", address=ADDRESS, transport=DeviceTransport.CLASSIC
        )
        with patch.object(backend_module, "_get_classic_adapter") as classic:
            plan = asyncio.create_task(
                self.backend.connect_attempts([ble_device(), fallback])
            )
            await asyncio.wait_for(connecting.wait(), timeout=5)
            await asyncio.wait_for(self.backend.disconnect(), timeout=5)
            await self.fails_soon(plan, ConnectionAbortedError)
        classic.assert_not_called()

    async def test_a_silent_ble_printer_is_not_described_in_classic_terms(
        self,
    ) -> None:
        async def hang(_target: Any) -> None:
            await asyncio.sleep(60)

        self.printer.on_connect = hang
        with patch.object(backend_module, "_BLE_SETUP_TIMEOUT_SEC", 0.2):
            message = await self.fails_soon(
                self.backend.connect(ble_device()), RuntimeError
            )
        self.assertIn("did not answer over Bluetooth LE", message)
        self.assertNotIn("RFCOMM", message)


class ExitTests(unittest.TestCase):
    def test_the_app_can_exit_while_a_printer_holds_a_job(self) -> None:
        script = """
import asyncio
from tests.fake_bleak import FakePrinter
from tests.test_bluetooth_link import ble_device
from catlabel.transport.bluetooth import SppBackend

async def main():
    printer = FakePrinter()
    printer.on_write = lambda _: printer.client.owner._transport.set_flow_paused(True)
    with printer.nearby():
        backend = SppBackend()
        await backend.connect(ble_device())
        job = asyncio.create_task(backend.write(bytes(2000), 128))
        while not printer.received:
            await asyncio.sleep(0.01)
        job.cancel()
        await backend.disconnect()

asyncio.run(main())
print("finished")
"""
        started = time.monotonic()
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.stdout.strip(), "finished", result.stderr)
        self.assertLess(time.monotonic() - started, 20)


class FlowLimitTests(unittest.TestCase):
    def test_every_profile_that_can_pause_says_for_how_long(self) -> None:
        for name, profile in _PROFILES.items():
            bulk = profile.bulk_write
            if profile.flow_controlled_standard_write or (
                bulk is not None and bulk.flow_controlled
            ):
                with self.subTest(profile=name):
                    self.assertEqual(profile.flow_resume_timeout_s, 600.0)


class LinuxCommandTests(unittest.TestCase):
    def scan(self, answers: dict[str, Any]) -> tuple[Any, list[list[str]]]:
        """Answer each command with its output, an exit status or an exception."""
        calls: list[list[str]] = []

        def run(command: list[str], **options: Any) -> Any:
            self.assertIsNotNone(options.get("timeout"), command)
            calls.append(command[1:])
            answer = answers.get(" ".join(command[1:]), "")
            if isinstance(answer, Exception):
                raise answer
            if isinstance(answer, int):
                return SimpleNamespace(stdout="", returncode=answer)
            return SimpleNamespace(stdout=answer, returncode=0)

        with (
            patch("shutil.which", return_value="/usr/bin/tool"),
            patch("subprocess.run", side_effect=run),
        ):
            devices, _ = LinuxCommandTools().scan_devices(5)
            LinuxCommandTools().resolve_rfcomm_channels(ADDRESS)
        return devices, calls

    def test_a_silent_bluetooth_service_is_reported(self) -> None:
        silence = subprocess.TimeoutExpired("bluetoothctl", 5)
        with self.assertRaisesRegex(RuntimeError, "service is not responding"):
            self.scan({"devices": silence})

    def test_an_empty_list_of_paired_devices_needs_no_further_questions(self) -> None:
        found = f"Device {ADDRESS} Printer\n"
        devices, calls = self.scan({"devices": found})
        self.assertEqual([device.paired for device in devices], [False])
        self.assertNotIn(["info", ADDRESS], calls)

        # Versions that know neither list are asked about each device.
        info = {f"info {ADDRESS}": "Paired: yes\n"}
        devices, _ = self.scan(
            {"devices": found, "devices Paired": 1, "paired-devices": 1, **info}
        )
        self.assertEqual([device.paired for device in devices], [True])


if __name__ == "__main__":
    unittest.main()
