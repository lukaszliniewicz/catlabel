from __future__ import annotations

import unittest
from datetime import date
from typing import Any

from tools.check import compare_debt, review_audits


class DebtPolicyTests(unittest.TestCase):
    def test_same_count_cannot_exchange_an_old_error_for_a_new_error(self) -> None:
        old = {
            "path": "catlabel/example.py",
            "rule": "F821",
            "message": "old",
            "line": 4,
        }
        new = dict(old, message="new")
        added, resolved = compare_debt([new], [old])
        self.assertEqual(len(added), 1)
        self.assertEqual(resolved, 1)

    def test_identical_duplicate_errors_are_counted(self) -> None:
        error = {"path": "catlabel/example.py", "rule": "F821", "line": 4}
        added, resolved = compare_debt([error, error], [error])
        self.assertEqual(len(added), 1)
        self.assertEqual(resolved, 0)

    def test_removed_errors_do_not_allow_new_positions(self) -> None:
        old = {"path": "catlabel/example.py", "rule": "F821", "line": 4}
        self.assertEqual(compare_debt([], [old]), ([], 1))
        added, _ = compare_debt([dict(old, line=5)], [old])
        self.assertEqual(len(added), 1)


class AuditPolicyTests(unittest.TestCase):
    today = date(2027, 1, 1)
    finding: dict[str, Any] = {
        "package": "example",
        "version": "1.0",
        "id": "CVE-2026-1",
        "aliases": ["GHSA-aaaa"],
    }
    exception: dict[str, Any] = {
        "tool": "python-advisories",
        "package": "example",
        "id": "CVE-2026-1",
        "owner": "maintainers",
        "reason": "No fixed release; the affected function is unused.",
        "expires": "2027-01-01",
    }

    def review(self, findings: list[Any], exceptions: list[Any]) -> list[str]:
        return review_audits({"python-advisories": findings}, exceptions, self.today)

    def test_reviewed_advisory_passes_until_the_end_of_its_expiry_date(self) -> None:
        self.assertEqual(self.review([self.finding], [self.exception]), [])

    def test_an_alias_identifies_the_same_advisory(self) -> None:
        exception = dict(self.exception, id="GHSA-aaaa")
        self.assertEqual(self.review([self.finding], [exception]), [])

    def test_an_unlisted_advisory_fails(self) -> None:
        for change in ({"id": "CVE-2026-2", "aliases": []}, {"package": "other"}):
            with self.subTest(change=change):
                finding = self.finding | change
                problems = self.review([self.finding, finding], [self.exception])
                self.assertEqual(len(problems), 1)
                self.assertIn("New advisory", problems[0])

    def test_an_exception_does_not_cover_another_ecosystem(self) -> None:
        exception = dict(self.exception, tool="npm-advisories")
        problems = self.review([self.finding], [exception])
        self.assertEqual(len(problems), 2)

    def test_an_expired_exception_names_its_package_and_date(self) -> None:
        exception = dict(self.exception, expires="2026-12-31")
        self.assertEqual(
            self.review([self.finding], [exception]),
            ["Exception for example CVE-2026-1 expired on 2026-12-31"],
        )

    def test_an_unused_or_unexplained_exception_fails(self) -> None:
        self.assertEqual(
            self.review([], [dict(self.exception, reason="")]),
            [
                "Exception for example CVE-2026-1 needs an owner and a reason",
                "Exception for example CVE-2026-1 matches nothing; remove it",
            ],
        )


if __name__ == "__main__":
    unittest.main()
