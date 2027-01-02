"""A printer can have a Classic and an LE side. It is one printer all the same."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from PIL import Image
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

from catlabel.core.models import PrinterProfile
from catlabel.services import printers
from catlabel.services.print_executor import execute_owned_print_jobs
from catlabel.services.printers import PrinterProfileUpdate, ServiceError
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
            # Linux shows the address of a side that has no name.
            (
                "no LE name on Linux",
                [DeviceInfo("GT01", ADDRESS), le("AA-BB-CC-DD-EE-FF")],
                1,
            ),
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
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(self.engine)
        self.addCleanup(self.engine.dispose)

    async def scan(self, *devices: DeviceInfo) -> tuple[dict[str, Any], list[Any]]:
        scanner = SimpleNamespace(
            scan_with_failures=AsyncMock(return_value=(list(devices), []))
        )
        cache: list[Any] = []
        result = await printers.scan_printers(
            db_engine=self.engine, scanner=scanner, cache=cache
        )
        return result, cache

    def choose(self, address: str, model: str | None) -> PrinterProfile:
        return printers.update_printer_profile(
            address, PrinterProfileUpdate(chosen_model=model), db_engine=self.engine
        )

    async def test_other_devices_are_listed_apart(self) -> None:
        result, _ = await self.scan(
            le("Headphones", "1"),
            le("P1", "2"),
            le("GT01", "3"),
            le("", "4"),
            DeviceInfo("11-22-33-44-55-66", "11:22:33:44:55:66"),
        )
        self.assertEqual([d["name"] for d in result["devices"]], ["GT01"])
        self.assertEqual(
            [
                (d["name"], d["detection_status"], d.get("detection_candidates"))
                for d in result["unrecognized"]
            ],
            [
                (
                    "P1",
                    "ambiguous",
                    ["generic:pocket_printer", "generic:toprint_tspl_p1"],
                ),
                ("Headphones", "unknown", None),
            ],
        )
        self.assertNotIn("width_px", result["unrecognized"][0])

    async def test_a_chosen_model_is_used_wherever_the_printer_is_met(self) -> None:
        self.choose("aa-bb-cc-dd-ee-ff", "generic:x6")
        for device in (
            le("Nobody knows me"),
            le("X6"),
            le("P1"),
            DeviceInfo("P1", ADDRESS),
            DeviceInfo.join([DeviceInfo("P1", ADDRESS), le("P1", MAC_ID)])[0],
        ):
            with self.subTest(device=device):
                result, _ = await self.scan(device)
                self.assertEqual(result["unrecognized"], [])
                [printer] = result["devices"]
                self.assertEqual(printer["model_id"], "x6")
                self.assertEqual(printer["detection_status"], "chosen")
                self.assertEqual(printer["name"], device.name)
        result, _ = await self.scan(le("X6"))
        self.assertEqual(
            result["devices"][0]["detection_candidates"],
            ["generic:yt01_v5g", "generic:x6"],
            "the models that the name belongs to stay on offer",
        )

        self.choose(ADDRESS, None)
        result, _ = await self.scan(le("X6"))
        self.assertEqual(result["devices"][0]["model_id"], "yt01_v5g")

    async def test_a_chosen_model_that_is_gone_is_ignored(self) -> None:
        self.choose(ADDRESS, "generic:x6")
        with patch.object(VendorRegistry, "get_model", return_value=None):
            result, _ = await self.scan(le("GT01"))
        self.assertEqual(result["devices"][0]["model_id"], "gt01")

    def test_another_model_does_not_keep_the_old_settings(self) -> None:
        printers.update_printer_profile(
            ADDRESS,
            PrinterProfileUpdate(energy=5, speed=9, paper_mode="tag"),
            db_engine=self.engine,
        )
        profile = self.choose(ADDRESS, "generic:x6")
        self.assertEqual(
            (profile.energy, profile.speed, profile.paper_mode), (None, None, None)
        )
        printers.update_printer_profile(
            ADDRESS, PrinterProfileUpdate(energy=4), db_engine=self.engine
        )
        profile = self.choose(ADDRESS, "generic:x6")
        self.assertEqual(profile.energy, 4, "the same model again changes nothing")
        for model in ("generic:generic", "x6", "generic:unheard of"):
            with self.subTest(model=model), self.assertRaises(ServiceError) as raised:
                self.choose(ADDRESS, model)
            self.assertEqual(raised.exception.status_code, 400)

    async def test_a_print_uses_the_chosen_model(self) -> None:
        drivers: list[str] = []

        def get_client(_device: Any, hardware: dict[str, Any], *_: Any) -> Any:
            drivers.append(hardware["model_id"])
            raise RuntimeError("far enough")

        manifest = SimpleNamespace(get_client=get_client)
        device = le("P1")

        async def images() -> list[Image.Image]:
            return [Image.new("L", (1, 1))]

        async def start() -> str:
            with (
                patch.object(VendorRegistry, "get_manifest", return_value=manifest),
                self.assertRaises(ServiceError) as raised,
            ):
                await execute_owned_print_jobs(
                    ADDRESS, images, db_engine=self.engine, devices_cache=[device]
                )
            return str(raised.exception)

        self.assertIn("does not know which model", await start())
        self.assertEqual(drivers, [])
        self.choose(ADDRESS, "generic:toprint_tspl_p1")
        await start()
        self.assertEqual(drivers, ["toprint_tspl_p1"])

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

    async def test_both_addresses_lead_to_the_same_settings(self) -> None:
        self.choose(ADDRESS, "generic:x6")
        both = DeviceInfo.join([DeviceInfo("P1", ADDRESS), le("P1", MAC_ID)])
        with patch.object(printers, "scanned_devices_cache", both):
            printers.update_printer_profile(
                MAC_ID, PrinterProfileUpdate(energy=3), db_engine=self.engine
            )
            for address in (MAC_ID, ADDRESS):
                profile = printers.get_printer_profile(address, db_engine=self.engine)
                self.assertEqual(
                    (profile.mac_address, profile.chosen_model, profile.energy),
                    (ADDRESS, "generic:x6", 3),
                )

    async def test_both_addresses_are_busy_while_one_prints(self) -> None:
        both = DeviceInfo.join([DeviceInfo("GT01", ADDRESS), le("GT01", MAC_ID)])

        async def try_the_other_address() -> list[Image.Image]:
            with self.assertRaises(ServiceError) as raised:
                await execute_owned_print_jobs(
                    MAC_ID, AsyncMock(), db_engine=self.engine, devices_cache=both
                )
            self.assertEqual(raised.exception.status_code, 409)
            raise RuntimeError("far enough")

        with self.assertRaisesRegex(RuntimeError, "far enough"):
            await execute_owned_print_jobs(
                ADDRESS,
                try_the_other_address,
                db_engine=self.engine,
                devices_cache=both,
            )

    async def test_a_scan_describes_the_devices_that_it_found(self) -> None:
        cache: list[Any] = []
        scanner = SimpleNamespace(
            scan_with_failures=AsyncMock(return_value=([le("GT01")], []))
        )

        async def after_another_scan(describe: Any) -> Any:
            cache[:] = [le("MX10", "other")]
            return describe()

        with patch.object(printers.asyncio, "to_thread", after_another_scan):
            result = await printers.scan_printers(
                db_engine=self.engine, scanner=scanner, cache=cache
            )
        self.assertEqual([d["name"] for d in result["devices"]], ["GT01"])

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
        self.assertIn("prints over Classic Bluetooth", raised.exception.detail)


if __name__ == "__main__":
    unittest.main()
