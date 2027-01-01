from __future__ import annotations

import base64
import io
import unittest

from PIL import Image
from playwright.sync_api import Locator, expect

from tests.browser_support import EditorTestCase


class EditorTests(EditorTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.page.goto(self.url)
        self.page.get_by_role("button", name="Start designing").click()
        expect(self.page.locator("canvas").first).to_be_visible()

    def tearDown(self) -> None:
        self.assertEqual(self.page_errors, [])

    def _type(self, field: Locator, text: str) -> None:
        field.click()
        field.press("ControlOrMeta+a")
        field.press_sequentially(text)

    def _dark_pixels(self) -> int:
        captured = self.page.evaluate("window.__getStageB64()")
        with Image.open(io.BytesIO(base64.b64decode(captured.split(",")[-1]))) as image:
            return sum(image.convert("L").histogram()[:128])

    def test_add_text(self) -> None:
        self.page.get_by_role("button", name="Add text").click()
        expect(self.page.get_by_role("textbox", name="Content")).to_be_visible()

    def test_codes_stay_visible_without_dithering(self) -> None:
        self.page.get_by_role("button", name="QR Code", exact=True).click()
        expect(self.page.get_by_label("Size (mm)")).to_be_visible()
        dithered = self._dark_pixels()
        self.assertGreater(dithered, 500)
        self.page.get_by_role("tab", name="Canvas and printer").click()
        self.page.get_by_label("Enable Dithering").uncheck()
        self.assertEqual(self._dark_pixels(), dithered)

    def test_a_typed_position_survives_a_click_on_the_label(self) -> None:
        self.page.get_by_role("button", name="Add text").click()
        undo = self.page.get_by_role("button", name="Undo")
        # A pause ends an undo step; without it both edits would be one.
        expect(undo).to_be_enabled()
        position = self.page.get_by_label("X Pos (mm)")
        self._type(position, "-3")
        box = self.page.locator("canvas").first.bounding_box()
        assert box is not None
        self.page.mouse.click(box["x"] + 5, box["y"] + 5)
        expect(position).to_be_hidden()
        self.page.get_by_role("button", name="Text: Text").click()
        expect(position).to_have_value("-3")
        undo.click()
        self.page.get_by_role("button", name="Text: Text").click()
        expect(position).to_have_value("0")

    def test_a_polish_excel_file_fills_the_labels(self) -> None:
        self.page.get_by_role("button", name="Add text").click()
        self.page.get_by_role("textbox", name="Content").fill(
            "{{ nazwa }}, {{ cena netto }}"
        )
        self.page.get_by_role("tab", name="Batch data").click()
        self.page.get_by_role("button", name="Import CSV").click()
        dialog = self.page.get_by_role("dialog", name="Import batch data")
        rows = "Nazwa;Cena netto;Kod;\r\nMasło;1,50;7;\r\nŻur;2,00;8;\r\n"
        dialog.locator("input[type=file]").set_input_files(
            {
                "name": "ceny.csv",
                "mimeType": "text/csv",
                "buffer": rows.encode("windows-1250"),
            }
        )
        expect(dialog.get_by_role("status")).to_contain_text("2 rows")
        dialog.get_by_label("text encoding").select_option("windows-1250")
        expect(dialog.get_by_role("cell", name="Masło")).to_be_visible()
        dialog.get_by_role("button", name="Apply").click()
        for field, value in (("nazwa", "Masło"), ("cena netto", "1,50"), ("Kod", "7")):
            expect(self.page.get_by_label(f"Row 1, {field}")).to_have_value(value)

    def test_the_small_arrows_of_a_number_field_apply_at_once(self) -> None:
        self.page.get_by_role("button", name="Add text").click()
        size = self.page.get_by_label("Font Size")
        before = float(size.input_value())
        box = size.bounding_box()
        assert box is not None
        size.hover()
        self.page.mouse.click(
            box["x"] + box["width"] - 14, box["y"] + box["height"] / 2 - 4
        )
        expect(size).to_have_value(f"{before + 0.5:g}")
        self.page.keyboard.press("Escape")
        expect(size).to_have_value(f"{before + 0.5:g}")


if __name__ == "__main__":
    unittest.main()
