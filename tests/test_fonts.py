from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from catlabel.core.paths import BUNDLED_FONTS_DIRECTORY
from catlabel.services import fonts


class InstallFontsTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="catlabel-fonts-")
        self.addCleanup(temporary.cleanup)
        self.installed = Path(temporary.name) / "fonts"
        self.legacy = Path(temporary.name) / "legacy"
        for name, path in (
            ("FONTS_DIRECTORY", self.installed),
            ("LEGACY_FONTS_DIRECTORY", self.legacy),
        ):
            replaced = patch.object(fonts, name, path)
            replaced.start()
            self.addCleanup(replaced.stop)

    def test_every_bundled_font_is_installed_and_has_its_licence(self) -> None:
        fonts.install_fonts()
        bundled = sorted(path.name for path in BUNDLED_FONTS_DIRECTORY.glob("*.ttf"))
        installed = sorted(path.name for path in self.installed.iterdir())
        self.assertEqual(installed, bundled)
        self.assertIn("RobotoCondensed.ttf", bundled)
        for name in bundled:
            licence = BUNDLED_FONTS_DIRECTORY / "licences" / f"{Path(name).stem}.txt"
            self.assertIn("SIL Open Font License", licence.read_text("utf-8"))

    def test_only_missing_and_broken_fonts_are_replaced(self) -> None:
        self.installed.mkdir()
        self.legacy.mkdir()
        bebas = (BUNDLED_FONTS_DIRECTORY / "BebasNeue.ttf").read_bytes()
        (self.installed / "Oswald.ttf").write_bytes(b"<html>Not found</html>")
        (self.installed / "Roboto.ttf").write_bytes(bebas)
        (self.installed / "Kept.ttf").write_bytes(b"kept")
        (self.legacy / "Kept.ttf").write_bytes(b"older")
        (self.legacy / "Old.OTF").write_bytes(b"old")
        fonts.install_fonts()
        self.assertEqual(
            (self.installed / "Oswald.ttf").read_bytes(),
            (BUNDLED_FONTS_DIRECTORY / "Oswald.ttf").read_bytes(),
        )
        self.assertEqual((self.installed / "Roboto.ttf").read_bytes(), bebas)
        self.assertEqual((self.installed / "Kept.ttf").read_bytes(), b"kept")
        self.assertEqual((self.installed / "Old.OTF").read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
