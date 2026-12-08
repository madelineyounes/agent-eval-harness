import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_eval.dashboard import metric_change


class DashboardTests(unittest.TestCase):
    def test_shows_mixed_transitions_even_when_the_pass_rate_is_unchanged(self):
        current = {"pass_rate": 0.5, "mean_score": 0.6}
        prior = {"cases": {"a": "pass", "b": "fail"}, "mean_score": 0.5}
        change, rate, mean = metric_change(current, {"a": "fail", "b": "pass"}, prior)
        self.assertEqual((change, rate), ("Mixed", 0))
        self.assertAlmostEqual(mean, 0.1)
        self.assertEqual(metric_change(current, {"a": "pass", "b": "error"}, prior), ("Incomplete", None, None))
        self.assertEqual(metric_change({"pass_rate": 1}, {"a": "pass", "b": "pass"}, prior), ("Improvement", 0.5, None))

    def test_uses_an_archived_baseline_with_empty_local_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            suite, report = root / "suite.json", root / "review.json"
            snapshot, markdown = root / "snapshot.json", root / "results.md"
            html = root / "dashboard.html"
            fixture = json.loads(Path("datasets/smoke/review.json").read_text(encoding="utf-8"))
            git_commit = "a" * 40

            def run(*args, expected=0):
                result = subprocess.run([sys.executable, "-m", "agent_eval", *map(str, args)],
                                        capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, expected, result.stderr)

            suite.write_text(json.dumps(fixture), encoding="utf-8")
            run("--suite", suite, "--report", report, "--no-history")
            run("dashboard", report, "--snapshot", snapshot, "--html", html)
            archive = json.loads(snapshot.read_text(encoding="utf-8"))
            self.assertNotIn(fixture["cases"][0]["id"], json.dumps(archive))
            archive["workflow_run"] = {"commit": git_commit, "created_at": "2026-12-01T00:00:00Z"}
            snapshot.write_text(json.dumps(archive), encoding="utf-8")

            fixture["cases"][0]["run"]["review_findings"] = []
            suite.write_text(json.dumps(fixture), encoding="utf-8")
            run("--suite", suite, "--report", report, "--no-history", expected=1)
            run("dashboard", report, "--html", html, "--markdown", markdown, "--history-db", root / "empty.sqlite3",
                "--baseline-archive", snapshot, "--base-revision", git_commit)
            self.assertIn("| Regression |", markdown.read_text(encoding="utf-8"))
            self.assertIn(git_commit, html.read_text(encoding="utf-8"))

            fixture["cases"][1]["expected"]["review_findings"] = [["app.py", "store", "wrong-default"]]
            suite.write_text(json.dumps(fixture), encoding="utf-8")
            run("--suite", suite, "--report", report, "--no-history", expected=1)
            run("dashboard", report, "--html", html, "--markdown", markdown,
                "--baseline-archive", snapshot, "--base-revision", git_commit)
            self.assertIn("Incompatible baseline", markdown.read_text(encoding="utf-8"))

    def test_cli_renders_regression_and_skipped_suite_using_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "history.sqlite3"
            suite = root / "suite.json"
            report = root / "review.json"
            fixture = json.loads(Path("datasets/smoke/review.json").read_text(encoding="utf-8"))
            fixture["cases"][0]["id"] = "<script>case</script>"
            for code in (0, 1):
                if code:
                    fixture["cases"][0]["run"]["review_findings"] = []
                suite.write_text(json.dumps(fixture), encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, "-m", "agent_eval", "--suite", str(suite), "--report", str(report),
                     "--history-db", str(database)], capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, code, result.stderr)

            html, markdown = root / "dashboard.html", root / "summary.md"
            result = subprocess.run(
                [sys.executable, "-m", "agent_eval", "dashboard", str(report), str(root / "docs.json"),
                 "--history-db", str(database), "--html", str(html), "--markdown", str(markdown)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            page = html.read_text(encoding="utf-8")
            self.assertIn("Regression", page)
            self.assertIn('href="#evidence"', page)
            self.assertIn('id="evidence"', page)
            self.assertIn("<figcaption>Case outcomes</figcaption>", page)
            self.assertIn("<figcaption>Pass-rate change</figcaption>", page)
            self.assertIn('class="loss"', page)
            self.assertIn('-50.0 pp', page)
            self.assertIn("&lt;script&gt;case&lt;/script&gt;", page)
            self.assertNotIn("<script>", page)
            table = markdown.read_text(encoding="utf-8")
            self.assertIn("| docs | Skipped |", table)
            self.assertIn("| Regression |", table)
            self.assertIn("-50.0 pp", table)
