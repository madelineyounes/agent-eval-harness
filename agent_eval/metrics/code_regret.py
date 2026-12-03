import re
from collections import Counter
from datetime import date


COMMIT = re.compile(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?")
OUTCOMES = {
    "regretted": ("fail", "Reviewed evidence confirms a merge-blocking defect"),
    "clear": ("pass", "Review found no merge-blocking defect by the evidence cutoff"),
    "unknown": ("error", "Evidence is missing or inconclusive"),
}


def merge_commit(run):
    commit = run.get("merge_commit")
    if isinstance(commit, str) and COMMIT.fullmatch(commit):
        return commit.lower()
    return None


def evaluate(expected, run):
    commit = merge_commit(run)
    if commit is None:
        raise ValueError("Code regret requires a full merge commit hash")
    cutoff = run.get("evidence_cutoff")
    try:
        if not isinstance(cutoff, str) or date.fromisoformat(cutoff).isoformat() != cutoff:
            raise ValueError
    except ValueError:
        raise ValueError("Code regret requires an evidence cutoff in YYYY-MM-DD format") from None

    review = run.get("merge_review", {})
    if not isinstance(review, dict):
        raise ValueError("Merge review must be an object")
    verdict = review.get("verdict", "unknown")
    if not isinstance(verdict, str) or verdict not in OUTCOMES:
        raise ValueError("Merge review verdict must be regretted, clear, or unknown")
    refs = review.get("evidence_refs", [])
    if not isinstance(refs, list) or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
        raise ValueError("Merge review evidence references must be nonempty strings")
    if verdict != "unknown" and not refs:
        raise ValueError("A definitive merge review verdict requires evidence")

    status, reason = OUTCOMES[verdict]
    return {
        "status": status,
        "reason": reason,
        "details": {
            "merge_commit": commit,
            "evidence_cutoff": cutoff,
            "verdict": verdict,
            "evidence_refs": refs,
        },
    }


def summarize(cases, metric):
    seen = set()
    counts = Counter()
    for case in cases:
        commit = merge_commit(case["run"])
        if commit is None:
            continue
        if commit in seen:
            raise ValueError(f"Duplicate merge commit for code regret: {commit}")
        seen.add(commit)
        result = case["metrics"][metric]
        counts[result.get("details", {}).get("verdict", "unknown")] += 1
    known = counts["regretted"] + counts["clear"]
    return {**{verdict: counts[verdict] for verdict in OUTCOMES},
            "rate": counts["regretted"] / known if known else None}
