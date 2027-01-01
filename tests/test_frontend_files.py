from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from starlette.applications import Starlette
from starlette.testclient import TestClient

from catlabel.api.main import FrontendFiles


class FrontendFilesTests(unittest.TestCase):
    def test_only_hashed_assets_may_be_kept_without_checking(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets").mkdir()
            (root / "index.html").write_text("page", encoding="utf-8")
            (root / "assets" / "index-abc.js").write_text("code", encoding="utf-8")
            application = Starlette()
            application.mount("/", FrontendFiles(directory=directory, html=True))
            client = TestClient(application)
            for address in ("/", "/index.html", "/?v=1"):
                with self.subTest(address=address):
                    response = client.get(address)
                    self.assertEqual(response.headers["cache-control"], "no-cache")
                    again = client.get(
                        address, headers={"If-None-Match": response.headers["etag"]}
                    )
                    self.assertEqual(again.status_code, 304)
            asset = client.get("/assets/index-abc.js")
            self.assertIn("immutable", asset.headers["cache-control"])


if __name__ == "__main__":
    unittest.main()
