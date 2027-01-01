from __future__ import annotations

import unittest

from playwright.sync_api import expect

from tests.browser_support import EditorTestCase


class EditorSmokeTests(EditorTestCase):
    def test_editor_opens_and_adds_text(self) -> None:
        self.page.goto(self.url)
        self.page.get_by_role("button", name="Start designing").click()
        expect(self.page.locator("canvas").first).to_be_visible()
        self.page.get_by_role("button", name="Add text").click()
        expect(self.page.get_by_role("textbox", name="Content")).to_be_visible()
        self.assertEqual(self.page_errors, [])


if __name__ == "__main__":
    unittest.main()
