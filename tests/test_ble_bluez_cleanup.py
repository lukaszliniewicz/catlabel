from __future__ import annotations

import asyncio
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from catlabel.transport.bluetooth.adapters.bleak_adapter import (
    _BleakBleAdapter,
    _BleakSocket,
)


class BlueZCleanupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.managers: dict[asyncio.AbstractEventLoop, SimpleNamespace] = {}
        self.bus = Mock(wait_for_disconnect=AsyncMock())
        self.enterContext(
            patch.dict(
                sys.modules,
                {
                    "bleak.backends.bluezdbus.manager": SimpleNamespace(
                        _global_instances=self.managers
                    ),
                },
            )
        )

    def test_scan_releases_its_own_manager_without_waiting_for_another_scan(self):
        other = asyncio.new_event_loop()
        self.addCleanup(other.close)
        other_bus = Mock()
        self.managers[other] = SimpleNamespace(_bus=other_bus)

        async def discover(**kwargs):
            self.managers[asyncio.get_running_loop()] = SimpleNamespace(_bus=self.bus)
            return {}

        bleak = SimpleNamespace(BleakScanner=SimpleNamespace(discover=discover))
        with asyncio.Runner(), patch.dict(sys.modules, {"bleak": bleak}):
            self.assertEqual(_BleakBleAdapter().scan_blocking(0.1), [])

        self.bus.disconnect.assert_called_once_with()
        self.bus.wait_for_disconnect.assert_awaited_once()
        self.assertEqual(list(self.managers), [other])
        other_bus.disconnect.assert_not_called()

    def test_failed_scan_also_releases_the_bus(self):
        async def discover(**kwargs):
            self.managers[asyncio.get_running_loop()] = SimpleNamespace(_bus=self.bus)
            raise TimeoutError("discovery timed out")

        bleak = SimpleNamespace(BleakScanner=SimpleNamespace(discover=discover))
        with (
            asyncio.Runner(),
            patch.dict(sys.modules, {"bleak": bleak}),
            self.assertRaisesRegex(RuntimeError, "discovery timed out"),
        ):
            _BleakBleAdapter().scan_blocking(0.1)

        self.bus.disconnect.assert_called_once_with()
        self.assertFalse(self.managers)

    def test_bus_error_does_not_prevent_loop_close_or_discard_bleak_fallback(self):
        socket = _BleakSocket()
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        socket._loop = loop
        self.managers[loop] = SimpleNamespace(_bus=self.bus)
        self.bus.wait_for_disconnect.side_effect = OSError("bus stopped")
        socket.close()
        self.bus.wait_for_disconnect.assert_awaited_once()
        self.assertTrue(loop.is_closed())
        self.assertIn(loop, self.managers)

    def test_socket_keeps_the_bus_until_client_disconnect_succeeds(self):
        socket = _BleakSocket()
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        socket._loop = loop
        self.managers[loop] = SimpleNamespace(_bus=self.bus)
        socket._client = SimpleNamespace(
            disconnect=AsyncMock(side_effect=[RuntimeError("busy"), None])
        )
        with self.assertRaisesRegex(RuntimeError, "busy"):
            socket.close()
        self.bus.disconnect.assert_not_called()
        socket.close()
        self.bus.disconnect.assert_called_once_with()
        self.bus.wait_for_disconnect.assert_awaited_once()
        self.assertTrue(loop.is_closed())
        self.assertFalse(self.managers)
