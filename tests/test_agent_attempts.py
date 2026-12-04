import json
import tempfile
import unittest
from pathlib import Path

from agent_eval.cli import evaluate_suite, main
from agent_eval.history import stored_report


def case_with_attempts():
    return {
        "id": "reply",
        "expected": {"answer_contains": ["expected"]},
        "attempts": [
            {"id": "first", "final_response": "expected"},
            {"id": "second", "final_response": "wrong"},
        ],
    }


class AgentAttemptTests(unittest.TestCase):
    def test_replay_aggregates_attempts_and_keeps_missing_slots(self):
        suite = {"metrics": ["response-expectations"], "cases": [case_with_attempts()]}
        for count, threshold, status, completed in ((2, 0.5, "pass", 2), (2, 0.51, "fail", 2), (3, 0.5, "error", 2)):
            with self.subTest(count=count, threshold=threshold):
                report = {"status": "pass", "cases": []}
                evaluate_suite(suite, None, report, agent_attempts=count, attempt_threshold=threshold)
                case = report["cases"][0]
                metric = case["metrics"]["response-expectations"]
                self.assertEqual(report["status"], status)
                self.assertEqual(report["summary"]["cases"]["overall"]["counts"][status], 1)
                self.assertEqual(metric["attempt_summary"]["mean"], 0.5)
                self.assertAlmostEqual(metric["attempt_summary"]["sample_stddev"], 0.70710678)
                self.assertEqual(metric["attempt_summary"]["completed"], completed)
                self.assertEqual(metric["attempt_summary"]["expected"], count)
                self.assertEqual([attempt["run_id"] for attempt in case["attempts"][:2]], ["first", "second"])
                if count == 3:
                    self.assertEqual(case["attempts"][2]["status"], "missing")

    def test_mixed_configurations_and_duplicate_attempt_ids_are_rejected(self):
        for field, values, message in (
            ("agent_model", ("a", "b"), "differ in agent model"),
            ("id", ("same", "same"), "unique, nonempty run ID"),
        ):
            with self.subTest(field=field):
                case = case_with_attempts()
                for run, value in zip(case["attempts"], values, strict=True):
                    run[field] = value
                with self.assertRaisesRegex(ValueError, message):
                    evaluate_suite({"metrics": ["response-expectations"], "cases": [case]}, None,
                                   {"status": "pass", "cases": []}, agent_attempts=2)

    def test_judge_repeats_stay_with_each_attempt_and_unrounded_mean_sets_the_verdict(self):
        case = case_with_attempts()
        for run in case["attempts"]:
            run["tool_calls"] = []
        scores = iter((0.3, 0.5, 0.6, 0.8))
        report = {"status": "pass", "cases": []}
        evaluate_suite(
            {"metrics": ["trajectory-quality"], "cases": [case]}, None, report, mode="live",
            judge=lambda run: {"score": next(scores), "reason": "Synthetic grade"},
            judge_threshold=0.55, repeats=2, agent_attempts=2,
        )
        result = report["cases"][0]
        metric = result["metrics"]["trajectory-quality"]
        self.assertEqual(report["status"], "pass")
        self.assertAlmostEqual(metric["score"], 0.55)
        self.assertEqual(metric["attempt_summary"]["threshold"], 0.55)
        self.assertEqual([len(attempt["metrics"]["trajectory-quality"]["repeats"]) for attempt in result["attempts"]], [2, 2])

    def test_live_attempts_persist_and_replay_with_their_original_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = root / "history.sqlite"
            report = root / "report.json"
            suite = "datasets/smoke/docs.json"
            self.assertEqual(main([
                "--suite", suite, "--mode", "live", "--adapter", "mock-docs", "--agent-attempts", "2",
                "--report", str(report), "--history-db", str(db),
            ]), 0)
            current = json.loads(report.read_bytes())
            self.assertEqual(stored_report(db, current["evaluation"]["id"]), current)
            ids = [attempt["run_id"] for case in current["cases"] for attempt in case["attempts"]]
            self.assertEqual(len(set(ids)), 6)

            replay = root / "replay.json"
            self.assertEqual(main([
                "--suite", suite, "--run-file", str(report), "--agent-attempts", "2",
                "--report", str(replay), "--no-history",
            ]), 0)
            repeated = json.loads(replay.read_bytes())
            self.assertEqual([a["run_id"] for c in repeated["cases"] for a in c["attempts"]], ids)
            html = root / "attempts.html"
            self.assertEqual(main(["dashboard", str(replay), "--html", str(html)]), 0)
            self.assertIn("Agent attempts", html.read_text(encoding="utf-8"))
