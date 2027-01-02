from __future__ import annotations

import asyncio
import base64
import os
import sys
import types
import unittest
from collections.abc import Callable
from contextlib import ExitStack
from io import BytesIO
from unittest.mock import AsyncMock, patch

from PIL import Image

from catlabel.core.resource_limits import ResourceLimitError
from catlabel.rendering import browser

HEADLESS_URL = "http://127.0.0.1:8123/index.html?mode=headless"
TWO_PAGES = {"pageLayouts": [{"pageIndex": 0}, {"pageIndex": 1}]}


def _png(color: str = "white") -> str:
    with Image.new("RGB", (3, 2), color) as image, BytesIO() as output:
        image.save(output, format="PNG")
        encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


class FakePlaywright:
    """Stands in for Playwright and everything that it starts."""

    def __init__(self) -> None:
        self.status = 200
        self.answer: Callable[[int], object] = lambda _index: {"image": _png()}
        self.start_gate: asyncio.Event | None = None
        self.starting = asyncio.Event()
        self.start_errors: list[Exception] = []
        self.draw_gate: asyncio.Event | None = None
        self.draw_seconds = 0.0
        self.windows_hang = False
        self.starts = 0
        self.stops = 0
        self.browsers: list[FakeBrowser] = []
        self.windows: list[FakeWindow] = []
        self.opened: list[object] = []
        self.drawn: list[int] = []
        self.drawing = asyncio.Event()

    def install(self) -> ExitStack:
        package = types.ModuleType("playwright")
        package.__path__ = []  # type: ignore[attr-defined]
        module = types.ModuleType("playwright.async_api")
        module.async_playwright = lambda: self  # type: ignore[attr-defined]
        stack = ExitStack()
        stack.enter_context(
            patch.dict(
                sys.modules, {"playwright": package, "playwright.async_api": module}
            )
        )
        stack.enter_context(
            patch.dict(os.environ, {"CATLABEL_HEADLESS_URL": HEADLESS_URL})
        )
        return stack

    async def start(self) -> FakePlaywright:
        return self

    @property
    def chromium(self) -> FakePlaywright:
        return self

    async def launch(self, *, headless: bool) -> FakeBrowser:
        assert headless
        self.starts += 1
        self.starting.set()
        if self.start_gate is not None:
            await self.start_gate.wait()
        if self.start_errors:
            raise self.start_errors.pop()
        self.browsers.append(FakeBrowser(self))
        return self.browsers[-1]

    async def stop(self) -> None:
        self.stops += 1

    async def __aexit__(self, *_error: object) -> None:
        await self.stop()


class FakeBrowser:
    def __init__(self, playwright: FakePlaywright) -> None:
        self.playwright = playwright
        self.closed = asyncio.Event()

    def is_connected(self) -> bool:
        return not self.closed.is_set()

    async def new_context(self, **_options: object) -> FakeWindow:
        window = FakeWindow(self)
        self.playwright.windows.append(window)
        return window

    async def close(self) -> None:
        self.closed.set()


class FakeWindow:
    def __init__(self, owner: FakeBrowser) -> None:
        self.owner = owner
        self.playwright = owner.playwright
        self.closed = False

    async def route(self, _pattern: str, _handler: object) -> None:
        pass

    async def new_page(self) -> FakeWindow:
        return self

    def set_default_timeout(self, timeout: float) -> None:
        assert timeout == 0

    async def goto(self, url: str, *, wait_until: str) -> object:
        assert (url, wait_until) == (HEADLESS_URL, "domcontentloaded")
        return types.SimpleNamespace(status=self.playwright.status)

    async def evaluate(self, script: str, argument: object = None) -> object:
        if script == browser.READY_SCRIPT:
            return None
        if script == browser.OPEN_SCRIPT:
            self.playwright.opened.append(argument)
            return None
        assert script == browser.DRAW_SCRIPT
        assert isinstance(argument, int)
        return await self._draw(argument)

    async def _draw(self, index: int) -> object:
        self.playwright.drawing.set()
        await asyncio.sleep(self.playwright.draw_seconds)
        gate = self.playwright.draw_gate
        if gate is not None:
            waits = [
                asyncio.create_task(event.wait()) for event in (gate, self.owner.closed)
            ]
            try:
                await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for wait in waits:
                    wait.cancel()
        if self.owner.closed.is_set():
            raise RuntimeError("Target page, context or browser has been closed")
        self.playwright.drawn.append(index)
        return self.playwright.answer(index)

    async def close(self) -> None:
        if self.playwright.windows_hang:
            await asyncio.Event().wait()
        self.closed = True


class BrowserRendererTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.playwright = FakePlaywright()
        self.renderer = browser.BrowserRenderer()
        installed = self.playwright.install()
        self.addCleanup(installed.close)
        self.addAsyncCleanup(self.renderer.close)

    def _limits(self, **seconds: float) -> None:
        for name, value in seconds.items():
            limit = patch.object(browser, name, value)
            limit.start()
            self.addCleanup(limit.stop)

    async def test_labels_are_fetched_one_by_one_and_copies_are_made_here(self) -> None:
        colors = ["red", "lime", "blue", "black"]
        self.playwright.answer = lambda index: {"image": _png(colors[index])}
        design = {**TWO_PAGES, "isRotated": True}
        rows = [{"n": "1"}, {"n": "2"}]
        images = await self.renderer.render(design, rows, copies=2)
        self.assertEqual(
            self.playwright.opened,
            [{"canvas_state": design, "variables_collection": rows}],
        )
        self.assertEqual(self.playwright.drawn, [0, 1, 2, 3])
        red, green, blue, black = (255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0)
        self.assertEqual(
            [image.getpixel((0, 0)) for image in images],
            [red, green, red, green, blue, black, blue, black],
        )
        self.assertEqual({image.size for image in images}, {(2, 3)})
        self.assertTrue(self.playwright.windows[0].closed)

    async def test_the_reason_why_a_label_failed_is_passed_on(self) -> None:
        self.playwright.answer = lambda _index: {"error": "Row 2: no picture"}
        with self.assertRaisesRegex(browser.RenderError, "Row 2: no picture"):
            await self.renderer.render({}, [{}])
        self.assertTrue(self.playwright.windows[0].closed)

    async def test_two_renders_run_two_wait_and_a_fifth_is_refused(self) -> None:
        self.playwright.draw_gate = gate = asyncio.Event()
        renders = [asyncio.create_task(self.renderer.render({}, [])) for _ in range(4)]
        await asyncio.wait_for(self.playwright.drawing.wait(), 1)
        with self.assertRaises(browser.RenderBusyError):
            await self.renderer.render({}, [])
        self.assertEqual(len(self.playwright.windows), 2)
        gate.set()
        await asyncio.gather(*renders)
        self.assertEqual(len(self.playwright.windows), 4)
        self.assertEqual(self.playwright.starts, 1)

    async def test_a_render_that_gets_no_turn_reports_a_busy_renderer(self) -> None:
        self.playwright.draw_gate = gate = asyncio.Event()
        active = [asyncio.create_task(self.renderer.render({}, [])) for _ in range(2)]
        await asyncio.wait_for(self.playwright.drawing.wait(), 1)
        with (
            patch.object(browser, "RENDER_SECONDS", 0.02),
            self.assertRaises(browser.RenderBusyError),
        ):
            await self.renderer.render({}, [])
        gate.set()
        await asyncio.gather(*active)

    async def test_a_stuck_label_fails_and_the_next_one_works(self) -> None:
        self._limits(LABEL_SECONDS=0.05)
        self.playwright.draw_gate = asyncio.Event()
        with self.assertRaisesRegex(TimeoutError, "1 label stopped making progress"):
            await self.renderer.render({}, [{}])
        self.assertTrue(self.playwright.windows[0].closed)
        self.playwright.draw_gate = None
        self.assertEqual(len(await self.renderer.render({}, [{}])), 1)
        self.assertEqual(self.playwright.starts, 1)

    async def test_every_finished_label_gives_the_next_one_its_own_time(self) -> None:
        self._limits(LABEL_SECONDS=0.4)
        self.playwright.draw_seconds = 0.15
        self.assertEqual(len(await self.renderer.render({}, [{}] * 4)), 4)
        self._limits(RENDER_SECONDS=0.3)
        with self.assertRaisesRegex(TimeoutError, "4 labels stopped making progress"):
            await self.renderer.render({}, [{}] * 4)

    async def _until(self, condition: Callable[[], bool]) -> None:
        async with asyncio.timeout(1):
            while not condition():
                await asyncio.sleep(0)

    async def test_a_cancelled_render_closes_its_window(self) -> None:
        self.playwright.draw_gate = asyncio.Event()
        render = asyncio.create_task(self.renderer.render({}, [{}]))
        await asyncio.wait_for(self.playwright.drawing.wait(), 1)
        render.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await render
        self.assertTrue(self.playwright.windows[0].closed)

    async def test_a_browser_that_stops_answering_is_replaced(self) -> None:
        self._limits(CLEANUP_SECONDS=0.02)
        self.playwright.windows_hang = True
        with self.assertLogs(browser.logger, "WARNING"):
            # The labels were drawn, so they are not lost.
            self.assertEqual(len(await self.renderer.render({}, [{}])), 1)
        self.playwright.windows_hang = False
        self.assertEqual(len(await self.renderer.render({}, [{}])), 1)
        self.assertEqual(self.playwright.starts, 2)
        self.assertTrue(self.playwright.browsers[0].closed.is_set())

    async def test_a_browser_that_has_gone_is_replaced(self) -> None:
        await self.renderer.render({}, [{}])
        self.playwright.browsers[0].closed.set()
        self.assertEqual(len(await self.renderer.render({}, [{}])), 1)
        self.assertEqual(self.playwright.starts, 2)

    async def test_a_slow_start_serves_the_render_after_the_one_that_gave_up(
        self,
    ) -> None:
        self.playwright.start_gate = gate = asyncio.Event()
        first = asyncio.create_task(self.renderer.render({}, [{}]))
        await asyncio.wait_for(self.playwright.starting.wait(), 1)
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        second = asyncio.create_task(self.renderer.render({}, [{}]))
        await self._until(lambda: self.renderer._admitted == 1)
        gate.set()
        self.assertEqual(len(await second), 1)
        self.assertEqual(self.playwright.starts, 1)

    async def test_a_failed_start_is_tried_again(self) -> None:
        self.playwright.start_errors = [RuntimeError("no display")]
        with self.assertRaisesRegex(RuntimeError, "no display"):
            await self.renderer.render({}, [{}])
        self.assertEqual(len(await self.renderer.render({}, [{}])), 1)

        await self.renderer.close()
        self._limits(BROWSER_START_SECONDS=0.02)
        self.playwright.start_gate = gate = asyncio.Event()
        renderer = browser.BrowserRenderer()
        with self.assertRaisesRegex(TimeoutError, "did not start"):
            await renderer.render({}, [{}])
        gate.set()
        self.assertEqual(len(await renderer.render({}, [{}])), 1)
        await renderer.close()

    async def test_closing_ends_what_is_drawn_and_stops_the_browser(self) -> None:
        self.playwright.draw_gate = asyncio.Event()
        render = asyncio.create_task(self.renderer.render({}, [{}]))
        await asyncio.wait_for(self.playwright.drawing.wait(), 1)
        await self.renderer.close()
        with self.assertRaises(browser.RendererStoppedError):
            await render
        with self.assertRaises(browser.RendererStoppedError):
            await self.renderer.render({}, [{}])
        self.assertTrue(self.playwright.browsers[0].closed.is_set())
        self.assertEqual(self.playwright.stops, 1)

    async def test_a_browser_that_starts_during_shutdown_is_closed(self) -> None:
        self.playwright.start_gate = gate = asyncio.Event()
        render = asyncio.create_task(self.renderer.render({}, [{}]))
        await asyncio.wait_for(self.playwright.starting.wait(), 1)
        closing = asyncio.create_task(self.renderer.close())
        await self._until(lambda: self.renderer._closed)
        gate.set()
        await closing
        with self.assertRaises(browser.RendererStoppedError):
            await render
        self.assertTrue(self.playwright.browsers[0].closed.is_set())
        self.assertEqual(self.playwright.stops, 1)

    async def test_the_page_must_be_there_and_the_label_within_limits(self) -> None:
        self.playwright.status = 503
        with self.assertRaisesRegex(RuntimeError, "expected HTTP 200"):
            await self.renderer.render({}, [{}])
        with self.assertRaises(ResourceLimitError):
            await self.renderer.render({"width": 10000, "height": 10000}, [{}])
        self.assertEqual(self.playwright.drawn, [])


class PageAddressTests(unittest.IsolatedAsyncioTestCase):
    def test_the_page_must_be_on_this_computer(self) -> None:
        for host in ("127.0.0.1", "localhost", "[::1]"):
            url = f"http://{host}:8765/index.html?mode=headless"
            with (
                self.subTest(url=url),
                patch.dict(os.environ, {"CATLABEL_HEADLESS_URL": url}),
            ):
                self.assertEqual(browser._headless_url(), url)
        elsewhere = "http://example.com/index.html?mode=headless"
        with (
            patch.dict(os.environ, {"CATLABEL_HEADLESS_URL": elsewhere}),
            self.assertRaisesRegex(RuntimeError, "must use http://127.0.0.1"),
        ):
            browser._headless_url()

    async def _treatment(self, page: str, requested: str) -> str:
        route = types.SimpleNamespace(
            request=types.SimpleNamespace(url=requested),
            continue_=AsyncMock(),
            abort=AsyncMock(),
        )
        await browser._own_requests_only(page)(route)
        return "blocked" if route.abort.await_count else "allowed"

    async def test_only_the_page_and_its_own_server_are_reached(self) -> None:
        plain = "http://127.0.0.1:80/index.html?mode=headless"
        custom = "http://127.0.0.1:8123/index.html"
        for page, requested, outcome in (
            (plain, "http://127.0.0.1/index.html?mode=headless", "allowed"),
            (custom, "http://127.0.0.1:8123/assets/index.js", "allowed"),
            (custom, "data:image/png;base64,AA==", "allowed"),
            (custom, "http://127.0.0.1/index.html", "blocked"),
            (custom, "http://example.com:8123/logo.png", "blocked"),
            (plain, "https://127.0.0.1/index.html", "blocked"),
        ):
            with self.subTest(page=page, requested=requested):
                self.assertEqual(await self._treatment(page, requested), outcome)


if __name__ == "__main__":
    unittest.main()
