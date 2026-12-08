import json
import os
import re
import shutil
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4

import yaml

from agent_eval.cli import main as evaluate
from agent_eval.dashboard import comparison_data, metric_change
from agent_eval.goldens import SPLITS, case_path, load_dataset, promote, read, validate_case
from agent_eval.history import list_reports, read_saved_report, same_location, save_report, stored_report
from agent_eval.judge_providers import validate_temperature
from agent_eval.metric_config import DEFAULT_DIRECTORY, JudgeMetric, load_metrics, parse_metric


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, mode="w", newline="\n", encoding="utf-8", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(text)
        except BaseException:
            handle.close()
            temporary.unlink()
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, value):
    write_text(path, json.dumps(value, indent=2, allow_nan=False) + "\n")


def segment(value, label):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value) or value.endswith("."):
        raise ValueError(f"Choose a {label} with letters, numbers, dots, underscores, or hyphens")
    return value


class Workspace:
    def __init__(self, root, history=None):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError("Choose an existing workspace folder")
        self.history = Path(history).resolve() if history else self.root / "artifacts" / "eval-history.sqlite3"

    def inside(self, *parts):
        path = self.root.joinpath(*parts)
        if not path.resolve().is_relative_to(self.root):
            raise ValueError("The selected path leaves the workspace")
        return path

    def runs(self, *, source="", date="", status="", metric=""):
        if not self.history.exists():
            return []
        filtered = []
        for row in list_reports(self.history, -1):
            if source.casefold() not in (row.get("source") or "").casefold():
                continue
            if date and not row["started_at"].startswith(date):
                continue
            if status and row["status"] != status:
                continue
            if metric and metric not in comparison_data(self.report(row["id"])):
                continue
            filtered.append(row)
        return filtered

    def report(self, run_id):
        return stored_report(self.history, run_id)

    def export_report(self, run_id, path):
        path = Path(path)
        if same_location(path, self.history):
            raise ValueError("Choose an export path separate from the history database")
        write_json(path, self.report(run_id))

    def import_report(self, path):
        path = Path(path)
        if same_location(path, self.history):
            raise ValueError("Choose a JSON report")
        report = read_saved_report(path)
        save_report(self.history, report)
        return report["evaluation"]["id"]

    def compare(self, baseline_id, candidate_id):
        before, after = self.report(baseline_id), self.report(candidate_id)
        key = before["evaluation"].get("comparison_key")
        if not key or key != after["evaluation"].get("comparison_key"):
            raise ValueError("Choose two runs with compatible evaluation settings")
        baseline = comparison_data(before)
        output = {}
        for metric, result in comparison_data(after).items():
            change, pass_delta, mean_delta = metric_change(result, result["cases"], baseline[metric])
            output[metric] = {"change": change, "pass_rate_delta": pass_delta, "mean_score_delta": mean_delta}
        return output

    def metric_files(self):
        sources = [DEFAULT_DIRECTORY, self.inside("metrics")]
        combined = {}
        for root in dict.fromkeys(sources):
            if not root.is_dir():
                continue
            paths = [path for path in root.iterdir() if path.suffix in (".yaml", ".yml")]
            if not paths:
                continue
            definitions = load_metrics(root)
            for path in paths:
                metric_id = yaml.safe_load(path.read_text(encoding="utf-8"))["id"]
                combined[metric_id] = (definitions[metric_id], path)
        return combined

    def stage_metric(self, value):
        definition = parse_metric(value)
        path = self.inside(".pomona", "drafts", "metrics", definition.id + ".yaml")
        write_text(path, yaml.safe_dump(value, sort_keys=False, allow_unicode=True))
        return path

    def publish_metric(self, draft):
        text = Path(draft).read_text(encoding="utf-8")
        definition = parse_metric(yaml.safe_load(text))
        metrics = self.metric_files()
        if definition.id in metrics:
            previous, source = metrics[definition.id]
            if previous == definition:
                return source
            if previous.version == definition.version:
                raise ValueError("Set a new version before publishing a changed metric")
            target = self.inside("metrics", source.name)
        else:
            target = self.inside("metrics", definition.id + ".yaml")
        write_text(target, text)
        return target

    def stage_case(self, dataset, version, metrics, case, *, seed_cases=()):
        dataset, version = segment(dataset, "dataset ID"), segment(version, "version")
        unknown = set(metrics) - self.metric_files().keys()
        if not metrics or unknown:
            raise ValueError("Choose published metric IDs for the dataset")
        split = case.get("split")
        if split not in SPLITS:
            raise ValueError("Select the development or held-out split")
        case_id = case.get("id")
        case_path(self.root, case_id)
        validate_case(case, case_id, split)
        path = self.inside(".pomona", "drafts", "datasets", dataset, version + ".json")
        draft = read(path) if path.is_file() else {
            "dataset": dataset, "version": version, "cases": {item["id"]: item for item in seed_cases},
        }
        cases = {**draft["cases"], case_id: case}
        for other in cases.values():
            if other["scenario_family"] == case["scenario_family"] and other["split"] != split:
                raise ValueError("A scenario family must stay in one split")
        draft.update(metrics=list(dict.fromkeys(metrics)), cases=cases)
        write_json(path, draft)
        return path

    def publish_dataset(self, proposal):
        draft = read(Path(proposal))
        dataset = segment(draft["dataset"], "dataset ID")
        version = segment(draft["version"], "version")
        target = self.inside("datasets", dataset, version)
        if target.exists():
            raise ValueError("That dataset version exists. Choose a new version.")
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as directory:
            stage = Path(directory) / "dataset"
            splits = {name: [] for name in SPLITS}
            for case_id, case in draft["cases"].items():
                splits[case["split"]].append(case_id)
                write_json(case_path(stage, case_id), case)
            write_json(stage / "manifest.json", {
                "schema_version": 1, "dataset_version": f"{dataset}/{version}",
                "metrics": draft["metrics"], "splits": splits,
            })
            load_dataset(stage)
            stage.rename(target)
        return target

    def stage_capture(self, dataset, evaluation_id, run_id, reason, *, include_capture=False):
        return promote(dataset, self.report(evaluation_id), run_id, self.inside(".pomona", "promotions"), reason,
                       include_capture=include_capture)

    def prepare_run(self, path, *, kind="suite", split="", metrics=(), adapter="", agent_model="",
                    agent_temperature=None, agent_attempts=1, attempt_threshold=0.5, judge_provider="",
                    judge_model="", judge_temperature=None, judge_repeats=1, draft=None):
        if kind not in ("suite", "dataset"):
            raise ValueError("Choose a suite or dataset")
        path = Path(path).resolve()
        if split and kind != "dataset":
            raise ValueError("Choose a split only for a dataset")
        if adapter and kind != "suite":
            raise ValueError("Live docs adapters use a suite with documents and capture settings")
        suite = load_dataset(path, split or None) if kind == "dataset" else read(path)
        if not isinstance(suite, dict) or not isinstance(suite.get("cases"), list):
            raise ValueError("The selected input needs a cases array")
        metrics = list(dict.fromkeys(metrics or suite.get("metrics", [])))
        files = self.metric_files()
        if draft is not None:
            path_to_draft = Path(draft)
            definition = parse_metric(yaml.safe_load(path_to_draft.read_text(encoding="utf-8")))
            files[definition.id] = (definition, path_to_draft)
        if not metrics or any(metric not in files for metric in metrics):
            raise ValueError("Select metrics available in this workspace")
        if any(isinstance(files[metric][0], JudgeMetric) for metric in metrics) and not (judge_provider and judge_model):
            raise ValueError("Choose a judge provider and model before running a judge metric")
        if adapter == "ollama-docs" and not agent_model:
            raise ValueError("Enter an Ollama agent model")
        if agent_attempts < 1 or judge_repeats < 1 or not 0 <= attempt_threshold <= 1:
            raise ValueError("Use positive attempt and repeat counts and a pass fraction from 0 to 1")
        if adapter != "ollama-docs" and (agent_model or agent_temperature is not None):
            raise ValueError("Agent model and temperature require the Ollama docs runner")
        validate_temperature(agent_temperature, "Agent temperature")
        validate_temperature(judge_temperature, "Judge temperature", {"openai": 2, "anthropic": 1}.get(judge_provider))
        job = self.inside(".pomona", "jobs", uuid4().hex)
        definitions = job / "metrics"
        definitions.mkdir(parents=True)
        for name in metrics:
            shutil.copyfile(files[name][1], definitions / (name + ".yaml"))
        mode = "live" if adapter or judge_provider else "replay"
        args = [f"--{kind}", str(path), "--mode", mode, "--metrics-dir", str(definitions),
                "--history-db", str(self.history), "--report", str(job / "report.json"),
                "--agent-attempts", str(agent_attempts), "--attempt-pass-threshold", str(attempt_threshold),
                "--repeats", str(judge_repeats)]
        if split:
            args += ["--split", split]
        for metric in metrics:
            args += ["--metric", metric]
        if adapter:
            args += ["--adapter", adapter, "--events"]
        for flag, value in (
            ("--agent-model", agent_model), ("--agent-temperature", agent_temperature),
            ("--judge-provider", judge_provider), ("--judge-model", judge_model), ("--judge-temperature", judge_temperature),
        ):
            if value is not None and value != "":
                args += [flag, str(value)]
        config = job / "request.json"
        write_json(config, args)
        return config


def run_worker(config):
    config = Path(config).resolve()
    with config.with_name("events.log").open("w", encoding="utf-8", buffering=1) as events, redirect_stdout(events):
        with config.with_name("errors.log").open("w", encoding="utf-8", buffering=1) as errors, redirect_stderr(errors):
            return evaluate(read(config))


def worker_command(config):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker", str(config)]
    return [sys.executable, "-m", "agent_eval.desktop", "--worker", str(config)]
