from statistics import mean, stdev

from agent_eval.intervals import judge_interval
from agent_eval.judge_providers import reported_temperature


def evaluate(run, judge, model, threshold, repeats, rubric_version):
    if judge is None or not isinstance(model, str) or not model.strip():
        raise ValueError("An LLM judge and model are required")
    if type(threshold) not in (int, float) or not 0 <= threshold <= 1:
        raise ValueError("Judge threshold must be between 0 and 1")
    if type(repeats) is not int or repeats < 1:
        raise ValueError("Judge repeats must be a positive integer")
    if not isinstance(run.get("final_response"), str) or not isinstance(run.get("tool_calls"), list):
        raise ValueError("LLM judging requires a final response and recorded tool calls")

    results = []
    scores = []
    for index in range(1, repeats + 1):
        grade = {}
        try:
            response = judge(run)
            if not isinstance(response, dict):
                raise ValueError("Judge grade must be an object")
            grade = response
            if "error" in grade:
                raise ValueError(grade["error"])
            score, reason = grade["score"], grade["reason"]
            if type(score) not in (int, float) or not 0 <= score <= 1 or not isinstance(reason, str) or not reason.strip():
                raise ValueError("Judge returned an invalid score or reason")
        except Exception as error:
            repeat = {"repeat": index, "error": str(error) or type(error).__name__}
        else:
            repeat = {"repeat": index, "score": score, "reason": reason}
            if (temperature := reported_temperature(grade.get("effective_temperature"))) is not None:
                repeat["effective_temperature"] = temperature
            scores.append(score)
        for field in ("usage", "trace"):
            if grade.get(field) is not None:
                repeat[field] = grade[field]
        results.append(repeat)

    complete = len(scores) == repeats
    score = mean(scores) if complete else None
    status = "error" if not complete else "pass" if score >= threshold else "fail"
    reason = "Applied the threshold to the mean judge score"
    if not complete:
        errors = {repeat["error"] for repeat in results if "error" in repeat}
        reason = next(iter(errors)) if len(errors) == 1 else "One or more judge repeats failed"
    return {
        "status": status,
        "reason": reason,
        "model": model,
        "rubric_version": rubric_version,
        "threshold": threshold,
        "score": score,
        "sample_stddev": stdev(scores) if complete and repeats > 1 else None,
        "requested_repeats": repeats,
        "completed_repeats": len(scores),
        "repeats": results,
        "confidence_interval": judge_interval(scores, complete=complete),
    }
