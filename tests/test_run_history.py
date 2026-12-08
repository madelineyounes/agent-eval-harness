import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from agent_eval.history import comparison_key, save_report
from agent_eval.reporting import rates


class RunHistoryTests(unittest.TestCase):
    def test_sample_standard_deviation_counts_scored_cases(self):
        results = [{"status": "pass", "score": 1}, {"status": "fail", "score": 3}, {"status": "error", "score": 10}]
        summary = rates(results)
        self.assertEqual(summary["score_count"], 2)
        self.assertEqual(summary["mean_score"], 2)
        self.assertAlmostEqual(summary["score_stddev"], 2 ** 0.5)
        self.assertIsNone(rates(results[:1])["score_stddev"])

    def test_cli_stores_passing_failing_and_setup_error_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "runs.sqlite3"
            output = Path(directory) / "report.json"
            reports = []
            suites = [
                ("datasets/smoke/review.json", 0),
                ("datasets/demo/coding-failure.json", 1),
                (str(Path(directory) / "missing.json"), 2),
            ]
            for suite, code in suites:
                process = subprocess.run(
                    [sys.executable, "-m", "agent_eval", "--suite", suite,
                     "--history-db", str(database), "--report", str(output)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(process.returncode, code, process.stderr)
                reports.append(json.loads(output.read_text(encoding="utf-8")))

            with closing(sqlite3.connect(database)) as connection:
                rows = connection.execute("SELECT report_json FROM evaluation_runs ORDER BY rowid").fetchall()
            self.assertEqual([json.loads(row[0]) for row in rows], reports)
            self.assertEqual([report["status"] for report in reports], ["pass", "fail", "error"])
            self.assertEqual(len({report["evaluation"]["id"] for report in reports}), 3)
            self.assertTrue(reports[0]["evaluation"]["comparison_key"])
            self.assertNotIn("comparison_key", reports[-1]["evaluation"])

    def test_compatibility_depends_on_expectations_and_metric_settings(self):
        suite = {"cases": [{"id": "one", "expected": {"value": 1}, "run": {"value": 1}}]}
        settings = {"check": {"version": "1"}}
        key = comparison_key(suite, settings, "replay")
        suite["cases"][0]["run"]["value"] = 2
        self.assertEqual(comparison_key(suite, settings, "replay"), key)
        self.assertNotEqual(comparison_key(suite, {"check": {"version": "2"}}, "replay"), key)
        suite["cases"][0]["expected"]["value"] = 2
        self.assertNotEqual(comparison_key(suite, settings, "replay"), key)

    def test_saving_the_same_report_twice_keeps_one_row(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "runs.sqlite3"
            report = {"evaluation": {"id": "one", "started_at": "2026-01-01T00:00:00+00:00"}}
            save_report(database, report)
            save_report(database, report)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM evaluation_runs").fetchone()[0], 1)

    def test_importing_legacy_and_current_reports_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database, saved = root / "runs.sqlite3", root / "saved.json"
            legacy = Path("examples/judge-v1/report.json")
            result = subprocess.run(
                [sys.executable, "-m", "agent_eval", "--suite", "datasets/smoke/review.json", "--no-history",
                 "--report", str(saved)], capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            for _ in range(2):
                result = subprocess.run(
                    [sys.executable, "-m", "agent_eval", "history", "import", str(legacy), str(saved),
                     "--history-db", str(database)], capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            with closing(sqlite3.connect(database)) as connection:
                records = [json.loads(body) for body, in connection.execute("SELECT report_json FROM evaluation_runs ORDER BY rowid")]
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0]["evaluation"]["kind"], "import")
            self.assertNotIn("comparison_key", records[0]["evaluation"])
            self.assertEqual(records[1], json.loads(saved.read_text(encoding="utf-8")))

    def test_database_only_run_can_be_listed_exported_and_replayed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database, report_path = root / "history.sqlite3", root / "export.json"
            suite = "examples/judge-v1/suite.json"
            db_args = ["--history-db", str(database)]

            def run(*args):
                return subprocess.run(
                    [sys.executable, "-m", "agent_eval", *args],
                    capture_output=True, text=True, check=True,
                ).stdout

            run("--suite", suite, *db_args)
            self.assertFalse(report_path.exists())
            record, = json.loads(run("history", "list", *db_args))
            self.assertEqual(record["status"], "pass")
            self.assertTrue(record["comparable"])
            self.assertEqual(record["source"], suite)
            run("history", "export", record["id"], *db_args, "--report", str(report_path))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["evaluation"]["id"], record["id"])
            self.assertIn("tool_calls", report["cases"][0]["run"])
            run("--suite", suite, "--run-file", str(report_path), "--no-history")
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute(
                    "SELECT run_id, metric_id, score_count FROM evaluation_metrics WHERE case_group = 'overall'"
                ).fetchall(), [(record["id"], "loop-detection", 0)])

    def test_report_path_cannot_replace_the_history_database(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            args = [sys.executable, "-m", "agent_eval", "--suite", "datasets/smoke/review.json",
                    "--history-db", str(database)]
            subprocess.run(args, capture_output=True, check=True)
            result = subprocess.run([*args, "--report", str(database)], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("history database", result.stderr)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM evaluation_runs").fetchone()[0], 1)

    def test_concurrent_writes_keep_distinct_runs_and_deduplicate_retries(self):
        from concurrent.futures import ThreadPoolExecutor

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            reports = [
                {"evaluation": {"id": str(index), "started_at": "2026-01-01T00:00:00+00:00"}}
                for index in range(8)
            ]
            with ThreadPoolExecutor(max_workers=4) as executor:
                list(executor.map(lambda report: save_report(database, report), reports * 2))
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM evaluation_runs").fetchone()[0], 8)
