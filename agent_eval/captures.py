from agent_eval.judge_providers import reported_temperature


def captured_agent_temperature(run):
    settings = run.get("agent_temperature") if isinstance(run, dict) else None
    if isinstance(settings, dict):
        return {field: reported_temperature(settings.get(field)) for field in ("requested", "effective")}
    return None


def captured_agent_model(run):
    if not isinstance(run, dict):
        return None
    explicit = run.get("agent_model")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    trajectory = run.get("trajectory")
    if run.get("runner") == "harbor" and isinstance(trajectory, dict):
        agent = trajectory.get("agent")
        model = agent.get("model_name") if isinstance(agent, dict) else None
        if isinstance(model, str) and model.strip():
            return model.strip()
    return None


def use_saved_runs(suite, report):
    if not isinstance(suite, dict) or not isinstance(suite.get("cases"), list):
        raise ValueError("Suite must contain cases to match saved runs")
    version = suite.get("dataset_version")
    if not isinstance(report, dict) or report.get("schema_version") != 1:
        raise ValueError("Saved runs must come from a schema version 1 report")
    if not isinstance(version, str) or not version.strip() or report.get("dataset_version") != version:
        raise ValueError("Suite and saved report require the same dataset_version")
    if not isinstance(report.get("cases"), list):
        raise ValueError("Saved report must contain cases")

    runs = {}
    for case in report["cases"]:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str):
            raise ValueError("Saved report case must have an ID")
        if case["id"] in runs:
            raise ValueError(f"Duplicate saved case {case['id']}")
        if isinstance(case.get("attempts"), list):
            if not all(isinstance(attempt, dict) and "run" in attempt for attempt in case["attempts"]):
                raise ValueError("Saved agent attempts must contain a run object or null")
            runs[case["id"]] = {"attempts": [attempt["run"] for attempt in case["attempts"]]}
        elif isinstance(case.get("run"), dict):
            runs[case["id"]] = {"run": case["run"]}
        else:
            raise ValueError("Saved report case must have a captured run or attempts")
    cases = []
    for case in suite["cases"]:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or case["id"] not in runs:
            raise ValueError(f"No saved run for suite case {case!r}")
        definition = {key: value for key, value in case.items() if key not in ("run", "attempts")}
        cases.append({**definition, **runs[case["id"]]})
    return {**suite, "cases": cases}
