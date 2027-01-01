"""A BLE printer as bleak presents it, for tests through the whole Bluetooth backend."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import patch

from catlabel.transport.bluetooth.adapters.bleak_adapter import _BleakBleAdapter

ADDRESS = "AA:BB:CC:DD:EE:FF"
NOTIFY = "0000ffe2-0000-1000-8000-00805f9b34fb"


def _characteristic(uuid: str, *properties: str) -> SimpleNamespace:
    return SimpleNamespace(
        uuid=uuid, properties=properties, max_write_without_response_size=180
    )


class FakePrinter:
    def __init__(self) -> None:
        self.services = [
            SimpleNamespace(
                uuid="0000ffe0-0000-1000-8000-00805f9b34fb",
                characteristics=[
                    _characteristic(
                        "0000ffe1-0000-1000-8000-00805f9b34fb", "write-without-response"
                    ),
                    _characteristic(NOTIFY, "notify"),
                ],
            )
        ]
        self.writes: list[bytes] = []
        self.on_write: Callable[[bytes], None] | None = None
        self.device = SimpleNamespace(name="Printer", address=ADDRESS)
        self.client: Any = None
        self.targets: list[Any] = []
        self.on_connect: Callable[[Any], Awaitable[None]] | None = None
        self.adapter = _BleakBleAdapter()

    @property
    def received(self) -> int:
        return sum(len(write) for write in self.writes)

    def say(self, payload: bytes) -> None:
        self.client.notify(payload)

    def switch_off(self) -> None:
        """End the link as the system reports it, from the loop that owns it."""
        self.client.connected = False
        self.client.lost(self.client)

    @contextmanager
    def nearby(self) -> Iterator[None]:
        """Put the printer within reach of a backend made inside this block."""
        printer = self

        class BleakClient:
            mtu_size = 183

            def __init__(self, target: Any, disconnected_callback=None, **_: Any):
                self.target = target
                self.lost = disconnected_callback
                self.owner = getattr(disconnected_callback, "__self__", None)
                self.services = printer.services
                self.callback: Callable[[Any, bytes], None] | None = None
                self.connected = False

            async def connect(self) -> None:
                printer.targets.append(self.target)
                await asyncio.sleep(0)
                if printer.on_connect is not None:
                    await printer.on_connect(self.target)
                self.connected = True
                printer.client = self

            async def disconnect(self) -> None:
                self.connected = False

            async def start_notify(self, endpoint: Any, callback: Any) -> None:
                _ = endpoint
                self.callback = callback

            async def stop_notify(self, endpoint: Any) -> None:
                _ = endpoint
                if not self.connected:
                    raise RuntimeError("Not connected")

            async def write_gatt_char(self, char: Any, data: bytes, **_: Any) -> None:
                _ = char
                if not self.connected:
                    raise RuntimeError("Not connected")
                printer.writes.append(bytes(data))
                if printer.on_write is not None:
                    printer.on_write(bytes(data))

            def notify(self, payload: bytes) -> None:
                if self.callback is not None:
                    self.callback(None, payload)

        async def find_device_by_filter(match: Any, timeout: float = 10.0) -> Any:
            _ = timeout
            await asyncio.sleep(0)
            advertisement = SimpleNamespace(local_name=printer.device.name)
            return printer.device if match(printer.device, advertisement) else None

        async def discover(**_: Any) -> list[Any]:
            return [printer.device]

        bleak = ModuleType("bleak")
        bleak.__dict__["BleakClient"] = BleakClient
        bleak.__dict__["BleakScanner"] = SimpleNamespace(
            discover=discover, find_device_by_filter=find_device_by_filter
        )
        with (
            patch.dict("sys.modules", {"bleak": bleak}),
            patch(
                "catlabel.transport.bluetooth.backend._get_ble_adapter",
                return_value=self.adapter,
            ),
        ):
            yield
