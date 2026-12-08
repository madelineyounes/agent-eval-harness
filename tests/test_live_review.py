import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agent_eval.cli import main


class LiveReviewTests(unittest.TestCase):
    def test_streams_attempt_evidence_and_promotes_the_exact_reviewed_capture(self):
        suite = json.loads(Path("datasets/smoke/docs.json").read_bytes())
        case = suite["cases"][0]
        suite["cases"] = [case]
        suite["metrics"] = ["response-expectations"]
        captures = iter(("Returns are accepted within 30 days.", None, "Returns are accepted within 10 days."))
        stream = io.StringIO()

        def respond(request, timeout):
            grades = [json.loads(line) for line in stream.getvalue().splitlines()]
            self.assertEqual(grades[-1]["event"], "attempt.tool")
            answer = next(captures)
            if answer is None:
                return io.BytesIO(b'{"done":false}')
            return io.BytesIO(json.dumps({"done": True, "message": {"content": answer}}).encode())

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            suite_path, database = root / "suite.json", root / "history.sqlite"
            suite_path.write_text(json.dumps(suite), encoding="utf-8")
            with redirect_stdout(stream), patch("agent_eval.judge_providers.urlopen", side_effect=respond):
                self.assertEqual(main([
                    "--suite", str(suite_path), "--mode", "live", "--adapter", "ollama-docs",
                    "--agent-model", "local-model", "--agent-temperature", "0", "--agent-attempts", "3",
                    "--events", "--history-db", str(database),
                ]), 2)
            events = [json.loads(line) for line in stream.getvalue().splitlines()]
            self.assertEqual(events[0]["event"], "evaluation.started")
            self.assertEqual(events[-1]["event"], "evaluation.finished")
            self.assertEqual(events[-1]["status"], "error")
            evaluation_id = events[-1]["evaluation_id"]
            self.assertEqual({event["evaluation_id"] for event in events}, {evaluation_id})
            attempts = [event for event in events if event["event"] == "attempt.scored"]
            self.assertEqual([event["status"] for event in attempts], ["pass", "error", "fail"])
            first, incomplete, wrong = (event["run_id"] for event in attempts)
            self.assertEqual(len({first, incomplete, wrong}), 3)
            captured = next(event["capture"] for event in events if event["event"] == "attempt.captured" and event["run_id"] == first)
            self.assertEqual(captured["agent_model"], "local-model")
            self.assertEqual(captured["agent_temperature"]["requested"], 0)

            dataset = root / "dataset"
            (dataset / "cases").mkdir(parents=True)
            original = {**case, "split": "development", "provenance": {"source": "synthetic", "origin": "fixture"}}
            case_id = case["id"]
            manifest = {
                "schema_version": 1, "dataset_version": suite["dataset_version"], "metrics": suite["metrics"],
                "splits": {"development": [case_id], "held-out": []},
            }
            (dataset / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            case_path = dataset / "cases" / f"{case_id}.json"
            case_path.write_text(json.dumps(original), encoding="utf-8")
            output = root / "staged"
            command = [
                "promote", "--dataset", str(dataset), "--history-run", evaluation_id, "--history-db", str(database),
                "--output", str(output), "--reason", "Reviewed the exact answer and lookup", "--include-reviewed-capture",
            ]
            for selected in (incomplete, wrong):
                self.assertEqual(main(command + ["--run-id", selected]), 2)
            self.assertFalse(output.exists())
            for _ in range(2):
                self.assertEqual(main(command + ["--run-id", first]), 0)
            paths = list(output.rglob(f"{case_id}.json"))
            self.assertEqual(len(paths), 1)
            proposed = json.loads(paths[0].read_bytes())
            self.assertEqual(proposed["run"], captured)
            reference = proposed["references"][-1]
            self.assertEqual(reference["evaluation_id"], evaluation_id)
            self.assertEqual(reference["attempt_position"], 1)
            self.assertEqual(reference["run_id"], first)
            self.assertEqual(json.loads(case_path.read_bytes()), original)
            reference_only = root / "reference-only"
            staged_reference = [str(reference_only) if value == str(output) else value for value in command
                                if value != "--include-reviewed-capture"]
            self.assertEqual(main(staged_reference + ["--run-id", first]), 0)
            reference_case = json.loads(next(reference_only.rglob(f"{case_id}.json")).read_bytes())
            self.assertEqual(reference_case["run"], original["run"])
            self.assertEqual(reference_case["references"][-1]["capture_review"], "review-before-including-capture")
            shutil.copyfile(paths[0], case_path)
            self.assertEqual(main(["--dataset", str(dataset), "--no-history"]), 0)
