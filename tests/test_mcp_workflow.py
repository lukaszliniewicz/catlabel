"""MCP adapter acceptance with real storage and a recorded hardware boundary."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import functools
import importlib.util
import io
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

from PIL import Image
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel

from catlabel.core.models import LabelPreset
from catlabel.rendering.browser_stream import RenderError
from catlabel.rendering.image_payload import decode_image_payloads
from catlabel.rendering.template import RenderBusyError
from catlabel.services import printers
from catlabel.services.artifacts import ArtifactStore
from catlabel.services.documents import (
    apply_operations,
    create_document,
    normalize_document,
)
from catlabel.services.harness import HarnessServices
from catlabel.services.harness_views import describe_plan
from catlabel.transport.bluetooth.types import DeviceInfo, DeviceTransport

SDK_AVAILABLE = importlib.util.find_spec("mcp") is not None


def _printer(name: str) -> DeviceInfo:
    return DeviceInfo(name, "AA:BB:CC:DD:EE:FF", True, DeviceTransport.BLE)


class DocumentEditTests(unittest.TestCase):
    def test_remove_first_page_compacts_indices_and_keeps_input_unchanged(self):
        original = create_document(48, 25, 203)
        changed = apply_operations(
            original,
            [
                {"op": "add_page"},
                {
                    "op": "add_element",
                    "element": {
                        "id": "qr",
                        "type": "qrcode",
                        "pageIndex": 1,
                        "text": "test",
                    },
                },
                {"op": "remove_page", "page_index": 0},
            ],
        )
        self.assertEqual(changed["pageLayouts"][0]["pageIndex"], 0)
        self.assertEqual(changed["items"][0]["pageIndex"], 0)
        self.assertEqual(original["items"], [])
        with self.assertRaisesRegex(ValueError, "retain at least"):
            apply_operations(original, [{"op": "remove_page", "page_index": 0}])

    def test_geometry_edits_set_orientation_and_otherwise_keep_it(self):
        size = {"op": "set_geometry", "width_mm": 40, "height_mm": 12}
        original = create_document(40, 12, 203)
        self.assertFalse(original["isRotated"])
        rotated = apply_operations(
            original, [{**size, "is_rotated": True, "split_mode": True}]
        )
        self.assertEqual((rotated["width"], rotated["height"]), (320, 96))
        self.assertTrue(rotated["isRotated"])
        self.assertTrue(rotated["splitMode"])
        kept = apply_operations(rotated, [size])
        self.assertTrue(kept["isRotated"])
        self.assertTrue(kept["splitMode"])
        self.assertFalse(
            apply_operations(rotated, [{**size, "is_rotated": False}])["isRotated"]
        )

    def test_a_new_resolution_keeps_the_printed_size_of_elements(self):
        element = {
            "id": "group",
            "type": "group",
            "x": 20,
            "y": 10,
            "width": 100,
            "height": 40,
            "rotation": 90,
            "children": [
                {"id": "text", "type": "text", "size": 20, "x": 5, "y": 5},
                {"id": "frame", "type": "shape", "width": 40},
            ],
        }
        original = apply_operations(
            create_document(50, 25, 200), [{"op": "add_element", "element": element}]
        )
        size = {"op": "set_geometry", "width_mm": 50, "height_mm": 25}
        scaled = apply_operations(original, [{**size, "dpi": 300}])
        self.assertEqual((scaled["width"], scaled["dpi"]), (591, 300))
        (group,) = scaled["items"]
        self.assertEqual(
            (group["x"], group["y"], group["width"], group["rotation"]),
            (30, 15, 150, 90),
        )
        text = group["children"][0]
        self.assertEqual((text["size"], text["x"]), (30, 7.5))
        # Without a width of its own, it was drawn in 100 dots, and the frame in 50.
        self.assertEqual(text["width"], 150)
        frame = group["children"][1]
        self.assertEqual((frame["width"], frame["height"]), (60, 75))
        self.assertEqual(apply_operations(original, [size])["items"], original["items"])

    def _edit(self, *operations, warnings=None):
        return apply_operations(
            create_document(48, 25), list(operations), warnings=warnings
        )

    def test_elements_in_a_group_follow_it_to_another_page(self):
        text = {"id": "text", "type": "text"}
        group = {"id": "group", "type": "group", "pageIndex": 1, "children": [text]}
        add = {"op": "add_element", "element": group}
        two_pages = self._edit({"op": "add_page"}, add)
        self.assertEqual(two_pages["items"][0]["children"][0]["pageIndex"], 1)
        one_page = apply_operations(two_pages, [{"op": "remove_page", "page_index": 0}])
        self.assertEqual(one_page["items"][0]["pageIndex"], 0)
        self.assertEqual(one_page["items"][0]["children"][0]["pageIndex"], 0)

    def test_fields_without_effect_are_named(self):
        warnings: list[str] = []
        label = {"id": "a", "type": "text", "size": 20, "fontSize": 60}
        patch_label = {"op": "update_element", "id": "a"}
        self._edit(
            {"op": "add_element", "element": label},
            {**patch_label, "patch": {"fontSize": 9, "weight": 400}},
            {**patch_label, "patch": {"colour": "red"}},
            warnings=warnings,
        )
        self.assertEqual(len(warnings), 2)
        self.assertIn("ignore fontSize", warnings[0])
        self.assertIn("ignore colour", warnings[1])

    def test_edits_that_would_draw_something_else_are_refused(self):
        template = {"op": "apply_template", "template_id": "spice_jar"}
        expiry = {"op": "apply_template", "template_id": "expiration_date"}
        barcode = {"type": "barcode", "data": "1", "barcode_type": "ean8"}
        for operation, message in (
            ({**template, "params": {"name": "Oregano"}}, "Its params are style"),
            ({**template, "params": {"show_subtitle": "maybe"}}, "true or false"),
            ({**template, "params": {"style": "gothic"}}, "one of jar_apothecary"),
            ({**template, "page_index": 3}, "Page 3 not found"),
            (expiry, "needs exp_date"),
            ({"op": "duplicate_page", "page_index": 3}, "Page 3 not found"),
            ({"op": "add_element", "element": barcode}, "one of code128"),
        ):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self._edit(operation)
        self._edit({**template, "params": {"title": 7, "style": "{{ style }}"}})

    def test_the_old_name_of_the_barcode_type_still_counts(self):
        document = create_document(48, 25)
        document["items"] = [
            {"id": "a", "type": "barcode", "barcodeType": "ean13"},
            {"id": "b", "type": "barcode", "barcode_type": "ean8"},
        ]
        types = [item["barcode_type"] for item in normalize_document(document)["items"]]
        self.assertEqual(types, ["ean13", "code128"])
        for patch_, expected in (
            ({"barcodeType": "code39"}, "code39"),
            ({"barcodeType": "code39", "barcode_type": "ean13"}, "ean13"),
        ):
            edit = {"op": "update_element", "id": "b", "patch": patch_}
            edited = apply_operations(document, [edit])
            self.assertEqual(edited["items"][1]["barcode_type"], expected)

    def test_a_plan_shows_the_settings_that_the_driver_uses(self):
        def shown(vendor, **profile):
            manifest = {
                "preview_id": "p",
                "printer_address": "a",
                "hardware": {"vendor": vendor, "model_id": "m"},
                "profile": profile,
                "settings": {"speed": 0, "energy": 9, "feed_lines": 200},
                **dict.fromkeys(
                    ("label_count", "copies", "is_rotated", "split_mode", "warnings")
                ),
            }
            plan = {"id": "1", "plan_hash": "h", "expires_at": 0, "manifest": manifest}
            return describe_plan(plan)["printer_settings"]

        self.assertEqual(shown("generic", energy=3), {"energy": 3, "feed_lines": 200})
        self.assertEqual(shown("generic", feed_lines=0), {"feed_lines": 0})
        self.assertEqual(shown("niimbot", energy=3), {"energy": 3})


@unittest.skipUnless(SDK_AVAILABLE, "MCP optional dependency is not installed")
class MCPWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import httpx2

        from catlabel.mcp.auth import Credential
        from catlabel.mcp.integration import build_mcp

        self.temporary = tempfile.TemporaryDirectory(prefix="catlabel-mcp-")
        self.root = Path(self.temporary.name)
        self.engine = create_engine(
            f"sqlite:///{self.root / 'app.db'}",
            connect_args={"check_same_thread": False},
        )
        SQLModel.metadata.create_all(self.engine)
        self.artifacts = ArtifactStore(self.engine, self.root / "artifacts")
        self.services = HarnessServices(
            self.engine, self.artifacts, principal="fixture"
        )
        self.registry, self.app = build_mcp(
            self.services, Credential("fixture", "x" * 48), 18261
        )
        self.manager = self.registry.server.session_manager.run()
        self.started = asyncio.Event()
        self.stopped = asyncio.Event()

        async def serve():
            async with self.manager:
                self.started.set()
                await self.stopped.wait()

        self.server_task = asyncio.create_task(serve())
        await self.started.wait()
        self.http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://127.0.0.1:18261",
            headers={"Authorization": "Bearer " + "x" * 48},
        )
        await self.http.__aenter__()

    async def asyncTearDown(self):
        await self.http.__aexit__(None, None, None)
        self.stopped.set()
        await self.server_task
        await self.services.jobs.close()
        self.artifacts.close()
        self.engine.dispose()
        self.temporary.cleanup()

    def client(self, mode="auto"):
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client

        return Client(
            streamable_http_client("http://127.0.0.1:18261/", http_client=self.http),
            mode=mode,
        )

    def text(self, result) -> str:
        from mcp.types import TextContent

        assert isinstance(result.content[0], TextContent)
        return result.content[0].text

    async def call(self, client, tool, /, **args):
        result = await client.call_tool(tool, args)
        self.assertFalse(result.is_error, result.content)
        return json.loads(self.text(result))

    async def refuse(self, client, tool, /, **args):
        result = await client.call_tool(tool, args)
        self.assertTrue(result.is_error, result.content)
        return json.loads(self.text(result))["error"]

    async def test_protocols_resources_and_security(self):
        for mode, version in [("auto", "2026-07-28"), ("legacy", "2025-11-25")]:
            async with self.client(mode) as client:
                result = await self.call(client, "catlabel_server_info")
                self.assertEqual(client.protocol_version, version)
                self.assertEqual(result["plan_minutes"], 15)
                tools = await client.list_tools()
                physical = next(
                    t for t in tools.tools if t.name == "catlabel_print_start"
                )
                assert physical.annotations is not None
                self.assertTrue(physical.annotations.destructive_hint)
                self.assertTrue(physical.annotations.idempotent_hint)
                resource = await client.read_resource("catlabel://schema/document")
                from mcp.types import TextResourceContents

                assert isinstance(resource.contents[0], TextResourceContents)
                self.assertIn("document_version", resource.contents[0].text)
        for headers, expected in [
            ({"Authorization": "Bearer wrong"}, 401),
            ({"Origin": "https://evil.example"}, 403),
            ({"Host": "evil.example"}, 421),
        ]:
            response = await self.http.post(
                "/",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 1, "method": "server/discover"},
            )
            self.assertEqual(response.status_code, expected)

    async def test_saved_edits_preview_frozen_plan_and_reconnect_do_not_duplicate(self):
        executions = []

        async def recorder(address, prepare, split_mode=False, dither=True, **kwargs):
            await kwargs["on_delivery_start"]()
            images = await prepare()
            executions.append(
                {
                    "address": address,
                    "images": len(images),
                    "size": images[0].size,
                    "settings": kwargs["frozen_settings"],
                }
            )
            for image in images:
                image.close()
            return {"success": True, "count": len(images), "delivery": "submitted"}

        printers.scanned_devices_cache[:] = [_printer("PD01")]
        self.addCleanup(printers.scanned_devices_cache.clear)
        async with self.client() as client:
            design = await self.call(
                client, "catlabel_design_create", name="MCP fixture"
            )
            design = await self.call(
                client,
                "catlabel_design_apply",
                design_id=design["id"],
                expected_revision=design["revision"],
                operations=[
                    {
                        "op": "add_element",
                        "element": {
                            "id": "qr",
                            "type": "qrcode",
                            "text": "MCP fixture",
                            "width": 96,
                            "height": 96,
                        },
                    }
                ],
            )
            self.assertEqual(design["added_elements"], ["qr"])
            stale = await self.refuse(
                client,
                "catlabel_design_apply",
                design_id=design["id"],
                expected_revision=1,
                operations=[{"op": "remove_element", "id": "missing"}],
            )
            self.assertEqual(stale["code"], "revision_conflict")
            self.assertEqual(stale["details"], {"current_revision": 2})
            with patch(
                "catlabel.services.harness.render_via_browser_async",
                new=AsyncMock(return_value=[Image.new("RGB", (384, 200), "white")]),
            ):
                result = await client.call_tool(
                    "catlabel_preview_create",
                    {
                        "design_id": design["id"],
                        "expected_revision": design["revision"],
                    },
                )
            self.assertFalse(result.is_error, result.content)
            self.assertEqual(
                [b.type for b in result.content], ["text", "image", "resource_link"]
            )
            self.assertIsNone(result.structured_content)
            preview = json.loads(self.text(result))
            plan = await self.call(
                client,
                "catlabel_print_prepare",
                preview_id=preview["preview_id"],
                expected_preview_hash=preview["preview_hash"],
                printer_address="aa-bb-cc-dd-ee-ff",
            )
            self.assertEqual(plan["printer_address"], "AA:BB:CC:DD:EE:FF")
            with patch(
                "catlabel.services.harness.execute_owned_print_jobs", new=recorder
            ):
                job = await self.call(
                    client,
                    "catlabel_print_start",
                    plan_id=plan["plan_id"],
                    expected_plan_hash=plan["plan_hash"],
                    idempotency_key="fixture-once",
                )
                for _ in range(50):
                    job = await self.call(client, "catlabel_job_get", job_id=job["id"])
                    if job["state"] == "submitted":
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(job["state"], "submitted", job)
        async with self.client("legacy") as client:
            replay = await self.call(
                client,
                "catlabel_print_start",
                plan_id=plan["plan_id"],
                expected_plan_hash=plan["plan_hash"],
                idempotency_key="fixture-once",
            )
            self.assertEqual(replay["id"], job["id"])
            self.assertEqual(len(executions), 1)
            self.assertEqual(executions[0]["size"], (384, 200))
            async with self.client() as client:
                listed = await self.call(client, "catlabel_jobs_list")
            self.assertEqual(
                {key: listed["jobs"][0][key] for key in ("design_name", "label_count")},
                {"design_name": "MCP fixture", "label_count": 1},
            )

    async def test_preset_label_is_turned_for_the_print_head_exactly_once(self):
        with Image.new("RGB", (320, 96), "white") as label, io.BytesIO() as output:
            label.paste("black", (0, 0, 40, 20))
            label.save(output, "PNG")
            encoded = base64.b64encode(output.getvalue()).decode("ascii")

        async def renderer(document, _records, _copies):
            return decode_image_payloads([encoded], rotate=bool(document["isRotated"]))

        received: list[Image.Image] = []

        async def driver(_address, prepare, *_args, **kwargs):
            await kwargs["on_delivery_start"]()
            received.extend(await prepare())
            return {"success": True, "count": 1, "delivery": "submitted"}

        with Session(self.engine) as session:
            preset = LabelPreset(
                name="D11 label", width_mm=40, height_mm=12, is_rotated=True
            )
            session.add(preset)
            session.commit()
            preset_id = preset.id
        printers.scanned_devices_cache[:] = [_printer("D11-1234")]
        self.addCleanup(printers.scanned_devices_cache.clear)
        with (
            patch("catlabel.services.harness.render_via_browser_async", new=renderer),
            patch("catlabel.services.harness.execute_owned_print_jobs", new=driver),
        ):
            async with self.client() as client:
                design = await self.call(
                    client, "catlabel_design_create", name="Jar", preset_id=preset_id
                )
                self.assertEqual((design["width"], design["height"]), (320, 96))
                self.assertTrue(design["is_rotated"])
                preview = await self.call(
                    client,
                    "catlabel_preview_create",
                    design_id=design["id"],
                    expected_revision=design["revision"],
                )
                page = self.artifacts.read_bytes(preview["artifact_id"])
                with Image.open(io.BytesIO(page)) as shown:
                    self.assertEqual(shown.size, (320, 96))
                arguments = {
                    "preview_id": preview["preview_id"],
                    "expected_preview_hash": preview["preview_hash"],
                    "printer_address": "AA:BB:CC:DD:EE:FF",
                }
                plan = await self.call(client, "catlabel_print_prepare", **arguments)
                # It says nothing about the size, because the label fits.
                self.assertEqual(len(plan["warnings"]), 1)
                printers.scanned_devices_cache[:] = [_printer("M02S")]
                finer = await self.refuse(client, "catlabel_print_prepare", **arguments)
                self.assertIn("dpi=300", finer["message"])
                printers.scanned_devices_cache[:] = [_printer("D11-1234")]
                with patch("catlabel.services.harness.RENDER_CONTRACT", 99):
                    outdated = await self.refuse(
                        client, "catlabel_print_prepare", **arguments
                    )
                self.assertIn("new preview", outdated["message"])
                job = await self.call(
                    client,
                    "catlabel_print_start",
                    plan_id=plan["plan_id"],
                    expected_plan_hash=plan["plan_hash"],
                    idempotency_key="rotated-once",
                )
                for _ in range(100):
                    job = await self.call(client, "catlabel_job_get", job_id=job["id"])
                    if job["state"] == "submitted":
                        break
                    await asyncio.sleep(0.01)
        # The same pixels that the editor sends for this label.
        expected = decode_image_payloads([encoded], rotate=True)[0]
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].size, (96, 320))
        self.assertEqual(
            received[0].tobytes(), expected.convert("RGB").tobytes(), job["state"]
        )

    async def test_copies_keep_the_pages_of_a_record_together(self):
        pages = []
        for width in (1, 2, 3, 4):
            with Image.new("RGB", (width, 9)) as page, io.BytesIO() as output:
                page.save(output, "PNG")
                pages.append(output.getvalue())
        stored = self.artifacts.put_many(pages, mime_type="image/png", kind="page")
        received: list[Image.Image] = []

        async def driver(_address, prepare, *_args, **_kwargs):
            received.extend(await prepare())
            return {}

        manifest = {
            "source_artifacts": stored,
            "pages_per_record": 2,
            "copies": 2,
            "is_rotated": True,
            **dict.fromkeys(
                (
                    "printer_address",
                    "split_mode",
                    "dither",
                    "settings",
                    "profile",
                    "hardware",
                )
            ),
        }
        with patch("catlabel.services.harness.execute_owned_print_jobs", new=driver):
            await self.services._execute(manifest, AsyncMock())
        self.assertEqual([image.height for image in received], [1, 2, 1, 2, 3, 4, 3, 4])
        self.assertEqual({image.width for image in received}, {9})
        self.assertEqual(len({id(image) for image in received}), len(received))
        for image in received:
            image.close()  # Each copy is its own picture, so each can be closed.
            with self.assertRaises(ValueError):
                image.getpixel((0, 0))

    async def test_a_preset_cannot_be_combined_with_a_document(self):
        async with self.client() as client:
            for arguments in (
                {"preset_id": 1, "document": create_document(48, 25)},
                {"preset_id": 999},
            ):
                result = await client.call_tool(
                    "catlabel_design_create", {"name": "Invalid", **arguments}
                )
                self.assertTrue(result.is_error)

    async def test_asset_import_and_portable_export(self):
        from mcp import MCPError
        from mcp.types import BlobResourceContents, TextResourceContents

        output = io.BytesIO()
        with Image.new("RGB", (3, 3), "white") as image:
            image.save(output, "PNG")
        async with self.client() as client:
            imported = await self.call(
                client,
                "catlabel_asset_import",
                base64_data=base64.b64encode(output.getvalue()).decode(),
                mime_type="image/png",
            )
            asset = imported["assets"][0]
            self.assertEqual((asset["width"], asset["height"]), (3, 3))
            document = create_document(48, 25)
            document["items"] = [{"id": "img", "type": "image", "src": asset["uri"]}]
            design = await self.call(
                client, "catlabel_design_create", name="Image export", document=document
            )
            exported = await self.call(
                client, "catlabel_design_export", design_id=design["id"]
            )
            canvas = exported["export"]["data"]["canvas_state"]
            source = canvas["items"][0]["src"]
            self.assertEqual(
                base64.b64decode(source.split(",", 1)[1]), output.getvalue()
            )
            original = await self.call(
                client, "catlabel_design_get", design_id=design["id"]
            )
            self.assertEqual(original["canvas_state"]["items"][0]["src"], asset["uri"])
            mislabelled = await self.refuse(
                client,
                "catlabel_asset_import",
                base64_data=base64.b64encode(output.getvalue()).decode(),
                mime_type="image/jpeg",
            )
            self.assertEqual(mislabelled["message"], "The data is not a JPEG picture.")
            file = await client.read_resource(exported["uri"])
            assert isinstance(file.contents[0], TextResourceContents)
            self.assertEqual(json.loads(file.contents[0].text), exported["export"])
            with self.assertRaisesRegex(MCPError, "not found") as missing:
                await client.read_resource("catlabel://artifacts/" + str(uuid.uuid4()))
            self.assertEqual(missing.exception.error.code, -32602)
            resource = await client.read_resource(asset["uri"])
            self.assertEqual(resource.contents[0].mime_type, "image/png")

            assert isinstance(resource.contents[0], BlobResourceContents)
            self.assertEqual(
                base64.b64decode(resource.contents[0].blob), output.getvalue()
            )

    async def test_an_embedded_picture_is_named_and_survives_edits(self):
        picture = "data:image/png;base64," + "QUJD" * 100_000
        drawing = "data:image/svg+xml;utf8,<svg viewBox='0 0 9 9'>" + "x" * 300
        document = create_document(48, 25)
        children = [{"id": "drawing", "type": "image", "src": drawing}]
        document["items"] = [
            {"id": "photo", "type": "image", "src": picture},
            {"id": "group", "type": "group", "children": children},
        ]
        document["pageLayouts"][0]["htmlContent"] = f'<img src="{picture}" /> A'
        document["batchRecords"] = [{"n": str(n)} for n in range(30)]
        async with self.client() as client:
            design = await self.call(
                client, "catlabel_design_create", name="Photo", document=document
            )
            shown = await client.call_tool(
                "catlabel_design_get", {"design_id": design["id"]}
            )
            self.assertLess(len(self.text(shown)), 3000)
            canvas = json.loads(self.text(shown))["canvas_state"]
            photo, group = canvas["items"]
            self.assertIn("type=image/png", photo["src"])
            self.assertEqual(len(canvas["batchRecords"]), 20)
            whole = await self.call(
                client, "catlabel_design_get", design_id=1, all_records=True
            )
            self.assertEqual(len(whole["canvas_state"]["batchRecords"]), 30)
            await self.call(
                client,
                "catlabel_design_apply",
                design_id=design["id"],
                expected_revision=1,
                operations=[
                    {"op": "update_element", "id": "photo", "patch": photo | {"x": 9}},
                    {"op": "update_element", "id": "group", "patch": group},
                ],
            )
            other = await self.refuse(
                client, "catlabel_design_create", name="Other", document=canvas
            )
            self.assertIn("not in this design", other["message"])
        saved = self.services.get_design(design["id"])["canvas_state"]
        self.assertEqual(saved["items"][0]["src"], picture)
        self.assertEqual(saved["items"][0]["x"], 9)
        self.assertEqual(saved["items"][1]["children"][0]["src"], drawing)
        self.assertIn(picture, saved["pageLayouts"][0]["htmlContent"])

    async def test_a_design_can_be_renamed_and_moved_between_categories(self):
        async with self.client() as client:
            category = functools.partial(self.call, client, "catlabel_category_upsert")
            kitchen = await category(name="Kitchen")
            spices = await category(name="Spice", parent_id=kitchen["id"])
            renamed = await category(category_id=spices["id"], name="Spices")
            self.assertEqual(renamed["parent_id"], kitchen["id"])
            moved = await category(category_id=spices["id"], parent_id=0)
            self.assertEqual((moved["name"], moved["parent_id"]), ("Spices", None))

            apply = functools.partial(
                self.call, client, "catlabel_design_apply", design_id=1
            )
            await self.call(client, "catlabel_design_create", name="Jar")
            design = await apply(
                expected_revision=1, name="Tea", category_id=spices["id"]
            )
            self.assertEqual(
                (design["name"], design["category_id"]), ("Tea", spices["id"])
            )
            design = await apply(expected_revision=2, category_id=0)
            self.assertEqual((design["name"], design["category_id"]), ("Tea", None))
            empty = await self.refuse(
                client, "catlabel_design_apply", design_id=1, expected_revision=3
            )
            self.assertEqual(empty["code"], "invalid_request")

    async def test_catalogues_are_short_and_give_details_on_request(self):
        async with self.client() as client:
            catalog = functools.partial(self.call, client, "catlabel_catalog_get")
            models = await catalog(kind="models")
            self.assertGreater(len(models["rows"]), 100)
            self.assertLess(len(json.dumps(models)), 12_000)
            found = await catalog(kind="models", query="niimbot d11")
            self.assertIn("niimbot:D11_H", [row[0] for row in found["rows"]])
            self.assertLess(len(found["rows"]), 15)
            (model,) = (await catalog(kind="models", id="niimbot:d11_h"))["models"]
            self.assertIn("capabilities", model)
            listed = (await catalog(kind="templates"))["templates"]
            jar = next(template for template in listed if template["id"] == "spice_jar")
            self.assertIn("subtitle_text", jar["params"])
            (jar,) = (await catalog(kind="templates", id="spice_jar"))["templates"]
            self.assertIn("options", jar["fields"][0])
            schema = await catalog(kind="schema")
            self.assertIn("barcode_type", schema["element_fields"]["barcode"])
            tools = await client.list_tools()
            size = len(tools.model_dump_json(by_alias=True, exclude_none=True))
            self.assertLess(size, 13_000)
            self.assertTrue(all(tool.output_schema is None for tool in tools.tools))

    async def test_failures_say_what_to_do(self):
        async with self.client() as client:
            await self.call(client, "catlabel_design_create", name="Jar")
            missing = await self.refuse(client, "catlabel_design_get", design_id=99)
            self.assertEqual(missing["code"], "not_found")
            preview = functools.partial(
                self.refuse,
                client,
                "catlabel_preview_create",
                design_id=1,
                expected_revision=1,
            )
            for error, code, retryable, text in (
                (RenderBusyError("Busy."), "renderer_busy", True, "Busy."),
                (RenderError("No picture."), "render_failed", None, "No picture."),
                (KeyError("/home/x"), "internal_error", None, "log says more"),
            ):
                with (
                    self.subTest(code),
                    patch(
                        "catlabel.services.harness.render_via_browser_async",
                        new=AsyncMock(side_effect=error),
                    ),
                    self.assertLogs("catlabel.mcp", "ERROR")
                    if code == "internal_error"
                    else contextlib.nullcontext(),
                ):
                    failure = await preview()
                self.assertEqual(
                    (failure["code"], failure.get("retryable")), (code, retryable)
                )
                self.assertIn(text, failure["message"])

    @unittest.skipIf(os.name == "nt", "Requires privileged Windows symlink acceptance")
    async def test_private_config_rejects_symlinks(self):
        from catlabel.mcp.__main__ import write_private_file

        target = self.root / "private.txt"
        write_private_file(target, b"private")
        write_private_file(target, b"private")
        link = self.root / "link"
        link.symlink_to(target)
        with self.assertRaises(RuntimeError):
            write_private_file(link, b"other")
        self.assertEqual(target.read_bytes(), b"private")
