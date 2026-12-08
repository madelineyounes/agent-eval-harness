import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from agent_eval.cli import main


class BamlJudgeTests(unittest.TestCase):
    def test_baml_report_records_judge_usage_and_preserves_agent_trace(self):
        registry = Mock()
        grade = Mock(return_value=SimpleNamespace(score=0.75, reason="The lookup supports the answer."))

        def collector():
            log = SimpleNamespace(id=f"judge-{grade.call_count + 1}", timing=SimpleNamespace(duration_ms=25),
                                  calls=[object()])
            usage = SimpleNamespace(input_tokens=10, output_tokens=4, cached_input_tokens=None)
            return SimpleNamespace(usage=usage, last=log)

        modules = {
            "baml_py": SimpleNamespace(ClientRegistry=lambda: registry, Collector=collector),
            "baml_client": SimpleNamespace(b=SimpleNamespace(GradeTrajectoryV1=grade)),
        }
        examples = Path(__file__).resolve().parents[1] / "examples" / "judge-v1"
        suite = examples / "suite.json"
        run = json.loads(suite.read_text(encoding="utf-8"))["cases"][0]["run"]
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.json"
            failed_report = Path(directory) / "failed.json"
            args = ["--suite", str(suite), "--mode", "live", "--metric", "trajectory-quality",
                    "--judge-backend", "baml", "--judge-provider", "ollama", "--judge-model", "test-model",
                    "--judge-temperature", "0.2"]
            with patch.dict(sys.modules, modules), patch.dict(os.environ, {"OLLAMA_BASE_URL": "http://localhost:11435"}):
                code = main([*args, "--repeats", "2", "--report", str(report)])
                grade.side_effect = ValueError("Raw response text")
                failure_code = main([*args, "--report", str(failed_report)])
            self.assertEqual(code, 0)
            self.assertEqual(failure_code, 2)
            saved = json.loads(report.read_text(encoding="utf-8"))
            case = saved["cases"][0]
            failure = json.loads(failed_report.read_text(encoding="utf-8"))["cases"][0]["metrics"]["trajectory-quality"]
        self.assertEqual(case["run"], run)
        result = case["metrics"]["trajectory-quality"]
        self.assertEqual(result["judge_backend"], "baml-v1")
        self.assertEqual(result["provider"], "ollama")
        self.assertEqual(saved["metric_metadata"]["trajectory-quality"]["judge"]["judge_backend"], "baml-v1")
        self.assertEqual([repeat["usage"] for repeat in result["repeats"]],
                         [{"input_tokens": 10, "output_tokens": 4}] * 2)
        self.assertEqual([repeat["trace"] for repeat in result["repeats"]], [
            {"id": "judge-1", "duration_ms": 25, "model_calls": 1},
            {"id": "judge-2", "duration_ms": 25, "model_calls": 1},
        ])
        self.assertEqual(failure["repeats"][0]["trace"]["id"], "judge-3")
        self.assertEqual(failure["repeats"][0]["error"], "BAML judge call failed (ValueError)")
        self.assertEqual(grade.call_count, 3)
        evidence = json.loads(grade.call_args.args[1])
        self.assertEqual(evidence["tool_calls"], [{"step": 1, "call": run["tool_calls"][0]}])
        self.assertEqual(registry.add_llm_client.call_args.kwargs["options"]["base_url"], "http://localhost:11435/v1")
        self.assertEqual(registry.add_llm_client.call_args.kwargs["options"]["temperature"], 0.2)
