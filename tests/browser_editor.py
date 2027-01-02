from __future__ import annotations

import base64
import io
import re
import unittest

import pypdfium2 as pdfium
from PIL import Image
from playwright.sync_api import Locator, Position, expect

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
        self.page.get_by_role("button", name="Text", exact=True).click()
        expect(self.page.get_by_role("textbox", name="Content")).to_be_visible()

    def test_codes_stay_visible_without_dithering(self) -> None:
        self.page.get_by_role("button", name="QR code", exact=True).click()
        expect(self.page.get_by_label("Size (mm)")).to_be_visible()
        dithered = self._dark_pixels()
        self.assertGreater(dithered, 500)
        self.page.get_by_role("button", name="Choose a printer").click()
        self.page.get_by_label("Dithering").uncheck()
        self.assertEqual(self._dark_pixels(), dithered)

    def test_each_page_of_a_pdf_gets_a_label_of_its_own(self) -> None:
        document = pdfium.PdfDocument.new()
        for width, height in ((72, 36), (720, 72)):
            document.new_page(width, height).close()
        pdf = io.BytesIO()
        document.save(pdf)
        document.close()
        self.page.locator("input[type=file][accept='application/pdf']").set_input_files(
            {
                "name": "parcels.pdf",
                "mimeType": "application/pdf",
                "buffer": pdf.getvalue(),
            }
        )
        expect(
            self.page.get_by_text("2 pages added, each on a label of its own")
        ).to_be_visible()
        first = self.page.get_by_role("button", name="Image: parcels.pdf, page 1")
        expect(first).to_be_visible()
        # One inch stays one inch.
        expect(self.page.get_by_label("Width (mm)")).to_have_value("25.4")
        expect(self.page.get_by_role("button", name="Print 2 labels")).to_be_visible()
        self.page.get_by_role("button", name="Undo").click()
        expect(first).to_be_hidden()
        expect(self.page.get_by_role("button", name="Print 2 labels")).to_be_hidden()

    def test_an_exported_project_can_be_imported_after_it_was_deleted(self) -> None:
        page = self.page
        page.get_by_role("button", name="Text", exact=True).click()
        page.get_by_role("button", name="Save", exact=True).click()
        page.get_by_label("Name").fill("Backup")
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
        self._open_panel("Projects")
        row = page.get_by_role("treeitem", name="Backup")
        expect(row).to_be_visible()

        def choose(action: str) -> None:
            row.hover()
            row.get_by_role("button", name="Actions for Backup").click()
            page.get_by_role("dialog").get_by_role("button", name=action).click()

        with page.expect_download() as download:
            choose("Export")
        self.assertEqual(download.value.suggested_filename, "Backup.json")
        choose("Delete")
        page.get_by_role("button", name="Delete saved project").click()
        expect(row).to_be_hidden()
        page.locator("input[aria-label='Import project package']").set_input_files(
            download.value.path()
        )
        expect(row).to_be_visible()

    def test_an_icon_is_drawn_and_kept_small(self) -> None:
        page = self.page
        page.get_by_role("button", name="Icon", exact=True).click()
        page.get_by_label("Search by name").fill("PackageOpen")
        page.get_by_role("button", name="PackageOpen", exact=True).click()
        expect(page.get_by_label("Width (mm)")).to_be_visible()
        page.wait_for_function("window.__getStageB64")
        self.assertGreater(self._dark_pixels(), 500)
        with page.expect_request("**/api/projects*") as saved:
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_label("Name").fill("Parcel")
            page.get_by_role("dialog").get_by_role("button", name="Save").click()
        self.assertLess(len(saved.value.post_data or ""), 5000)

    def test_a_typed_position_survives_a_click_on_the_label(self) -> None:
        self.page.get_by_role("button", name="Text", exact=True).click()
        undo = self.page.get_by_role("button", name="Undo")
        # A pause ends an undo step; without it both edits would be one.
        expect(undo).to_be_enabled()
        position = self.page.get_by_label("X (mm)")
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
        self.page.get_by_role("button", name="Text", exact=True).click()
        self.page.get_by_role("textbox", name="Content").fill(
            "{{ nazwa }}, {{ cena netto }}"
        )
        self._open_panel("Data")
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
        self.page.get_by_role("button", name="Text", exact=True).click()
        size = self.page.get_by_label("Font size")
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

    def test_what_the_editor_makes_can_be_saved_and_opened_again(self) -> None:
        page = self.page
        page.get_by_role("button", name="Text", exact=True).click()
        page.get_by_role("button", name="QR code", exact=True).click()
        page.get_by_role("button", name="Text: Text").press("Shift+Space")
        page.get_by_label("Group", exact=True).click()
        page.get_by_role("button", name="Duplicate label 1").click()
        self._open_panel("Data")
        page.get_by_role("button", name="Import CSV").click()
        dialog = page.get_by_role("dialog", name="Import batch data")
        rows = "name\n" + "".join(f"Jam {number}\n" for number in range(1000))
        dialog.locator("input[type=file]").set_input_files(
            {"name": "jam.csv", "mimeType": "text/csv", "buffer": rows.encode()}
        )
        expect(dialog.get_by_role("status")).to_contain_text("1,000 rows")
        dialog.get_by_role("button", name="Apply").click()

        header = page.locator("header").first
        expect(header).to_contain_text("Unsaved changes")
        page.keyboard.press("ControlOrMeta+s")
        naming = page.get_by_role("dialog", name="Save design")
        naming.get_by_label("Name").fill("Jam")
        naming.get_by_role("button", name="Save").click()
        expect(naming).to_be_hidden()
        expect(header.get_by_role("heading", level=2)).to_have_text("Jam")
        expect(header.get_by_role("status").first).to_have_text("Saved")

        page.reload()
        expect(header.get_by_role("heading", level=2)).to_have_text("Untitled design")
        self._open_panel("Projects")
        page.get_by_role("treeitem", name="Jam").get_by_text("Jam").click()
        expect(header.get_by_role("heading", level=2)).to_have_text("Jam")
        expect(header.get_by_role("status").first).to_have_text("Saved")
        groups = page.evaluate(
            """async () => {
                const load = async path => (await fetch(path, { headers: { 'X-CatLabel-Client': '1' } })).json();
                const { projects } = await load('/api/projects/summaries');
                const { id } = projects.find(project => project.name === 'Jam');
                const project = await load(`/api/projects/${id}`);
                return project.canvas_state.items.map(item => item.children.map(child => child.id));
            }"""
        )
        self.assertEqual([len(group) for group in groups], [2, 2])
        self.assertEqual(len({child for group in groups for child in group}), 4)

    def test_work_left_unsaved_is_offered_and_new_work_is_kept_too(self) -> None:
        page = self.page
        page.on("dialog", lambda dialog: dialog.accept())
        for name in ("Text", "QR code"):
            page.get_by_role("button", name=name, exact=True).click()
            page.reload()
            expect(page.get_by_text("was kept in this browser")).to_be_visible()
        expect(page.get_by_text("1 more will be offered after this")).to_be_visible()
        page.get_by_role("button", name="Recover", exact=True).click()
        expect(page.locator("header").first).to_contain_text("Unsaved changes")
        expect(page.get_by_role("button", name="Text: Text")).to_be_hidden()
        expect(page.get_by_text("was kept in this browser")).to_be_visible()
        page.get_by_role("button", name="Discard", exact=True).click()
        expect(page.get_by_text("was kept in this browser")).to_be_hidden()

    def test_text_follows_its_box_until_somebody_types_a_size(self) -> None:
        page = self.page
        page.get_by_role("button", name="Text", exact=True).click()
        size, fit = page.get_by_label("Font size"), page.get_by_label("Fit to box")
        before = float(size.input_value())
        fit.check()
        expect(size).not_to_have_value(f"{before:g}")
        filled = float(size.input_value())
        page.get_by_role("textbox", name="Content").fill(
            "A much longer text that has to become smaller"
        )
        expect(size).not_to_have_value(f"{filled:g}")
        self.assertLess(float(size.input_value()), filled)
        self._type(size, "20")
        size.press("Tab")
        expect(fit).not_to_be_checked()
        expect(size).to_have_value("20")

    def test_an_added_date_is_that_of_the_day_it_is_printed(self) -> None:
        page = self.page
        content = page.get_by_role("textbox", name="Content")
        page.get_by_role("button", name="Date", exact=True).click()
        dialog = page.get_by_role("dialog", name="Add a date")
        dialog.get_by_role("button", name="Days ahead").click()
        dialog.get_by_label("Days from today").fill("7")
        dialog.get_by_label("Format").select_option("DD/MM/YYYY")
        dialog.get_by_role("button", name="Add to label").click()
        expect(content).to_have_value("{{ $date+7 | DD/MM/YYYY }}")
        page.get_by_role("button", name="Date", exact=True).click()
        dialog.get_by_label("Use the date of the day it is printed").uncheck()
        dialog.get_by_role("button", name="Add to label").click()
        expect(content).to_have_value(re.compile(r"^\d{4}-\d\d-\d\d$"))

    def test_a_broken_code_is_named_beside_the_rest_of_the_label(self) -> None:
        page = self.page
        page.get_by_role("region", name="Settings of the selection").get_by_text(
            "Advanced"
        ).click()
        layout = page.get_by_label("Background HTML")
        layout.fill(
            "<p>HELLO</p><style>button { display: none !important }</style>"
            "<div class='catlabel-code' data-type='barcode' data-format='ean13'"
            " data-value='tea'></div>"
        )
        problem = page.get_by_role("alert").filter(has_text="label code")
        expect(problem).to_be_visible()
        expect(page.get_by_text("HELLO", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="Undo")).to_be_visible()
        layout.fill("<p>HELLO</p>")
        expect(problem).to_be_hidden()

    def test_a_code_says_when_it_will_not_print_well(self) -> None:
        page = self.page
        page.get_by_role("button", name="Barcode", exact=True).click()
        content = page.get_by_role("textbox", name="Content")
        note = page.get_by_role("status").filter(
            has_text=re.compile("may not scan|digits")
        )
        content.fill("TEA")
        expect(note).to_be_hidden()
        content.fill("A very long text that needs far too many narrow bars")
        expect(note).to_contain_text("The bars are very thin")
        page.get_by_label("Type").select_option("ean13")
        expect(note).to_have_text("EAN-13 must be 12 or 13 digits")
        content.fill("5901234123457")
        expect(note).to_be_hidden()

    def test_the_preview_shows_the_dots_with_and_without_dithering(self) -> None:
        page = self.page
        page.get_by_role("button", name="Text", exact=True).click()
        page.get_by_role("button", name="Choose a printer").click()
        page.get_by_role("button", name="Preview in black and white").click()
        dialog = page.get_by_role("dialog", name="Preview in black and white")
        picture = dialog.get_by_role("img", name="The label as the printer draws it")
        expect(picture).to_be_visible()
        before = picture.get_attribute("src")
        dialog.get_by_label("Dithering").uncheck()
        expect(picture).not_to_have_attribute("src", str(before))
        colours = picture.evaluate(
            """async image => {
                await image.decode();
                const canvas = new OffscreenCanvas(image.naturalWidth, image.naturalHeight);
                const context = canvas.getContext('2d');
                context.drawImage(image, 0, 0);
                const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
                return [...new Set(data.filter((_, index) => index % 4 === 0))].sort();
            }"""
        )
        self.assertEqual(colours, [0, 255])
        dialog.get_by_role("button", name="Close").click()
        expect(page.get_by_label("Dithering")).not_to_be_checked()

    def test_a_switch_of_a_template_can_be_turned_back_on(self) -> None:
        page = self.page
        self._open_panel("Templates")
        page.get_by_role("button", name="Pantry / spice jar").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_label("Subtitle / details").fill("SMALL")
        dialog.get_by_role("button", name="Create label").click()
        subtitle = page.get_by_text("SMALL", exact=True)
        expect(subtitle).to_be_visible()
        switch = page.get_by_label("Include subtitle")
        switch.uncheck()
        expect(subtitle).to_be_hidden()
        switch.check()
        expect(subtitle).to_be_visible()

    def test_a_right_click_offers_what_can_be_done_with_an_element(self) -> None:
        page = self.page
        page.get_by_role("button", name="Rectangle", exact=True).click()
        items = page.get_by_role("toolbar", name="Objects on this label").locator(
            "button"
        )
        canvas = page.locator("canvas").first
        box = canvas.bounding_box()
        assert box is not None
        middle: Position = {"x": box["width"] / 2, "y": box["height"] / 2}
        page.keyboard.press("Escape")
        canvas.click(button="right", position=middle)
        page.get_by_role("menuitem", name="Copy").click()
        canvas.click(button="right", position={"x": 50, "y": 50})
        expect(page.get_by_role("menuitem", name="Delete")).to_be_hidden()
        page.get_by_role("menuitem", name="Paste").click()
        expect(items).to_have_count(2)
        page.wait_for_timeout(500)  # A pause closes a step of undo.
        canvas.click(button="right", position=middle)
        page.keyboard.press("ArrowUp")
        page.keyboard.press("Enter")
        expect(items).to_have_count(1)
        expect(page.get_by_role("menu")).to_be_hidden()
        page.get_by_role("button", name="Undo").click()
        expect(items).to_have_count(2)

    def test_a_phone_shows_the_label_above_what_is_being_edited(self) -> None:
        page = self.page
        page.set_viewport_size({"width": 390, "height": 660})
        expect(page.get_by_role("button", name="Edit", exact=True)).to_be_visible()
        self._open_panel("Add")
        page.get_by_role("button", name="Text", exact=True).click()
        page.get_by_role("textbox", name="Content").fill("TEA")
        settings = page.get_by_role("region", name="Settings of the selection")
        canvas = page.locator("canvas").first
        print_button = page.get_by_role("button", name="Print label", exact=True)
        for control in (settings, canvas, print_button):
            box = control.bounding_box()
            assert box is not None
            self.assertGreaterEqual(box["x"], 0)
            self.assertLessEqual(box["x"] + box["width"], 390)
        label, sheet = canvas.bounding_box(), settings.bounding_box()
        assert label is not None and sheet is not None
        middle = label["y"] + label["height"] / 2
        self.assertLess(150, middle)
        self.assertLess(middle + 20, sheet["y"])
        # A press on the label must not move it away under the finger.
        settings.get_by_role("button", name="Close").click()
        canvas.click(position={"x": 180, "y": 180})
        expect(page.get_by_role("button", name="Bold")).to_be_visible()
        expect(settings).to_be_hidden()

    def test_templates_keep_all_their_texts_on_every_shape_of_label(self) -> None:
        page = self.page
        self._open_panel("Templates")
        templates = page.get_by_role("region", name="Templates").get_by_role("button")
        texts = templates.locator(".auto-text").filter(has_text=re.compile(r"\w"))
        for length in ("48", "40", "55", "20", "150"):
            self._type(page.get_by_label("Height (mm)"), length)
            page.keyboard.press("Tab")
            page.wait_for_timeout(700)
            sizes = texts.evaluate_all(
                "all => all.map(text => [text.textContent.trim(),"
                " parseFloat(getComputedStyle(text).fontSize)])"
            )
            self.assertGreater(len(sizes), 20)
            self.assertEqual([text for text, size in sizes if size < 8], [], length)


if __name__ == "__main__":
    unittest.main()
