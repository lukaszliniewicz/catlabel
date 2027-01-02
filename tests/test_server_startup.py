from __future__ import annotations

import io
import socket
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi import Request
from fastapi.testclient import TestClient

from catlabel import __main__ as entry
from catlabel import __version__
from catlabel.__main__ import open_browser_when_ready
from catlabel.api.main import _can_quit, app
from catlabel.core.runtime_lease import RuntimeLease
from catlabel.core.server_security import ServerSecurity


class ServerStartupTests(unittest.TestCase):
    def test_explicit_lan_url_is_used_after_startup(self) -> None:
        server = SimpleNamespace(started=True, should_exit=False)
        opened_urls: list[str] = []
        opened = open_browser_when_ready(
            server,
            8000,
            browser_url="http://192.168.1.20:8000",
            browser_open=opened_urls.append,
        )
        self.assertTrue(opened)
        self.assertEqual(opened_urls, [f"http://192.168.1.20:8000/?v={__version__}"])

    def test_browser_opens_only_after_server_reports_ready(self) -> None:
        server = SimpleNamespace(started=False, should_exit=False)
        opened_urls: list[str] = []
        sleeps: list[float] = []

        def mark_ready(delay: float) -> None:
            sleeps.append(delay)
            server.started = True

        opened = open_browser_when_ready(
            server,
            8123,
            poll_interval=0.25,
            browser_open=opened_urls.append,
            sleeper=mark_ready,
        )

        self.assertTrue(opened)
        self.assertEqual(sleeps, [0.25])
        self.assertEqual(opened_urls, [f"http://localhost:8123/?v={__version__}"])

    def test_browser_does_not_open_if_server_exits_during_startup(self) -> None:
        server = SimpleNamespace(started=False, should_exit=False)
        opened_urls: list[str] = []

        def stop_server(_delay: float) -> None:
            server.should_exit = True

        opened = open_browser_when_ready(
            server,
            8000,
            browser_open=opened_urls.append,
            sleeper=stop_server,
        )

        self.assertFalse(opened)
        self.assertEqual(opened_urls, [])


class SecondStartTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="catlabel-second-start-")
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.program = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(self.program.close)
        self.port = self.program.getsockname()[1]

    def _start(self) -> tuple[int, str, list[str]]:
        opened: list[str] = []
        output = io.StringIO()
        settings = ServerSecurity(port=self.port)
        with (
            mock.patch.object(entry, "DATA_DIRECTORY", self.data),
            mock.patch.object(ServerSecurity, "from_environment", lambda: settings),
            mock.patch.object(entry.webbrowser, "open", opened.append),
            mock.patch.object(entry.uvicorn, "Server", side_effect=AssertionError),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            return entry.main(), output.getvalue(), opened

    def test_a_second_start_opens_the_running_one(self) -> None:
        with RuntimeLease(self.data):
            status, output, opened = self._start()
        self.assertEqual((status, opened), (0, [f"http://localhost:{self.port}"]))
        self.assertEqual(output.count("\n"), 1)

    def test_what_is_in_the_way_is_explained(self) -> None:
        status, output, opened = self._start()
        self.assertEqual((status, opened), (1, []))
        self.assertIn(f"Another program uses port {self.port}", output)
        self.program.close()
        with RuntimeLease(self.data):
            status, output, opened = self._start()
        self.assertEqual((status, opened), (1, []))
        self.assertIn(str(self.data), output)


class QuitTests(unittest.TestCase):
    def _quit(self, client: str, address: str) -> tuple[bool, int]:
        browser = TestClient(
            app,
            base_url=address,
            client=(client, 50000),
            headers={"X-CatLabel-Client": "1"},
        )
        available = browser.get("/api/quit").json().get("available") is True
        return available, browser.post("/api/quit").status_code

    def test_only_this_computer_can_stop_catlabel(self) -> None:
        here = "http://localhost:8000"
        # Under a server that other programs started, there is nothing to stop.
        self.assertEqual(self._quit("127.0.0.1", here), (False, 403))
        stop = mock.Mock()
        app.state.stop_server = stop
        self.addCleanup(delattr, app.state, "stop_server")
        self.assertEqual(self._quit("192.168.1.5", here), (False, 403))
        through_a_proxy = Request(
            {
                "type": "http",
                "client": ("127.0.0.1", 50000),
                "server": ("labels.example", 443),
                "scheme": "https",
                "path": "/api/quit",
                "headers": [],
            }
        )
        self.assertFalse(_can_quit(through_a_proxy))
        stop.assert_not_called()
        self.assertEqual(self._quit("127.0.0.1", here), (True, 200))
        stop.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
