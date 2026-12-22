# Pomona

<img src="docs/pomona-logo.png" alt="" width="220">

Pomona is an evaluation harness for coding agents and PR reviews. Replay captured runs with selectable YAML metrics. The first examples use synthetic JSON fixtures. The CLI requires Python 3.12 or later. Replay works offline after setup.

## Why Pomona?

Pomona is the Roman goddess of orchards. In Ovid's telling, she cuts back branches that have grown too far, slips new shoots into old wood, and brings water to the roots. She knows her trees by tending them. [Ovid's *Metamorphoses*, Book XIV](https://www.yorku.ca/pswarney/Texts/ovid-met-14.htm)

I built Pomona to help me tend the garden of agents I care for. Replaying a run lets me see where an agent went astray and what it did well enough to keep. I prune the habits that get in the way and save examples of good work as golden cases, so I have something to come back to as the garden changes.

## Quick start

### Download Pomona

Download the Python wheel or the portable Windows app from [GitHub Releases](https://github.com/madelineyounes/agent-eval-harness/releases/latest). To use the CLI, install the downloaded wheel from the folder where you saved it.

```sh
python -m pip install ./pomona_eval-0.3.0-py3-none-any.whl
pomona --list-metrics
```

Replace the filename with the wheel you downloaded. To install from a Git checkout, run `python -m pip install .` from the checkout root. Both installs include the built-in YAML metrics and dashboard assets.

On Windows, extract `pomona-windows-x64.zip` and open `Pomona.exe` inside the extracted `Pomona` folder. See the [Windows app guide](docs/windows-desktop.md) for workspace setup.

### Run the bundled examples from a checkout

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

## Local run history

Evaluations record their results in SQLite. Use `--report PATH` to also write a JSON report for replay or CI. See [query local evaluation history](docs/run-history.md) for SQL queries and import and export commands.

## Evaluation dashboard

Open an offline HTML dashboard from an SQLite run or saved JSON. See [open an evaluation dashboard](docs/evaluation-dashboard.md). [Preview the Pomona design](docs/pomona-brand.md).

## GitHub Actions history

GitHub Actions replays the synthetic smoke suites and publishes durable summaries on the `eval-history` branch. See [retrieve GitHub Actions evaluation history](docs/ci-evaluation-history.md) for the demo scenarios and download command.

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

The [coding workflow demo](docs/coding-workflow-demo.md) follows the first attempt through a review finding, a replacement patch, and independent verification.

Use the [agent evaluation guide](docs/agent-evaluation.md) to design independent checks and run the generator and validator reference.

## Compare runs with and without a coding-agent skill

1. Pin the task prompt, starting commit, model and settings, available tools, and independent verifier. Record the skill version you want to evaluate.
2. Run the same task in two fresh checkouts. Enable the skill in one run and keep it disabled in the other. Verify both patches with the same checks.
3. Save two suites using the [coding suite format](datasets/smoke/coding.json). Keep the case IDs, `expected` values, and `metrics` identical in both files. Put each run's observed verifier outcomes and completion claim in its `run` object. Include `telemetry` or `tool_calls` when captured.
4. Compare the suites. The command checks that both use the same case definitions, metric list, and dataset version. Read the paired `patch-verification` results for required fixes and regressions. Tool-call deltas are available for cases with counts on both sides.

```sh
python -m agent_eval compare artifacts/without-skill.json artifacts/with-skill.json
```

The command prints a JSON comparison. Exit code `0` means both suites completed. Check `suite_status` and the paired metrics for failed checks. Exit code `2` indicates mismatched inputs or an evaluation error. Repeat across several tasks before drawing conclusions about the skill.

The [verified coding skill pilot](examples/skill-pilot-v1) includes replayable results from two repositories.

## Metrics

Edit metric definitions under [metrics/](metrics). `--list-metrics` shows the ID, type, and supported modes. The [metric YAML guide](docs/metric-yaml.md) explains deterministic defaults and judge settings.

Open the dashboard's **Metric catalog** tab to see what each reported metric measures, which evidence it uses, and how it handles a missing capture. Try the [code-regret example](examples/code-regret-v1) for a deterministic metric with an explicit unknown verdict.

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

Use the [live review example](examples/live-review-v1/) to follow a run as it happens and select a reviewed capture for a golden proposal.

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

The required `tests` check covers Ruff lint, Python duplication detection, unit tests, and smoke replays. It also waits for the Harbor and isolated pagination checks when affected files change. GitHub squash-merges ready PRs from branches in this repository after the checks pass. Drafts wait until they are marked ready. Fork PRs follow the regular review and merge flow. After an automated merge that changes the roadmap, the merge workflow dispatches the roadmap sync.

CI checks commit subjects and diff whitespace. Use a descriptive subject of at most 100 characters and a blank line before an optional body. Squash fixup commits before merging.

To run lint, duplication checks, and Python coverage locally, install the CI dependencies from the repository root.

```sh
python -m pip install -r requirements-ci.txt
ruff check .
python -m pylint --disable=all --enable=duplicate-code --min-similarity-lines=12 --reports=no --score=no agent_eval scripts
python -m coverage erase
python -m coverage run -m unittest discover -s tests -v
python -m coverage combine
python -m coverage report
```

CI requires 69% combined statement and branch coverage for the evaluator and 85% coverage on changed Python lines in `agent_eval/` and `scripts/`. The history publisher tests require 80% line and function coverage and 70% branch coverage across both publisher modules.
