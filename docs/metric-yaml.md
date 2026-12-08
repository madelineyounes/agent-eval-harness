# Edit metric definitions

Put one `.yaml` or `.yml` file per metric in `metrics/`. Choose the files to load with `--metrics-dir PATH`. A custom directory supplies the entire registry for that run. A suite or `--metric` selects definitions by ID. The report records each metric's type and version.

```sh
python -m agent_eval --list-metrics
```

## Deterministic metrics

Use `type: deterministic` and select a built-in evaluator by name. The evaluator checks recorded evidence. Use `expected` for shared rules and limits. Case expectations override these defaults one top-level field at a time. For example, a case that defines `budgets` replaces the full default budgets mapping.

```yaml
id: short-tool-run
type: deterministic
version: "1"
evaluator: execution-budget
expected:
  budgets:
    tool_calls: 4
```

Copy an existing definition to use a different ID or defaults. Change the version when a rule or threshold changes so saved reports identify the metric that scored them.

## Run an LLM judge

Use `type: llm-judge` with `provider`, `model`, `threshold`, `rubric_version`, and a multiline `rubric`. Judges run in `--mode live`. `--judge-provider`, `--judge-model`, and `--judge-threshold` override the YAML defaults for a run. Supply a model name when changing providers. Set optional `temperature` in the YAML definition or override it with `--judge-temperature` for the selected judges.

**Choose a judge from a different model family than the agent.** This reduces the chance that both models share the same blind spots. Record both model IDs and check the judge's scores against human-labeled traces before relying on them.

| Provider | Setup |
| --- | --- |
| `openai` | Set `OPENAI_API_KEY` and use a model that supports structured Responses API output. |
| `anthropic` | Set `ANTHROPIC_API_KEY` and use a Claude model that supports JSON structured outputs. |
| `ollama` | Start Ollama and pull a model that supports structured output. The default endpoint is `http://127.0.0.1:11434`. Set `OLLAMA_BASE_URL` to use another server. |

```sh
python -m agent_eval --suite examples/judge-v1/suite.json --mode live --metric trajectory-quality --judge-provider ollama --judge-model qwen3.5:9b --repeats 2 --report artifacts/ollama-judge.json
python -m agent_eval --suite examples/judge-v1/suite.json --mode live --metric trajectory-quality --judge-provider anthropic --judge-model claude-sonnet-4-6 --repeats 2 --report artifacts/claude-judge.json
```

### Run the BAML judge

From the repository root, install the optional BAML runtime and generate the Python client. Regenerate the client after editing `baml_src/`.

```bash
python -m pip install -r requirements-baml.txt
baml-cli generate
```

Start Ollama and use a model you have pulled. The BAML judge uses Ollama's OpenAI-compatible endpoint. Run this in Bash to score the bundled trace and write a timestamped report.

```bash
report="artifacts/baml-judge-$(date +%Y%m%d-%H%M%S).json"
BAML_LOG=off python -m agent_eval --suite examples/judge-v1/suite.json \
  --mode live --metric trajectory-quality --judge-backend baml \
  --judge-provider ollama --judge-model qwen3.5:9b --repeats 2 --report "$report"
```

Use the provider settings above for OpenAI or Anthropic. By default the harness uses its native judge. Use a separate report for each backend when comparing scores on the same captures.

BAML results record `judge_backend: baml-v1`. Each repeat includes its judge trace ID, duration, model call count, and token usage when the runtime reports them. The original agent trace is available in `cases[].run.tool_calls`.

The `trajectory-decisions` definition grades tool choice, recovery, and stopping. It is available for manual evaluation and rubric calibration. [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs) · [Anthropic structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) · [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

## Identify the agent and judge

The evaluator reads the assessed model from the captured run's `agent_model` field. Capture adapters should record the model identifier here and keep the agent runner name and version in their own fields. Harbor imports its default model from `agent.model_name` in the ATIF capture. [ATIF specification](https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md).

Mix deterministic and judged metrics by selecting both. The example captures a synthetic agent model. Replace `JUDGE_MODEL` with a model available from your configured provider.

```sh
python -m agent_eval --suite examples/judge-v1/suite.json --mode live \
  --metric loop-detection --metric trajectory-quality \
  --judge-provider ollama --judge-model JUDGE_MODEL --report artifacts/mixed.json
python -m agent_eval dashboard artifacts/mixed.json
```

The report records each metric's type and effective judge settings in `metric_metadata`. The dashboard shows the assessed model in suite evidence and the judge beside the corresponding metric. Captures without model metadata show **Model unavailable**.

## Set sampling temperature

Choose agent and judge settings independently. Use the docs suite to try a model-backed agent with an Ollama model you have pulled. The adapter performs the fixture's recorded document lookup and asks the agent model to answer from that result.

```sh
python -m agent_eval --suite datasets/smoke/docs.json --mode live --adapter ollama-docs \
  --agent-model AGENT_MODEL --agent-temperature 0.4 \
  --metric trajectory-quality --judge-provider ollama --judge-model JUDGE_MODEL \
  --judge-temperature 0.1 --report artifacts/docs-sampling.json
```

You can put `agent.model` and `agent.temperature` in the suite for `ollama-docs`. The corresponding CLI flags override them. The `mock-docs` adapter returns scripted answers. To change the temperature of a captured agent, collect a new run with a model-backed adapter.

Omit temperature in both places to let the provider choose. An explicit zero is sent as zero. OpenAI accepts values from 0 to 2 on supported models and Anthropic accepts values from 0 to 1 on supported models. Ollama receives a nonnegative number in its chat options. A model may reject a setting the provider accepts for other models. Pomona reports the rejection as an error. [OpenAI Responses API](https://developers.openai.com/api/reference/python/resources/responses/methods/create) | [Anthropic parameter support](https://platform.claude.com/docs/en/docs/about-claude/model-deprecations) | [Ollama chat options](https://docs.ollama.com/api/chat)

History and JSON reports keep the agent's setting in `run.agent_temperature` and the judge's setting under `metric_metadata`. Each records a requested value and an effective value when the provider reports it. An effective value of `null` means the provider's resolved setting is unknown at that level. Check the individual judge repeats if values differ. History compatibility accounts for requested and reported temperatures when they are available. [Harbor capture](../examples/harbor-v1/)

## Document a catalog entry

Add a `documentation` mapping to a metric definition to explain it in the dashboard catalog. Use `name`, `description`, `evidence`, `pass`, `fail`, and `missing_evidence`. For a judge metric, add a plain-language `rubric_summary` alongside the existing scoring rubric. See the complete [built-in definitions](../metrics/).

An evaluation saves the documentation with the selected metric's version and settings. Editing documentation leaves scoring and historical comparison compatibility unchanged.
