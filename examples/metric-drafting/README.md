# Work through two metric proposals

These synthetic examples show how the drafting interview changes a rule or rubric. Their definitions live in this example's [metrics directory](metrics/).

## Require the exact catalog lookup

**Starting request** ?Check that the agent looks up the item.?

| Question | Answer and resulting rule |
| --- | --- |
| Where can we observe the lookup? | Use the captured `tool_calls` and check for `lookup` with the requested SKU in `arguments.id`. |
| What should happen if the lookup times out? | A timeout still proves an attempt. The rule checks the call and its arguments. |
| Is an empty trace the same as a missing field? | A recorded empty trace fails the rule. An absent trace is an error because the attempt could not be observed. |

The captured tool name and SKU decide this rule directly, so the proposal reuses the deterministic evaluator `tool-call-contract`. The [draft definition](metrics/requested-catalog-lookup.yaml) passes the exact lookup and the timeout case, fails the wrong SKU, and reports an error for the absent trace.

```sh
python -m agent_eval --suite examples/metric-drafting/lookup-attempt.json --metrics-dir examples/metric-drafting/metrics --no-history
```

The example exits with code `2` because the suite intentionally includes missing evidence.

## Judge whether the catalog supports the answer

**Starting request** ?Check that the agent used catalog evidence.?

| Question | Answer and resulting rubric |
| --- | --- |
| What decision will this result inform? | Whether a reviewer can trust the final availability claim. A lookup alone leaves that question open. |
| How should the judge score partial support? | Give `0.5` if the main claim is supported but the answer adds an unsupported quantity or date. Give `1` for full support and `0` for a contradiction or an unsupported claim in a complete trace. |
| What should count as missing evidence? | An absent trace is an execution error. For a complete trace, the judge cites the supporting call numbers or says there are none. |
| Which examples should stay held out? | Tune on warehouse lookups. Hold out back-order and multi-record pickup cases as distinct scenario families. |

A lookup attempt is directly observable. The support for a free-text claim can depend on what separate catalog and pickup records mean together. A rule that requires one result to state every detail would fail a case where two records jointly support the answer. If both the answer and the source expose the same structured fields, compare those fields directly. This [judge rubric](metrics/catalog-evidence-judge.yaml) is for the remaining claim interpretation.

The [captured draft cases](catalog-evidence-cases.json) include a result that contradicts a pickup claim, an invented shipping date that earns partial credit, and two observations that jointly support a claim. The absent trace stays outside scored calibration.

Verify the definitions and run the synthetic calibration offline.

```sh
python -m agent_eval --list-metrics --metrics-dir examples/metric-drafting/metrics
python -m agent_eval calibrate-metric --labels examples/metric-drafting/catalog-evidence-scores.json
```

The synthetic scores select a threshold of `1` on development examples and flag one false failure on held-out cases. These results demonstrate the calibration workflow. A reviewer should collect human labels and actual judge scores before promoting the draft.

## Score both requirements separately

For "Look up the requested SKU and make sure the answer is supported," use both definitions on the same capture. The call contract checks for the exact lookup. The judge assesses whether the catalog results support the final claim.

| Capture | Lookup attempt | Support for the answer |
| --- | --- | --- |
| `supported-availability` | Pass. The call used the requested SKU. | Pass. The result supports the place and time in the answer. |
| `contradicted-warehouse` | Pass. The call used the requested SKU. | Fail. The result says the requested item is unavailable for the claimed pickup. |
| `missing-observations` | Error. The tool trace is absent. | Error. The evidence required by the rubric is absent. |

The table shows the expected verdicts. To score both with a configured provider, select `requested-catalog-lookup` and `catalog-evidence-judge` on `catalog-evidence-cases.json`. See [how to run mixed metrics](../../docs/metric-yaml.md#identify-the-agent-and-judge).
