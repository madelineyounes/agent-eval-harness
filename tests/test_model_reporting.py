import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_eval.cli import evaluate_suite, main
from agent_eval.harbor_import import import_trial


class ModelReportingTests(unittest.TestCase):
    def test_dashboard_distinguishes_mixed_agent_models_from_effective_judge(self):
        fixture = json.loads(Path("examples/judge-v1/suite.json").read_text(encoding="utf-8"))
        first = fixture["cases"][0]
        first["run"]["agent_model"] = "agent-family/model-a"
        fixture["cases"].extend([
            {**first, "id": "other-agent", "run": {**first["run"], "agent_model": "agent-family/model-b"}},
            {**first, "id": "legacy-agent", "run": {**first["run"], "agent_model": None}},
        ])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            suite, report, html = (root / name for name in ("suite.json", "report.json", "dashboard.html"))
            suite.write_text(json.dumps(fixture), encoding="utf-8")
            with patch("agent_eval.cli.make_judge", return_value=lambda run: {"score": 1, "reason": "Synthetic"}) as judge:
                code = main([
                    "--suite", str(suite), "--mode", "live", "--metric", "loop-detection",
                    "--metric", "trajectory-quality", "--judge-provider", "ollama", "--judge-model", "judge-test",
                    "--no-history", "--report", str(report),
                ])
                self.assertEqual(code, 0)
                self.assertEqual(judge.call_args.args[:2], ("ollama", "judge-test"))
            data = json.loads(report.read_text(encoding="utf-8"))
            metadata = data["metric_metadata"]
            self.assertEqual(metadata["loop-detection"]["type"], "deterministic")
            self.assertEqual(metadata["trajectory-quality"]["judge"]["model"], "judge-test")
            self.assertEqual(metadata["trajectory-quality"]["judge"]["provider"], "ollama")
            self.assertEqual(main(["dashboard", str(report), "--html", str(html)]), 0)
            page = html.read_text(encoding="utf-8")
            for value in ("Assessed agent models by case", "agent-family/model-a", "agent-family/model-b",
                          "Model unavailable", "Deterministic", "LLM judge", "ollama / judge-test"):
                self.assertIn(value, page)

    def test_setup_error_still_renders_the_effective_judge(self):
        with tempfile.TemporaryDirectory() as directory:
            report, html = (Path(directory) / name for name in ("report.json", "dashboard.html"))
            with patch("agent_eval.cli.make_judge", side_effect=ValueError("Judge credentials are missing")):
                self.assertEqual(main([
                    "--suite", "examples/judge-v1/suite.json", "--mode", "live", "--metric", "trajectory-quality",
                    "--judge-model", "judge-for-error", "--no-history", "--report", str(report),
                ]), 2)
            self.assertEqual(main(["dashboard", str(report), "--html", str(html)]), 0)
            page = html.read_text(encoding="utf-8")
            self.assertIn("openai / judge-for-error", page)
            self.assertIn("Judge credentials are missing", page)

    def test_failed_judge_request_keeps_its_provider_and_model(self):
        suite = json.loads(Path("examples/judge-v1/suite.json").read_text(encoding="utf-8"))
        report = {"status": "pass", "cases": []}

        def failed_request(run):
            raise OSError("Request failed")

        evaluate_suite(suite, ["trajectory-quality"], report, mode="live", judge=failed_request, judge_model="error-judge")
        result = report["cases"][0]["metrics"]["trajectory-quality"]
        self.assertEqual(result["status"], "error")
        self.assertEqual((result["provider"], result["model"]), ("openai", "error-judge"))

    def test_legacy_report_lists_missing_type_and_agent_model(self):
        with tempfile.TemporaryDirectory() as directory:
            html = Path(directory) / "dashboard.html"
            self.assertEqual(main(["dashboard", "examples/judge-v1/report.json", "--html", str(html)]), 0)
            page = html.read_text(encoding="utf-8")
            self.assertIn("Type unavailable", page)
            self.assertIn("Model unavailable", page)

    def test_harbor_import_uses_the_recorded_atif_model(self):
        source = Path("examples/harbor-v1/saved-trial")
        trial = json.loads((source / "result.json").read_text(encoding="utf-8"))
        trajectory = json.loads((source / "agent/trajectory.json").read_text(encoding="utf-8"))
        self.assertIsNone(import_trial(trial, trajectory).get("agent_model"))
        trajectory["agent"]["model_name"] = "agent-family/imported-model"
        self.assertEqual(import_trial(trial, trajectory)["agent_model"], "agent-family/imported-model")
