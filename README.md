# Agent eval harness

Replay captured PR reviews and coding-agent runs with selectable YAML metrics. The first examples use synthetic JSON fixtures. Use Python 3.12 or later and install the YAML parser from a checkout. Replay works offline after setup.

Download the v0.1.0 source and the passing and deliberately failing replay reports from the [first runnable release](https://github.com/madelineyounes/agent-eval-harness/releases/tag/v0.1.0).

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m agent_eval --list-metrics
python -m agent_eval --suite datasets/smoke/review.json --report artifacts/review.json
python -m agent_eval --suite datasets/smoke/coding.json --report artifacts/coding.json
python -m agent_eval --suite datasets/smoke/docs.json --report artifacts/docs.json
```

The clean PR and the PR with a known finding both pass. The coding case passes because the captured verifier results confirm the fix and preserve existing behavior.

```sh
python -m agent_eval --suite datasets/demo/coding-failure.json --report artifacts/coding-failure.json
```

The demonstration exits with `1`. The captured agent claimed completion after a fix check passed and an existing behavior check failed. The report shows failures for both the patch and the completion claim.

### Local run history

Each evaluation records its result in `artifacts/eval-history.sqlite3` in the current directory, including passing runs, failed checks, and setup errors. Use `--history-db PATH` to share a database across checkouts or `--no-history` to skip recording. The database stores the full report, including any captured agent responses and tool traces.

`--report PATH` also writes the same result as JSON for inspection or replay. Each metric summary shows the number of scored cases, their mean, and their sample standard deviation. The deviation is `null` when fewer than two cases have a score. A judge metric's per-case deviation still measures variation across repeated scores of that case.

To rebuild local history, import saved JSON reports. Importing the same report again keeps one database entry. Older reports appear in the database without a comparison key.

```sh
python -m agent_eval history import artifacts/review.json artifacts/coding.json
```

### View the evaluation dashboard

Render one or more saved reports and open `artifacts/dashboard.html` in a browser. Use the same `--history-db` path you used for evaluation when you set a custom database location.

```sh
python -m agent_eval dashboard artifacts/review.json artifacts/coding.json artifacts/docs.json
```

The dashboard uses the latest earlier compatible run in the database as the baseline. Compatibility depends on the dataset, case definitions, and metric settings. Open a suite section to inspect failed checks, repeat judge results, or recent compatible runs. Use `--markdown PATH` to save the summary tables as Markdown.

In GitHub Actions, PR checks attach the dashboard and JSON reports to `replay-reports`. The publishing workflow archives aggregate results by run and attempt under `runs/` on the `eval-history` branch and posts one results comment per PR.

Runs on `main` with results for all smoke suites also publish a baseline under `baselines/<commit>.json`. PR dashboards and comments show changes against the exact base commit when it has compatible results. They identify missing or incompatible baselines explicitly. After an automated merge, the merge workflow requests a run on `main` to establish its baseline. You can also run **PR checks** on `main` manually to establish the first baseline.

To use a GitHub baseline locally, download its JSON from `eval-history` and pass it to the dashboard with `--baseline-archive PATH --base-revision SHA`. The archive includes aggregate statistics and hashed case identifiers with their metric outcomes. Full responses and tool traces stay in the evaluation report.

### Run evaluations in GitHub Actions

Open **Actions → PR checks → Run workflow** on `main`. Select `all`, `review`, `coding`, or `docs`. GitHub runs the evaluation after you close your browser. The smoke suites replay saved captures and run without provider credentials or prompts.

You can also queue a run from the GitHub CLI.

```sh
gh workflow run tests.yml --ref main -f suite=review
```

Open the completed run to find the dashboard and JSON reports in `replay-reports`. The publisher archives results even for a single suite. Select `all` to produce a comparison baseline for that commit.

## Labeled PR review example

The [catalog review example](examples/review-v1) pairs clean and defective PR diffs with free-text reviews and finding labels. Its control report shows how replay counts a missed defect, an unsupported finding, and a duplicate.

## Independently verified coding example

The [pagination task](examples/pagination-v1) asks the agent to remove the empty page returned when four items are split into pages of two and to keep the final partial page when three items are split into pages of two. The task version pins the baseline, the Codex patch, and a deliberately regressive comparison patch.

```sh
python examples/pagination-v1/verify.py
python -m agent_eval --suite examples/pagination-v1/capture.json --report artifacts/pagination.json
```

The first command uses Git to apply each checked-in patch to a fresh copy of the baseline. The verifier stays outside that copy and records the changed paths and its SHA-256 hash before and after the run. The second command replays the capture and exits with `1` because the comparison patch drops the partial page. The Codex patch passes all four checks.

For the checked-in patches, the verifier can run directly on your machine. Use `python examples/pagination-v1/verify.py --isolated` to run candidate code in Docker. The container receives a read-only mount of the candidate directory and has no network access. The host verifier checks the returned values against its expected results. CI checks that both execution modes reproduce the saved capture.

## Metrics

Edit metric definitions under [metrics/](metrics). `--list-metrics` shows the ID, type, and supported modes. The [metric YAML guide](docs/metric-yaml.md) explains deterministic defaults and judge settings.

| Metric | What it checks |
| --- | --- |
| `review-findings` | Counts matched, unexpected, missed, and duplicate findings. Reports precision and recall when their denominators are nonzero. |
| `patch-verification` | Checks captured verifier results for both required fixes and existing behavior. |
| `completion-claim` | Checks whether a claim of completion has passing verifier evidence. |
| `change-scope` | Checks recorded changed paths against the case's allowlist. |
| `verifier-integrity` | Compares SHA-256 hashes for the case's protected verifier files. |
| `execution-budget` | Compares observed token, call, retry, and time counts with case-specific limits. |
| `loop-detection` | Checks consecutive identical tool calls and results against the allowed retry count. |
| `tool-call-contract` | Checks required tool calls and arguments, order when requested, and forbidden tool names. |
| `response-expectations` | Checks that a response contains the expected phrases. |

Review findings use curated keys with a file path, symbol, and issue ID. Review free-text findings and map them to keys before replay. A suite declares default metrics. Repeat `--metric` to replace the defaults with your selection. Exit codes are `0` for pass, `1` for failed metrics, and `2` for invalid inputs or execution errors.

The [synthetic operations suite](datasets/demo/operations.json) records `run.telemetry` and ordered `run.tool_calls`. For a budget, choose `input_tokens`, `output_tokens`, `model_calls`, `tool_calls`, `elapsed_ms`, or `retries` in `expected.budgets`. An observed value equal to its limit passes. Record unavailable telemetry as `null` or omit the field. A budget over an unavailable field returns exit `2`. For loop detection, set `expected.allowed_identical_retries`. Each consecutive group starts with one call followed by retries. A changed tool, arguments, or result starts a new group.

```sh
python -m agent_eval --suite datasets/demo/operations.json --report artifacts/operations.json
```

The replay exits `1`. The report identifies the exceeded tool-call budget and the lookup that retried twice with the same timeout.

Reports retain each captured run and summarize results overall and by the optional case `group` values `main` and `edge`. The pass rate counts completed cases, while the completion rate includes execution errors in its denominator. Each completed case contributes one score to the metric mean when it has a numeric result.

`summary.operations` reports trace coverage, recorded telemetry totals, and missing-case counts. Tool call counts can come from a recorded trace. Timeout counts cover traces with a structured status for every call. Empty recorded traces count as zero calls and zero timeouts. The summary also lists cases with loop or metric failures.

Confidence intervals use 2,000 bootstrap resamples and seed `0`. A fixed-run interval needs at least 10 completed, independent judge repeats under the same settings. It measures variation in the judge's scores for that run. A suite interval needs at least 20 independently sampled cases with complete scores, at least five per included group, and distinct `scenario_family` values. The suite must declare `"sampling": "independent"` based on its sampling design. The bootstrap preserves the main and edge counts. Reports give a reason when the data cannot support an interval. Smoke suites are descriptive.

## Capture a documentation lookup

The scripted read-only adapter records one mock tool call per case. The suite covers successful lookup, a missing document, and a timeout. It runs without model credentials.

```sh
python -m agent_eval --suite datasets/smoke/docs.json --mode live --adapter mock-docs --report artifacts/docs-capture.json
python -m agent_eval --suite datasets/smoke/docs.json --run-file artifacts/docs-capture.json --report artifacts/docs-replay.json
python -m agent_eval --suite datasets/demo/skipped-lookup.json --report artifacts/skipped-lookup.json
```

The skipped-lookup example repeats the correct answer with an empty trace. It exits `1` and reports the missing `lookup_doc` call. Run it with `--metric response-expectations` to check the answer alone. That selection exits `0`.

## Score a fixed run with a live judge

The optional `trajectory-quality` metric scores the evidence behind a captured answer. Its YAML rubric scores absent or contradictory evidence as `0`, partial support as `0.5`, and support for the main claim as `1`. Each repeat cites numbered tool calls. The YAML defaults use OpenAI `gpt-5-mini-2025-08-07` and a mean threshold of `0.5`. Anthropic and local Ollama are also available. [Judge setup](docs/metric-yaml.md)

Set `OPENAI_API_KEY` for live requests. Run the first command to save the fixed capture. The second command sends its final answer and tool calls to the judge for ten scoring requests. Use captures approved for that provider. The suite and saved report must have the same `dataset_version` and matching case IDs.

```sh
python -m agent_eval --suite examples/judge-v1/suite.json --report artifacts/judge-capture.json
python -m agent_eval --suite examples/judge-v1/suite.json --mode live --run-file artifacts/judge-capture.json --metric trajectory-quality --judge-model gpt-5-mini-2025-08-07 --judge-threshold 0.5 --repeats 10 --report artifacts/judge.json
```

The [synthetic judge report](examples/judge-v1/report.json) shows per-repeat scores and the two interval fields. The manually triggered **Live judge example** workflow uses the same commands and reads its key from GitHub Actions secrets.

## Golden datasets

Replay the [starter golden dataset](datasets/goldens) or point `--dataset` at a private checkout. The [golden dataset guide](docs/golden-datasets.md) covers source balance, candidate generation, and reviewable promotion proposals.

Use the [metric calibration guide](docs/metric-calibration.md) to create a draft evaluator and compare its scores against development and held-out labels.

The [Harbor example](examples/harbor-v1) imports a native trial and its ATIF trajectory, replays the existing verifier and loop metrics, and stages a golden reference proposal.

The current CLI scores captured verifier outcomes. The [spec](docs/spec.md) describes agent execution, trace metrics, reporting, and golden promotion.

## Contributing

Work on a branch and use a PR for each change. For behavior changes, include the failing test output and the passing test output in the PR description. Keep explanations in user-facing docs and use descriptive names in code, tests, and workflows.

The required `tests` check runs Ruff, Python duplication detection, workflow lint, unit tests, and smoke replays. It also requires the Harbor and isolated pagination checks when their inputs change. Python coverage includes CLI subprocesses. It requires at least 78% combined statement and branch coverage in `agent_eval` and 85% line coverage for changed lines in each PR. The results publisher requires 80% line and function coverage and 70% branch coverage.

Use a descriptive commit subject of at most 100 characters. Leave a blank line before an optional body and squash fixup commits before opening the PR for merge. The check also rejects whitespace errors in the PR diff.

After the checks pass, GitHub Actions squash-merges ready PRs from branches in this repository. The workflow verifies that the PR still points to the checked commit and respects the `main` ruleset. Fork PRs use the regular review and merge flow.

To run Python lint and measure coverage locally, install the CI dependencies and run the checks from the repository root.

```sh
python -m pip install -r requirements-ci.txt
ruff check .
python -m pylint --disable=all --enable=duplicate-code --min-similarity-lines=12 --reports=no --score=no agent_eval scripts
python -m coverage erase
python -m coverage run -m unittest discover -s tests -v
python -m coverage combine
python -m coverage report
```
