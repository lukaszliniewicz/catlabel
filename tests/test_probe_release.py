from __future__ import annotations

import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from tools import probe_release


class _Candidate(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.headers["Authorization"].encode())

    def log_message(self, format: str, *args: object) -> None:
        pass


class ProbeReleaseTests(unittest.TestCase):
    def test_a_proxy_does_not_stand_between_the_probe_and_this_computer(self) -> None:
        server = HTTPServer(("127.0.0.1", 0), _Candidate)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        proxy = {"http_proxy": "http://127.0.0.1:9", "no_proxy": ""}
        with mock.patch.dict(os.environ, proxy):
            answer = probe_release._fetch(
                f"http://127.0.0.1:{server.server_port}/", {"Authorization": "key"}, 99
            )
        self.assertEqual(answer, b"key")

    def test_a_release_that_cannot_start_its_addon_is_refused(self) -> None:
        probe_release._check_mcp({"enabled": True, "error": None})
        for answer in (
            {"enabled": False, "error": "The log says why."},
            {"enabled": False, "error": None},
        ):
            with self.assertRaisesRegex(RuntimeError, "did not start"):
                probe_release._check_mcp(answer)

    def test_the_end_of_the_log_is_kept(self) -> None:
        with tempfile.TemporaryDirectory(prefix="catlabel-probe-") as directory:
            log = Path(directory) / "startup.log"
            log.write_bytes(b"\xff\n" + b"".join(b"line %d\n" % n for n in range(99)))
            lines = probe_release._last_lines(log).splitlines()
        self.assertEqual((lines[0], lines[-1], len(lines)), ("line 49", "line 98", 50))


if __name__ == "__main__":
    unittest.main()
