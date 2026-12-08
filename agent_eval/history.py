import argparse
import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4


DEFAULT_DATABASE = Path("artifacts/eval-history.sqlite3")


def evaluation_metadata(source, kind, split):
    try:
        git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
        revision = git.stdout.strip() if git.returncode == 0 else None
    except OSError:
        revision = None
    return {
        "id": str(uuid4()),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "source": source.as_posix(),
        "kind": kind,
        "split": split,
        "revision": revision,
    }


def comparison_key(suite, metric_settings, mode):
    cases = [{key: value for key, value in case.items() if key != "run"} for case in suite["cases"]]
    inputs = {
        "cases": sorted(cases, key=lambda case: case["id"]),
        "dataset_version": suite.get("dataset_version"),
        "sampling": suite.get("sampling"),
        "metrics": metric_settings,
        "mode": mode,
    }
    return sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def save_report(database, report):
    metadata = report["evaluation"]
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=30)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS evaluation_runs (
                id TEXT PRIMARY KEY NOT NULL,
                started_at TEXT NOT NULL,
                comparison_key TEXT,
                report_json TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS evaluation_runs_comparison
            ON evaluation_runs (comparison_key, started_at)
        """)
        connection.execute("""
            INSERT INTO evaluation_runs (id, started_at, comparison_key, report_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
        """, (metadata["id"], metadata["started_at"], metadata.get("comparison_key"), json.dumps(report)))


def previous_reports(database, report, limit=10):
    metadata = report.get("evaluation", {})
    key = metadata.get("comparison_key")
    if not key or not database.is_file():
        return []
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        rows = connection.execute("""
            SELECT report_json FROM evaluation_runs
            WHERE comparison_key = ? AND started_at < ?
                AND json_extract(report_json, '$.status') IN ('pass', 'fail')
            ORDER BY started_at DESC, id DESC LIMIT ?
        """, (key, metadata["started_at"], limit)).fetchall()
    return [json.loads(body) for body, in rows]


def read_saved_report(path):
    report = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(report, dict) or report.get("schema_version") != 1 or
            report.get("status") not in ("pass", "fail", "error") or not isinstance(report.get("cases"), list)):
        raise ValueError("Expected a schema version 1 evaluation report")
    metadata = report.get("evaluation")
    if metadata is None:
        content = json.dumps(report, sort_keys=True).encode("utf-8")
        report["evaluation"] = {
            "id": f"import:{sha256(content).hexdigest()}",
            "started_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
            "kind": "import",
            "source": path.as_posix(),
        }
        return report
    if not isinstance(metadata, dict) or not isinstance(metadata.get("id"), str) or not metadata["id"].strip():
        raise ValueError("Evaluation metadata requires a nonempty ID")
    started = datetime.fromisoformat(metadata.get("started_at", ""))
    if started.tzinfo is None:
        raise ValueError("Evaluation timestamp requires a time zone")
    metadata["started_at"] = started.astimezone(timezone.utc).isoformat()
    key = metadata.get("comparison_key")
    if key is not None and not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Invalid evaluation comparison key")
    return report


def history_command(argv):
    parser = argparse.ArgumentParser(description="Import saved JSON evaluation reports into SQLite history.")
    parser.add_argument("action", choices=("import",))
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--history-db", type=Path, default=DEFAULT_DATABASE)
    args = parser.parse_args(argv)
    for path in args.reports:
        try:
            save_report(args.history_db, read_saved_report(path))
        except (OSError, ValueError, TypeError, sqlite3.Error) as error:
            print(f"Could not import {path}: {error}", file=sys.stderr)
            return 2
    return 0
