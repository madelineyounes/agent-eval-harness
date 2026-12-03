---
name: pomona-draft-metric
description: Draft a new Pomona evaluation metric by asking targeted questions about observable behavior, evidence, scoring, and calibration. Use when someone has an evaluation idea to turn into a staged deterministic metric or LLM judge rubric.
---

# Draft a Pomona metric

Work from the Pomona checkout. Read [metric definitions](../../../docs/metric-yaml.md) for the YAML schema and [drafting and calibration](../../../docs/metric-calibration.md) when you need the command details.

## Ask what changes the scoring rule

Start with the user's goal and any captures they supplied. Ask the smallest set of questions needed to fill gaps. Use concrete examples to resolve words like "good," "used," or "finished."

- What observable behavior should the metric measure, and what decision will the result inform?
- Which capture field contains the evidence? Find one representative answer, tool call, tool result, or verifier outcome.
- What should clearly pass or fail? Which edge case distinguishes the intended rule from an easier proxy? How should the score handle an absent trace or incomplete evidence?
- Can the recorded fields decide the outcome directly? For a judge rubric, ask which evidence to cite and what separates adjacent scores.
- If calibration is in scope, ask who can label the cases and which scenario families should stay held out.

Summarize the proposed metric ID, evidence, scoring rule, and example verdicts before creating files. Resolve any open question that could change those verdicts.

## Stage and verify the proposal

1. Choose a stable kebab-case ID and check it against `python -m agent_eval --list-metrics`. Stage a proposal under `artifacts/metric-drafts/` or the user's requested staging directory. Include `proposal.md` with the goal, decisions, evidence fields, and calibration plan, plus a YAML definition and reviewable examples for pass, fail, edge, and missing evidence.
2. For a tool-based rule or rubric, use `python -m agent_eval draft-metric --id METRIC_ID --behavior "OBSERVABLE_BEHAVIOR" --tool RECORDED_TOOL --output artifacts/metric-drafts` to start. Adapt the applicable starter to the reviewed rule. Reuse a registered deterministic evaluator when it covers the rule. When it needs new code, stage evaluator tests with the proposal and describe the registration work needed for replay. For a rule with no tool input, use the YAML schema directly.
3. Load stage definitions with `--metrics-dir`. Replay deterministic examples and compare the case verdicts with the ones agreed in the interview. For a judge, write score anchors and citation requirements. Verify the definition offline and use `calibrate-metric --labels PATH` when labeled scores are available. Record label provenance, tune on development cases, and keep each held-out scenario family separate. Use synthetic evidence or recorded scores for a dry run.
4. Record what was verified and any judgment that still needs review. Keep proposals outside the default metric registry and smoke suites until approved.

See the [worked deterministic and judge proposals](../../../examples/metric-drafting/README.md) for how the questions changed the resulting rules.
