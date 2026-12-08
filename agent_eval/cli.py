import argparse
import json
import sqlite3
import sys
from dataclasses import asdict
from functools import partial
from pathlib import Path

from agent_eval.attempts import aggregate_attempts, attempt_runs
from agent_eval.baml_judge import JUDGE_BACKEND_VERSION, make_baml_judge
from agent_eval.calibration import calibrate, draft_metric
from agent_eval.captures import use_saved_runs
from agent_eval.dashboard import dashboard_command
from agent_eval.docs_adapter import capture_docs, docs_generator
from agent_eval.goldens import SPLITS, draft, draft_document, load_dataset, promote, read, write_proposal
from agent_eval.harbor_import import import_trial
from agent_eval.history import (
    DEFAULT_DATABASE, comparison_key, evaluation_metadata, history_command, same_location, save_report, stored_report,
)
from agent_eval.judge_providers import PROVIDERS, make_judge, validate_temperature
from agent_eval.metric_config import DEFAULT_DIRECTORY, EVALUATORS, DeterministicMetric, JudgeMetric, load_metrics
from agent_eval.metrics import code_regret, trajectory_quality
from agent_eval.operations import tool_call_count
from agent_eval.reporting import GROUPS, STATUSES, summarize


EXIT_CODES = {"pass": 0, "fail": 1, "error": 2}


def evaluate_suite(suite, selected_metrics, report, *, definitions=None, mode="replay",
                   judge=None, judge_provider=None, judge_model=None, judge_threshold=None, judge_temperature=None,
                   repeats=1, agent_attempts=1, attempt_threshold=0.5, emit=None, judge_backend="native"):
    if not isinstance(suite, dict):
        raise ValueError("Suite must be a JSON object")
    if type(agent_attempts) is not int or agent_attempts < 1:
        raise ValueError("Agent attempts must be a positive integer")
    if type(attempt_threshold) not in (int, float) or not 0 <= attempt_threshold <= 1:
        raise ValueError("Agent attempt pass threshold must be between 0 and 1")
    if agent_attempts > 1:
        report["agent_attempts"] = {"count": agent_attempts, "binary_threshold": attempt_threshold}
    cases = suite.get("cases")
    metrics = selected_metrics or suite.get("metrics")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Suite must contain at least one case")
    if not isinstance(metrics, list) or not metrics:
        raise ValueError("Select at least one metric")
    if definitions is None:
        definitions = load_metrics()
    for metric in metrics:
        if not isinstance(metric, str) or metric not in definitions:
            raise ValueError(f"Unknown metric {metric!r}")
        if mode not in definitions[metric].modes:
            raise ValueError(f"Metric {metric!r} requires --mode live")

    report["selected_metrics"] = list(dict.fromkeys(metrics))
    if judge_temperature is not None and not any(isinstance(definitions[metric], JudgeMetric) for metric in metrics):
        raise ValueError("--judge-temperature requires a selected LLM judge metric")
    metadata = report["metric_metadata"] = {}
    for metric in report["selected_metrics"]:
        definition = definitions[metric]
        metadata[metric] = {"type": definition.type, "version": definition.version}
        if definition.documentation:
            metadata[metric]["documentation"] = definition.documentation
        if isinstance(definition, JudgeMetric):
            provider = judge_provider if judge_provider is not None else definition.provider
            if provider != definition.provider and not judge_model:
                raise ValueError(f"Set --judge-model when changing the provider for {metric}")
            model = judge_model if judge_model is not None else definition.model
            threshold = judge_threshold if judge_threshold is not None else definition.threshold
            if not isinstance(model, str) or not model.strip() or not 0 <= threshold <= 1:
                raise ValueError("Judge requires a model and threshold between 0 and 1")
            requested = definition.temperature if judge_temperature is None else judge_temperature
            maximum = {"openai": 2, "anthropic": 1}.get(provider)
            requested = validate_temperature(requested, f"{provider} judge temperature", maximum)
            metadata[metric]["judge"] = {
                "provider": provider, "model": model, "threshold": threshold,
                "rubric_version": definition.rubric_version, "repeats": repeats,
                "temperature": {"requested": requested, "effective": None},
            }
            if judge_backend == "baml":
                metadata[metric]["judge"]["judge_backend"] = JUDGE_BACKEND_VERSION
    judge_factory = make_baml_judge if judge_backend == "baml" else make_judge
    judges = {}
    for metric, entry in metadata.items():
        if info := entry.get("judge"):
            judges[metric] = judge if judge is not None else judge_factory(
                info["provider"], info["model"], definitions[metric].rubric, temperature=info["temperature"]["requested"]
            )
    if "dataset_version" in suite:
        report["dataset_version"] = suite["dataset_version"]
    if suite.get("source") in ("real", "synthetic"):
        report["dataset_source"] = suite["source"]
    if "source_balance" in suite:
        report["source_balance"] = suite["source_balance"]
    seen_cases = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Each case must be a JSON object")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen_cases:
            raise ValueError("Each case needs a unique, nonempty ID")
        seen_cases.add(case_id)
        expected = case.get("expected")
        if not isinstance(expected, dict):
            raise ValueError(f"{case_id} requires an expected object")
        case_result = {"id": case_id}
        if case.get("group") in GROUPS:
            case_result["group"] = case["group"]
        if isinstance(case.get("scenario_family"), str) and case["scenario_family"].strip():
            case_result["scenario_family"] = case["scenario_family"]
        report["cases"].append(case_result)
        if agent_attempts == 1:
            run = attempt_runs(case, 1)[0] if "attempts" in case else case.get("run")
            if not isinstance(run, dict):
                raise ValueError(f"{case_id} requires a captured run")
            case_result.update(score_capture(run, expected, metadata, definitions, judges, repeats))
        else:
            attempts = []
            for index, run in enumerate(attempt_runs(case, agent_attempts), 1):
                attempt = {"position": index}
                attempt.update(score_capture(run, expected, metadata, definitions, judges, repeats))
                attempts.append(attempt)
            case_result["attempts"] = attempts
            case_result["metrics"] = aggregate_attempts(attempts, metadata, attempt_threshold)
        if emit is not None:
            for position, attempt in enumerate(case_result.get("attempts", [case_result]), 1):
                outcome = max((result["status"] for result in attempt["metrics"].values()),
                              key=STATUSES.index, default="missing")
                emit("attempt.scored", case_id=case_id, run_id=attempt.get("run_id"), position=position,
                     status=outcome, metrics=attempt["metrics"])
        report["status"] = max(
            report["status"], *(result["status"] for result in case_result["metrics"].values()), key=STATUSES.index,
        )
    effective_temperatures = {}
    for metric in judges:
        by_case = {
            case["id"]: [
                repeat.get("effective_temperature")
                for attempt in case.get("attempts", [case])
                for repeat in attempt["metrics"].get(metric, {}).get("repeats", [])
            ]
            for case in report["cases"]
        }
        observed = {temperature for samples in by_case.values() for temperature in samples}
        if len(observed) == 1 and None not in observed and all(by_case.values()):
            metadata[metric]["judge"]["temperature"]["effective"] = next(iter(observed))
        if observed - {None}:
            effective_temperatures[metric] = by_case
    report["summary"] = summarize(report["cases"], report["selected_metrics"], suite.get("sampling"))
    for metric in report["selected_metrics"]:
        definition = definitions[metric]
        if agent_attempts == 1 and isinstance(definition, DeterministicMetric) and definition.evaluator == "code-regret":
            report["summary"]["metrics"][metric]["overall"]["code_regret"] = code_regret.summarize(report["cases"], metric)
    if "evaluation" in report and report["status"] != "error":
        settings = {metric: {key: value for key, value in asdict(definitions[metric]).items() if key != "documentation"}
                    for metric in report["selected_metrics"]}
        for metric in judges:
            settings[metric].update(metadata[metric]["judge"])
            if settings[metric]["temperature"]["requested"] is None:
                del settings[metric]["temperature"]
            if metric in effective_temperatures:
                settings[metric]["effective_temperatures"] = effective_temperatures[metric]
        evaluation = report["evaluation"]
        evaluation["comparison_key"] = comparison_key(
            suite, settings, mode, evaluation["split"], evaluation.get("adapter"),
            attempts=report.get("agent_attempts"),
        )


def score_capture(run, expected, metadata, definitions, judges, repeats):
    if run is None:
        return {"run": None, "status": "missing", "metrics": {}}
    results = {}
    for metric, entry in metadata.items():
        definition = definitions[metric]
        info = entry.get("judge")
        try:
            if run.get("execution_error"):
                raise ValueError("Captured run contains an execution error")
            if info:
                result = trajectory_quality.evaluate(
                    run, judges[metric], info["model"], info["threshold"], repeats, definition.rubric_version
                )
            else:
                result = EVALUATORS[definition.evaluator]({**definition.expected, **expected}, run)
        except ValueError as error:
            result = {"status": "error", "reason": str(error)}
        if info:
            result.update(provider=info["provider"], model=info["model"])
            if "judge_backend" in info:
                result["judge_backend"] = info["judge_backend"]
        results[metric] = {**result, "metric_type": definition.type, "metric_version": definition.version}
    capture = {"metrics": results, "run": run}
    if "id" in run:
        capture["run_id"] = run["id"]
    return capture


def golden_command(command, argv):
    parser = argparse.ArgumentParser(prog=f"python -m agent_eval {command}")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    if command == "draft-goldens":
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--seed", action="append")
        source.add_argument("--source-file", type=Path, help="Approved UTF-8 documentation for a lookup draft.")
        parser.add_argument("--document-id", help="Lookup ID used with --source-file.")
    else:
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--report", type=Path)
        source.add_argument("--history-run", help="Evaluation ID from local history.")
        parser.add_argument("--history-db", type=Path, default=DEFAULT_DATABASE)
        parser.add_argument("--include-reviewed-capture", action="store_true",
                            help="Include the full selected capture after reviewing it for publication.")
        parser.add_argument("--run-id", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--reviewed-case", type=Path)
        parser.add_argument("--excerpt-file", type=Path)
    args = parser.parse_args(argv)
    try:
        if command == "draft-goldens":
            if bool(args.source_file) != bool(args.document_id):
                raise ValueError("Use --source-file and --document-id together")
            paths = ([draft_document(args.dataset, args.source_file, args.document_id, args.output)]
                     if args.source_file else draft(args.dataset, args.seed, args.output))
        else:
            report = read(args.report) if args.report else stored_report(args.history_db, args.history_run)
            paths = [promote(
                args.dataset, report, args.run_id, args.output, args.reason,
                reviewed_case=read(args.reviewed_case) if args.reviewed_case else None,
                excerpt=read(args.excerpt_file) if args.excerpt_file else None,
                include_capture=args.include_reviewed_capture,
            )]
    except (OSError, ValueError, sqlite3.Error) as error:
        print(error, file=sys.stderr)
        return 2
    for path in paths:
        print(path)
    return 0


def calibration_command(command, argv):
    parser = argparse.ArgumentParser(prog=f"python -m agent_eval {command}")
    if command == "draft-metric":
        parser.add_argument("--id", required=True)
        parser.add_argument("--behavior", required=True)
        parser.add_argument("--tool", required=True)
        parser.add_argument("--output", type=Path, required=True)
    else:
        parser.add_argument("--labels", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if command == "draft-metric":
            print(draft_metric(args.output, args.id, args.behavior, args.tool))
        else:
            print(json.dumps(calibrate(read(args.labels)), indent=2))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


def harbor_command(argv):
    parser = argparse.ArgumentParser(prog="python -m agent_eval import-harbor")
    parser.add_argument("--trial", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        dataset = load_dataset(args.dataset)
        case = next((case for case in dataset["cases"] if case["id"] == args.case_id), None)
        if case is None:
            raise ValueError(f"Unknown dataset case {args.case_id}")
        if any(args.output.resolve().is_relative_to(source.resolve()) for source in (args.trial, args.dataset)):
            raise ValueError("Import output must be outside the trial and dataset")
        run = import_trial(read(args.trial / "result.json"), read(args.trial / "agent/trajectory.json"))
        if run["task"] != case.get("harbor_task"):
            raise ValueError(f"Harbor task does not match reviewed case {args.case_id}")
        suite = {**dataset, "cases": [{**case, "run": run}]}
        write_proposal(args.output.parent.resolve(), args.output, suite)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    print(args.output)
    return 0


def case_definitions(suite):
    if not isinstance(suite, dict) or not isinstance(suite.get("cases"), list) or not suite["cases"]:
        raise ValueError("Each suite must contain at least one case")
    definitions = {}
    for case in suite["cases"]:
        case_id = case.get("id") if isinstance(case, dict) else None
        if not isinstance(case_id, str) or not case_id.strip() or case_id in definitions:
            raise ValueError("Each case needs a unique, nonempty ID")
        definitions[case_id] = {key: value for key, value in case.items() if key not in ("run", "attempts")}
    return definitions


def compare_command(argv):
    parser = argparse.ArgumentParser(
        prog="python -m agent_eval compare", description="Compare two matched Pomona suites in replay mode.",
    )
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--metrics-dir", type=Path, default=DEFAULT_DIRECTORY)
    args = parser.parse_args(argv)

    try:
        baseline, candidate = read(args.baseline), read(args.candidate)
        if case_definitions(baseline) != case_definitions(candidate):
            raise ValueError("Suites must contain the same case definitions")
        if any(baseline.get(key) != candidate.get(key) for key in ("metrics", "dataset_version")):
            raise ValueError("Suites must use the same metrics and dataset version")
        definitions = load_metrics(args.metrics_dir)
        reports = {}
        for label, suite in (("baseline", baseline), ("candidate", candidate)):
            report = {"status": "pass", "cases": []}
            evaluate_suite(suite, None, report, definitions=definitions)
            reports[label] = report
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2

    candidate_cases = {case["id"]: case for case in reports["candidate"]["cases"]}
    cases = []
    for before in reports["baseline"]["cases"]:
        after = candidate_cases[before["id"]]
        before_calls, after_calls = tool_call_count(before["run"]), tool_call_count(after["run"])
        cases.append({
            "id": before["id"],
            "metrics": {
                name: {"baseline": result, "candidate": after["metrics"][name]}
                for name, result in before["metrics"].items()
            },
            "tool_calls": {
                "baseline": before_calls,
                "candidate": after_calls,
                "delta": after_calls - before_calls if before_calls is not None and after_calls is not None else None,
            },
        })
    print(json.dumps({
        "schema_version": 1,
        "suite_status": {label: report["status"] for label, report in reports.items()},
        "cases": cases,
    }, indent=2))
    return 2 if any(report["status"] == "error" for report in reports.values()) else 0


def validate_output(args, database):
    if args.report and database and same_location(args.report, database):
        raise ValueError("Report path refers to the history database")
    for label, output in (("Report", args.report), ("History database", database)):
        if output is None:
            continue
        resolved = output.resolve()
        if args.dataset and resolved.is_relative_to(args.dataset.resolve()):
            raise ValueError(f"{label} path must be outside the active dataset")
        if resolved.is_relative_to(args.metrics_dir.resolve()) and resolved.suffix in (".yaml", ".yml"):
            raise ValueError(f"{label} path must be outside the YAML metric definitions")
        for source, kind in ((args.suite, "input suite"), (args.run_file, "saved runs input")):
            if source and same_location(output, source):
                raise ValueError(f"{label} path refers to the {kind}")


def stream_event(evaluation_id, event, **data):
    print(json.dumps({"schema_version": 1, "evaluation_id": evaluation_id, "event": event, **data}), flush=True)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("draft-goldens", "promote"):
        return golden_command(argv[0], argv[1:])
    if argv and argv[0] in ("draft-metric", "calibrate-metric"):
        return calibration_command(argv[0], argv[1:])
    if argv and argv[0] == "import-harbor":
        return harbor_command(argv[1:])
    if argv and argv[0] == "compare":
        return compare_command(argv[1:])
    if argv and argv[0] == "dashboard":
        return dashboard_command(argv[1:])
    if argv and argv[0] == "history":
        return history_command(argv[1:])
    parser = argparse.ArgumentParser(description="Pomona is an evaluation harness for coding agents and PR reviews.")
    parser.add_argument("--list-metrics", action="store_true", help="List metric IDs, types, and supported modes.")
    parser.add_argument("--metrics-dir", type=Path, default=DEFAULT_DIRECTORY, help="Directory of YAML metric definitions.")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--suite", type=Path, help="Path to a JSON replay suite.")
    inputs.add_argument("--dataset", type=Path, help="Path to a versioned golden dataset directory.")
    parser.add_argument("--split", choices=SPLITS, help="Select one split of a golden dataset.")
    parser.add_argument("--metric", action="append", help="Select a metric, replacing suite defaults. Repeat for multiple metrics.")
    parser.add_argument("--repeats", type=int, default=1, help="Number of scores to request for each stochastic metric.")
    parser.add_argument("--agent-attempts", type=int, default=1, help="Independent agent captures per case.")
    parser.add_argument("--attempt-pass-threshold", type=float, default=0.5,
                        help="Minimum pass fraction for deterministic metrics across agent attempts (default: 0.5).")
    parser.add_argument("--mode", choices=("replay", "live"), default="replay", help="Enable a live judge in live mode.")
    parser.add_argument("--run-file", type=Path, help="Load fixed runs from a saved evaluation report.")
    parser.add_argument("--adapter", choices=("mock-docs", "ollama-docs"), help="Capture one new run per case with a live adapter.")
    parser.add_argument("--events", action="store_true", help="Stream live progress as JSON Lines on stdout.")
    parser.add_argument("--agent-model", help="Model for the ollama-docs adapter, overriding suite agent.model.")
    parser.add_argument("--agent-temperature", type=float, help="Override suite agent.temperature for ollama-docs.")
    parser.add_argument("--judge-provider", choices=PROVIDERS, help="Override the provider in the YAML judge definition.")
    parser.add_argument("--judge-backend", choices=("native", "baml"), default="native",
                        help="Choose the implementation for live LLM judges.")
    parser.add_argument("--judge-model", help="Override the model in the YAML judge definition.")
    parser.add_argument("--judge-threshold", type=float, help="Minimum mean trajectory judge score to pass.")
    parser.add_argument("--judge-temperature", type=float, help="Override temperature for selected LLM judge metrics.")
    parser.add_argument("--report", type=Path, help="Write the evaluation report as JSON.")
    history = parser.add_mutually_exclusive_group()
    history.add_argument("--history-db", type=Path, default=DEFAULT_DATABASE,
                         help=f"SQLite run history path (default: {DEFAULT_DATABASE.as_posix()}).")
    history.add_argument("--no-history", action="store_true", help="Skip writing local run history.")
    args = parser.parse_args(argv)
    if args.list_metrics:
        try:
            for definition in load_metrics(args.metrics_dir).values():
                print(f"{definition.id}\t{definition.type}\t{', '.join(definition.modes)}")
        except (OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 2
        return 0
    if args.suite is None and args.dataset is None:
        parser.error("--suite or --dataset is required unless --list-metrics is used")
    if args.split and args.dataset is None:
        parser.error("--split requires --dataset")
    if args.repeats < 1:
        parser.error("--repeats must be a positive integer")
    if args.agent_attempts < 1 or not 0 <= args.attempt_pass_threshold <= 1:
        parser.error("Choose positive agent attempts and an attempt pass threshold between 0 and 1")
    if args.adapter and (args.mode != "live" or args.run_file is not None):
        parser.error("--adapter requires --mode live and cannot be used with --run-file")
    if args.events and not args.adapter:
        parser.error("--events requires a live --adapter")
    if (args.agent_model is not None or args.agent_temperature is not None) and args.adapter != "ollama-docs":
        parser.error("--agent-model and --agent-temperature require --adapter ollama-docs")
    database = None if args.no_history else args.history_db
    try:
        validate_output(args, database)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    report = {"schema_version": 1, "mode": args.mode, "status": "pass", "cases": []}
    if database is not None or args.report is not None or args.events:
        report["evaluation"] = evaluation_metadata(
            args.dataset or args.suite, "dataset" if args.dataset else "suite", args.split
        )
        if args.adapter:
            report["evaluation"]["adapter"] = args.adapter
    emit = partial(stream_event, report["evaluation"]["id"]) if args.events else None
    if emit is not None:
        emit("evaluation.started", state="running", adapter=args.adapter)
    try:
        suite = load_dataset(args.dataset, args.split) if args.dataset is not None else read(args.suite)
        if args.run_file is not None:
            suite = use_saved_runs(suite, json.loads(args.run_file.read_text(encoding="utf-8")))
        if args.adapter:
            generate = None
            if args.adapter == "ollama-docs":
                generate = docs_generator(suite.get("agent", {}), args.agent_model, args.agent_temperature)
            suite = capture_docs(suite, generate=generate, attempts=args.agent_attempts, emit=emit)
        evaluate_suite(
            suite, args.metric, report, definitions=load_metrics(args.metrics_dir), mode=args.mode,
            judge_provider=args.judge_provider, judge_model=args.judge_model,
            judge_threshold=args.judge_threshold, judge_temperature=args.judge_temperature, repeats=args.repeats,
            agent_attempts=args.agent_attempts, attempt_threshold=args.attempt_pass_threshold, emit=emit,
            judge_backend=args.judge_backend,
        )
    except (OSError, TypeError, ValueError) as error:
        report.update(status="error", reason=str(error))

    history_failed = False
    if database is not None:
        try:
            save_report(database, report)
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"Could not store run history: {error}", file=sys.stderr)
            history_failed = True

    report_failed = False
    if args.report is not None:
        try:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        except OSError as error:
            print(f"Could not write report: {error}", file=sys.stderr)
            report_failed = True

    if "reason" in report:
        print(report["reason"], file=sys.stderr)
    if report.get("source_balance", {}).get("warning"):
        print(report["source_balance"]["warning"], file=sys.stderr)
    status = "error" if history_failed or report_failed else report["status"]
    if emit is not None:
        emit("evaluation.finished", state="error" if status == "error" else "completed", status=status,
             history_saved=database is not None and not history_failed,
             report_saved=args.report is not None and not report_failed, reason=report.get("reason"))
    elif not report_failed:
        for case in report["cases"]:
            for metric, result in case["metrics"].items():
                print(f"{case['id']} | {metric} | {result['status']} | {result['reason']}")
    return EXIT_CODES[status]
