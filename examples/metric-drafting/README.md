# Work through two metric proposals

These synthetic examples show how the drafting interview changes a rule or rubric. Their definitions live in this example's [metrics directory](metrics/).

## Require the exact catalog lookup

**Starting request** ?Check that the agent looks up the item.?

| Question | Answer and resulting rule |
| --- | --- |
| Where can we observe the lookup? | Use the captured `tool_calls` and check for `lookup` with the requested SKU in `arguments.id`. |
| What should happen if the lookup times out? | A timeout still proves an attempt. The rule checks the call and its arguments. |
| Is an empty trace the same as a missing field? | A recorded empty trace fails the rule. An absent trace is an error because the attempt could not be observed. |

Those answers narrowed the metric to one exact tool call, so it reuses `tool-call-contract`. The [draft definition](metrics/requested-catalog-lookup.yaml) passes the exact lookup and the timeout case, fails the wrong SKU, and reports an error for the absent trace.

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

Those answers produced a [judge rubric](metrics/catalog-evidence-judge.yaml) based on whether recorded results support the claim. In the [captured draft cases](catalog-evidence-cases.json), a wrong warehouse contradicts the claim, an invented shipping date receives partial credit, and two observations can jointly support a claim. The absent trace stays outside scored calibration.

Verify the definitions and run the synthetic calibration offline.

```sh
python -m agent_eval --list-metrics --metrics-dir examples/metric-drafting/metrics
python -m agent_eval calibrate-metric --labels examples/metric-drafting/catalog-evidence-scores.json
```

The synthetic scores select a threshold of `1` on development examples and flag one false failure on held-out cases. These results demonstrate the calibration workflow. A reviewer should collect human labels and actual judge scores before promoting the draft.
