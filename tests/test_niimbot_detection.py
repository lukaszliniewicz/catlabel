from __future__ import annotations

import unittest

from catlabel.vendors import VendorRegistry
from catlabel.vendors.niimbot.manifest import NiimbotManifest


class NiimbotDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = NiimbotManifest()

    def test_each_name_leads_to_its_model_and_recipe(self) -> None:
        for name, model_id, variant in (
            ("D11", "D110", "d11_auto"),
            (" D11-123 ", "D110", "d11_auto"),
            ("niimbot D11", "D110", "d11_auto"),
            ("D110_serial", "D110", "d110"),
            ("NIIMBOT-D110_serial", "D110", "d110"),
            ("D110-M123", "D110", "d110"),
            ("D11-H1234567", "D110", "d11_auto"),
            ("D11S_serial", "D11S", "d11_v1"),
            ("D110_M-H123", "D110_M", "d110m_auto"),
            ("D110M-1", "D110_M", "d110m_auto"),
            ("D11_H-H123", "D11_H", "d110m_v4"),
            ("D11 PRO-1", "D11_H", "d110m_v4"),
            ("D101 series", "D101", "b1"),
            ("N1-123", "N1", "b1"),
            ("B18-123", "B18", "b21_v1"),
            ("B18S-123", "B18", "b21_v1"),
            ("B1_serial", "B1", "b1"),
            ("B1_PRO-123", "B1_PRO", "d110m_v4"),
            ("B1 PRO-123", "B1_PRO", "d110m_v4"),
            ("NIIMBOT_B21-serial", "B21", "b21_v1"),
            ("B21S-123", "B21", "d110"),
            ("B21S_C2B-123", "B21", "d110"),
            ("B21_C2B-123", "B21", "b1"),
            ("B21_PRO-123", "B1_PRO", "d110m_v4"),
            ("B3S-serial", "B3S", "b21_v1"),
            ("B24_serial", "B3S", "b21_v1"),
            ("M2_H-123", "M2_H", "b1"),
        ):
            with self.subTest(name=name):
                detected = self.manifest.identify_device(name)
                assert detected is not None
                self.assertEqual(detected["model_id"], model_id)
                self.assertEqual(detected["protocol_variant"], variant)

    def test_models_keep_their_head_and_darkness(self) -> None:
        facts = {
            "D110": (96, 12, 203, 3, 2),
            "D11_V1": (96, 12, 203, 3, 2),
            "D11S": (96, 12, 203, 3, 2),
            "D110_M": (96, 12, 203, 5, 3),
            "D11_H": (144, 12, 300, 5, 3),
            "D101": (192, 24, 203, 3, 2),
            "N1": (96, 12, 203, 3, 2),
            "B18": (96, 12, 203, 3, 2),
            "B1": (384, 48, 203, 5, 3),
            "B21": (384, 48, 203, 5, 3),
            "B1_PRO": (576, 48, 300, 5, 3),
            "B3S": (576, 72, 203, 5, 3),
            "M2_H": (576, 48, 300, 5, 3),
        }
        found = {}
        for model in self.manifest.get_supported_models():
            density = model["capabilities"]["density"]
            self.assertEqual(density["min"], 1)
            found[model["model_id"]] = (
                model["width_px"],
                model["width_mm"],
                model["dpi"],
                density["max"],
                density["default"],
            )
        self.assertEqual(found, facts)

    def test_similar_names_are_not_claimed(self) -> None:
        for name in (
            "D111",
            "D1100",
            "B18PROJECT",
            "B100",
            "B210",
            "NIIMBOTD110",
            "UNKNOWN D11",
            "",
        ):
            with self.subTest(name=name):
                self.assertIsNone(self.manifest.identify_device(name))

    def test_no_niimbot_is_taken_for_a_cat_printer(self) -> None:
        for name in ("D11_H-H1", "D110_M-H1", "D110M-1", "D11H-1", "D110_X-1"):
            with self.subTest(name=name):
                found = VendorRegistry.identify_device(name)
                self.assertTrue(
                    found["vendor"] == "niimbot"
                    or found["detection_status"] == "ambiguous",
                    found["name"],
                )


if __name__ == "__main__":
    unittest.main()
