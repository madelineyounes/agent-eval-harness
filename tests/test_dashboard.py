import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_eval.dashboard import metric_change


class DashboardTests(unittest.TestCase):
    def test_distinguishes_mixed_case_transitions_from_aggregate_comparisons(self):
        counts = {"pass": 1, "fail": 1, "error": 0}
        current = {"counts": counts, "mean_score": 0.6}
        prior = {"cases": {"a": "pass", "b": "fail"}, "counts": counts, "mean_score": 0.5}
        change, rate, mean = metric_change(current, {"a": "fail", "b": "pass"}, prior)
        self.assertEqual((change, rate), ("Mixed", 0))
        self.assertAlmostEqual(mean, 0.1)
        prior.pop("cases")
        self.assertEqual(metric_change(current, {"a": "fail", "b": "pass"}, prior)[:2], ("Improvement", 0))

    def test_renders_database_only_runs_and_escaped_failure_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database, suite = root / "history.sqlite3", root / "review.json"
            output = root / "dashboard.html"
            fixture = json.loads(Path("datasets/smoke/review.json").read_text(encoding="utf-8"))
            fixture["cases"][0]["id"] = "<script>case</script>"

            def run(*args, expected=0):
                result = subprocess.run([sys.executable, "-m", "agent_eval", *map(str, args)],
                                        capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, expected, result.stderr)
                return result.stdout

            for expected in (0, 1):
                if expected:
                    fixture["cases"][0]["run"]["review_findings"] = []
                suite.write_text(json.dumps(fixture), encoding="utf-8")
                run("--suite", suite, "--history-db", database, expected=expected)
                records = json.loads(run("history", "list", "--history-db", database))
                run("dashboard", "--run-id", records[0]["id"], "--history-db", database, "--html", output)
                page = output.read_text(encoding="utf-8")
                self.assertIn("<title>Pomona | Evaluation results</title>", page)
                self.assertIn('<p class="wordmark">', page)
                self.assertIn('id="dashboard-theme"', page)
                self.assertIn("data:image/png;base64,", page)
                self.assertIn('class="logo"', page)
                self.assertIn('rel="icon"', page)
                self.assertEqual(re.findall(r'<option value="(\w+)">', page), ["green", "black", "blue", "cream", "dark"])
                loaded = re.findall(r'(?:url\(|<link[^>]* href=|src=)"([^"]*)"', page)
                self.assertGreaterEqual(len(loaded), 8)
                self.assertTrue(all(target.startswith("data:") for target in loaded))
                if expected == 0:
                    self.assertIn("No earlier compatible run", page)
                else:
                    self.assertIn("Regression", page)
                    self.assertIn("-50.0 pp", page)
                    self.assertIn("Recent comparable runs", page)
                    self.assertIn("&lt;script&gt;case&lt;/script&gt;", page)
                    self.assertNotIn("<script>case</script>", page)
                    self.assertEqual(page.count("<script>"), 2)

    def test_uses_a_durable_ci_archive_and_names_incompatible_and_missing_suites(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = json.loads(Path("datasets/smoke/review.json").read_text(encoding="utf-8"))
            suite, report = root / "suite.json", root / "review.json"
            baseline, html = root / "baseline.json", root / "dashboard.html"
            revision = "a" * 40

            def run(*args, expected=0):
                result = subprocess.run([sys.executable, "-m", "agent_eval", *map(str, args)],
                                        capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, expected, result.stderr)

            suite.write_text(json.dumps(fixture), encoding="utf-8")
            run("--suite", suite, "--report", report, "--no-history")
            original = json.loads(report.read_text(encoding="utf-8"))
            overall = original["summary"]["metrics"]["review-findings"]["overall"]
            baseline.write_text(json.dumps({
                "schema_version": 1, "workflow_run": {"head_sha": revision, "id": 42, "attempt": 2},
                "suites": {"review": {"status": "pass", "comparison_key": original["evaluation"]["comparison_key"],
                                      "metrics": {"review-findings": overall}}},
            }), encoding="utf-8")

            for compatible in (True, False):
                fixture["cases"][0]["run"]["review_findings"] = []
                if not compatible:
                    fixture["cases"][0]["expected"]["review_findings"][0][2] += "-different"
                suite.write_text(json.dumps(fixture), encoding="utf-8")
                run("--suite", suite, "--report", report, "--no-history", expected=1)
                run("dashboard", report, root / "docs.json", "--baseline-archive", baseline,
                    "--base-revision", revision, "--html", html)
                page = html.read_text(encoding="utf-8")
                self.assertIn("Skipped", page)
                self.assertIn("Regression" if compatible else "Incompatible baseline", page)
                if compatible:
                    self.assertIn("workflow run 42, attempt 2", page)
                    self.assertIn("100.0% (2/2)", page)
