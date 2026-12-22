# Open the Pomona dashboard

The Pomona dashboard is a standalone HTML file. It contains verdicts, completion counts, failed-case evidence, and metric comparisons. Save it locally to open it offline. The report can contain captured responses and tool results. Use **Mat** in the header to change the colors.

## Use local history or a saved report

Run an evaluation and list the recorded run IDs.

```sh
python -m agent_eval --suite datasets/smoke/review.json
python -m agent_eval history list
python -m agent_eval dashboard --run-id RUN_ID
```

Replace `RUN_ID` with an ID from the list. Repeat `--run-id` to display more runs. When using a custom database, pass the same `--history-db PATH` to each command. To open an exported report instead, run `python -m agent_eval dashboard artifacts/review.json`.

Open `artifacts/dashboard.html`. The dashboard compares with the latest earlier complete run with the same evaluation inputs. It lists prior compatible runs under the suite evidence. The pass-rate columns show the number of passing cases and the number of completed cases. The scored-case column shows the sample sizes for the current and baseline means. Per-case judge repeats and suite confidence intervals are available in their own evidence panels.

## Look up a metric

Open **Metric catalog** or select a metric name from the results table. The catalog shows the description and evidence rules saved with the run. Select a judge metric to read its rubric summary and effective judge settings. Older reports whose definitions are unavailable still show the metric ID and any recorded version and type.

Use the Left and Right Arrow keys to move between Results and Metric catalog. The catalog and its links work in a standalone HTML file.

## Compare with GitHub Actions

Open the `dashboard.html` file in the PR workflow's `replay-reports-ATTEMPT` artifact. The workflow uses the archived summaries for the exact PR base commit when a complete baseline is available. The dashboard identifies missing, incompatible, and incomplete comparisons.

To use a downloaded GitHub archive locally, pass it with `--baseline-archive PATH`. Use a report named for its GitHub suite, such as `review.json`, and supply `--base-revision SHA` to require a specific base commit. Archived comparisons use aggregate statistics. Local comparisons can also show cases that moved in opposite directions even when the aggregate pass rate stayed the same. [Retrieve an archived result](ci-evaluation-history.md).
