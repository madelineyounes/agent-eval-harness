import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def evaluate(suite, database, expected, report=None):
    args = ["--suite", str(suite), "--history-db", str(database)]
    if report is not None:
        args.extend(("--report", str(report)))
    result = subprocess.run([sys.executable, "-m", "agent_eval", *args], check=False)
    if result.returncode != expected:
        raise SystemExit(f"Expected evaluator exit {expected}, got {result.returncode}")


def main():
    parser = argparse.ArgumentParser(description="Render a Pomona dashboard with synthetic evidence.")
    parser.add_argument("--output", type=Path, default=Path("artifacts/pomona-preview.html"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pomona-preview-") as folder:
        root = Path(folder)
        database = root / "history.sqlite3"
        suite = root / "review-suite.json"
        review, coding, docs = (root / f"{name}.json" for name in ("review", "coding", "docs"))
        fixture = json.loads(Path("datasets/smoke/review.json").read_text(encoding="utf-8"))
        suite.write_text(json.dumps(fixture), encoding="utf-8")
        evaluate(suite, database, 0)
        fixture["cases"][0]["run"]["review_findings"] = []
        suite.write_text(json.dumps(fixture), encoding="utf-8")
        evaluate(suite, database, 1, review)
        evaluate("datasets/smoke/coding.json", database, 0, coding)
        subprocess.run([
            sys.executable, "-m", "agent_eval", "dashboard", str(review), str(coding), str(docs),
            "--history-db", str(database), "--html", str(args.output),
        ], check=True)

    page = args.output.read_text(encoding="utf-8")
    args.output.write_text(page.replace('<details><summary><span class="case-id">',
                                        '<details open><summary><span class="case-id">', 1), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
