from __future__ import annotations

import json
import unittest
from typing import Any

from playwright.sync_api import expect

from tests.browser_support import EditorTestCase

ADDRESS = "offline-test-printer"


class PrinterSettingsTests(EditorTestCase):
    def _stored(self) -> dict[str, Any]:
        response = self.page.request.get(
            f"{self.url}/api/printers/{ADDRESS}/profile",
            headers={"X-CatLabel-Client": "1"},
        )
        return response.json()

    def test_changed_settings_are_stored_and_shown_again(self) -> None:
        models = self.page.request.get(
            f"{self.url}/api/printers/supported_models",
            headers={"X-CatLabel-Client": "1"},
        ).json()["models"]
        model = next(item for item in models if item["model_id"].lower() == "d110")
        printer = {**model, "address": ADDRESS, "transport": "offline"}
        remembered = {
            "catlabel_manual_printers": json.dumps([printer]),
            "catlabel_selected_offline_profile_v1": ADDRESS,
        }
        self.page.add_init_script(
            f"Object.assign(localStorage, {json.dumps(remembered)})"
        )
        self.page.goto(self.url)
        self.page.get_by_role("button", name="Start designing").click()
        darkness = self.page.get_by_label("Print darkness")
        expect(darkness.locator("option")).to_have_text(
            ["1 - Light", "2 - Normal", "3 - Dark"]
        )
        expect(darkness).to_have_value("2")
        darkness.select_option("3")
        expect(self.page.get_by_text("Printer settings saved.")).to_be_visible()

        stored = self._stored()
        self.assertEqual(stored["energy"], 3)
        self.assertIsNone(stored["speed"], "defaults on display must not be stored")
        self.page.reload()
        expect(self.page.get_by_label("Print darkness")).to_have_value("3")
        self.assertEqual(self.page_errors, [])


if __name__ == "__main__":
    unittest.main()
