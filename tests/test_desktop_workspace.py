import json
import tempfile
import unittest
from pathlib import Path

from agent_eval.desktop_workspace import Workspace, run_worker
from agent_eval.history import stored_report


class DesktopWorkspaceTests(unittest.TestCase):
    def test_configure_metric_and_golden_then_run_compare_and_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = Workspace(root)
            metric = {
                "id": "return-window", "version": "1", "type": "deterministic",
                "evaluator": "response-expectations", "expected": {"answer_contains": ["30 days"]},
                "documentation": {"name": "Return window", "evidence": "The final answer."},
            }
            draft = workspace.stage_metric(metric)
            self.assertFalse((root / "metrics" / "return-window.yaml").exists())
            workspace.publish_metric(draft)

            case = {
                "id": "returns", "group": "main", "split": "development",
                "prompt": "How long do I have to return an order?", "scenario_family": "returns",
                "expected": {}, "provenance": {"source": "synthetic", "origin": "Desktop test fixture"},
                "run": {"id": "manual-returns", "final_response": "You have 30 days.", "tool_calls": []},
            }
            staged = workspace.stage_case("policy", "v1", ["return-window"], case)
            approved = workspace.publish_dataset(staged)
            records = []
            for _ in range(2):
                job = workspace.prepare_run(approved, kind="dataset", split="development", metrics=["return-window"])
                self.assertEqual(run_worker(job), 0)
                report = json.loads(job.with_name("report.json").read_bytes())
                records.append(report["evaluation"]["id"])
                self.assertEqual(stored_report(workspace.history, records[-1])["status"], "pass")
            self.assertEqual(len(workspace.runs(source="policy", status="pass", metric="return-window")), 2)
            self.assertEqual(workspace.compare(*records)["return-window"]["change"], "Unchanged")
            exported = root / "export.json"
            workspace.export_report(records[0], exported)
            self.assertEqual(workspace.import_report(exported), records[0])
            self.assertEqual(len(workspace.runs()), 2)
