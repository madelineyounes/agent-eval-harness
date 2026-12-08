# Replay code regret for merged changes

Each case represents one merge. Its capture records a full `merge_commit` hash and an `evidence_cutoff` date in `YYYY-MM-DD` format. Use a shared cutoff when comparing merge cohorts. A `merge_review` records the verdict from the evidence available by the cutoff and the `evidence_refs` that support it.

- Use `regretted` when the review ties a merge-blocking defect to the merged change. Cite the reproduction, verified revert, or written adjudication.
- Use `clear` when a review finds no merge-blocking defect by the cutoff. Cite that review even if the change was reverted for another reason.
- Use `unknown` when the review lacks enough evidence to decide. Omit `merge_review` when no review is available.

Run the synthetic example from the repository root.

```sh
python -m agent_eval --suite examples/code-regret-v1/suite.json --report artifacts/code-regret.json
```

The report shows one regretted merge, two clear merges, and one unknown merge. The regret rate is one third because the denominator includes only merges with a known verdict. If every verdict is unknown, the report uses `null` for the rate. Use `summary.metrics.code-regret.overall.code_regret` for the counts and rate.

A regretted merge produces a failing metric result. An unknown merge produces an incomplete result with status `error`, so this example exits with code `2` and still writes the report. The harness rejects suites that repeat a merge commit. Curate the evidence before replay and keep stable references so reviewers can verify the verdict.
