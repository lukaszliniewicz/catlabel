from __future__ import annotations

import asyncio
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect

from catlabel.rendering.template import close_browser_renderer, render_via_browser_async
from catlabel.services.documents import create_document
from tests.browser_support import EditorTestCase

TOKEN = "browser-test-access-token-0123456789abcdef"


class _OtherWebsite(BaseHTTPRequestHandler):
    requests: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        self.requests.append(self.path)
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        pass


class NetworkAccessTests(EditorTestCase):
    """Use CatLabel as another device does: over plain HTTP, with a token."""

    browser_arguments = ["--host-resolver-rules=MAP catlabel.test 127.0.0.1"]

    @classmethod
    def server_environment(cls, port: int) -> dict[str, str]:
        return {
            "CATLABEL_ACCESS_TOKEN": TOKEN,
            "CATLABEL_ALLOWED_ORIGINS": f"http://catlabel.test:{port}",
        }

    def test_sign_in_opens_an_editor_that_can_capture_the_label(self) -> None:
        self.page.goto(f"http://catlabel.test:{urlsplit(self.url).port}")
        self.page.get_by_label("Access token").fill(TOKEN)
        self.page.get_by_role("button", name="Open CatLabel").click()
        self.page.get_by_role("button", name="Start designing").click()
        expect(self.page.locator("canvas").first).to_be_visible()
        self.assertFalse(self.page.evaluate("window.isSecureContext"))
        captured = self.page.evaluate("window.__getStageB64()")
        self.assertGreater(len(captured), 100)
        self.assertEqual(self.page_errors, [])

    def test_server_renders_sign_in_and_never_contact_other_sites(self) -> None:
        _OtherWebsite.requests.clear()
        website = HTTPServer(("127.0.0.1", 0), _OtherWebsite)
        threading.Thread(target=website.serve_forever, daemon=True).start()
        self.addCleanup(website.server_close)
        self.addCleanup(website.shutdown)
        label = create_document(40, 12)
        label["pageLayouts"] = [{"htmlContent": "<b>Label</b>"}]
        linked = create_document(40, 12)
        picture = f"http://127.0.0.1:{website.server_port}/logo.png"
        linked["pageLayouts"] = [{"htmlContent": f'<img src="{picture}">'}]

        async def render() -> None:
            try:
                images = await render_via_browser_async(label, [{}], 1)
                self.assertEqual(len(images), 1)
                with self.assertRaisesRegex(RuntimeError, "Pictures from websites"):
                    await render_via_browser_async(linked, [{}], 1)
            finally:
                await close_browser_renderer()

        environment = {
            "CATLABEL_HEADLESS_URL": f"{self.url}/index.html?mode=headless",
            "CATLABEL_ACCESS_TOKEN": TOKEN,
        }
        # The page fixture already runs an event loop in this thread.
        with patch.dict(os.environ, environment), ThreadPoolExecutor(1) as worker:
            worker.submit(asyncio.run, render()).result()
        self.assertEqual(_OtherWebsite.requests, [])


class DamagedCredentialTests(EditorTestCase):
    @classmethod
    def server_environment(cls, port: int) -> dict[str, str]:
        return {"CATLABEL_MCP_ENABLED": "1"}

    @classmethod
    def _start_server(cls, scratch: Path) -> None:
        credential = scratch / "data" / "mcp-credential.json"
        credential.parent.mkdir()
        credential.write_text("{", encoding="utf-8")
        credential.chmod(0o600)
        super()._start_server(scratch)

    def test_the_editor_opens_and_says_why_harnesses_cannot_connect(self) -> None:
        self.page.goto(self.url)
        self.page.get_by_role("button", name="Start designing").click()
        self.page.get_by_role("button", name="Settings").click()
        self.page.get_by_role("button", name="Connect AI harness").click()
        panel = self.page.get_by_role("dialog", name="Connect AI harness")
        expect(panel.get_by_role("alert")).to_contain_text(
            "mcp-credential.json is damaged. Delete it"
        )


if __name__ == "__main__":
    unittest.main()
