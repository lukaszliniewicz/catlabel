from __future__ import annotations

import unittest
from typing import Any

from catlabel.vendors.generic.models import (
    DetectionRule,
    PrinterModelRegistry,
    WhitespaceMode,
)


def model(model_no: str, **rule: Any) -> dict[str, Any]:
    return {
        "model_no": model_no,
        "name": model_no,
        "apps": [],
        "detection": [rule],
        "protocol_family": "legacy",
        "papers": ["roll"],
        "dpi": 203,
        "speed": 10,
        "chunk_size": 128,
        "delay_ms": 4,
        "one_length": 8,
        "post_print_feed_count": 2,
    }


def registry(
    *models: dict[str, Any],
    other_drivers: tuple[dict[str, Any], ...] = (),
    unsupported: tuple[dict[str, Any], ...] = (),
) -> PrinterModelRegistry:
    paper = {"label": "Roll", "paper_width_px": 384, "render_width_px": 384}
    return PrinterModelRegistry(
        {
            "apps": {},
            "papers": {"roll": paper},
            "models": models,
            "other_drivers": other_drivers,
            "unsupported": unsupported,
        }
    )


def found(
    catalog: PrinterModelRegistry,
    name: str,
    address: str | None = None,
    data: dict[int, bytes] | None = None,
) -> str | None:
    model = catalog.detect_from_device_name(name, address, manufacturer_data=data)
    return model and model.model_no


class PrinterDetectionRuleTests(unittest.TestCase):
    def test_an_exact_name_counts_more_than_the_beginning_of_one(self) -> None:
        exact = DetectionRule(exact_names=("X6",)).match_score(
            "X6", None, casefold=False
        )
        prefix = DetectionRule(prefixes=("X6",)).match_score("X6", None, casefold=False)
        assert exact is not None
        assert prefix is not None
        self.assertGreater(exact, prefix)

    def test_the_longest_matching_part_of_a_name_decides(self) -> None:
        catalog = registry(
            model("short", prefixes=["X"]), model("long", prefixes=["X6-"])
        )
        self.assertEqual(found(catalog, "X6-12AB"), "long")
        self.assertEqual(found(catalog, "x6-12ab"), "long")
        self.assertEqual(found(catalog, "X7"), "short")
        self.assertIsNone(found(catalog, "Y6"))
        self.assertIsNone(found(catalog, ""))

    def test_spaces_count_as_each_model_says(self) -> None:
        for mode, accepted, rejected in (
            ("remove", ["AB", " A\t B ", "a b"], ["AC"]),
            ("trim", ["A B", " A B ", "a b"], ["AB", "A  B", "A\tB"]),
            ("preserve", [" A B ", " a b "], ["A B", "AB", " A  B "]),
        ):
            catalog = registry(model("only", exact_names=[" A B "]) | {"spaces": mode})
            for name in accepted:
                with self.subTest(mode=mode, name=name):
                    self.assertEqual(found(catalog, name), "only")
            for name in rejected:
                with self.subTest(mode=mode, name=name):
                    self.assertIsNone(found(catalog, name))

    def test_spaces_count_for_how_close_a_match_is(self) -> None:
        for mode, name, length in (
            (WhitespaceMode.REMOVE, "AB_12", 2),
            (WhitespaceMode.TRIM, "A B_12", 3),
            (WhitespaceMode.PRESERVE, " A B_12", 4),
        ):
            rule = DetectionRule(prefixes=(" A B_",), whitespace_mode=mode)
            score = rule.match_score(name, None, casefold=False)
            assert score is not None
            self.assertEqual(score[0], length)

    def test_a_name_that_is_not_clear_finds_nothing(self) -> None:
        first = model("first", exact_names=["Name"])
        for case, catalog in (
            ("tie", registry(first, model("second", exact_names=["Name"]))),
            (
                "unsupported",
                registry(
                    model("first", prefixes=["N"]),
                    unsupported=(model("other", exact_names=["Name"]),),
                ),
            ),
            (
                "another driver",
                registry(first, other_drivers=(model("other", exact_names=["Name"]),)),
            ),
        ):
            with self.subTest(case=case):
                self.assertIsNone(found(catalog, "Name"))
        # A name that two apps know equally well is taken for the supported model.
        shared = registry(first, unsupported=(model("other", exact_names=["Name"]),))
        self.assertEqual(found(shared, "Name"), "first")

    def test_an_address_ending_needs_a_real_address(self) -> None:
        catalog = registry(
            model("any", exact_names=["Name"]),
            model("only_59", exact_names=["Name"], mac_suffixes=["59"]),
        )
        self.assertEqual(found(catalog, "Name", "00:11:22:33:44:59"), "only_59")
        for address in ("00:11:22:33:44:58", "ABCDEF59", None):
            with self.subTest(address=address):
                self.assertEqual(found(catalog, "Name", address), "any")

    def test_ending_and_length_must_belong_to_the_same_advertisement(self) -> None:
        catalog = registry(
            model(
                "special",
                exact_names=["BQ17"],
                manufacturer_data_suffixes=["59"],
                manufacturer_data_lengths=[5, 7],
            ),
            model("fallback", prefixes=["BQ"]),
        )
        for data in (
            None,
            {},
            {1: b"\x59"},
            {1: b"1234\x58"},
            {1: b"1234\x58", 2: b"\x59"},
        ):
            with self.subTest(data=data):
                address = "00:11:22:33:44:59"  # An address is no advertisement.
                self.assertEqual(found(catalog, "BQ17", address, data), "fallback")
        for advertised in (b"1234\x59", b"123456\x59"):
            with self.subTest(advertised=advertised):
                self.assertEqual(
                    found(catalog, "BQ17", data={0x1234: advertised}), "special"
                )


if __name__ == "__main__":
    unittest.main()
