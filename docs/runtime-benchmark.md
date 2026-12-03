# Runtime benchmark

Keep Python for the evaluation harness. The largest replay exercised here took about 1.2 seconds from the CLI, including a 25 MB JSON report write. If larger offline suites become routine, optimize tool-call argument encoding first. For live runs, measure provider latency and consider bounded concurrency within provider limits.

## Reproduce the run

Install the repository requirements and run these commands from the repository root.

```sh
python -m pip install -r requirements.txt
python -m scripts.benchmark_replay --repeats 7
```

The benchmark disables SQLite history writes. The benchmark prints JSON with the machine and interpreter, commands, median wall times, process memory peaks, and a cumulative CPU profile. It generates input and report files in a temporary directory.

- The three smoke suites use their checked-in metric selections and write a fresh JSON report on every run.
- The large synthetic suite repeats the three documentation cases with unique case and run IDs. It has 2,000 cases, 50 tool calls per case, and about 11.9 MB of input. It runs `tool-call-contract` and `response-expectations`. Repeating cases gives a fixed workload with limited argument diversity.
- The CLI column starts a new Python process each time. The in-process column starts timing after the harness imports and includes parsing, scoring, report generation, and writing. The memory column records one separate invocation's peak resident process memory, measured as peak working set on Windows. A bare Python process took a median of 30.89 ms to start.

## Results

Measured on Windows 10 build 19045 with CPython 3.14.2 on Intel64 family 6 model 165 stepping 5. The baseline harness revision was `a0319b7e8830d24e4de10c4e87217e4483d8afb5`. Wall times are medians of seven runs.

| Offline suite | CLI wall time | In-process wall time | Peak process memory |
| --- | ---: | ---: | ---: |
| Review smoke | 272.58 ms | 8.62 ms | 31.31 MiB |
| Coding smoke | 275.92 ms | 9.46 ms | 30.97 MiB |
| Docs smoke | 291.42 ms | 10.38 ms | 31.57 MiB |
| Large synthetic suite | 1,191.82 ms | 885.42 ms | 184.73 MiB |

In the profiled large replay, `tool_call_contract.evaluate` accounted for 0.96 s of 1.80 s cumulative runtime, including 0.87 s in `signature`. The profiler adds overhead, so use those times to rank bottlenecks.

A follow-up experiment reused `json.JSONEncoder(sort_keys=True, allow_nan=False).encode` in `signature`. It replaced the equivalent per-call `json.dumps` invocation and alternated the baseline and candidate seven times on the same suite. In-process median time fell from 898.46 ms to 795.64 ms, an 11% reduction. Both produced byte-identical reports. Treat this as a targeted opportunity if the workload grows. The benchmark leaves the production encoder as it is.

## Simulated live judging

The harness made ten Ollama-compatible HTTP requests to a loopback stub. The stub delayed each response by 50 ms. Median wall time was 559.51 ms, with a median of 544.84 ms inside the provider HTTP calls. These timings describe the simulated setup. Real model, service, and network latency will vary.
