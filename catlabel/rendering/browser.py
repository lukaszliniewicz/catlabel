"""Draws labels in a headless browser, with the same code as the editor."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

from PIL import Image

from ..core.resource_limits import validate_render_budget
from .image_payload import decode_image_payloads
from .owned_decode import add_copies, decode_owned

logger = logging.getLogger(__name__)

MAX_ADMITTED_RENDERS = 4
MAX_ACTIVE_RENDERS = 2
# A large batch may take minutes, but a label that is stuck should fail soon.
LABEL_SECONDS = 30.0
RENDER_SECONDS = 600.0
BROWSER_START_SECONDS = 60.0
CLEANUP_SECONDS = 4.0

# The editor's security policy forbids eval, which Playwright's own waiting uses.
READY_SCRIPT = """() => new Promise((resolve) => {
  const look = () => window.__CATLABEL_RENDERER__ ? resolve() : setTimeout(look, 10);
  look();
})"""
OPEN_SCRIPT = "(design) => window.__CATLABEL_RENDERER__.open(design)"
DRAW_SCRIPT = "(index) => window.__CATLABEL_RENDERER__.draw(index)"


class RenderError(RuntimeError):
    """A label could not be drawn. The message says why, for people."""


class RenderBusyError(RuntimeError):
    """Too many labels are being drawn already."""


class RendererStoppedError(RuntimeError):
    """CatLabel is shutting down."""

    def __init__(self, message: str = "The label browser is shutting down.") -> None:
        super().__init__(message)


def _headless_url() -> str:
    configured = os.environ.get("CATLABEL_HEADLESS_URL")
    if configured is None:
        port_text = os.environ.get("CATLABEL_PORT", "8000")
        try:
            port = int(port_text)
        except ValueError as exc:
            raise RuntimeError("CATLABEL_PORT must be a valid TCP port.") from exc
        if not 1 <= port <= 65535:
            raise RuntimeError("CATLABEL_PORT must be a valid TCP port.")
        configured = f"http://127.0.0.1:{port}/index.html?mode=headless"

    try:
        parsed = urlsplit(configured)
        hostname = parsed.hostname
        port = parsed.port
        query = parse_qs(parsed.query, keep_blank_values=True)
    except ValueError as exc:
        raise RuntimeError(
            "CATLABEL_HEADLESS_URL is not a valid loopback URL."
        ) from exc

    if (
        parsed.scheme != "http"
        or hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path != "/index.html"
        or query.get("mode") != ["headless"]
        or parsed.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise RuntimeError(
            "CATLABEL_HEADLESS_URL must use http://127.0.0.1, localhost, or [::1], "
            "with /index.html?mode=headless."
        )
    return configured


def _own_requests_only(page_url: str) -> Callable[[Any], Awaitable[None]]:
    page = urlsplit(page_url)

    async def handle(route: Any) -> None:
        requested = urlsplit(route.request.url)
        if requested.scheme in {"data", "blob"} or (
            requested.scheme == page.scheme
            and requested.hostname == page.hostname
            # Browsers leave the standard port out of an address.
            and (requested.port or 80) == (page.port or 80)
        ):
            await route.continue_()
        else:
            await route.abort("blockedbyclient")

    return handle


@dataclass(frozen=True)
class _Browser:
    """A running browser and the Playwright driver that started it."""

    driver: Any
    chromium: Any

    async def close(self) -> None:
        for stop in (self.chromium.close, self.driver.stop):
            try:
                async with asyncio.timeout(CLEANUP_SECONDS):
                    await stop()
            except Exception as exc:
                logger.warning("The label browser did not stop cleanly: %r", exc)


class BrowserRenderer:
    """Shares one browser between renders and replaces it when it stops answering."""

    def __init__(self) -> None:
        self._slots = asyncio.Semaphore(MAX_ACTIVE_RENDERS)
        self._admitted = 0
        self._browser: _Browser | None = None
        self._starting: asyncio.Task[_Browser] | None = None
        self._background: set[asyncio.Task[Any]] = set()
        self._closed = False

    async def render(
        self,
        canvas_state: dict[str, Any],
        variables_collection: list[dict[str, str]],
        copies: int = 1,
    ) -> list[Image.Image]:
        canvas_state = canvas_state or {}
        records = variables_collection or [{}]
        validate_render_budget(canvas_state, records=len(records), copies=copies)
        # Copies look the same, so draw each label once and repeat it afterwards.
        labels, _ = validate_render_budget(canvas_state, records=len(records), copies=1)
        url = _headless_url()
        if self._admitted >= MAX_ADMITTED_RENDERS:
            raise RenderBusyError("The browser renderer is busy. Retry shortly.")
        self._admitted += 1
        try:
            async with self._slot():
                browser = await self._running_browser()
                images = await self._draw(browser, url, canvas_state, records, labels)
            return await decode_owned(
                lambda: add_copies(images, labels // len(records), copies)
            )
        except TimeoutError as exc:
            if str(exc):
                raise
            raise TimeoutError(
                f"Preparing {labels} label{'s' if labels != 1 else ''} "
                "stopped making progress."
            ) from exc
        except Exception as exc:
            if self._closed:  # Closing the browser ends what it was drawing.
                raise RendererStoppedError from exc
            raise
        finally:
            self._admitted -= 1

    @asynccontextmanager
    async def _slot(self) -> AsyncIterator[None]:
        try:
            # Large batches ahead may take minutes, without being stuck.
            async with asyncio.timeout(RENDER_SECONDS):
                await self._slots.acquire()
        except TimeoutError as exc:
            raise RenderBusyError(
                "The browser renderer is busy. Retry shortly."
            ) from exc
        try:
            yield
        finally:
            self._slots.release()

    async def _draw(
        self,
        browser: _Browser,
        url: str,
        canvas_state: dict[str, Any],
        records: list[dict[str, str]],
        labels: int,
    ) -> list[Image.Image]:
        loop = asyncio.get_running_loop()
        latest = loop.time() + RENDER_SECONDS
        rotate = bool(canvas_state.get("isRotated"))
        images: list[Image.Image] = []
        async with (
            self._window(browser) as window,
            asyncio.timeout(LABEL_SECONDS) as patience,
        ):
            # Labels never contact other sites, so those cannot see the token either.
            await window.route("**/*", _own_requests_only(url))
            page = await window.new_page()
            page.set_default_timeout(0)
            response = await page.goto(url, wait_until="domcontentloaded")
            if response is None or response.status != 200:
                status = "no response" if response is None else str(response.status)
                raise RuntimeError(
                    f"Headless frontend returned HTTP {status}; expected HTTP 200."
                )
            await page.evaluate(READY_SCRIPT)
            design = {"canvas_state": canvas_state, "variables_collection": records}
            await page.evaluate(OPEN_SCRIPT, design)
            for index in range(labels):
                patience.reschedule(min(loop.time() + LABEL_SECONDS, latest))
                label = await page.evaluate(DRAW_SCRIPT, index)
                if "error" in label:
                    raise RenderError(f"The label could not be drawn. {label['error']}")
                images += await decode_owned(
                    lambda image=label["image"]: decode_image_payloads(
                        [image], rotate=rotate
                    )
                )
        return images

    @asynccontextmanager
    async def _window(self, browser: _Browser) -> AsyncIterator[Any]:
        """Open a window that shares nothing with others, and always close it again."""
        access_token = os.environ.get("CATLABEL_ACCESS_TOKEN", "")
        headers = {"Authorization": f"Bearer {access_token}"} if access_token else None
        opening = self._keep(browser.chromium.new_context(extra_http_headers=headers))

        async def close() -> None:
            try:
                async with asyncio.timeout(CLEANUP_SECONDS):
                    window = await opening
                    await window.close()
            except Exception:
                if browser is self._browser:
                    logger.warning(
                        "The label browser stopped answering. The next label starts it again.",
                        exc_info=True,
                    )
                    self._replace_browser()

        try:
            async with asyncio.timeout(LABEL_SECONDS):
                window = await asyncio.shield(opening)
            yield window
        finally:
            await asyncio.shield(self._keep(close()))

    async def _running_browser(self) -> _Browser:
        if self._closed:
            raise RendererStoppedError
        if self._browser is not None:
            if self._browser.chromium.is_connected():
                return self._browser
            self._replace_browser()
        if self._starting is None:
            self._starting = self._keep(self._start_browser())
        # A request that gives up leaves the started browser to the next one.
        return await asyncio.shield(self._starting)

    async def _start_browser(self) -> _Browser:
        try:
            try:
                from playwright.async_api import async_playwright
            except ImportError as exc:
                raise RenderError(
                    "Playwright is not installed. Headless API printing is disabled. "
                    "To enable it, install the headless extra and run: "
                    "playwright install chromium"
                ) from exc
            playwright = async_playwright()
            try:
                async with asyncio.timeout(BROWSER_START_SECONDS):
                    driver = await playwright.start()
                    chromium = await driver.chromium.launch(headless=True)
            except BaseException as exc:
                self._keep(playwright.__aexit__())
                if isinstance(exc, TimeoutError):
                    raise TimeoutError(
                        "The browser that draws labels did not start."
                    ) from exc
                raise
            browser = _Browser(driver, chromium)
            if self._closed:
                await browser.close()
                raise RendererStoppedError
            self._browser = browser
            return browser
        finally:
            self._starting = None

    def _replace_browser(self) -> None:
        browser, self._browser = self._browser, None
        if browser is not None:
            self._keep(browser.close())

    def _keep(self, work: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        """Let work finish by itself, whether or not anyone still waits for it."""
        task = asyncio.create_task(work)
        self._background.add(task)

        def forget(finished: asyncio.Task[Any]) -> None:
            self._background.discard(finished)
            if not finished.cancelled():
                finished.exception()

        task.add_done_callback(forget)
        return task

    async def close(self) -> None:
        self._closed = True
        self._replace_browser()
        if self._background:
            await asyncio.wait(self._background, timeout=3 * CLEANUP_SECONDS)


_renderer: BrowserRenderer | None = None


async def render_via_browser_async(
    canvas_state: dict[str, Any],
    variables_collection: list[dict[str, str]],
    copies: int = 1,
) -> list[Image.Image]:
    global _renderer
    if _renderer is None:
        _renderer = BrowserRenderer()
    return await _renderer.render(canvas_state, variables_collection, copies)


async def close_browser_renderer() -> None:
    global _renderer
    renderer, _renderer = _renderer, None
    if renderer is not None:
        await renderer.close()
