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

    def _model(self, model_id: str) -> dict[str, Any]:
        models = self.page.request.get(
            f"{self.url}/api/printers/supported_models",
            headers={"X-CatLabel-Client": "1"},
        ).json()["models"]
        return next(item for item in models if item["model_id"].lower() == model_id)

    def test_labels_are_prepared_sent_and_reported_beside_the_print_button(
        self,
    ) -> None:
        """Only the scan and the printer's answer are replaced."""
        page = self.page
        address = "AA:BB:CC:DD:EE:FF"
        printer = {
            **self._model("d110"),
            "name": "D110-1",
            "address": address,
            "display_address": address,
            "paired": True,
            "transport": "ble",
        }
        answers: list[dict[str, Any]] = [
            {
                "status": 503,
                "json": {
                    "detail": {
                        "message": "The printer is out of labels.",
                        "suggestion": "Load a new roll.",
                        "stage": "send",
                    }
                },
            },
            {
                "json": {
                    "status": "submitted",
                    "submitted": 2,
                    "physical_completion": "unverified",
                    "job_id": "test",
                    "message": "Sent",
                }
            },
        ]
        page.route(
            "**/api/printers/scan",
            lambda route: route.fulfill(
                json={"devices": [printer], "unrecognized": [], "failures": []}
            ),
        )
        page.route(
            "**/api/print/prepared/*/commit",
            lambda route: route.fulfill(**answers.pop()),
        )
        page.goto(self.url)
        page.get_by_role("button", name="Start designing").click()
        page.get_by_role("button", name="Print label", exact=True).click()
        panel = page.get_by_role("region", name="Print")
        panel.get_by_role("button", name="Find printers").click()
        panel.get_by_role("button", name="D110-1").click()
        panel.get_by_label("Copies").fill("2")
        panel.get_by_label("Copies").press("Enter")
        panel.get_by_role("button", name="Print 2 labels").click()
        expect(panel.get_by_text("2 labels sent to D110-1.")).to_be_visible()

        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        page.get_by_role("button", name="Print 2 labels").click()
        alert = page.get_by_role("alert")
        expect(alert).to_contain_text("The printer is out of labels.Load a new roll.")
        self.assertEqual(answers, [])
        self.assertEqual(self.page_errors, [])

    def test_changed_settings_are_stored_and_shown_again(self) -> None:
        printer = {
            **self._model("d110"),
            "address": ADDRESS,
            "transport": "offline",
        }
        remembered = {
            "catlabel_manual_printers": json.dumps([printer]),
            "catlabel_selected_offline_profile_v1": ADDRESS,
        }
        self.page.add_init_script(
            f"Object.assign(localStorage, {json.dumps(remembered)})"
        )
        self.page.goto(self.url)
        self.page.get_by_role("button", name="Start designing").click()
        choose = self.page.get_by_role("button", name=printer["name"])
        choose.click()
        darkness = self.page.get_by_label("Print darkness")
        expect(darkness.locator("option")).to_have_text(
            ["1, light", "2, normal", "3, dark"]
        )
        expect(darkness).to_have_value("2")
        darkness.select_option("3")
        expect(self.page.get_by_text("Printer settings saved.")).to_be_visible()

        stored = self._stored()
        self.assertEqual(stored["energy"], 3)
        self.assertIsNone(stored["speed"], "defaults on display must not be stored")
        self.page.reload()
        choose.click()
        expect(self.page.get_by_label("Print darkness")).to_have_value("3")
        self.assertEqual(self.page_errors, [])


if __name__ == "__main__":
    unittest.main()
