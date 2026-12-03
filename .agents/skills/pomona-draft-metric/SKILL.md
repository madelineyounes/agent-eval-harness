---
name: pomona-draft-metric
description: Draft a new Pomona evaluation metric by asking targeted questions about observable behavior, evidence, scoring, and calibration. Use when someone has an evaluation idea to turn into a staged deterministic metric or LLM judge rubric.
---

# Draft a Pomona metric

Work from the Pomona checkout. Read [metric definitions](../../../docs/metric-yaml.md) for the YAML schema and [drafting and calibration](../../../docs/metric-calibration.md) when you need the command details.

## Ask what changes the scoring rule

Start with the user's goal and any captures they supplied. Ask the smallest set of questions needed to fill gaps. Use concrete examples to resolve words like "good," "used," or "finished."

- What observable behavior should the metric measure, and what decision will the result inform?
- Which recorded fields contain the evidence? Find a representative structured output, tool call and arguments, tool result, verifier outcome, or telemetry event.
- What rule over those fields would decide pass or fail? Use clear pass and fail examples, an edge case, and a missing-evidence case to test the rule.

## Choose the evaluator

- **Deterministic.** Use a rule when the recorded evidence can decide the outcome reliably. Check `python -m agent_eval --list-metrics` and the [evaluator definitions](../../../metrics/) for an existing evaluator that covers the rule.
- **LLM judge.** Ask what judgment still requires interpretation after checking the structured evidence. Name a case a rule would misgrade, explain why the judgment needs a rubric, and ask which evidence the judge should cite and what separates adjacent scores. Treat absent required evidence as an error and ask who can label cases and which scenario families should stay held out.
- **Mixed.** Draft separate metrics when a request includes a checkable requirement and a judgment. Score the checkable part deterministically and apply the rubric only to the remaining judgment. Give each metric its own evidence and verdict.

Summarize the proposed metric IDs, evaluator choices, evidence, scoring rules, and example verdicts before creating files. Resolve any open question that could change those verdicts.

## Stage and verify the proposal

1. Choose a stable kebab-case ID and check it against `python -m agent_eval --list-metrics`. Stage a proposal under `artifacts/metric-drafts/` or the user's requested staging directory. Include `proposal.md` with the goal, evaluator choice and rationale, evidence fields, and calibration plan, plus a YAML definition and reviewable examples for pass, fail, edge, and missing evidence.
2. For a tool-based rule or rubric, use `python -m agent_eval draft-metric --id METRIC_ID --behavior "OBSERVABLE_BEHAVIOR" --tool RECORDED_TOOL --output artifacts/metric-drafts` to start. Adapt the starter for each chosen evaluator to the reviewed rule. When it needs new code, stage evaluator tests with the proposal and describe the registration work needed for replay. For a rule with no tool input, use the YAML schema directly.
3. Load stage definitions with `--metrics-dir`. Replay deterministic examples and compare the case verdicts with the ones agreed in the interview. For a judge, write score anchors and citation requirements. Verify the definition offline and use `calibrate-metric --labels PATH` when labeled scores are available. Record label provenance, tune on development cases, and keep each held-out scenario family separate. Use synthetic evidence or recorded scores for a dry run.
4. Record what was verified and any judgment that still needs review. Keep proposals outside the default metric registry and smoke suites until approved.

See the [worked deterministic and judge proposals](../../../examples/metric-drafting/README.md) for how the questions changed the resulting rules.
