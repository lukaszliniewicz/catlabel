from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from catlabel.vendors import VendorRegistry


class VendorRegistryTests(unittest.TestCase):
    def test_real_names_keep_vendor_and_specific_geometry(self) -> None:
        for name, vendor, model in (
            ("D100", "generic", "d100"),
            ("DP_D80_123", "generic", "luck_d80"),
            ("D30", "phomemo", "D30"),
            ("M02PRO", "phomemo", "M02_PRO"),
            ("D110", "niimbot", "D110"),
        ):
            with self.subTest(name=name):
                info = VendorRegistry.identify_device(name)
                self.assertEqual((info["vendor"], info["model_id"]), (vendor, model))
                self.assertEqual(info["detection_status"], "recognized")

    def test_unknown_and_blocked_names_keep_the_unknown_sentinel(self) -> None:
        for name in ("D2", "D80", "M02H", "unrecognized printer"):
            with self.subTest(name=name):
                info = VendorRegistry.identify_device(name)
                self.assertEqual(
                    (info["vendor"], info["model_id"]), ("generic", "generic")
                )
                self.assertEqual(info["detection_status"], "unknown")

    def test_a_shared_name_offers_its_models(self) -> None:
        for name, model, status, candidates in (
            ("P1", "generic", "ambiguous", ["pocket_printer", "toprint_tspl_p1"]),
            ("X6", "yt01_v5g", "recognized", ["x6"]),
        ):
            with self.subTest(name=name):
                info = VendorRegistry.identify_device(name)
                self.assertEqual(info["model_id"], model)
                self.assertEqual(info["detection_status"], status)
                self.assertEqual(
                    info["detection_candidates"],
                    [f"generic:{candidate}" for candidate in candidates],
                )
        self.assertNotIn("detection_candidates", VendorRegistry.identify_device("GT01"))

    def test_a_brand_knows_its_names_better_than_a_prefix_of_the_list(self) -> None:
        # The general list takes every name that begins with D1 for a pocket printer.
        for name, model in (("D110M-1", "D110_M"), ("D11 PRO", "D11_H")):
            with self.subTest(name=name):
                info = VendorRegistry.identify_device(name)
                self.assertEqual((info["vendor"], info["model_id"]), ("niimbot", model))
                self.assertEqual(
                    info["detection_candidates"], ["generic:pocket_printer"]
                )

    def test_every_listed_model_can_be_chosen(self) -> None:
        for model in VendorRegistry.get_all_models():
            with self.subTest(model=model["model_id"]):
                key = f"{model['vendor']}:{model['model_id']}"
                self.assertEqual(VendorRegistry.get_model(key), model)
        for key in ("", None, "generic:generic", "generic:no such model", "D110", "x:"):
            with self.subTest(key=key):
                self.assertIsNone(VendorRegistry.get_model(key))

    def test_conflicting_vendors_are_not_chosen_by_registration_order(self) -> None:
        fallback = {"vendor": "generic", "model_id": "generic"}

        def plugin(vendor: str):
            return SimpleNamespace(
                identify_device=lambda *_args: {
                    "vendor": vendor,
                    "model_id": "same-name",
                    "protocol_family": vendor,
                },
                find_candidates=lambda *_args: [],
                knows_name=lambda _name: True,
                get_fallback_info=lambda: dict(fallback),
            )

        generic = SimpleNamespace(
            identify_device=lambda *_args: None,
            find_candidates=lambda *_args: [],
            knows_name=lambda _name: False,
            get_fallback_info=lambda: dict(fallback),
        )
        for plugins in (
            {"generic": generic, "one": plugin("one"), "two": plugin("two")},
            {"two": plugin("two"), "one": plugin("one"), "generic": generic},
            {"one": plugin("one"), "generic": plugin("generic")},
        ):
            with (
                self.subTest(order=list(plugins)),
                patch.object(VendorRegistry, "_plugins", plugins),
            ):
                info = VendorRegistry.identify_device("same-name")
                self.assertEqual(info["model_id"], "generic")
                self.assertEqual(info["detection_status"], "ambiguous")
                self.assertEqual(len(info["detection_candidates"]), 2)


if __name__ == "__main__":
    unittest.main()
