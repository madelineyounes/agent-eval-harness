from statistics import mean, stdev

from agent_eval.captures import captured_agent_model, captured_agent_temperature


def attempt_runs(case, count):
    captures = case.get("attempts", [case.get("run")])
    if not isinstance(captures, list):
        raise ValueError("Case attempts must be a list of captured runs or null slots")
    captures = captures[:count]
    seen = set()
    settings = {}
    for run in captures:
        if run is None:
            continue
        run_id = run.get("id") if isinstance(run, dict) else None
        if not isinstance(run_id, str) or not run_id.strip() or run_id in seen:
            raise ValueError("Each agent attempt requires a unique, nonempty run ID within its case")
        seen.add(run_id)
        if run.get("execution_error"):
            continue
        sampling = captured_agent_temperature(run) or {}
        attempt_settings = {
            "prompt": run.get("prompt"), "starting state": run.get("task_version"),
            "agent model": captured_agent_model(run), "agent version": run.get("agent_version"),
            "requested temperature": sampling.get("requested"), "effective temperature": sampling.get("effective"),
        }
        for name, value in attempt_settings.items():
            if value is not None and settings.setdefault(name, value) != value:
                raise ValueError(f"Agent attempts for {case['id']} differ in {name}")
    return captures + [None] * (count - len(captures))


def aggregate_attempts(attempts, metadata, binary_threshold):
    aggregated = {}
    for metric, entry in metadata.items():
        judge = entry.get("judge")
        threshold = judge["threshold"] if judge else binary_threshold
        grades = [a["metrics"][metric] for a in attempts if a["run"] is not None]
        completed = [grade for grade in grades if grade["status"] != "error"]
        scores = [grade["score"] if judge else int(grade["status"] == "pass") for grade in completed]
        average = mean(scores) if scores else None
        complete = len(scores) == len(attempts)
        status = ("pass" if average >= threshold else "fail") if complete else "error"
        aggregated[metric] = {
            "status": status,
            "reason": "Applied the threshold to the mean agent-attempt score" if complete
                      else "Some agent attempts are missing or could not be scored",
            "score": average if complete else None,
            "metric_type": entry["type"],
            "metric_version": entry["version"],
            "attempt_summary": {
                "expected": len(attempts), "completed": len(scores),
                "pass": sum(grade["status"] == "pass" for grade in completed),
                "fail": sum(grade["status"] == "fail" for grade in completed),
                "missing": len(attempts) - len(grades), "error": len(grades) - len(scores),
                "mean": average, "sample_stddev": stdev(scores) if len(scores) > 1 else None,
                "threshold": threshold,
            },
        }
    return aggregated
