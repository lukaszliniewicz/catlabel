"""A printer can have a Classic and an LE side. It is one printer all the same."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from catlabel.services import printers
from catlabel.transport.bluetooth import DeviceInfo, DeviceTransport
from catlabel.vendors import VendorRegistry

CLASSIC, BLE = DeviceTransport.CLASSIC, DeviceTransport.BLE
ADDRESS = "AA:BB:CC:DD:EE:FF"
MAC_ID = (
    "F4B3C8E3-C284-9C3A-C549-D786345CB559"  # macOS hides the address of LE devices.
)


def le(name: str, address: str = ADDRESS, **details: Any) -> DeviceInfo:
    return DeviceInfo(name, address, transport=BLE, **details)


class JoinedPrinterTests(unittest.TestCase):
    def test_both_sides_of_a_printer_become_one_entry(self) -> None:
        for name, devices, joined in (
            ("one address", [DeviceInfo("GT01", ADDRESS.lower()), le("GT01")], 1),
            ("no LE name", [DeviceInfo("GT01", ADDRESS), le("")], 1),
            ("macOS", [DeviceInfo("GT01", ADDRESS), le("GT01 ", MAC_ID)], 1),
            ("macOS, no name", [DeviceInfo("", ADDRESS), le("", MAC_ID)], 2),
            (
                "macOS, two of a kind",
                [DeviceInfo("GT01", ADDRESS), le("GT01", MAC_ID), le("GT01", "B")],
                3,
            ),
            ("two printers", [DeviceInfo("GT01", "00:11:22:33:44:55"), le("GT01")], 2),
        ):
            with self.subTest(name):
                found = DeviceInfo.join(devices)
                self.assertEqual(len(found), joined)
                if joined == 1:
                    self.assertEqual((found[0].name.strip()), "GT01")
                    self.assertIs(found[0].transport, BLE)
                    self.assertIs(found[0].classic, devices[0])
                    self.assertTrue(found[0].has_address("aa-bb-cc-dd-ee-ff"))

    def test_only_real_connections_are_tried(self) -> None:
        both = DeviceInfo.join([DeviceInfo("GT01", ADDRESS), le("GT01", MAC_ID)])[0]
        for name, device, order, expected in (
            ("both", both, (CLASSIC, BLE), [(CLASSIC, ADDRESS), (BLE, MAC_ID)]),
            ("LE first", both, (BLE, CLASSIC), [(BLE, MAC_ID), (CLASSIC, ADDRESS)]),
            # Classic would pair an LE printer with the computer.
            ("LE seen", le("GT01"), (BLE, CLASSIC), [(BLE, ADDRESS)]),
            (
                "a Classic model of which only the LE side was seen",
                le("GT01"),
                (CLASSIC, BLE),
                [(CLASSIC, ADDRESS), (BLE, ADDRESS)],
            ),
            # Linux lists LE printers among the Classic ones.
            (
                "Classic seen",
                DeviceInfo("GT01", ADDRESS),
                (BLE, CLASSIC),
                [(BLE, ADDRESS), (CLASSIC, ADDRESS)],
            ),
            ("macOS", le("GT01", MAC_ID), (CLASSIC, BLE), [(BLE, MAC_ID)]),
            ("macOS, Classic only", le("GT01", MAC_ID), (CLASSIC,), []),
        ):
            with self.subTest(name):
                self.assertEqual(
                    [(c.transport, c.address) for c in device.connections(order)],
                    expected,
                )


class ScanTests(unittest.IsolatedAsyncioTestCase):
    async def scan(self, *devices: DeviceInfo) -> tuple[dict[str, Any], list[Any]]:
        scanner = SimpleNamespace(
            scan_with_failures=AsyncMock(return_value=(list(devices), []))
        )
        cache: list[Any] = []
        return await printers.scan_printers(scanner=scanner, cache=cache), cache

    async def test_a_printer_is_listed_once_and_found_at_either_address(self) -> None:
        result, cache = await self.scan(
            DeviceInfo("GT01", ADDRESS, paired=True), le("GT01", MAC_ID)
        )
        self.assertEqual(
            [(d["model_id"], d["address"], d["paired"]) for d in result["devices"]],
            [("gt01", MAC_ID, True)],
        )
        for address in (MAC_ID, ADDRESS):
            found = await printers.find_printer(address, cache=cache)
            self.assertEqual(found.address, MAC_ID)

    async def test_the_side_that_says_more_decides(self) -> None:
        for name, devices, model in (
            (
                "the Classic name",
                [DeviceInfo("GT01", ADDRESS), le("BT device")],
                "gt01",
            ),
            ("the LE name", [DeviceInfo("Headset", ADDRESS), le("GT01")], "gt01"),
            (
                "the advertisement",
                [
                    DeviceInfo("MX10", ADDRESS),
                    le("MX10", manufacturer_data={1: b"1234\x59"}),
                ],
                "v5x",
            ),
        ):
            with self.subTest(name):
                result, _ = await self.scan(*devices)
                self.assertEqual([d["model_id"] for d in result["devices"]], [model])

    async def test_a_driver_lists_only_printers_that_it_can_reach(self) -> None:
        for name, listed in (("M02", 1), ("GT01", 1), ("D30", 0), ("D110", 0)):
            with self.subTest(name=name, seen="Classic"):
                result, _ = await self.scan(DeviceInfo(name, ADDRESS))
                self.assertEqual(len(result["devices"]), listed)
            with self.subTest(name=name, seen="LE"):
                result, _ = await self.scan(le(name))
                self.assertEqual(len(result["devices"]), 1)

    async def test_a_printer_that_needs_classic_says_so(self) -> None:
        hardware = VendorRegistry.identify_device("PPA2L_1234")
        client = VendorRegistry.get_manifest("generic").get_client(
            le("PPA2L_1234", MAC_ID), hardware, None, None
        )
        with (
            patch.object(client, "backend", new=AsyncMock()),
            self.assertRaises(HTTPException) as raised,
        ):
            await client.connect()
        self.assertIn("needs Classic Bluetooth", raised.exception.detail)


if __name__ == "__main__":
    unittest.main()
