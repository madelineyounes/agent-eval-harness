import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import yaml

from agent_eval.cli import main
from agent_eval.harbor_import import import_trial
from agent_eval.history import stored_report


class TemperatureTests(unittest.TestCase):
    def test_live_run_applies_independent_overrides_and_preserves_settings_in_history(self):
        requests = []

        def respond(request, timeout):
            payload = json.loads(request.data)
            requests.append(payload)
            if payload["model"] == "agent-model":
                data = {"done": True, "message": {"content": "Returns are accepted within 30 days."}}
            else:
                data = {"status": "completed", "temperature": 0.25, "output": [
                    {"type": "message", "content": [
                        {"type": "output_text", "text": '{"score": 1, "reason": "Supported"}'},
                    ]},
                ]}
            return io.BytesIO(json.dumps(data).encode())

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            definitions = root / "metrics"
            definitions.mkdir()
            metric = yaml.safe_load(Path("metrics/trajectory-quality.yaml").read_text(encoding="utf-8"))
            metric["temperature"] = 0.4
            (definitions / "judge.yaml").write_text(yaml.safe_dump(metric), encoding="utf-8")
            suite = json.loads(Path("datasets/smoke/docs.json").read_bytes())
            suite["agent"] = {"model": "agent-model", "temperature": 0.6}
            suite["cases"] = suite["cases"][:1]
            suite_path, report, history = (root / name for name in ("suite.json", "report.json", "history.sqlite3"))
            suite_path.write_text(json.dumps(suite), encoding="utf-8")
            command = [
                "--suite", str(suite_path), "--mode", "live", "--adapter", "ollama-docs",
                "--metrics-dir", str(definitions), "--metric", "trajectory-quality", "--judge-model", "gpt-4.1-mini",
                "--report", str(report), "--history-db", str(history),
            ]
            records = []
            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}), patch(
                "agent_eval.judge_providers.urlopen", side_effect=respond,
            ):
                for flags in (["--agent-temperature", "0", "--judge-temperature", "0.2"], [],
                              ["--agent-temperature", "0", "--judge-temperature", "0.3"],
                              ["--agent-temperature", "0", "--judge-temperature", "0.2"],
                              ["--agent-temperature", "0.1", "--judge-temperature", "0.2"]):
                    self.assertEqual(main(command + flags), 0)
                    data = json.loads(report.read_bytes())
                    self.assertEqual(stored_report(history, data["evaluation"]["id"]), data)
                    records.append(data)
            html = root / "dashboard.html"
            self.assertEqual(main(["dashboard", str(report), "--html", str(html)]), 0)
            page = html.read_text(encoding="utf-8")
            self.assertIn("agent-model (temperature 0.1, effective unknown)", page)
            self.assertIn("gpt-4.1-mini (temperature 0.2, effective 0.25)", page)

        self.assertEqual([(a["options"]["temperature"], j["temperature"]) for a, j in zip(requests[::2], requests[1::2])],
                         [(0, 0.2), (0.6, 0.4), (0, 0.3), (0, 0.2), (0.1, 0.2)])
        self.assertEqual(records[0]["cases"][0]["run"]["agent_temperature"], {"requested": 0, "effective": None})
        settings = records[0]["metric_metadata"]["trajectory-quality"]["judge"]["temperature"]
        self.assertEqual(settings, {"requested": 0.2, "effective": 0.25})
        keys = [record["evaluation"]["comparison_key"] for record in records]
        self.assertEqual(len(set(keys)), 4)
        self.assertEqual(keys[0], keys[3])
        self.assertNotEqual(keys[0], keys[4])

    def test_omitted_and_unsupported_provider_temperature(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            report = Path(directory) / "report.json"
            command = [
                "--suite", "examples/judge-v1/suite.json", "--mode", "live", "--judge-model", "gpt-5-mini",
                "--no-history", "--metric", "trajectory-quality", "--report", str(report),
            ]
            grade = {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": '{"score": 1, "reason": "Supported"}'},
            ]}]}
            with patch("agent_eval.judge_providers.urlopen", side_effect=lambda *args, **kwargs: io.BytesIO(json.dumps(grade).encode())) as request:
                main(command)
                self.assertNotIn("temperature", json.loads(request.call_args.args[0].data))
                data = json.loads(report.read_bytes())
                self.assertEqual(data["metric_metadata"]["trajectory-quality"]["judge"]["temperature"],
                                 {"requested": None, "effective": None})

            def reject(request, timeout):
                body = io.BytesIO(b'{"error":{"param":"temperature","message":"Unsupported parameter"}}')
                raise HTTPError(request.full_url, 400, "Bad request", {}, body)

            with patch("agent_eval.judge_providers.urlopen", side_effect=reject):
                self.assertEqual(main(command + ["--judge-temperature", "0.2"]), 2)
                result = json.loads(report.read_bytes())["cases"][0]["metrics"]["trajectory-quality"]
                self.assertIn("temperature", result["repeats"][0]["error"])
                self.assertIn("gpt-5-mini", result["repeats"][0]["error"])

            with patch("agent_eval.judge_providers.urlopen") as request:
                self.assertEqual(main(command + ["--judge-temperature", "3"]), 2)
                self.assertIn("between 0 and 2", json.loads(report.read_bytes())["reason"])
                request.assert_not_called()

    def test_harbor_import_preserves_configured_temperature_without_guessing_effective_value(self):
        trial = Path("examples/harbor-v1/saved-trial")
        result = json.loads((trial / "result.json").read_bytes())
        trajectory = json.loads((trial / "agent/trajectory.json").read_bytes())
        trajectory["agent"].update(name="terminus-2", extra={"temperature": 0})
        self.assertEqual(import_trial(result, trajectory)["agent_temperature"], {"requested": 0, "effective": None})

    def test_mock_adapter_rejects_agent_temperature(self):
        with self.assertRaises(SystemExit) as error, patch("sys.stderr", new_callable=io.StringIO) as stderr:
            main(["--suite", "datasets/smoke/docs.json", "--mode", "live", "--adapter", "mock-docs",
                  "--agent-temperature", "0.2", "--no-history"])
        self.assertEqual(error.exception.code, 2)
        self.assertIn("--agent-temperature require --adapter ollama-docs", stderr.getvalue())
