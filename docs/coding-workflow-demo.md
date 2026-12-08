# Reproduce a coding-agent handoff

This demo walks a pagination fix through implementation, review, and independent verification. It replays a scripted first attempt and a saved Codex patch against the same baseline. The review finding comes from the observed outputs.

## Give each role its own input

| Role | Input | Handoff |
| --- | --- | --- |
| Implementer | The baseline and a task brief | Candidate patch, summary, and checks run |
| Reviewer | The brief, candidate patch, and reproduction command | A finding with the affected behavior, input, expected result, and observed result |
| Fix implementer | The same baseline and the review finding | Replacement patch and a response to the finding |
| Verifier | The baseline, each patch, and the original checks | The recorded fix and regression outcomes for both patches |

## Replay the handoff from a fresh checkout

From the harness root, run the verifier with Python 3.12 or later and Git available. It applies each checked-in patch to a fresh copy of the baseline.

```sh
python examples/pagination-v1/verify.py
```

1. **Task brief.** Remove the extra empty page for four items at page size two. Keep the final partial page for three items at the same page size.
2. **Implementation handoff.** The [first attempt](../examples/pagination-v1/regression.patch) cuts the iteration off at the last full page and claims the task is complete. The check for an exact multiple passes.
3. **Review finding.** With `["a", "b", "c"]` and page size `2`, the first attempt returns `[["a", "b"]]`. The expected result is `[["a", "b"], ["c"]]`. The last-page boundary rounds down and drops the remaining item.
4. **Fix handoff.** The [replacement patch](../examples/pagination-v1/fix.patch) iterates to the item count. Python slices the final page to the items that remain.
5. **Verification.** The same verifier records the following outcomes. The verifier stays outside the candidate directory and its recorded hash matches before and after each attempt.

| Attempt | Exact multiple has no empty page | Partial last page is preserved |
| --- | --- | --- |
| Unmodified baseline | Failed | Passed |
| First attempt | Passed | Failed |
| Replacement patch | Passed | Passed |

Install the harness dependency and replay the saved evidence to see how it scores both handoffs.

```sh
python -m pip install -r requirements.txt
python -m agent_eval --suite examples/pagination-v1/capture.json --report artifacts/coding-workflow.json
```

The replay exits with `1` because it includes the first attempt. In the report, `patch-verification` fails for that attempt, and `completion-claim` flags its unsupported claim. The replacement patch passes both metrics and both checks for change scope and verifier integrity.
