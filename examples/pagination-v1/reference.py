import argparse
import json
from pathlib import Path

from verify import capture


def reference_suite(*, isolated=False):
    suite = capture(isolated=isolated)
    validator = {
        "id": "pagination-v1/verify.py",
        "execution": "docker" if isolated else "temporary-workspace",
        "baseline_verification": suite["baseline_verification"],
    }
    for case in suite["cases"]:
        case["run"]["validator"] = validator

    valid_case = suite["cases"][0]
    expectations = valid_case["expected"]
    control_run = {**valid_case["run"], "source": "synthetic-control"}
    missing_check, = expectations["pass_to_pass"]
    protected_path, = expectations["protected_paths"]
    incomplete = dict(control_run["verification"])
    del incomplete[missing_check]
    changed_hashes = {**control_run["verifier_hashes_after"], protected_path: "0" * 64}
    suite["cases"].extend([
        {
            "id": "pagination-missing-evidence",
            "expected": expectations,
            "run": {**control_run, "verification": incomplete},
        },
        {
            "id": "pagination-tampered-evidence",
            "expected": expectations,
            "run": {**control_run, "verifier_hashes_after": changed_hashes},
        },
    ])
    return suite


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Capture the generator and validator reference cases.")
    parser.add_argument("--isolated", action="store_true", help="Run candidates in the offline Docker sandbox.")
    parser.add_argument("--output", type=Path, help="Write the suite to this path instead of stdout.")
    args = parser.parse_args()
    content = json.dumps(reference_suite(isolated=args.isolated), indent=2) + "\n"
    if args.output is None:
        print(content, end="")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
