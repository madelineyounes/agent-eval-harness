# Follow a live Pomona run and review an attempt

This example follows three independent attempts per case with the scripted docs runner. It uses a local SQLite database and can run offline. Run the commands from the repository root after installing the requirements.

```sh
python -m agent_eval --suite datasets/smoke/docs.json --mode live --adapter mock-docs --agent-attempts 3 --events --history-db artifacts/live-review.sqlite3
```

Use `--adapter ollama-docs --agent-model MODEL` in place of `--adapter mock-docs` to run the same fixture with an installed Ollama model. [Model and sampling settings](../../docs/metric-yaml.md#set-sampling-temperature)

## Read the live events

With `--events`, stdout contains one flushed JSON object per line. Diagnostics appear on stderr. Each event has `schema_version: 1`, an `event` name, and the same `evaluation_id` as the saved SQLite report. Attempt events carry a case ID, run ID, and one-based position.

| Event | What to display |
| --- | --- |
| `evaluation.started` | The evaluation is running and names its adapter. |
| `attempt.started` | The identified attempt is running. |
| `attempt.tool` | A completed tool call and its result, available before the answer. |
| `attempt.captured` | The completed or errored capture, including its response, tools, and available model settings. |
| `attempt.scored` | The attempt verdict and the metrics' available evidence. |
| `evaluation.finished` | The final verdict and whether history or a JSON file was saved. |

A failed check can finish with a completed state. An execution or scoring error is reported separately. Captures appear as the runner returns them, then Pomona scores them. If a process stops before sending the final event, treat its stream as incomplete. The stream includes local evidence and may contain private data.

## Stage the reviewed attempt

Find `lookup-success` in the events. Choose one passing `attempt.scored` and inspect its matching `attempt.captured` before copying the run ID. The evaluation ID identifies the SQLite entry and the run ID identifies the selected output within it. This example stages a case in the development split.

```sh
python -m agent_eval promote --dataset examples/live-review-v1/dataset --history-db artifacts/live-review.sqlite3 --history-run EVALUATION_ID --run-id RUN_ID --reason "Verified the return policy against the lookup" --include-reviewed-capture --output artifacts/live-review-proposals
```

Use `--include-reviewed-capture` after reviewing the full capture for the intended dataset. Without it, the proposal records an evidence reference and leaves any existing case capture intact. To attach an approved excerpt, use `--excerpt-file PATH`. The proposal keeps the expected evidence, target split, evaluation and attempt IDs, and a digest of the selected capture. Repeating the same request returns the same proposal path. An incomplete or failing attempt cannot be promoted.

After review, copy the proposed case over the corresponding case file in a private copy of the example dataset and update that copy's manifest version. Replay the approved dataset with `python -m agent_eval --dataset PATH --split development`. Use `python -m agent_eval history export EVALUATION_ID --history-db artifacts/live-review.sqlite3` to retrieve the original evaluation.
