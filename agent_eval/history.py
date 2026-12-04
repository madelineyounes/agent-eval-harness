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

from agent_eval.attempts import attempt_runs
from agent_eval.captures import captured_agent_temperature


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


def comparison_key(suite, metric_settings, mode, split=None, adapter=None, *, attempts=None):
    cases = [{key: value for key, value in case.items() if key not in ("run", "attempts")} for case in suite["cases"]]
    inputs = {
        "cases": sorted(cases, key=lambda case: case["id"]),
        "dataset_version": suite.get("dataset_version"),
        "sampling": suite.get("sampling"),
        "documents": suite.get("documents"),
        "metrics": metric_settings,
        "mode": mode,
        "split": split,
        "adapter": adapter,
    }
    temperatures = {}
    if attempts:
        inputs["agent_attempts"] = attempts
    for case in suite["cases"]:
        if attempts or "attempts" in case:
            settings = [captured_agent_temperature(run) for run in attempt_runs(case, attempts["count"] if attempts else 1)]
        else:
            settings = [captured_agent_temperature(case.get("run"))]
        if any(entry and any(value is not None for value in entry.values()) for entry in settings):
            temperatures[case["id"]] = settings if attempts else settings[0]
    if temperatures:
        inputs["agent_temperatures"] = temperatures
    return sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def save_report(database, report):
    metadata = report["evaluation"]
    body = json.dumps(report, separators=(",", ":"), allow_nan=False)
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=30)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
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
            CREATE INDEX IF NOT EXISTS evaluation_runs_started ON evaluation_runs (started_at, id)
        """)
        connection.execute("""
            CREATE VIEW IF NOT EXISTS evaluation_metrics AS
            SELECT r.id AS run_id, m.key AS metric_id, g.key AS case_group,
                json_extract(g.value, '$.counts.pass') AS passed,
                json_extract(g.value, '$.counts.fail') AS failed,
                json_extract(g.value, '$.counts.error') AS errors,
                json_extract(g.value, '$.score_count') AS score_count,
                json_extract(g.value, '$.mean_score') AS mean_score,
                json_extract(g.value, '$.score_stddev') AS score_stddev
            FROM evaluation_runs AS r, json_each(r.report_json, '$.summary.metrics') AS m, json_each(m.value) AS g
        """)
        connection.execute("""
            INSERT INTO evaluation_runs (id, started_at, comparison_key, report_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
        """, (metadata["id"], metadata["started_at"], metadata.get("comparison_key"), body))


def open_readonly(database):
    return sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)


def previous_reports(database, report, limit=10):
    metadata = report.get("evaluation", {})
    key = metadata.get("comparison_key")
    if not key or not database.is_file():
        return []
    with closing(open_readonly(database)) as connection:
        rows = connection.execute("""
            SELECT report_json FROM evaluation_runs
            WHERE comparison_key = ? AND started_at < ?
                AND json_extract(report_json, '$.status') IN ('pass', 'fail')
            ORDER BY started_at DESC, id DESC LIMIT ?
        """, (key, metadata["started_at"], limit)).fetchall()
    return [json.loads(body) for body, in rows]


def list_reports(database, limit):
    if not database.exists():
        return []
    with closing(open_readonly(database)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("""
            SELECT id, started_at, comparison_key,
                json_extract(report_json, '$.status') AS status,
                json_extract(report_json, '$.mode') AS mode,
                json_extract(report_json, '$.evaluation.source') AS source,
                json_extract(report_json, '$.evaluation.kind') AS kind,
                json_extract(report_json, '$.evaluation.split') AS split,
                json_extract(report_json, '$.evaluation.revision') AS revision
            FROM evaluation_runs ORDER BY started_at DESC, id DESC LIMIT ?
        """, (limit,)).fetchall()
    return [{**row, "comparable": row["comparison_key"] is not None and row["status"] in ("pass", "fail")}
            for row in rows]


def stored_report(database, run_id):
    with closing(open_readonly(database)) as connection:
        row = connection.execute("SELECT report_json FROM evaluation_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise ValueError(f"No evaluation run with ID {run_id}")
    return json.loads(row[0])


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
    if key is not None and (not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key)):
        raise ValueError("Invalid evaluation comparison key")
    return report


def same_location(first, second):
    return first.resolve() == second.resolve() or (
        first.exists() and second.exists() and first.samefile(second)
    )


def history_command(argv):
    parser = argparse.ArgumentParser(description="List, export, or import Pomona evaluation history.")
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="List recent evaluation runs as JSON.")
    listing.add_argument("--limit", type=int, default=20)
    exporting = actions.add_parser("export", help="Export an evaluation run as a replayable JSON report.")
    exporting.add_argument("run_id")
    exporting.add_argument("--report", type=Path, help="Write the report to a file instead of standard output.")
    importing = actions.add_parser("import", help="Import one or more existing JSON reports.")
    importing.add_argument("reports", nargs="+", type=Path)
    for action in (listing, exporting, importing):
        action.add_argument("--history-db", type=Path, default=DEFAULT_DATABASE)
    args = parser.parse_args(argv)
    try:
        if args.action == "list":
            if args.limit < 1:
                raise ValueError("History limit must be positive")
            print(json.dumps(list_reports(args.history_db, args.limit), indent=2))
        elif args.action == "export":
            report = stored_report(args.history_db, args.run_id)
            if args.report is None:
                print(json.dumps(report, indent=2))
            else:
                if same_location(args.report, args.history_db):
                    raise ValueError("Report path refers to the history database")
                args.report.parent.mkdir(parents=True, exist_ok=True)
                args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        else:
            for path in args.reports:
                if same_location(path, args.history_db):
                    raise ValueError("Import path refers to the history database")
                save_report(args.history_db, read_saved_report(path))
    except (OSError, ValueError, TypeError, sqlite3.Error) as error:
        print(f"Could not {args.action} history: {error}", file=sys.stderr)
        return 2
    return 0
