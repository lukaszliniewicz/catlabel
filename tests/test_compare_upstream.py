import json
import unittest

from tools.compare_upstream import DIFFERENCES, Difference, Findings, review, update


class AcceptedDifferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.findings = Findings(
            output={"gb03": Difference("another feed", "a1")},
            detection={"P11": Difference("another model", "b2")},
        )
        self.accepted = [
            {"reason": "Chosen.", "output": {"gb03": "a1"}, "detection": {"P11": "b2"}}
        ]

    def test_explained_differences_pass(self) -> None:
        self.assertEqual(review(self.findings, self.accepted), [])

    def test_a_new_difference_is_reported_with_its_description(self) -> None:
        self.findings.output["gt01"] = Difference("another heat", "c3")
        self.assertEqual(
            review(self.findings, self.accepted),
            ["output: gt01 differs: another heat"],
        )

    def test_an_accepted_model_cannot_hide_a_further_change(self) -> None:
        self.findings.output["gb03"] = Difference("another feed and heat", "d4")
        [problem] = review(self.findings, self.accepted)
        self.assertIn("gb03 differs in another way than accepted", problem)
        update(self.findings, self.accepted)
        self.assertEqual(review(self.findings, self.accepted), [])

    def test_an_update_accepts_nothing_new(self) -> None:
        self.findings.output["gt01"] = Difference("another heat", "c3")
        update(self.findings, self.accepted)
        self.assertEqual(list(self.accepted[0]["output"]), ["gb03"])

    def test_a_failed_comparison_cannot_be_accepted(self) -> None:
        self.findings.output["gb03"] = Difference("ValueError('no recipe')", None)
        update(self.findings, self.accepted)
        self.assertEqual(
            review(self.findings, self.accepted),
            ["output: gb03 could not be compared: ValueError('no recipe')"],
        )

    def test_a_difference_that_went_away_must_leave_the_list(self) -> None:
        del self.findings.detection["P11"]
        [problem] = review(self.findings, self.accepted)
        self.assertIn("P11 no longer differs", problem)

    def test_each_difference_has_one_entry_with_a_reason(self) -> None:
        self.accepted.append({"reason": " ", "output": {"gb03": "a1"}})
        problems = review(self.findings, self.accepted)
        self.assertEqual(len(problems), 2)
        self.assertIn("gb03 is listed more than once", problems[0])
        self.assertIn("no reason", problems[1])

    def test_the_upstream_commit_is_pinned_in_full(self) -> None:
        config = json.loads(DIFFERENCES.read_text(encoding="utf-8"))
        self.assertRegex(config["commit"], r"\A[0-9a-f]{40}\Z")
