"""Run the built editor in Chromium against a real server and a scratch database."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import ClassVar

from playwright.sync_api import Browser, Page, Playwright, sync_playwright

STARTUP_SECONDS = 60


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class ServerTestCase(unittest.TestCase):
    """Share one server per class."""

    url: ClassVar[str]

    @classmethod
    def server_environment(cls, port: int) -> dict[str, str]:
        """Add settings for the server under test."""
        return {}

    @classmethod
    def setUpClass(cls) -> None:
        if "CATLABEL_FRONTEND_DIR" not in os.environ:
            raise RuntimeError(
                "Run `python -m tools.check --lane browser`; "
                "without a fresh build these tests would open the committed one"
            )
        scratch = tempfile.TemporaryDirectory(prefix="catlabel-browser-")
        cls.addClassCleanup(scratch.cleanup)
        cls._start_server(Path(scratch.name))

    @classmethod
    def _start_server(cls, scratch: Path) -> None:
        port = _free_port()
        cls.url = f"http://127.0.0.1:{port}"
        log = (scratch / "server.log").open("w+", encoding="utf-8")
        cls.addClassCleanup(log.close)
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "catlabel.api.main:app"]
            + ["--host", "127.0.0.1", "--port", str(port)],
            cwd=scratch,
            env=os.environ
            | {
                "CATLABEL_ACCEPTANCE_PROBE": "1",  # Do not download fonts.
                # Leave out the developer's own server settings.
                "CATLABEL_ACCESS_TOKEN": "",
                "CATLABEL_HOST": "127.0.0.1",
                "CATLABEL_DATA_DIR": str(scratch / "data"),
                "CATLABEL_PORT": str(port),
            }
            | cls.server_environment(port),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        cls.addClassCleanup(cls._stop_server, server)
        deadline = time.monotonic() + STARTUP_SECONDS
        while True:
            try:
                with urllib.request.urlopen(cls.url, timeout=5):
                    return
            except urllib.error.HTTPError:
                return  # It answers; a configured token makes it ask to sign in.
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                if server.poll() is not None or time.monotonic() > deadline:
                    log.seek(0)
                    raise RuntimeError(f"Server did not start:\n{log.read()}") from None
                time.sleep(0.2)

    @staticmethod
    def _stop_server(server: subprocess.Popen[bytes]) -> None:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


class EditorTestCase(ServerTestCase):
    """Add one browser per class; every test gets a fresh page."""

    _playwright: ClassVar[Playwright]
    _browser: ClassVar[Browser]
    browser_arguments: ClassVar[list[str]] = []

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._playwright = sync_playwright().start()
        cls.addClassCleanup(cls._playwright.stop)
        cls._browser = cls._playwright.chromium.launch(args=cls.browser_arguments)
        cls.addClassCleanup(cls._browser.close)

    def setUp(self) -> None:
        context = self._browser.new_context(viewport={"width": 1440, "height": 900})
        self.addCleanup(context.close)
        self.page: Page = context.new_page()
        self.page.set_default_timeout(15_000)
        self.page_errors: list[str] = []
        self.page.on("pageerror", lambda error: self.page_errors.append(str(error)))

    def _open_panel(self, name: str) -> None:
        """Open one of the panels on the left."""
        tools = self.page.get_by_role("navigation", name="Tools")
        button = tools.get_by_role("button", name=name)
        if button.get_attribute("aria-expanded") != "true":
            button.click()
