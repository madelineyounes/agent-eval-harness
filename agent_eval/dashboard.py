import argparse
import json
import re
import sqlite3
import sys
from base64 import b64encode
from dataclasses import dataclass
from html import escape
from pathlib import Path

from agent_eval.captures import captured_agent_model, captured_agent_temperature
from agent_eval.history import DEFAULT_DATABASE, previous_reports, same_location, stored_report


RESULTS = {"pass": "Passed", "fail": "Failed", "error": "Error"}
SUITE_COLUMNS = ("Suite", "Result", "Passed", "Failed", "Errors", "Completed")
METRIC_COLUMNS = (
    "Suite", "Metric", "Change", "Pass rate", "Pass-rate delta", "Baseline pass rate",
    "Scored cases (current / baseline)", "Mean score", "Case sample SD", "Mean delta", "Scoring",
)


@dataclass(frozen=True)
class MetricLink:
    name: str
    target: str


def catalog_links(records, catalog):
    links = {}
    for metric, entry in records.items():
        key = json.dumps((metric, entry), sort_keys=True)
        if key not in catalog:
            catalog[key] = (MetricLink(metric, f"metric-card-{len(catalog) + 1}"), entry)
        links[metric] = catalog[key][0]
    return links


def metric_records(report):
    records = {metric: dict(entry) for metric, entry in report.get("metric_metadata", {}).items()}
    for metric in report.get("selected_metrics", []):
        records.setdefault(metric, {})
    for case in report.get("cases", []):
        for metric, result in case["metrics"].items():
            entry = records.setdefault(metric, {})
            for key in ("type", "version"):
                if result.get("metric_" + key):
                    entry.setdefault(key, result["metric_" + key])
            if entry.get("type") == "llm-judge":
                entry.setdefault("judge", {key: result[key] for key in ("provider", "model", "threshold", "rubric_version")
                                           if key in result})
    return records


def metric_type_label(entry):
    return {"deterministic": "Deterministic", "llm-judge": "LLM judge"}.get(entry.get("type"), "Type unavailable")


def temperature_label(settings, default):
    if settings is None:
        return ""
    requested = settings.get("requested")
    effective = settings.get("effective")
    return (f"temperature {requested if requested is not None else default}, "
            f"effective {effective if effective is not None else 'unknown'}")


def scoring_label(entry):
    label = metric_type_label(entry)
    if entry.get("type") == "llm-judge":
        info = entry.get("judge", {})
        label += f": {info.get('provider') or 'Provider unavailable'} / {info.get('model') or 'Model unavailable'}"
        if sampling := temperature_label(info.get("temperature"), "provider default"):
            label += f" ({sampling})"
    return label


def comparison_data(report):
    metrics = report.get("summary", {}).get("metrics", {})
    data = {metric: {**groups["overall"], "cases": {}} for metric, groups in metrics.items()}
    for case in report.get("cases", []):
        for metric, result in case["metrics"].items():
            if metric in data:
                data[metric]["cases"][case["id"]] = result["status"]
    return data


def pass_rate(counts):
    passed, failed = (counts.get(status) for status in ("pass", "fail"))
    if passed is None or failed is None or passed + failed == 0:
        return None
    return passed / (passed + failed)


def display_rate(counts):
    rate = pass_rate(counts)
    if rate is None:
        return "—"
    return f"{rate:.1%} ({counts['pass']}/{counts['pass'] + counts['fail']})"


def metric_rows(suite, current, baseline, missing_label, records, links):
    for metric in dict.fromkeys([*current, *records]):
        result = current.get(metric, {"counts": {}, "cases": {}})
        prior = baseline.get(metric)
        change, pass_delta, mean_delta = missing_label, None, None
        if prior is not None:
            change, pass_delta, mean_delta = metric_change(result, result["cases"], prior)
        scored = result.get("score_count", "—")
        prior_scored = prior.get("score_count") if prior else None
        yield (
            suite, links[metric], change, display_rate(result["counts"]),
            f"{pass_delta * 100:+.1f} pp" if pass_delta is not None else "—",
            display_rate(prior.get("counts", {})) if prior else "—",
            f"{scored} / {prior_scored if prior_scored is not None else '—'}",
            format_score(result.get("mean_score")), format_score(result.get("score_stddev")),
            format_score(mean_delta, "+.3f"), scoring_label(records.get(metric, {})),
        )


def metric_change(current, cases, prior):
    before = prior.get("cases")
    counts, prior_counts = current["counts"], prior.get("counts", {})
    if counts.get("error") != 0 or prior_counts.get("error") != 0:
        return "Incomplete", None, None
    if before is not None and (cases.keys() != before.keys() or "error" in (*cases.values(), *before.values())):
        return "Incomplete", None, None
    transitions = {(before[key], status) for key, status in cases.items()} if before is not None else set()
    current_rate, prior_rate = pass_rate(counts), pass_rate(prior_counts)
    current_mean, prior_mean = current.get("mean_score"), prior.get("mean_score")
    pass_delta = current_rate - prior_rate if current_rate is not None and prior_rate is not None else None
    mean_delta = current_mean - prior_mean if current_mean is not None and prior_mean is not None else None
    deltas = [delta for delta in (pass_delta, mean_delta) if delta is not None]
    if not deltas and not transitions:
        return "Incomplete", None, None
    improved = ("fail", "pass") in transitions or any(delta > 0 for delta in deltas)
    regressed = ("pass", "fail") in transitions or any(delta < 0 for delta in deltas)
    if improved and regressed:
        change = "Mixed"
    elif improved:
        change = "Improvement"
    elif regressed:
        change = "Regression"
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
            if isinstance(cell, MetricLink):
                value = f'<a class="metric-link" href="#{cell.target}">{escape(cell.name)}</a>'
            else:
                value = escape(str(cell))
            if index == highlight:
                value = f'<strong class="status {value.lower().replace(" ", "-")}">{value}</strong>'
            cells.append(f"<td>{value}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (f'<div class="table" tabindex="0" role="region" aria-label="{escape(label)}">'
            f'<table><thead><tr>{header}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def model_details(cases):
    models = []
    for case in cases:
        labels = set()
        for attempt in case.get("attempts", [case]):
            run = attempt.get("run")
            if run is None or run.get("execution_error"):
                continue
            model = captured_agent_model(run) or "Model unavailable"
            if sampling := temperature_label(captured_agent_temperature(run), "provider default"):
                model += f" ({sampling})"
            labels.add(model)
        models.extend((case["id"], model) for model in sorted(labels or {"Model unavailable"}))
    distinct = {model for _, model in models}
    if len(distinct) <= 1:
        return f"<p>Assessed agent model: {escape(next(iter(distinct), 'Model unavailable'))}</p>"
    table = html_table(("Case", "Assessed agent model"), models, label="Assessed agent models")
    return f"<details><summary>Assessed agent models by case</summary>{table}</details>"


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
            if result["status"] != "pass" or "repeats" in result or "attempt_summary" in result:
                case_id = escape(case["id"])
                meta = escape(f"{metric} · {RESULTS[result['status']]}")
                if "repeats" in result:
                    meta += " · Judge repeats within this case"
                data = {"result": result}
                if "attempt_summary" in result:
                    summary = result["attempt_summary"]
                    meta += (f" &middot; Agent attempts {summary['completed']}/{summary['expected']}"
                             f" &middot; Mean {format_score(summary['mean'])}"
                             f" &middot; Sample SD {format_score(summary['sample_stddev'])}")
                    data["attempts"] = [
                        {"position": attempt["position"], "run_id": attempt.get("run_id"), "capture": attempt["run"],
                         "result": attempt["metrics"].get(metric), "status": attempt.get("status")}
                        for attempt in case["attempts"]
                    ]
                elif result["status"] != "pass":
                    data["capture"] = case.get("run")
                payload = escape(json.dumps(data, indent=2))
                evidence.append(f'<details><summary><span class="case-id">{case_id}</span>'
                                f'<span class="detail-meta">{meta}</span></summary><pre>{payload}</pre></details>')
    history = []
    for entry in previous:
        metadata = entry["evaluation"]
        for metric, groups in entry["summary"]["metrics"].items():
            overall = groups["overall"]
            history.append((metadata["started_at"], metadata.get("revision") or metadata["id"], metric,
                            display_rate(overall["counts"]),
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
    models = model_details(report.get("cases", []))
    return (f'<article class="evidence-suite"><h3>{escape(name)}</h3>'
            f'<p>{escape(comparison)}</p>{models}{reason}{"".join(evidence)}</article>')


def dashboard_command(argv):
    parser = argparse.ArgumentParser(description="Render a Pomona dashboard from JSON reports or SQLite runs.")
    parser.add_argument("reports", type=Path, nargs="*")
    parser.add_argument("--run-id", action="append", default=[], help="Read a current evaluation from SQLite history.")
    parser.add_argument("--history-db", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--html", type=Path, default=Path("artifacts/dashboard.html"))
    parser.add_argument("--base-revision", help="Compare against an archived GitHub Actions run at this commit.")
    parser.add_argument("--baseline-archive", type=Path, help="Read an archived GitHub Actions baseline.")
    args = parser.parse_args(argv)
    if not (args.reports or args.run_id):
        parser.error("Supply a JSON report path or --run-id")
    if args.base_revision and not re.fullmatch(r"[0-9a-f]{40}", args.base_revision):
        parser.error("--base-revision requires a full Git commit SHA")

    suites, metrics, sections, catalog = [], [], [], {}
    try:
        inputs = [*args.reports, args.history_db]
        if args.baseline_archive:
            inputs.append(args.baseline_archive)
        if any(same_location(args.html, path) for path in inputs):
            raise ValueError("Dashboard output must use a different path from the reports and database")
        archive = load_archive(args.baseline_archive, args.base_revision)
        entries = [(path.stem, json.loads(path.read_text(encoding="utf-8")) if path.exists() else None)
                   for path in args.reports]
        for run_id in args.run_id:
            report = stored_report(args.history_db, run_id)
            entries.append((Path(report.get("evaluation", {}).get("source") or run_id).stem, report))

        for name, report in entries:
            if report is not None and (not isinstance(report, dict) or report.get("schema_version") != 1):
                raise ValueError(f"{name} must be a schema version 1 evaluation report")
            suites.append(suite_row(name, report))
            if report is None:
                continue
            previous = previous_reports(args.history_db, report)
            baseline = comparison_data(previous[0]) if previous else {}
            note, label = None, "No baseline"
            if args.base_revision or archive:
                key = report.get("evaluation", {}).get("comparison_key")
                baseline, note, label = archive_comparison(archive, name, key, args.base_revision)
            current, records = comparison_data(report), metric_records(report)
            for metric in current:
                records.setdefault(metric, {})
            links = catalog_links(records, catalog)
            metrics.extend(metric_rows(name, current, baseline, label, records, links))
            sections.append(details(name, report, previous, note))

        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(html_page(suites, metrics, sections, catalog), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print(f"Could not render dashboard: {error}", file=sys.stderr)
        return 2
    return 0


def load_archive(path, revision):
    if path is None:
        return {}
    archive = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(archive, dict) or archive.get("schema_version") != 1
            or not isinstance(archive.get("suites"), dict)
            or not isinstance(archive.get("workflow_run"), dict)):
        raise ValueError("Expected a schema version 1 evaluation archive")
    if revision and archive["workflow_run"].get("head_sha") != revision:
        raise ValueError("Archived results must match the requested base revision")
    return archive


def archived_metrics(archive, suite, key):
    baseline = archive.get("suites", {}).get(suite)
    if not baseline or baseline.get("status") not in ("pass", "fail") or not baseline.get("metrics"):
        return {}, "No baseline"
    if not key or key != baseline.get("comparison_key"):
        return {}, "Incompatible baseline"
    return baseline["metrics"], "No baseline"


def compare_archive_suites(suites, archive):
    comparisons = {}
    for suite, current in suites.items():
        baseline, label = archived_metrics(archive, suite, current.get("comparison_key"))
        comparisons[suite] = {
            metric: metric_change(result, {}, baseline[metric]) if metric in baseline else (label, None, None)
            for metric, result in current.get("metrics", {}).items()
        }
    return comparisons


def archive_comparison(archive, suite, key, revision):
    provenance = archive.get("workflow_run", {})
    revision = revision or provenance.get("head_sha", "unknown commit")
    baseline, label = archived_metrics(archive, suite, key)
    if label == "Incompatible baseline":
        return {}, f"Archived baseline {revision} has different evaluation inputs.", label
    if not baseline:
        return {}, f"No archived baseline for {revision}.", label
    note = f"GitHub baseline {revision}, workflow run {provenance['id']}, attempt {provenance['attempt']}."
    return baseline, note, label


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
        rows.append(f'<li class="{kind}"><span class="chart-metric">{escape(metric.name)}<small>{escape(suite)}</small></span>'
                    f'<span class="track" aria-hidden="true"><span style="width:{width:.3f}%"></span></span>'
                    f'<strong>{escape(label)}</strong></li>')
    axis = f'<div aria-hidden="true" class="axis"><span>−{scale:g} pp</span><span>0</span><span>+{scale:g} pp</span></div>'
    return (f'<figure class="changes"><figcaption>Pass-rate change</figcaption><div class="scale">{axis}</div><ul class="comparison-list">'
            f'{"".join(rows)}</ul></figure>')


def definition_list(fields):
    items = "".join(f"<dt>{label}</dt><dd>{escape(str(value))}</dd>" for label, value in fields if value is not None)
    return f'<dl class="catalog-definition">{items}</dl>' if items else ""


def catalog_entry(link, entry):
    docs = entry.get("documentation") or {}
    name = escape(str(docs.get("name") or link.name))
    description = escape(str(docs.get("description") or "Description unavailable in this report."))
    version = escape(str(entry.get("version") or "unavailable"))
    definitions = definition_list([
        ("Evidence", docs.get("evidence")), ("Pass", docs.get("pass")), ("Fail", docs.get("fail")),
        ("Missing evidence", docs.get("missing_evidence")), ("Rubric summary", docs.get("rubric_summary")),
    ])
    judge = entry.get("judge") or {}
    judge_description = definition_list([
        ("Provider", judge.get("provider")), ("Model", judge.get("model")), ("Threshold", judge.get("threshold")),
        ("Repeat count", judge.get("repeats")), ("Rubric version", judge.get("rubric_version")),
    ])
    settings = f'<details class="catalog-judge" open><summary>Judge settings</summary>{judge_description}</details>' if judge_description else ""
    return (f'<article class="catalog-entry" id="{link.target}" tabindex="-1"><h3>{name}</h3>'
            f'<p class="catalog-meta"><code>{escape(link.name)}</code> | Version {version} | {metric_type_label(entry)}</p>'
            f"<p>{description}</p>{definitions}{settings}</article>")


def data_uri(path):
    kinds = {".png": "image/png", ".svg": "image/svg+xml", ".woff2": "font/woff2"}
    return f"data:{kinds[path.suffix]};base64,{b64encode(path.read_bytes()).decode('ascii')}"


def dashboard_styles(assets):
    images = "".join(f'--{name.replace(".", "-")}: url("{data_uri(assets / name)}");'
                     for name in ("paper.png", "wear.png", "fade.png", "logo-ink.svg", "logo-pink.svg"))
    fonts = "".join(f'@font-face {{font-family: "{family}"; font-weight: {weight}; src: url("{data_uri(assets / name)}") format("woff2");}}'
                    for family, weight, name in (("Fraunces", "500 700", "fraunces-latin.woff2"),
                                                 ("Source Serif 4", "400 700", "source-serif-4-latin.woff2")))
    return f"{fonts}:root {{{images}}}{(assets.parent / 'dashboard.css').read_text(encoding='utf-8')}"


def html_page(suites, metrics, sections, catalog):
    assets = Path(__file__).parent
    artwork = assets / "dashboard_assets"
    styles = dashboard_styles(artwork)
    icon = (artwork / "icon.svg").read_text(encoding="utf-8").strip()
    theme = (assets / "dashboard_theme.js").read_text(encoding="utf-8")
    catalog_script = (assets / "dashboard_catalog.js").read_text(encoding="utf-8")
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
    definitions = "".join(catalog_entry(link, entry) for link, entry in catalog.values())
    if not definitions:
        definitions = "<p>No metrics were recorded for this report.</p>"
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Pomona | Evaluation results</title>
  <link rel="icon" type="image/svg+xml" href="{data_uri(artwork / "icon.svg")}">
  <style>{styles}</style>
  <script>{theme}</script>
</head>
<body>
<header class="bar">
  <p class="wordmark"><span class="brand-mark" aria-hidden="true">{icon}</span>Pomona</p>
  <nav aria-label="Report sections">{links}</nav>
  <label class="theme-control">Mat
    <select id="dashboard-theme">
      <option value="green">Green</option>
      <option value="black">Black</option>
      <option value="blue">Blue</option>
      <option value="cream">Cream</option>
      <option value="dark">Dark</option>
    </select>
  </label>
</header>
<main class="sheet">
  <div class="hero">
    <div>
      <h1>Evaluation results</h1>
      <p>See what grew well and what needs pruning.</p>
    </div>
    <span class="logo" aria-hidden="true"><i class="pink"></i><i class="ink"></i></span>
  </div>
  <dl class="overview">
    <div><dt>Suites passed</dt><dd>{passed}<small> / {len(suites)}</small></dd></div>
    <div><dt>Metrics regressed</dt><dd class="loss">{regressed}</dd></div>
    <div><dt>Metrics improved</dt><dd class="gain">{improved}</dd></div>
  </dl>
  <nav class="report-tabs" aria-label="Evaluation views">
    <a id="results-tab" href="#report-results">Results</a>
    <a id="catalog-tab" href="#metric-catalog">Metric catalog</a>
  </nav>
  <div id="report-results">
  <section class="panel suites" id="suites"><h2>Suites</h2>{outcome_chart(suites)}
    {html_table(SUITE_COLUMNS, suites, 1, "Suite results")}</section>
  <section class="panel metrics" id="metrics"><h2>Metrics</h2>{change_chart(metrics)}{metric_table}</section>
  {evidence}
  </div>
  <section class="panel" id="metric-catalog"><h2>Metric catalog</h2>{definitions}</section>
</main>
<script>{catalog_script}</script>
</body>
</html>
'''
