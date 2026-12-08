# Evaluate a generator with an independent validator

The generator produces an answer, artifact, or patch. The validator collects evidence about whether the output meets the task requirements. Keep the validator, expected results, and scoring configuration outside the workspace the generator can change. A claim such as "all tests passed" belongs in the run record. The test results have to come from the validator. [Agent evals and trace grading](https://developers.openai.com/api/docs/guides/agent-evals)

## Define the evidence before generating candidates

1. Specify what success looks like and what must keep working. For a bug fix, confirm that one check fails on the baseline and must pass after the change. Confirm that an existing behavior passes on the baseline and must keep passing. Record the baseline revision, check names, expected outcomes, and permitted output paths. [SWE-bench Verified test criteria](https://openai.com/index/introducing-swe-bench-verified/)
2. Start with deterministic checks on structured evidence. Use schemas, test results, file comparisons, or tool events when they answer the question directly. Define how evidence can be incomplete. In Pomona's patch verification, a missing required check is an error. An explicit `not_run` is recorded evidence that the check did not run and fails the metric. The [Pomona drafting skill](../.agents/skills/pomona-draft-metric/SKILL.md) helps choose the evaluator before writing a draft.
3. Add a known pass, a known failure, and an incomplete capture. Add a tampering control when the generator could affect what gets scored. For quality that requires interpretation, write a rubric with anchored examples. Review the rubric with people and calibrate a separate judge against human labels. Hide agent identities from reviewers when feasible and reserve whole scenario families for held-out assessment. [Pomona's metric calibration guide](metric-calibration.md) ? [Evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices)

## Compare runs fairly

Keep the case inputs, prompt, tools and permissions, initial workspace, validator revision, and scoring criteria fixed when comparing agent models. Record agent and judge models separately, including versions and settings such as temperature when exposed. Save run IDs, dataset and prompt revisions, and the setting you intentionally changed. Freeze case definitions before collecting the comparison runs.

| Source of variation | What to repeat or vary |
| --- | --- |
| Agent attempts | Generate fresh outputs for the same case and configuration. Start from the same state each time and report attempts per case, average score, and pass rate. |
| Judge decisions | Use `--repeats` to judge the same captured output several times. These repeats estimate judge variability on that output. |
| Cases | Run different prompts or scenarios to measure coverage and generalization. Report how many distinct cases you ran separately from the number of attempts. |

Choose the aggregation and pass threshold before reading results. Keep errors and missing evidence visible alongside the pass rate. Treat attempts as nested within their cases when reporting uncertainty. Review candidate goldens against the original task and independent evidence, then keep the source run and reason for promotion. [Golden dataset guide](golden-datasets.md)

## Repeat an assessed agent

Choose the attempt count before running the evaluation. This command runs the scripted docs adapter three times per case and puts every capture in local history. Use `ollama-docs` with a model to sample model outputs. [Model and temperature settings](metric-yaml.md#set-sampling-temperature)

```sh
python -m agent_eval --suite datasets/smoke/docs.json --mode live --adapter mock-docs --agent-attempts 3 --report artifacts/attempts.json
python -m agent_eval --suite datasets/smoke/docs.json --run-file artifacts/attempts.json --agent-attempts 3 --report artifacts/attempts-replay.json
python -m agent_eval dashboard artifacts/attempts-replay.json
```

An input suite can also put ordered captured runs in a case's `attempts` array. Each run needs a distinct ID. Use `null` for an empty slot. Replay takes the first requested captures and counts unfilled slots as missing. A case with only one `run` supplies one capture. Keep the same starting state and settings across captures. Pomona rejects differing recorded prompts, task versions, models, agent versions, or temperatures within a case.

For a deterministic metric, a pass scores 1 and a failure scores 0. The mean must meet `--attempt-pass-threshold`, which defaults to 0.5. A judged metric averages the score of each attempt and uses the judge threshold on that same scale. You can also set `--repeats` to obtain several judge scores per attempt.

The report retains every capture ID, verdict, and judge repeat. It shows the mean and sample standard deviation of completed attempts when available. If any required attempt is missing or could not be scored, the case metric reports an error and keeps the partial statistics. The suite summary counts the case once. An ordinary single-attempt run keeps its usual verdict and report shape.

## Run the pagination reference

From the repository root, install the dependencies and build a suite from the recorded agent patch and the regression control. The reference applies each patch in a fresh temporary workspace and runs the same verifier against the baseline and both patches.

```sh
python -m pip install -r requirements.txt
python examples/pagination-v1/reference.py --output artifacts/generator-validator-suite.json
python -m agent_eval --suite artifacts/generator-validator-suite.json --report artifacts/generator-validator.json --no-history
```

The default command runs the repository's two known patches locally. To exercise the existing Docker sandbox, run the capture command with `--isolated` and have `python:3.12-slim` available locally. The container mounts only the candidate directory as read-only and has no network access. The recorded generation attempt and its review are described in the [coding workflow demo](coding-workflow-demo.md).

The evaluator writes `artifacts/generator-validator.json` and exits with code 2 because the suite deliberately includes an evidence error.

| Case | Expected result |
| --- | --- |
| `codex-pagination-fix` | The fix and regression checks pass. Scope and verifier hashes agree with the expectations. |
| `pagination-regression-control` | The fix check passes, but the partial-page check fails. The completion claim fails too. |
| `pagination-missing-evidence` | The reference removes a required check result from a copy of the valid capture. Patch verification and the completion claim report an error. |
| `pagination-tampered-evidence` | The reference alters a protected verifier hash in a copy of the valid capture. Verifier integrity fails even though the recorded behavior checks pass. |

Each report case retains the validator identifier, execution mode, baseline outcomes, candidate evidence, and verifier hashes. To reuse the pattern, swap in your own task and validator, set the expected outcomes and allowed paths before generating candidates, and emit the same structured evidence. Run the baseline before accepting any candidate results. Reuse `patch-verification`, `completion-claim`, `change-scope`, and `verifier-integrity` where they fit. Add rubric and calibration review for any qualitative part of the task.
