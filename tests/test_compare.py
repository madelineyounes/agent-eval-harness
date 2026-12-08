import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CompareCliTests(unittest.TestCase):
    def compare(self, change_candidate):
        source = Path("datasets/smoke/coding.json").read_text(encoding="utf-8")
        baseline, candidate = json.loads(source), json.loads(source)
        change_candidate(baseline, candidate)
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory) / name for name in ("baseline.json", "candidate.json")]
            for path, suite in zip(paths, (baseline, candidate), strict=True):
                path.write_text(json.dumps(suite), encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-m", "agent_eval", "compare", *map(str, paths)],
                capture_output=True, text=True, check=False,
            )

    def test_pairs_verifier_outcomes_and_preserves_missing_tool_counts(self):
        def change(baseline, candidate):
            baseline["cases"][0]["run"]["verification"]["test_store_empty_value"] = "failed"
            candidate["cases"][0]["run"]["verification"]["test_store_nonempty_value"] = "failed"
            candidate["cases"][0]["run"]["tool_calls"] = []

        process = self.compare(change)

        self.assertEqual(process.returncode, 0, process.stderr)
        case, = json.loads(process.stdout)["cases"]
        verifier = case["metrics"]["patch-verification"]
        self.assertEqual(verifier["baseline"]["details"]["fix_checks"]["failed"], ["test_store_empty_value"])
        self.assertEqual(verifier["candidate"]["details"]["regression_checks"]["failed"], ["test_store_nonempty_value"])
        self.assertEqual(case["tool_calls"], {"baseline": None, "candidate": 0, "delta": None})

    def test_rejects_different_expectations(self):
        def change(baseline, candidate):
            candidate["cases"][0]["expected"]["fail_to_pass"] = ["other_check"]

        process = self.compare(change)

        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertIn("same case definitions", process.stderr)

    def test_reports_execution_errors_in_the_comparison(self):
        def change(baseline, candidate):
            candidate["cases"][0]["run"]["execution_error"] = "timed out"
            baseline["cases"][0]["run"]["telemetry"] = {"tool_calls": 4}
            candidate["cases"][0]["run"]["tool_calls"] = [{}]

        process = self.compare(change)

        self.assertEqual(process.returncode, 2, process.stderr)
        case, = json.loads(process.stdout)["cases"]
        self.assertEqual(case["metrics"]["patch-verification"]["candidate"]["status"], "error")
        self.assertEqual(case["tool_calls"], {"baseline": 4, "candidate": 1, "delta": -3})
