from __future__ import annotations

import base64
import io
import itertools
import json
import unittest
import urllib.request
from typing import Any

from PIL import Image, ImageChops, ImageFont, ImageOps
from playwright.sync_api import Route, expect

from catlabel.rendering.browser import DRAW_SCRIPT, OPEN_SCRIPT, READY_SCRIPT
from tests.browser_support import EditorTestCase

WIDTH, HEIGHT = 384, 120
TEXT = {"type": "text", "text": "HELLO", "width": 384, "height": 120, "size": 24}
CODE = "<div class='catlabel-code' data-type='qrcode' data-value='{}'></div>"


class RenderingTests(EditorTestCase):
    """Draw designs as agents and API prints do, without the editor."""

    def _render(
        self,
        *items: dict[str, Any],
        html: str = "",
        rows: Any = None,
        height: int = HEIGHT,
    ) -> list[Image.Image]:
        state = {
            "width": WIDTH,
            "height": height,
            "items": [
                {"id": str(index), "x": 0, "y": 0, **item}
                for index, item in enumerate(items)
            ],
            "pageLayouts": [{"pageIndex": 0, "htmlContent": html}],
        }
        rows = rows or [{}]
        self.page.goto(f"{self.url}/index.html?mode=headless")
        self.page.evaluate(READY_SCRIPT)
        design = {"canvas_state": state, "variables_collection": rows}
        self.page.evaluate(OPEN_SCRIPT, design)
        images: list[Image.Image] = []
        for index in range(len(rows)):
            label = self.page.evaluate(DRAW_SCRIPT, index)
            self.assertNotIn("error", label)
            png = base64.b64decode(label["image"].split(",")[1])
            images.append(Image.open(io.BytesIO(png)).convert("L"))
        return images

    def _ink(self, image: Image.Image) -> tuple[int, int]:
        box = ImageOps.invert(image).point([0] * 128 + [255] * 128).getbbox()
        assert box is not None
        return box[2] - box[0], box[3] - box[1]

    def _assert_same(self, first: Image.Image, second: Image.Image) -> None:
        self.assertIsNone(ImageChops.difference(first, second).getbbox())

    def _api(
        self, path: str, body: bytes | None = None, kind: str = "application/json"
    ) -> Any:
        headers = {"Content-Type": kind, "X-CatLabel-Client": "1"}
        request = urllib.request.Request(self.url + path, body, headers)
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)

    def _upload_font(self, name: str) -> None:
        # Pillow brings a font along, which looks unlike those of the system.
        font = ImageFont.load_default(20)
        assert isinstance(font, ImageFont.FreeTypeFont)
        body = (
            b'--x\r\nContent-Disposition: form-data; name="file"; filename="'
            + name.encode()
            + b'"\r\nContent-Type: font/ttf\r\n\r\n'
            + font.font_bytes
            + b"\r\n--x--\r\n"
        )
        self._api("/api/fonts", body, "multipart/form-data; boundary=x")

    def _hold_back(self, address: str, seconds: int) -> None:
        def answer(route: Route) -> None:
            self.page.wait_for_timeout(1000 * seconds)
            route.continue_()

        self.page.unroute_all()
        self.page.route(address, answer)

    def _choose_default_font(self, name: str) -> None:
        settings = self._api("/api/settings") | {"default_font": name}
        self._api("/api/settings", json.dumps(settings).encode())

    def test_text_that_follows_its_box_fills_it(self) -> None:
        fitted = TEXT | {"fit_to_width": True}
        group = {"type": "group", "width": 384, "height": 120}
        for name, item, least, most in (
            ("plain", fitted, 300, 384),
            ("italic", fitted | {"italic": True}, 280, 384),
            ("padded", fitted | {"padding": 20}, 230, 344),
            ("in a group", group | {"children": [fitted | {"id": "a"}]}, 300, 384),
        ):
            with self.subTest(name):
                width, height = self._ink(self._render(item)[0])
                self.assertGreater(width, least)
                self.assertLessEqual(width, most)
                self.assertLess(height, 120)

    def test_every_row_gets_the_size_that_suits_the_longest(self) -> None:
        item = TEXT | {"text": "{{ name }}", "fit_to_width": True, "no_wrap": True}
        rows = [{"name": "TEA"}, {"name": "A MUCH LONGER NAME FOR TEA"}]
        short, long = self._render(item, rows=rows)
        self.assertAlmostEqual(self._ink(short)[1], self._ink(long)[1], delta=1)
        self.assertGreater(self._ink(long)[0], 330)

    def test_html_text_grows_with_and_without_a_marked_box(self) -> None:
        text = "<div class='auto-text'>HELLO</div>"
        column = "display:flex;flex-direction:column;height:100%"
        row = f"<div style='flex:1;min-height:0;overflow:hidden'>{text}</div>"
        for name, html in (
            ("marked", f"<div class='bound-box'>{text}</div>"),
            ("alone", text),
            ("in a plain element", f"<section><div>{text}</div></section>"),
            ("in two rows", f"<div style='{column}'>{row}{row}</div>"),
            ("twice without rows", text + text),
        ):
            with self.subTest(name):
                width, height = self._ink(self._render(html=html)[0])
                self.assertGreater(height, 60)
                self.assertLessEqual(height, 120)
                self.assertGreater(width, 100)

    def test_a_value_with_quotes_reaches_the_code_whole(self) -> None:
        value = '1/2" bolt <M8>'
        expected = self._render(html=CODE.format("1/2&quot; bolt &lt;M8&gt;"))[0]
        rendered = self._render(html=CODE.format("{{ name }}"), rows=[{"name": value}])
        self._assert_same(rendered[0], expected)

    def _assert_whole_dots(self, image: Image.Image, least: int) -> None:
        self.assertEqual(sum(image.histogram()[1:255]), 0, "no grey edges")
        for line in (image, image.transpose(Image.Transpose.TRANSPOSE)):
            row = line.crop((0, line.height // 2, line.width, line.height // 2 + 1))
            runs = [len(list(dots)) for _, dots in itertools.groupby(row.tobytes())]
            self.assertTrue(all(run % least == 0 for run in runs[1:-1]), runs)

    def test_codes_are_drawn_in_whole_dots(self) -> None:
        place = {"x": 10.5, "y": 7.5, "height": 100}
        bars = {"type": "barcode", "data": "SKU-0012", "width": 300.4}
        squares = {"type": "qrcode", "data": "https://example.com", "width": 100}
        for name, item, least in (("bars", bars, 2), ("squares", squares, 3)):
            for turn, position in ((0, place), (90, place | {"x": 150.5})):
                with self.subTest(name, turn=turn):
                    turned = item | position | {"rotation": turn}
                    image = self._render(turned, height=WIDTH)[0]
                    self._assert_whole_dots(image, least)
        column = "<div style='display:flex;height:100%;padding:3.3px'>{}</div>"
        html = column.format(f"<div class='bound-box'>{CODE.format('tea')}</div>")
        self._assert_whole_dots(self._render(html=html)[0], 4)

    def test_labels_are_drawn_in_a_tab_that_is_not_in_view(self) -> None:
        text = f"<div class='auto-text'>HELLO</div>{CODE.format('tea')}"
        expected = self._render(TEXT, html=text)[0]
        self.page.add_init_script(
            "Object.defineProperty(document, 'hidden', { get: () => true });"
            "window.requestAnimationFrame = () => 0;"
        )
        self._assert_same(self._render(TEXT, html=text)[0], expected)

    def test_a_picture_from_a_website_is_explained(self) -> None:
        source = "https://example.com/a.png"
        for name, items, html in (
            ("element", [{"type": "image", "src": source, "width": 90}], ""),
            ("HTML", [], f"<img src='{source}'>"),
        ):
            with (
                self.subTest(name),
                self.assertRaisesRegex(AssertionError, "from websites"),
            ):
                self._render(*items, html=html)

    def test_fonts_of_any_name_and_the_chosen_default_are_used(self) -> None:
        name = "Łódź+Sans (1).ttf"
        plain = self._render(TEXT | {"size": 80, "font": "arial.ttf"})[0]
        self._upload_font(name)
        named = self._render(TEXT | {"size": 80, "font": name})[0]
        self.assertIsNotNone(ImageChops.difference(plain, named).getbbox())
        self._choose_default_font(name)
        self._assert_same(self._render(TEXT | {"size": 80})[0], named)
        text = "<p style='margin:0;font-size:80px;font-weight:700'>HELLO</p>"
        self.assertEqual(self._ink(self._render(html=text)[0])[0], self._ink(named)[0])

    def test_the_editor_measures_with_the_font_that_it_shows(self) -> None:
        self._upload_font("Late.ttf")
        item = TEXT | {"id": "a", "x": 0, "y": 0, "fit_to_width": True, "no_wrap": True}
        document = {
            "document_version": 1,
            "dpi": 203,
            "width": WIDTH,
            "height": HEIGHT,
            "items": [item],
            "pageLayouts": [],
        }
        self._api(
            "/api/projects",
            json.dumps({"name": "Fonts", "canvas_state": document}).encode(),
        )
        page = self.page
        sizes = []
        for font, delay in (("arial.ttf", 0), ("Late.ttf", 0), ("Late.ttf", 1)):
            self._choose_default_font(font)
            self._hold_back("**/Late.ttf", delay)
            page.goto(self.url)
            if not sizes:
                page.get_by_role("button", name="Start designing").click()
            self._open_panel("Projects")
            page.get_by_role("treeitem", name="Fonts").get_by_text("Fonts").click()
            page.get_by_role("button", name="Text: HELLO").click()
            page.wait_for_timeout(300 + 1500 * delay)
            sizes.append(page.get_by_label("Font size").input_value())
            expect(
                page.locator("header").first.get_by_role("status").first
            ).to_have_text("Saved")
            expect(page.get_by_role("button", name="Undo")).to_be_disabled()
        self.assertNotEqual(sizes[0], sizes[1])
        self.assertEqual(sizes[1], sizes[2])

    def test_a_failure_names_the_row(self) -> None:
        item = {"type": "barcode", "data": "{{ sku }}", "width": 200, "height": 60}
        with self.assertRaisesRegex(AssertionError, "Row 2, label 1"):
            self._render(item, rows=[{"sku": "A1"}, {"sku": ""}])


if __name__ == "__main__":
    unittest.main()
