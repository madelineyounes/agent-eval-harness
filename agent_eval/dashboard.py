import argparse
import json
import re
import sqlite3
import sys
from hashlib import sha256
from html import escape
from pathlib import Path

from agent_eval.history import DEFAULT_DATABASE, previous_reports


RESULTS = {"pass": "Passed", "fail": "Failed", "error": "Error"}
SUITE_COLUMNS = ("Suite", "Result", "Passed", "Failed", "Errors", "Completed")
METRIC_COLUMNS = ("Suite", "Metric", "Change", "Pass rate", "Delta", "Scored", "Mean", "Sample SD", "Mean delta")


def comparison_data(report):
    metrics = report.get("summary", {}).get("metrics", {})
    data = {metric: {"mean_score": groups["overall"].get("mean_score"), "cases": {}} for metric, groups in metrics.items()}
    for case in report.get("cases", []):
        key = sha256(case["id"].encode("utf-8")).hexdigest()
        for metric, result in case["metrics"].items():
            if metric in data:
                data[metric]["cases"][key] = result["status"]
    return data


def metric_rows(suite, report, current_data, baseline, missing_label="No baseline"):
    metrics = report.get("summary", {}).get("metrics", {})
    for metric, groups in metrics.items():
        current = groups["overall"]
        prior = baseline.get(metric)
        counts = current["counts"]
        change, pass_delta, mean_delta = missing_label, None, None
        if prior:
            change, pass_delta, mean_delta = metric_change(current, current_data[metric]["cases"], prior)
        passed, failed = counts["pass"], counts["fail"]
        rate = f"{current['pass_rate']:.1%} ({passed}/{passed + failed})" if current.get("pass_rate") is not None else "—"
        yield (suite, metric, change, rate, f"{pass_delta * 100:+.1f} pp" if pass_delta is not None else "—",
               current.get("score_count", "—"), format_score(current.get("mean_score")),
               format_score(current.get("score_stddev")), format_score(mean_delta, "+.3f"))


def metric_change(current, cases, prior):
    before = prior["cases"]
    if cases.keys() != before.keys() or "error" in cases.values() or "error" in before.values():
        return "Incomplete", None, None
    transitions = {(before[key], status) for key, status in cases.items()}
    improved = ("fail", "pass") in transitions
    regressed = ("pass", "fail") in transitions
    prior_rate = sum(status == "pass" for status in before.values()) / len(before) if before else None
    prior_mean = prior.get("mean_score")
    pass_rate, mean = current.get("pass_rate"), current.get("mean_score")
    pass_delta = pass_rate - prior_rate if pass_rate is not None and prior_rate is not None else None
    mean_delta = mean - prior_mean if mean is not None and prior_mean is not None else None
    if improved and regressed:
        change = "Mixed"
    elif regressed or (not improved and mean_delta is not None and mean_delta < 0):
        change = "Regression"
    elif improved or (mean_delta is not None and mean_delta > 0):
        change = "Improvement"
    else:
        change = "Unchanged"
    return change, pass_delta, mean_delta


def format_score(value, spec=".3f"):
    return format(value, spec) if value is not None else "—"


def suite_row(name, report):
    if report is None:
        return (name, "Skipped", "—", "—", "—", "—")
    counts = report.get("summary", {}).get("cases", {}).get("overall", {}).get("counts")
    if counts is None:
        return (name, RESULTS[report["status"]], "—", "—", "—", "—")
    passed, failed, errors = (counts[key] for key in RESULTS)
    return (name, RESULTS[report["status"]], passed, failed, errors, f"{passed + failed}/{passed + failed + errors}")


def html_table(columns, rows, highlight=None, label="Results"):
    header = "".join(f'<th scope="col">{escape(label)}</th>' for label in columns)
    body = []
    for row in rows:
        cells = []
        for index, cell in enumerate(row):
            value = escape(str(cell))
            if index == highlight:
                value = f'<strong class="status {value.lower().replace(" ", "-")}">{value}</strong>'
            cells.append(f"<td>{value}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (f'<div class="table" tabindex="0" role="region" aria-label="{escape(label)}">'
            f'<table><thead><tr>{header}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def markdown_table(columns, rows):
    def line(values):
        return "| " + " | ".join(escape(" ".join(str(value).split())).replace("|", "&#124;") for value in values) + " |"

    return "\n".join([line(columns), line(["---"] * len(columns)), *(line(row) for row in rows)])


def details(name, report, previous, archive_note=None):
    if report is None:
        return ""
    comparison = archive_note or "No earlier compatible run in this database."
    if previous and archive_note is None:
        metadata = previous[0]["evaluation"]
        revision = metadata.get("revision") or metadata["id"]
        comparison = f"Baseline {revision} from {metadata['started_at']}."
    evidence = []
    for case in report.get("cases", []):
        for metric, result in case["metrics"].items():
            if result["status"] != "pass" or "repeats" in result:
                case_id = escape(case["id"])
                meta = escape(f"{metric} · {RESULTS[result['status']]}")
                payload = escape(json.dumps(result, indent=2))
                evidence.append(f'<details><summary><span class="case-id">{case_id}</span>'
                                f'<span class="detail-meta">{meta}</span></summary><pre>{payload}</pre></details>')
    history = []
    for entry in previous:
        metadata = entry["evaluation"]
        for metric, groups in entry["summary"]["metrics"].items():
            overall = groups["overall"]
            pass_rate = overall.get("pass_rate")
            history.append((metadata["started_at"], metadata.get("revision") or metadata["id"], metric,
                            f"{pass_rate:.1%}" if pass_rate is not None else "—",
                            format_score(overall.get("mean_score")), format_score(overall.get("score_stddev"))))
    if history:
        history_table = html_table(("Started (UTC)", "Revision", "Metric", "Pass rate", "Mean", "Sample SD"), history,
                                   label="Recent comparable runs")
        evidence.append(f"<details><summary>Recent comparable runs</summary>{history_table}</details>")
    summary = report.get("summary")
    if summary:
        data = escape(json.dumps(summary, indent=2))
        evidence.append(f"<details><summary>Groups, telemetry and confidence intervals</summary><pre>{data}</pre></details>")
    reason = f"<p class=\"run-error\">{escape(report['reason'])}</p>" if "reason" in report else ""
    return f'<article class="evidence-suite"><h3>{escape(name)}</h3><p>{escape(comparison)}</p>{reason}{"".join(evidence)}</article>'


def dashboard_command(argv):
    parser = argparse.ArgumentParser(description="Render an evaluation dashboard from JSON reports and SQLite history.")
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--history-db", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--html", type=Path, default=Path("artifacts/dashboard.html"))
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--snapshot", type=Path, help="Write aggregate results for CI publishing.")
    parser.add_argument("--base-revision", help="Compare against the archived run for this Git commit.")
    parser.add_argument("--baseline-archive", type=Path, help="Path to the archived run for --base-revision.")
    args = parser.parse_args(argv)
    if args.base_revision and not re.fullmatch(r"[0-9a-f]{40}", args.base_revision):
        parser.error("--base-revision requires a full Git commit SHA")
    if args.baseline_archive and not args.base_revision:
        parser.error("--baseline-archive requires --base-revision")
    suites, metrics, sections, keys, comparisons = [], [], [], {}, {}
    try:
        inputs = {path.resolve() for path in [*args.reports, args.history_db]}
        if args.baseline_archive:
            inputs.add(args.baseline_archive.resolve())
        outputs = [path.resolve() for path in (args.html, args.markdown, args.snapshot) if path is not None]
        if inputs.intersection(outputs) or len(set(outputs)) != len(outputs):
            raise ValueError("Dashboard outputs must use separate paths from the reports and database")
        archive = load_archive(args.baseline_archive, args.base_revision)
        for path in args.reports:
            report = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            if report is not None and (not isinstance(report, dict) or report.get("schema_version") != 1):
                raise ValueError(f"{path} must be a schema version 1 evaluation report")
            suites.append(suite_row(path.stem, report))
            if report is not None:
                keys[path.stem] = report.get("evaluation", {}).get("comparison_key")
                comparisons[path.stem] = comparison_data(report)
                previous = previous_reports(args.history_db, report)
                baseline = comparison_data(previous[0]) if previous else {}
                note, label = None, "No baseline"
                if args.base_revision:
                    baseline, note, label = archive_comparison(archive, path.stem, keys[path.stem], args.base_revision)
                metrics.extend(metric_rows(path.stem, report, comparisons[path.stem], baseline, label))
                sections.append(details(path.stem, report, previous, note))

        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(html_page(suites, metrics, sections), encoding="utf-8")
        if args.markdown:
            args.markdown.parent.mkdir(parents=True, exist_ok=True)
            summary = ["## Evaluation results", markdown_table(SUITE_COLUMNS, suites)]
            if args.base_revision:
                summary.append(f"Base commit `{args.base_revision}`.")
            if metrics:
                summary.append(markdown_table(METRIC_COLUMNS, metrics))
            args.markdown.write_text("\n\n".join(summary) + "\n", encoding="utf-8")
        if args.snapshot:
            args.snapshot.parent.mkdir(parents=True, exist_ok=True)
            snapshot = {"schema_version": 1, "suites": suites, "metrics": metrics, "comparison_keys": keys,
                        "comparisons": comparisons, "base_revision": args.base_revision}
            args.snapshot.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print(f"Could not render dashboard: {error}", file=sys.stderr)
        return 2
    return 0


def load_archive(path, revision):
    if path is None or not path.is_file():
        return {}
    archive = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(archive, dict) or archive.get("schema_version") != 1 or archive.get("workflow_run", {}).get("commit") != revision:
        raise ValueError("Archived results must match the requested base revision and schema version")
    return archive


def archive_comparison(archive, suite, key, revision):
    baseline = archive.get("comparisons", {}).get(suite)
    if not baseline:
        return {}, f"No archived baseline for {revision}.", "No baseline"
    if not key or key != archive.get("comparison_keys", {}).get(suite):
        return {}, f"Archived baseline {revision} has different evaluation inputs.", "Incompatible baseline"
    started = archive["workflow_run"].get("created_at")
    return baseline, f"GitHub baseline {revision} from {started}.", "No baseline"


def outcome_chart(suites):
    counts = [sum(row[index] for row in suites if isinstance(row[index], int)) for index in (2, 3, 4)]
    if not any(counts):
        return ""
    outcomes = list(zip(("Passed", "Failed", "Errors"), ("passed", "failed", "error"), counts))
    bars = "".join(f'<span class="{kind}" style="flex-grow:{count}"></span>' for _, kind, count in outcomes if count)
    labels = "".join(f'<li><span class="dot {kind}" aria-hidden="true"></span>{label} <strong>{count}</strong></li>'
                     for label, kind, count in outcomes)
    return (f'<figure class="outcomes"><figcaption>Case outcomes</figcaption><div class="stack" aria-hidden="true">'
            f'{bars}</div><ul class="legend">{labels}</ul></figure>')


def change_chart(metrics):
    changes = [(row[0], row[1], row[4], float(row[4].removesuffix(" pp"))) for row in metrics if row[4] != "—"]
    if not changes:
        return ""
    scale = max(10, max(abs(delta) for _, _, _, delta in changes))
    rows = []
    for suite, metric, label, delta in sorted(changes, key=lambda item: -abs(item[3])):
        kind = "gain" if delta > 0 else "loss" if delta < 0 else "zero"
        width = abs(delta) / scale * 50
        rows.append(f'<li class="{kind}"><span class="chart-metric">{escape(metric)}<small>{escape(suite)}</small></span>'
                    f'<span class="track" aria-hidden="true"><span style="width:{width:.3f}%"></span></span>'
                    f'<strong>{escape(label)}</strong></li>')
    axis = f'<div aria-hidden="true" class="axis"><span>−{scale:g} pp</span><span>0</span><span>+{scale:g} pp</span></div>'
    return (f'<figure class="changes"><figcaption>Pass-rate change</figcaption><div class="scale">{axis}</div><ul class="comparison-list">'
            f'{"".join(rows)}</ul></figure>')


def html_page(suites, metrics, sections):
    styles = Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")
    passed = sum(row[1] == "Passed" for row in suites)
    compared = any(row[2] in ("Regression", "Improvement", "Mixed", "Unchanged") for row in metrics)
    regressed = sum(row[2] in ("Regression", "Mixed") for row in metrics) if compared else "—"
    improved = sum(row[2] in ("Improvement", "Mixed") for row in metrics) if compared else "—"
    links = '<a href="#suites">Suites</a><a href="#metrics">Metrics</a>'
    evidence = "".join(sections)
    if evidence:
        links += '<a href="#evidence">Evidence</a>'
        evidence = f'<section class="panel evidence" id="evidence"><h2>Suite evidence</h2>{evidence}</section>'
    metric_table = html_table(METRIC_COLUMNS, metrics, 2, "Metric results") if metrics else "<p>No metric results available.</p>"
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Evaluation results</title>
  <style>{styles}</style>
</head>
<body>
<header class="masthead">
  <div class="layout">
    <nav aria-label="Report sections">{links}</nav>
    <h1>Evaluation results</h1>
    <dl class="overview">
      <div><dt>Suites passed</dt><dd>{passed}<small> / {len(suites)}</small></dd></div>
      <div><dt>Metrics regressed</dt><dd class="loss">{regressed}</dd></div>
      <div><dt>Metrics improved</dt><dd class="gain">{improved}</dd></div>
    </dl>
  </div>
</header>
<main class="layout content">
  <section class="panel suites" id="suites"><h2>Suites</h2>{outcome_chart(suites)}
    {html_table(SUITE_COLUMNS, suites, 1, "Suite results")}</section>
  <section class="panel metrics" id="metrics"><h2>Metrics</h2>{change_chart(metrics)}{metric_table}</section>
  {evidence}
</main>
</body>
</html>
'''
