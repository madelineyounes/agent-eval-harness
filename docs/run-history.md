# Query local evaluation history

The evaluation CLI writes one run to `artifacts/eval-history.sqlite3` in the current directory. The database keeps passing runs, failed checks, and setup errors. Each row stores the original evidence, including captured responses and tool traces. Use `--history-db PATH` for a different database or `--no-history` to skip recording a run.

## Run an evaluation and inspect its history

```sh
python -m agent_eval --suite examples/judge-v1/suite.json
python -m agent_eval history list
```

Each list entry includes the run ID, UTC start time, input, mode, result, and Git revision when available. The comparison key includes the case definitions, selected metric configuration, dataset version and split, mode, and adapter. It includes the attempt count, aggregation threshold, and known sampling temperatures. It excludes captured outputs so different attempts at the same task remain comparable. Use matching keys from entries marked `comparable` to find candidates for historical comparison.

Query the `evaluation_metrics` view for per-run counts and statistics. For example, run this query in a SQLite client connected to the database.

```sql
SELECT run_id, metric_id, passed, failed, errors, score_count, mean_score, score_stddev
FROM evaluation_metrics
WHERE case_group = 'overall';
```

The sample standard deviation describes scores across cases for the same metric. It is `null` when fewer than two cases have a numeric score. Per-case agent-attempt statistics, judge-repeat statistics, and confidence intervals remain in the report. Open a case's evidence to inspect its original attempt IDs and captures. Read `evaluation_runs.report_json` with SQLite JSON functions to inspect the full case evidence and telemetry. Missing telemetry stays missing.

## Export or import a report

Pass `--report PATH` during evaluation when CI or another tool needs a JSON file. You can also export a prior run and replay the capture against its original suite. Replace `RUN_ID` with an ID from `history list`.

```sh
python -m agent_eval history export RUN_ID --report artifacts/saved.json
python -m agent_eval --suite examples/judge-v1/suite.json --run-file artifacts/saved.json
python -m agent_eval history import artifacts/saved.json
```

Use the same `--history-db PATH` with the evaluation, list, export, and import commands when working with a custom database. Importing the same run ID again keeps the original entry. Reports created before local history use a content-based ID and appear without a comparison key.
