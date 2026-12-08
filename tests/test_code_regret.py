import json
import unittest
from pathlib import Path

from agent_eval.cli import evaluate_suite


SUITE = Path(__file__).resolve().parents[1] / "examples" / "code-regret-v1" / "suite.json"


class CodeRegretTests(unittest.TestCase):
    def setUp(self):
        self.suite = json.loads(SUITE.read_text(encoding="utf-8"))
        self.report = {"status": "pass", "cases": []}

    def evaluate(self):
        evaluate_suite(self.suite, None, self.report)
        return self.report["summary"]["metrics"]["code-regret"]["overall"]["code_regret"]

    def test_reports_verdicts_and_rate_for_reviewed_merges(self):
        self.assertEqual(self.evaluate(), {"regretted": 1, "clear": 2, "unknown": 1, "rate": 1 / 3})
        results = [case["metrics"]["code-regret"] for case in self.report["cases"]]
        self.assertEqual([result["details"]["verdict"] for result in results],
                         ["regretted", "clear", "clear", "unknown"])
        first = results[0]["details"]
        self.assertEqual(first["merge_commit"], "1" * 40)
        self.assertEqual(first["evidence_cutoff"], "2026-12-01")
        self.assertEqual(first["evidence_refs"], ["verifier/pagination-regression", "review/confirmed-regression"])

    def test_all_unknown_leaves_rate_unavailable(self):
        self.suite["cases"] = self.suite["cases"][-1:]
        self.assertEqual(self.evaluate(), {"regretted": 0, "clear": 0, "unknown": 1, "rate": None})

    def test_rejects_duplicate_merge_commits(self):
        self.suite["cases"][1]["run"]["merge_commit"] = self.suite["cases"][0]["run"]["merge_commit"]
        with self.assertRaisesRegex(ValueError, "Duplicate merge commit"):
            self.evaluate()

    def test_rejects_a_definitive_verdict_without_evidence(self):
        self.suite["cases"] = self.suite["cases"][:1]
        self.suite["cases"][0]["run"]["merge_review"]["evidence_refs"] = []
        self.assertIsNone(self.evaluate()["rate"])
        result = self.report["cases"][0]["metrics"]["code-regret"]
        self.assertEqual(result["status"], "error")
        self.assertIn("requires evidence", result["reason"])
