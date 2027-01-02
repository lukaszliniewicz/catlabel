from __future__ import annotations

import json
import unittest
from typing import Any

from playwright.sync_api import Page, expect

from tests.browser_support import EditorTestCase

DRAFT = "catlabel_document_draft_v1"
PAD = 40


def _box(name: str, x: int, y: int, **details: Any) -> dict[str, Any]:
    """Describe a filled square of 60 dots, which is easy to hit."""
    return {
        "id": name,
        "type": "shape",
        "shapeType": "rect",
        "fill": "black",
        "x": x,
        "y": y,
        "width": 60,
        "height": 60,
        "pageIndex": 0,
        **details,
    }


class CanvasTests(EditorTestCase):
    """Use the real mouse on a label of 384 by 384 dots."""

    def tearDown(self) -> None:
        self.assertEqual(self.page_errors, [])

    def _open(
        self,
        *items: dict[str, Any],
        page: Page | None = None,
        record: dict[str, str] | None = None,
        size: tuple[int, int] = (384, 384),
    ) -> None:
        page = page or self.page
        document = {
            "document_version": 1,
            "dpi": 203,
            "width": size[0],
            "height": size[1],
            "items": list(items),
            "pageLayouts": [],
            "batchRecords": [record or {}],
        }
        page.goto(self.url)
        page.evaluate(
            "([key, value]) => localStorage.setItem(key, value)",
            [DRAFT, json.dumps({"draft_schema": 1, "canvas_state": document})],
        )
        page.reload()
        page.get_by_role("button", name="Start designing").click()
        page.get_by_role("button", name="Recover", exact=True).click()
        if size == (384, 384):
            self._zoom_to(page, 100)
        canvas = page.locator("canvas").first
        canvas.scroll_into_view_if_needed()
        place = canvas.bounding_box()
        assert place is not None
        self.left, self.top = place["x"] + PAD, place["y"] + PAD

    def _zoom(self, page: Page) -> int:
        fit = page.get_by_role("button", name="Show the whole label")
        return int(fit.inner_text().rstrip("%"))

    def _zoom_to(self, page: Page, percent: int) -> None:
        for _ in range(20):
            zoom = self._zoom(page)
            if zoom == percent:
                return
            name = "Zoom in" if zoom < percent else "Zoom out"
            page.get_by_role("button", name=name).click()
        self.fail(f"The zoom never came to {percent}%")

    def _items(self, page: Page | None = None) -> dict[str, dict[str, Any]]:
        """Read the design from the copy that the editor keeps of unsaved work."""
        page = page or self.page
        page.wait_for_timeout(700)
        items = page.evaluate(
            "key => JSON.parse(Object.entries(localStorage)"
            ".find(([name]) => name.startsWith(key))[1]).canvas_state.items",
            DRAFT,
        )
        return {item["id"]: item for item in items}

    def _places(self) -> dict[str, tuple[float, float]]:
        return {
            name: (round(item["x"]), round(item["y"]))
            for name, item in self._items().items()
        }

    def _wait_for_frame(self) -> None:
        """Let Konva redraw, because until then it does not know what was pressed."""
        self.page.evaluate(
            "() => new Promise(done =>"
            " requestAnimationFrame(() => requestAnimationFrame(done)))"
        )

    def _click(self, x: float, y: float) -> None:
        self.page.mouse.click(self.left + x, self.top + y)
        self._wait_for_frame()

    def _drag(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        mouse = self.page.mouse
        mouse.move(self.left + start[0], self.top + start[1])
        mouse.down()
        mouse.move(self.left + end[0], self.top + end[1], steps=6)
        mouse.up()
        self._wait_for_frame()

    def test_several_elements_are_selected_and_dragged_together(self) -> None:
        self._open(_box("a", 30, 30), _box("b", 130, 30), _box("c", 230, 230))
        self._click(50, 50)
        self.page.keyboard.down("Shift")
        self._click(150, 50)
        self.page.keyboard.up("Shift")
        self.page.keyboard.down("Alt")
        self._drag((50, 50), (73, 161))
        self.page.keyboard.up("Alt")
        moved = {"a": (53, 141), "b": (153, 141), "c": (230, 230)}
        self.assertEqual(self._places(), moved)

        # A click without a drag leaves only the clicked element selected.
        self._click(70, 160)
        self.page.keyboard.press("ArrowDown")
        self.assertEqual(self._places(), {**moved, "a": (53, 142)})

        # One undo step takes the whole drag back.
        undo = self.page.get_by_role("button", name="Undo")
        undo.click()
        undo.click()
        self.assertEqual(
            self._places(), {"a": (30, 30), "b": (130, 30), "c": (230, 230)}
        )

    def test_a_selection_keeps_its_arrangement_when_it_snaps(self) -> None:
        self._open(_box("a", 30, 30), _box("b", 133, 47), _box("c", 300, 300))
        self._drag((10, 10), (210, 120))
        self._drag((50, 50), (24, 140))
        # The left edge of the selection comes within reach of the label's.
        places = self._places()
        self.assertEqual(places["a"][0], 0)
        self.assertEqual(
            (places["b"][0] - places["a"][0], places["b"][1] - places["a"][1]),
            (103, 17),
        )
        self.assertEqual(places["c"], (300, 300))

    def test_a_box_released_outside_the_canvas_still_selects(self) -> None:
        self._open(_box("a", 30, 30), _box("b", 130, 30), _box("c", 230, 230))
        self._drag((-20, -20), (600, 120))
        self.page.keyboard.press("Delete")
        self.assertEqual(list(self._items()), ["c"])

    def test_groups_and_lines_can_be_clicked_and_dragged(self) -> None:
        line = _box("line", 20, 300, shapeType="line", width=200, height=2)
        group = {
            "id": "group",
            "type": "group",
            "x": 100,
            "y": 100,
            "width": 100,
            "height": 100,
            "pageIndex": 0,
            "children": [_box("inner", 0, 0), _box("other", 40, 40)],
        }
        self._open(line, group)
        self.page.keyboard.down("Alt")
        self._drag((180, 110), (220, 60))  # Between the two children.
        self._drag((100, 304), (110, 334))  # Just below the thin line.
        self.page.keyboard.up("Alt")
        self.assertEqual(self._places(), {"line": (30, 330), "group": (140, 50)})

    def test_handles_keep_codes_square_and_groups_whole(self) -> None:
        code = _box("code", 20, 20, type="qrcode", data="tea", width=100, height=100)
        group = {
            "id": "group",
            "type": "group",
            "x": 150,
            "y": 150,
            "width": 60,
            "height": 60,
            "pageIndex": 0,
            "children": [_box("inner", 10, 10, width=40, height=40)],
        }
        line = _box("line", 20, 340, shapeType="line", width=100, height=2)
        self._open(code, group, line)
        self._click(70, 70)
        self._drag((120, 120), (170, 170))
        self._click(180, 180)
        self._drag((210, 210), (270, 270))
        self._click(70, 340)
        self._drag((120, 340), (220, 340))
        items = self._items()
        self.assertAlmostEqual(items["code"]["width"], 150, delta=3)
        self.assertEqual(items["code"]["width"], items["code"]["height"])
        inner = items["group"]["children"][0]
        self.assertAlmostEqual(items["group"]["width"], 120, delta=3)
        self.assertAlmostEqual(inner["width"], 80, delta=3)
        self.assertAlmostEqual(inner["x"], 20, delta=1)
        self.assertAlmostEqual(items["line"]["width"], 200, delta=3)
        self.assertAlmostEqual(items["line"]["height"], 2)

    def test_a_resized_text_keeps_all_lines_of_its_value(self) -> None:
        text = _box("text", 20, 20, type="text", text="{{name}}", width=100, size=20)
        del text["height"]
        self._open(text, record={"name": "A\nB"})
        self._click(30, 30)
        self._drag((120, 43), (170, 43))
        text = self._items()["text"]
        self.assertAlmostEqual(text["width"], 150, delta=3)
        self.assertAlmostEqual(text["height"], 46)

    def test_space_moves_the_page_and_not_the_elements_on_it(self) -> None:
        self._open(_box("a", 30, 30))
        page = self.page
        self._zoom_to(page, 200)
        page.mouse.click(700, 500)  # Space would press the button again.
        canvas = page.locator("canvas").first
        before = canvas.bounding_box()
        page.keyboard.down("Space")
        page.mouse.down()
        page.mouse.move(640, 430, steps=4)
        page.mouse.up()
        page.keyboard.up("Space")
        after = canvas.bounding_box()
        assert before and after
        self.assertAlmostEqual(before["y"] - after["y"], 70, delta=2)
        offset = page.evaluate(
            "() => { const [canvas] = document.querySelectorAll('canvas');"
            " return [canvas.offsetLeft, canvas.offsetTop]; }"
        )
        self.assertEqual(offset, [0, 0])
        self.assertEqual(self._places(), {"a": (30, 30)})

    def test_sizes_in_percent_become_dots_that_can_be_edited(self) -> None:
        text = {"type": "text", "text": "Tea", "size": 40, "width": "100%", "x": "5%"}
        self._open(_box("text", 0, 0) | text)
        self._click(100, 30)
        self.page.keyboard.press("ArrowRight")
        item = self._items()["text"]
        self.assertAlmostEqual(item["x"], 384 * 0.05 + 1, places=3)
        self.assertEqual(item["width"], 384)

    def test_a_tap_beside_the_elements_clears_the_selection(self) -> None:
        context = self._browser.new_context(
            viewport={"width": 1280, "height": 900}, has_touch=True
        )
        self.addCleanup(context.close)
        page = context.new_page()
        self._open(_box("a", 30, 30), page=page)
        delete = page.get_by_role("button", name="Delete", exact=True).first
        page.touchscreen.tap(self.left + 50, self.top + 50)
        expect(delete).to_be_visible()
        page.touchscreen.tap(self.left + 250, self.top + 250)
        expect(delete).to_be_hidden()

    def test_a_code_that_cannot_be_drawn_can_still_be_selected(self) -> None:
        code = _box("code", 30, 30, type="barcode", data="tea", width=200)
        self._open({**code, "barcode_type": "ean13"})
        self._click(100, 60)
        self.page.keyboard.press("Delete")
        self.assertEqual(self._items(), {})

    def test_new_elements_land_inside_a_narrow_label(self) -> None:
        self._open(size=(320, 96))
        for name in ("Text", "Barcode", "QR code"):
            self.page.get_by_role("button", name=name, exact=True).click()
        items = self._items().values()
        self.assertEqual(
            sorted(item["type"] for item in items), ["barcode", "qrcode", "text"]
        )
        for item in items:
            self.assertGreaterEqual(item["y"], 0, item)
            self.assertLessEqual(item["y"] + item["height"], 96, item)
        expect(self.page.get_by_text("not fit.")).to_be_hidden()

    def test_what_a_smaller_label_cuts_off_can_be_brought_back(self) -> None:
        code = _box("code", 200, 30, type="qrcode", data="tea", width=100, height=100)
        self._open(code, size=(320, 96))
        notice = self.page.get_by_text("One object does not fit.")
        expect(notice).to_be_visible()
        self.page.get_by_role("button", name="Fit everything on the label").click()
        expect(notice).to_be_hidden()
        fitted = self._items()["code"]
        self.assertAlmostEqual(fitted["height"], 96)
        self.assertAlmostEqual(fitted["y"], 0)

    def test_a_banner_opens_whole_and_the_wheel_zooms_at_the_pointer(self) -> None:
        self._open(_box("a", 30, 10), size=(2400, 96))
        page = self.page
        canvas = page.locator("canvas").first
        fitted = canvas.bounding_box()
        viewport = page.viewport_size
        assert fitted and viewport
        self.assertLess(fitted["width"], viewport["width"] / 2)
        x, y = fitted["x"] + 0.7 * fitted["width"], fitted["y"] + 20
        page.mouse.move(x, y)
        page.keyboard.down("Control")
        for _ in range(8):
            page.mouse.wheel(0, -100)
            self._wait_for_frame()
        page.keyboard.up("Control")
        grown = canvas.bounding_box()
        assert grown
        self.assertGreater(grown["width"], 3 * fitted["width"])
        self.assertAlmostEqual((x - grown["x"]) / grown["width"], 0.7, delta=0.01)
        page.get_by_role("button", name="Show the whole label").click()
        self.assertEqual(canvas.bounding_box(), fitted)

    def test_an_object_named_in_the_list_comes_into_view(self) -> None:
        self._open(_box("top", 160, 20), _box("end", 160, 2900), size=(384, 3000))
        page = self.page
        self._zoom_to(page, 100)
        objects = page.get_by_role("toolbar", name="Objects on this label")
        canvas = page.locator("canvas").first
        viewport = page.viewport_size
        assert viewport
        for index, middle in ((1, 2930), (0, 50)):
            objects.get_by_role("button").nth(index).click()
            self._wait_for_frame()
            label = canvas.bounding_box()
            assert label
            self.assertGreater(label["y"] + PAD + middle, 60)
            self.assertLess(label["y"] + PAD + middle, viewport["height"])

    def test_the_wheel_keeps_its_spot_above_open_settings(self) -> None:
        page = self.page
        page.set_viewport_size({"width": 800, "height": 900})
        self._open(_box("a", 20, 20))
        self._click(50, 50)
        page.get_by_role("button", name="Edit", exact=True).click()
        self._wait_for_frame()
        canvas = page.locator("canvas").first
        fitted = canvas.bounding_box()
        assert fitted
        x, y = fitted["x"] + 100, 250  # Above the settings.
        spot = (y - fitted["y"]) / fitted["height"]
        page.mouse.move(x, y)
        page.keyboard.down("Control")
        for _ in range(8):
            page.mouse.wheel(0, -100)
            self._wait_for_frame()
        page.keyboard.up("Control")
        grown = canvas.bounding_box()
        assert grown
        self.assertGreater(grown["height"], 3 * fitted["height"])
        self.assertAlmostEqual((y - grown["y"]) / grown["height"], spot, delta=0.01)


if __name__ == "__main__":
    unittest.main()
