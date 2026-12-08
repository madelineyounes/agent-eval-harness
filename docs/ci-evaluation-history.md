# Retrieve Pomona's GitHub Actions history

Open **Actions → PR checks → Run workflow** on `main` and choose a scenario. The workflow runs the same Python evaluator used for local replay.

| Scenario | Expected result |
| --- | --- |
| `pass` | All three synthetic smoke suites pass. |
| `fail` | The coding regression control fails. The review and docs reports are still produced. |
| `partial` | Review and coding pass. The history marks the docs suite as missing. |

Find the full JSON reports in the `replay-reports-ATTEMPT` artifact. The separate **Publish evaluation history** workflow writes a record to `runs/RUN_ID/ATTEMPT.json` on the `eval-history` branch. The record survives Actions artifact expiry. It includes the workflow, commit, attempt, available PR numbers, and synthetic suite and metric summaries. A rerun has its own attempt file.

Read a record through GitHub or download it with the GitHub CLI. Replace `RUN_ID` and `ATTEMPT` with the values from the Actions run.

```sh
gh api -H 'Accept: application/vnd.github.raw+json' \
  'repos/madelineyounes/agent-eval-harness/contents/runs/RUN_ID/ATTEMPT.json?ref=eval-history' \
  > evaluation-history.json
```

PR checks run with read-only repository access. A second read-only job checks out the publisher code from the default branch and extracts allowed fields from the reports. Only the final publishing job can write to the Git history branch. Full traces, responses, and raw case evidence stay in the evaluation report artifacts. Missing, invalid, or non-synthetic reports remain visible in the archive as missing or unavailable suites.

## Read results on a pull request

The publisher maintains one **Pomona evaluation results** comment per PR. It shows the suite outcomes, available baseline deltas, and links to the Actions run and report artifact. The publisher uses the same comparison rules as the dashboard. A rerun updates the comment, and results for an older attempt or superseded commit leave the newer result in place.

The comment job checks out the default-branch publisher and receives pull-request write access. The evaluator and report summarizer retain read-only access.
