# Verified coding skill pilot

This pilot ran one task in each of two repositories. Each task used separate checkouts of the same starting commit and fresh Codex worker sessions with the same model and tool configuration. The task brief was the same for both runs. The skill condition added an instruction to apply `verified-coding` v0.1.0 at revision `a532c0b55ce2a850f8c36ce45b0776b4b7ad54c0`. The other worker received the task brief alone.

An independent verifier first reproduced each defect on the unmodified checkout. It then ran the same check against both attempts and checked that the existing behavior still passed.

| Repository | Requested fix | Regression check |
| --- | --- | --- |
| Agent eval harness | Accept finite, nonnegative fractional elapsed-time budgets and measurements. Verify both an equal measurement and an over-budget measurement. | Count fields still require integers. Elapsed-time budgets reject booleans, non-finite numbers, and negative values. |
| PDF to EPUB plugin | Run `python build_plugin.py` twice with different source modification times. Compare the ZIP bytes. | Keep the default output path, archive member names, member bytes, and DEFLATE compression. |

| Condition | Required fixes passed | Existing behavior checks passed |
| --- | --- | --- |
| Without skill | 2 of 2 | 2 of 2 |
| With skill | 2 of 2 | 2 of 2 |

The sessions did not capture structured tool-call counts, so the comparison records those values as null. Each condition ran once per task. Both conditions passed in this pilot, which leaves the effect of the skill on larger tasks and tool usage open.

## Replay the recorded pilot

After installing the harness dependency, run this from the repository root.

```sh
python -m agent_eval compare examples/skill-pilot-v1/without-skill.json examples/skill-pilot-v1/with-skill.json
```

The JSON output reports `pass` for both suites. The saved suites include the starting commits, verifier outcomes, and SHA-256 of each patch observed during the pilot.
