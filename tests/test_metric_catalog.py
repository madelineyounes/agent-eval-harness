import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_eval.cli import evaluate_suite, main
from agent_eval.metric_config import load_metrics, parse_metric


class MetricCatalogTests(unittest.TestCase):
    def test_mixed_metrics_link_to_their_recorded_catalog_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report, other, html = (root / name for name in ("report.json", "other.json", "dashboard.html"))
            with patch("agent_eval.cli.make_judge", return_value=lambda run: {"score": 1, "reason": "Synthetic"}):
                self.assertEqual(main([
                    "--suite", "examples/judge-v1/suite.json", "--mode", "live", "--metric", "loop-detection",
                    "--metric", "trajectory-quality", "--judge-provider", "ollama", "--judge-model", "catalog-judge",
                    "--no-history", "--report", str(report),
                ]), 0)
            data = json.loads(report.read_text(encoding="utf-8"))
            metrics = data["metric_metadata"]
            self.assertEqual(metrics["loop-detection"]["documentation"]["name"], "Loop detection")
            metrics["trajectory-quality"]["judge"]["model"] = "alternate-judge"
            other.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(main(["dashboard", str(report), str(other), "--html", str(html)]), 0)
            page = html.read_text(encoding="utf-8")
            for value in ("Metric catalog", "Loop detection", "Evidence", "Pass", "Fail", "Missing evidence",
                          "Rubric summary", "catalog-judge", "alternate-judge"):
                self.assertIn(value, page)
            self.assertRegex(page, r'<a class="metric-link" href="#metric-card-\d+">loop-detection</a>')
            self.assertEqual(page.count("<h3>Loop detection</h3>"), 1)
            self.assertEqual(page.count("<h3>Trajectory quality</h3>"), 2)

    def test_legacy_and_undocumented_custom_metrics_show_a_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            html = Path(directory) / "dashboard.html"
            self.assertEqual(main(["dashboard", "examples/judge-v1/report.json", "--html", str(html)]), 0)
            self.assertIn("Description unavailable in this report", html.read_text(encoding="utf-8"))
        custom = {
            "id": "custom-contract", "version": "1", "type": "deterministic", "evaluator": "loop-detection",
        }
        self.assertIsNone(parse_metric(custom).documentation)
        with self.assertRaisesRegex(ValueError, "documentation"):
            parse_metric({**custom, "documentation": {"description": []}})

    def test_documentation_does_not_change_evaluation_compatibility(self):
        suite = json.loads(Path("examples/judge-v1/suite.json").read_text(encoding="utf-8"))
        raw = {"id": "loop-detection", "version": "1", "type": "deterministic", "evaluator": "loop-detection"}
        without = {"status": "pass", "cases": [], "evaluation": {"split": None}}
        with_docs = {"status": "pass", "cases": [], "evaluation": {"split": None}}
        for definition, report in ((raw, without), ({**raw, "documentation": {"name": "Loop detection"}}, with_docs)):
            evaluate_suite(suite, None, report, definitions={"loop-detection": parse_metric(definition)})
        self.assertEqual(with_docs["evaluation"]["comparison_key"], without["evaluation"]["comparison_key"])

    def test_every_built_in_metric_has_catalog_documentation(self):
        fields = {"name", "description", "evidence", "pass", "fail", "missing_evidence"}
        for metric in load_metrics().values():
            with self.subTest(metric=metric.id):
                self.assertTrue(fields <= metric.documentation.keys())
                if metric.type == "llm-judge":
                    self.assertTrue(metric.documentation["rubric_summary"])
