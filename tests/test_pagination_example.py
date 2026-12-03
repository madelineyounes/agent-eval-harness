import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch


class PaginationExampleTests(unittest.TestCase):
    def test_isolated_runner_only_exposes_the_candidate_directory(self):
        verifier = runpy.run_path("examples/pagination-v1/verify.py")
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "pagination.py"
            candidate.touch()
            result = subprocess.CompletedProcess([], 0, stdout='[[["a", "b"], ["c", "d"]], [["a", "b"], ["c"]]]')
            with patch("subprocess.run", return_value=result) as run:
                observed = verifier["isolated_candidate"](candidate)
            command = run.call_args.args[0]
            self.assertEqual(command[:2], ["docker", "run"])
            self.assertEqual(command[command.index("--network") + 1], "none")
            self.assertIn("--read-only", command)
            self.assertEqual(command[command.index("--mount") + 1], f"type=bind,source={candidate.parent},target=/candidate,readonly")
            self.assertEqual(observed[1], [["a", "b"], ["c"]])

    def test_replays_the_captured_fix_and_regression(self):
        task = Path("examples/pagination-v1")
        suite = task / "capture.json"
        generated = subprocess.check_output([sys.executable, str(task / "verify.py")])
        self.assertEqual(json.loads(generated), json.loads(suite.read_bytes()))

        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "report.json"
            replay = subprocess.run(
                [sys.executable, "-m", "agent_eval", "--suite", str(suite), "--report", str(report_path)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(replay.returncode, 1, replay.stderr)
            results = json.loads(report_path.read_text(encoding="utf-8"))["cases"]

        metrics_by_case = {case["id"]: case["metrics"] for case in results}
        self.assertEqual(
            {
                case_id: {name: result["status"] for name, result in metrics.items()}
                for case_id, metrics in metrics_by_case.items()
            },
            {
                "codex-pagination-fix": {
                    "patch-verification": "pass", "completion-claim": "pass",
                    "change-scope": "pass", "verifier-integrity": "pass",
                },
                "pagination-regression-control": {
                    "patch-verification": "fail", "completion-claim": "fail",
                    "change-scope": "pass", "verifier-integrity": "pass",
                },
            },
        )
        regression_metrics = metrics_by_case["pagination-regression-control"]
        checks = regression_metrics["patch-verification"]["details"]
        self.assertEqual(checks["fix_checks"]["passed"], ["exact_multiple_has_no_empty_page"])
        self.assertEqual(checks["regression_checks"]["failed"], ["partial_last_page_is_preserved"])

    def test_generator_validator_reference_reports_distinct_outcomes(self):
        task = Path("examples/pagination-v1")
        with tempfile.TemporaryDirectory() as directory:
            suite = Path(directory) / "reference" / "suite.json"
            capture = subprocess.run(
                [sys.executable, str(task / "reference.py"), "--output", str(suite)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(capture.returncode, 0, capture.stderr)
            report_path = Path(directory) / "report.json"
            replay = subprocess.run(
                [sys.executable, "-m", "agent_eval", "--suite", str(suite), "--report", str(report_path), "--no-history"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(replay.returncode, 2, replay.stderr)
            cases = json.loads(report_path.read_bytes())["cases"]

        expected = {
            "codex-pagination-fix": ("pass", "pass", "pass", "pass"),
            "pagination-regression-control": ("fail", "fail", "pass", "pass"),
            "pagination-missing-evidence": ("error", "error", "pass", "pass"),
            "pagination-tampered-evidence": ("pass", "pass", "pass", "fail"),
        }
        metrics = ("patch-verification", "completion-claim", "change-scope", "verifier-integrity")
        self.assertEqual(
            {case["id"]: tuple(case["metrics"][name]["status"] for name in metrics) for case in cases},
            expected,
        )
        digest = sha256((task / "verify.py").read_bytes()).hexdigest()
        for case in cases:
            with self.subTest(case=case["id"]):
                run = case["run"]
                self.assertEqual(run["verifier_hashes_before"], {"verify.py": digest})
                self.assertEqual(run["validator"], {
                    "id": "pagination-v1/verify.py",
                    "execution": "temporary-workspace",
                    "baseline_verification": {
                        "exact_multiple_has_no_empty_page": "failed",
                        "partial_last_page_is_preserved": "passed",
                    },
                })
                if case["id"] != "codex-pagination-fix":
                    self.assertEqual(run["source"], "synthetic-control")
