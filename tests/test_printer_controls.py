"""Check that every control the app offers for a printer changes what it prints."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from PIL import Image

from catlabel.core.models import PrinterProfile, Settings
from catlabel.vendors.generic import client as client_module
from catlabel.vendors.generic.manifest import GenericManifest
from catlabel.vendors.generic.models import PrinterModel, PrinterModelRegistry
from catlabel.vendors.phomemo.client import PhomemoClient
from catlabel.vendors.phomemo.manifest import PhomemoManifest
from catlabel.vendors.registry import VendorRegistry

ADDRESS = "00:11:22:33:44:55"


async def _printed(
    hardware: dict[str, Any], model: PrinterModel | None = None, **saved: int | None
) -> bytes:
    client = client_module.GenericClient(
        SimpleNamespace(name=hardware["name"], address=ADDRESS, model=model),
        hardware,
        PrinterProfile.model_validate({"mac_address": ADDRESS, **saved}),
        Settings(),
    )
    sent: list[bytes] = []

    async def capture(_model: Any, _connection: Any, job: Any, **_: Any) -> None:
        sent.append(
            b"".join(step.data for step in job.steps) if job.steps else job.payload
        )

    with (
        patch.object(client_module, "send_prepared_job", new=capture),
        patch.object(client_module, "runtime_controller_for_device", return_value=None),
        Image.new("L", (64, 8), "black") as label,
    ):
        await client.print_images([label], dither=False)
    return b"".join(sent)


class PrinterControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_every_offered_control_changes_the_print(self) -> None:
        settings = {"speed": "speed", "density": "energy", "feed": "feed_lines"}
        offered = dict.fromkeys(settings, 0)
        for model in PrinterModelRegistry.load().models:
            if model.vendor in {"niimbot", "phomemo"}:
                continue
            hardware = GenericManifest().identify_device(
                "", SimpleNamespace(model=model)
            )
            assert hardware is not None
            self.assertFalse(hardware["capabilities"]["energy"]["available"])
            for control, setting in settings.items():
                capability = hardware["capabilities"][control]
                if not capability["available"]:
                    continue
                offered[control] += 1
                lowest = capability.get("min", 0) or 1
                with self.subTest(model=model.model_no, control=control):
                    self.assertNotEqual(
                        await _printed(hardware, model, **{setting: lowest}),
                        await _printed(
                            hardware,
                            model,
                            **{setting: max(lowest + 1, capability.get("max", 99))},
                        ),
                    )
        self.assertGreater(offered["density"], 130)
        self.assertGreater(min(offered.values()), 50)

    async def test_the_exact_paper_is_used_and_listed(self) -> None:
        hardware = VendorRegistry.identify_device("APA41_123", None, ADDRESS)
        self.assertIn(
            {
                "key": "luck_a4_roll_56mm",
                "label": "56 mm roll",
                "paper_mode": "plain",
                "width_px": 432,
                "height_px": None,
                "rotation": 0,
            },
            hardware["papers"],
        )
        for paper_mode, paper_preset, width in (
            (None, None, 1648),
            ("folder", None, 1616),
            ("plain", "luck_a4_roll_56mm", 432),
            ("folder", "luck_a4_folder_a5", 1108),
            ("folder", "a paper of another printer", 1616),
        ):
            with self.subTest(paper_mode=paper_mode, paper_preset=paper_preset):
                client = client_module.GenericClient(
                    SimpleNamespace(name="APA41_123", address=ADDRESS),
                    hardware,
                    PrinterProfile(
                        mac_address=ADDRESS,
                        paper_mode=paper_mode,
                        paper_preset=paper_preset,
                    ),
                    Settings(),
                )
                self.assertEqual(client._selected_paper().render_width_px, width)
        plain = VendorRegistry.identify_device("GT01", None, ADDRESS)
        self.assertEqual(plain["papers"], [], "one paper per type needs no list")

    async def test_an_unknown_printer_keeps_the_heat_setting(self) -> None:
        hardware = VendorRegistry.identify_device("Nobody knows me", None, ADDRESS)
        self.assertEqual(hardware["model_id"], "generic")
        for saved, heat in ((None, 5000), (12000, 12000)):
            with self.subTest(saved=saved):
                self.assertIn(
                    b"\x51\x78\xaf\x00\x02\x00" + heat.to_bytes(2, "little"),
                    await _printed(hardware, energy=saved),
                )

    async def test_feed_zero_means_none_and_unset_means_the_usual(self) -> None:
        hardware = VendorRegistry.identify_device("GT01", None, ADDRESS)
        feed = b"\x51\x78\xa1\x00\x02\x00"
        self.assertNotIn(feed, await _printed(hardware, feed_lines=0))
        for saved, lines in ((None, 50), (7, 7)):
            with self.subTest(saved=saved):
                self.assertIn(
                    feed + lines.to_bytes(2, "little"),
                    await _printed(hardware, feed_lines=saved),
                )

    async def test_phomemo_printers_offer_what_their_recipe_uses(self) -> None:
        async def sent(hardware: dict[str, Any], **saved: int | None) -> list[Any]:
            client = PhomemoClient(
                SimpleNamespace(name=hardware["name"], address=ADDRESS),
                hardware,
                PrinterProfile.model_validate({"mac_address": ADDRESS, **saved}),
                Settings(),
            )
            send = AsyncMock()
            with (
                patch.object(client, "_send", new=send),
                patch("catlabel.vendors.phomemo.client.asyncio.sleep", new=AsyncMock()),
                Image.new("L", (hardware["width_px"], 8), "black") as label,
            ):
                await client.print_images([label], dither=False)
            return send.await_args_list

        settings = {"density": "energy", "feed": "feed_lines"}
        for hardware in PhomemoManifest().get_supported_models():
            for control, setting in settings.items():
                with self.subTest(model=hardware["model_id"], control=control):
                    capability = hardware["capabilities"][control]
                    prints = [
                        await sent(hardware, **{setting: value})
                        for value in (1, capability["max"] or 8, 300)
                    ]
                    (
                        self.assertNotEqual
                        if capability["available"]
                        else self.assertEqual
                    )(prints[0], prints[1])
                    if capability["available"]:
                        self.assertEqual(prints[1], prints[2], "300 is too much")


if __name__ == "__main__":
    unittest.main()
