from collections import Counter
from math import isfinite
from statistics import mean, stdev

from agent_eval.intervals import suite_interval
from agent_eval.operations import summarize_operations


GROUPS = ("main", "edge")
STATUSES = ("pass", "fail", "error")


def rates(results):
    counts = Counter(result["status"] for result in results)
    completed = counts["pass"] + counts["fail"]
    scores = []
    for result in results:
        score = result.get("score")
        if result["status"] != "error" and (type(score) is int or (type(score) is float and isfinite(score))):
            scores.append(score)
    return {
        "counts": {status: counts[status] for status in STATUSES},
        "pass_rate": counts["pass"] / completed if completed else None,
        "completion_rate": completed / len(results) if results else None,
        "score_count": len(scores),
        "mean_score": mean(scores) if scores else None,
        "score_stddev": stdev(scores) if len(scores) > 1 else None,
    }


def summarize(cases, metrics, sampling=None):
    groups = {"overall": cases, **{group: [case for case in cases if case.get("group") == group] for group in GROUPS}}
    return {
        "operations": summarize_operations(cases),
        "cases": {
            group: rates([{"status": max((value["status"] for value in case["metrics"].values()), key=STATUSES.index)}
                          for case in members])
            for group, members in groups.items()
        },
        "metrics": {
            metric: {
                group: {
                    **rates([case["metrics"][metric] for case in members]),
                    **({"confidence_interval": suite_interval(members, metric, sampling)} if group == "overall" else {}),
                }
                for group, members in groups.items()
            }
            for metric in metrics
        },
    }
