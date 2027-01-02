from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, create_engine

from catlabel.api import routes_settings
from catlabel.api.main import seed_default_presets


class SettingsRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = create_engine(f"sqlite:///{Path(directory.name) / 'test.db'}")
        self.addCleanup(self.engine.dispose)
        SQLModel.metadata.create_all(self.engine)
        used = patch.object(routes_settings, "engine", self.engine)
        used.start()
        self.addCleanup(used.stop)
        app = FastAPI()
        app.include_router(routes_settings.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_only_the_settings_that_are_given_change(self) -> None:
        before = self.client.get("/api/settings").json()
        self.assertEqual(before["default_font"], "RobotoCondensed.ttf")
        changed = self.client.post("/api/settings", json={"default_dpi": 300})
        self.assertEqual(changed.json(), before | {"default_dpi": 300})
        self.assertEqual(self.client.get("/api/settings").json(), changed.json())
        # The editor sends everything back, with the id.
        again = self.client.post("/api/settings", json=before)
        self.assertEqual(again.json(), before)

    def test_settings_that_make_no_sense_are_refused(self) -> None:
        before = self.client.get("/api/settings").json()
        for wrong in (
            {"default_dpi": "abc"},
            {"feed_lines": -5},
            {"paper_width_mm": None},
            {"paper_width_mm": "Infinity"},
            {"default_font": ""},
            {"intended_media_type": "stone"},
        ):
            with self.subTest(**wrong):
                response = self.client.post("/api/settings", json=wrong)
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get("/api/settings").json(), before)

    def test_own_presets_can_be_deleted_and_the_supplied_ones_stay(self) -> None:
        seed_default_presets(self.engine)
        supplied = self.client.get("/api/presets").json()
        self.assertTrue(all(preset["built_in"] for preset in supplied))

        jar = {"name": "Spice jar", "width_mm": 40, "height_mm": 20}
        own = self.client.post("/api/presets", json=jar).json()
        listed = {
            p["id"]: p["built_in"] for p in self.client.get("/api/presets").json()
        }
        self.assertIs(listed[own["id"]], False)
        self.assertEqual(self.client.post("/api/presets", json=jar).status_code, 409)
        for wrong in ({"width_mm": -1}, {"height_mm": 0}, {"border": "wavy"}):
            with self.subTest(**wrong):
                response = self.client.post(
                    "/api/presets", json=jar | {"name": "Other"} | wrong
                )
                self.assertEqual(response.status_code, 422)

        for preset_id, status in ((own["id"], 200), (own["id"], 404), (1, 409)):
            response = self.client.delete(f"/api/presets/{preset_id}")
            self.assertEqual(response.status_code, status)
        self.assertEqual(self.client.get("/api/presets").json(), supplied)

    def test_an_address_needs_all_its_lines(self) -> None:
        address = {"alias": "Home", "name": "Ada", "street": "1 Lane"}
        self.assertEqual(
            self.client.post("/api/addresses", json=address).status_code, 422
        )
        address |= {"zip": "1", "city": "York", "country": "UK"}
        saved = self.client.post("/api/addresses", json=address).json()
        self.assertEqual(self.client.get("/api/addresses").json(), [saved])
        self.client.delete(f"/api/addresses/{saved['id']}")
        self.assertEqual(self.client.get("/api/addresses").json(), [])


if __name__ == "__main__":
    unittest.main()
