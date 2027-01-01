from __future__ import annotations

import asyncio
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from PIL import Image, ImageOps
from sqlalchemy import create_engine
from sqlmodel import SQLModel

from catlabel.rendering.template import close_browser_renderer
from catlabel.services import printers, projects
from catlabel.services.artifacts import ArtifactStore
from catlabel.services.documents import create_document
from catlabel.services.harness import HarnessServices
from catlabel.transport.bluetooth.types import DeviceTransport
from tests.browser_support import ServerTestCase

PRINTER = SimpleNamespace(
    name="D11-1234",
    address="AA:BB:CC:DD:EE:FF",
    paired=True,
    transport=DeviceTransport.BLE,
)


def _ink(image: Image.Image) -> tuple[int, int, int, int]:
    with image.convert("L") as grey, ImageOps.invert(grey) as inverted:
        box = inverted.point([255 * (value > 128) for value in range(256)]).getbbox()
    assert box is not None
    return box


class AgentPrintTests(ServerTestCase):
    def test_rotated_label_reaches_the_driver_turned_once(self) -> None:
        """Use the real renderer; only the printer is replaced."""
        address = f"{self.url}/index.html?mode=headless"
        with (
            tempfile.TemporaryDirectory(prefix="catlabel-agent-") as directory,
            patch.dict(os.environ, {"CATLABEL_HEADLESS_URL": address}),
        ):
            shown, received = asyncio.run(self._print(Path(directory)))
        self.assertEqual(shown.size, (320, 96))
        self.assertEqual(received.size, (96, 320))
        # The bar is at the left of the label, so it must arrive at the bottom.
        self.assertLess(_ink(shown)[2], 60)
        self.assertGreater(_ink(received)[1], 260)

    async def _print(self, root: Path) -> tuple[Image.Image, Image.Image]:
        received: list[Image.Image] = []

        async def driver(
            _address: str, prepare: Any, *_args: Any, **options: Any
        ) -> dict[str, Any]:
            await options["on_delivery_start"]()
            received.extend(await prepare())
            return {"success": True, "count": 1, "delivery": "submitted"}

        engine = create_engine(
            f"sqlite:///{root / 'app.db'}", connect_args={"check_same_thread": False}
        )
        SQLModel.metadata.create_all(engine)
        artifacts = ArtifactStore(engine, root / "artifacts")
        services = HarnessServices(engine, artifacts, principal="browser-test")
        document = create_document(40, 12, is_rotated=True)
        document["items"] = [
            {
                "id": "bar",
                "type": "shape",
                "shapeType": "rect",
                "x": 10,
                "y": 10,
                "width": 30,
                "height": 70,
                "fill": "black",
                "pageIndex": 0,
            }
        ]
        try:
            design = projects.create_project(
                projects.ProjectCreate(name="Rotated", canvas_state=document),
                db_engine=engine,
            )
            assert design.id is not None
            preview = await services.preview(design.id, design.revision)
            page = artifacts.read_bytes(preview["artifacts"][0]["id"])
            shown = Image.open(io.BytesIO(page))
            shown.load()
            with (
                patch.object(printers, "scanned_devices_cache", [PRINTER]),
                patch("catlabel.services.harness.execute_owned_print_jobs", new=driver),
            ):
                plan = await services.prepare(
                    preview["preview_id"], preview["preview_hash"], PRINTER.address
                )
                job = await services.jobs.start(
                    plan["id"], plan["plan_hash"], "once", "browser-test"
                )
                while job["state"] in {"accepted", "sending"}:
                    await asyncio.sleep(0.05)
                    job = services.jobs.job_get(job["id"], "browser-test")
            self.assertEqual(job["state"], "submitted", job)
            return shown, received[0]
        finally:
            await services.jobs.close()
            await close_browser_renderer()
            artifacts.close()
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
