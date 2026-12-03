import argparse
import cProfile
import io
import json
import os
import platform
import pstats
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from threading import Thread
from time import perf_counter, sleep
from unittest.mock import patch

from agent_eval import cli, judge_providers


SMOKE = Path("datasets/smoke")
LARGE_CASES = 2000
CALLS_PER_CASE = 50
JUDGE_REPEATS = 10
STUB_DELAY = 0.05


def peak_memory_mib():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class MemoryCounters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("page_faults", wintypes.DWORD),
                        ("peak_working_set", ctypes.c_size_t), ("other_counters", ctypes.c_size_t * 7)]

        counters = MemoryCounters(size=ctypes.sizeof(MemoryCounters))
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            wintypes.HANDLE(-1), ctypes.byref(counters), counters.size
        ):
            raise ctypes.WinError()
        peak_bytes = counters.peak_working_set
    else:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak_bytes = peak if sys.platform == "darwin" else peak * 1024
    return round(peak_bytes / (1024 * 1024), 2)


def measure(action, repeats):
    elapsed = []
    for _ in range(repeats):
        start = perf_counter()
        action()
        elapsed.append((perf_counter() - start) * 1000)
    return round(median(elapsed), 2)


def check_exit(exit_code):
    if exit_code != 0:
        raise RuntimeError(f"Replay returned exit code {exit_code}")


def run_cli(args):
    with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stdout(sink):
        check_exit(cli.main(["--no-history", *args]))


def process(command):
    return subprocess.run([sys.executable, *command], stdout=subprocess.PIPE, text=True, check=True).stdout


def peak_for(args):
    command = [
        "-c",
        "from scripts.benchmark_replay import peak_memory_mib, run_cli;"
        "import sys; run_cli(sys.argv[1:]); print(peak_memory_mib())",
        *args,
    ]
    return float(process(command))


def make_large_suite(path):
    suite = json.loads((SMOKE / "docs.json").read_text(encoding="utf-8"))
    source_cases = suite["cases"]
    suite["cases"] = []
    for index in range(LARGE_CASES):
        case = deepcopy(source_cases[index % len(source_cases)])
        case["id"] += f"-{index}"
        case["run"]["id"] += f"-{index}"
        case["run"]["tool_calls"] *= CALLS_PER_CASE
        suite["cases"].append(case)
    path.write_text(json.dumps(suite), encoding="utf-8")
    return suite["metrics"]


class JudgeStub(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        sleep(STUB_DELAY)
        content = json.dumps({
            "done": True,
            "message": {"content": json.dumps({"score": 1, "reason": "Simulated score"})},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format, *args):
        pass


def measure_live(report, repeats):
    provider_ms = []
    real_post = judge_providers.post

    def timed_post(*args, **kwargs):
        start = perf_counter()
        try:
            return real_post(*args, **kwargs)
        finally:
            provider_ms[-1] += (perf_counter() - start) * 1000

    def score():
        provider_ms.append(0)
        run_cli([
            "--suite", "examples/judge-v1/suite.json", "--mode", "live", "--metric", "trajectory-quality",
            "--judge-provider", "ollama", "--judge-model", "simulated", "--repeats", str(JUDGE_REPEATS),
            "--report", str(report),
        ])
        data = json.loads(report.read_text(encoding="utf-8"))
        if data["cases"][0]["metrics"]["trajectory-quality"]["completed_repeats"] != JUDGE_REPEATS:
            raise RuntimeError("The stub did not complete every judge repeat")

    with ThreadingHTTPServer(("127.0.0.1", 0), JudgeStub) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = {"OLLAMA_BASE_URL": f"http://127.0.0.1:{server.server_port}", "NO_PROXY": "127.0.0.1"}
            with patch.dict(os.environ, env), patch.object(judge_providers, "post", timed_post):
                wall_ms = measure(score, repeats)
        finally:
            server.shutdown()
            thread.join()
    return {
        "judge_repeats": JUDGE_REPEATS,
        "simulated_delay_ms": STUB_DELAY * 1000,
        "median_wall_ms": wall_ms,
        "median_http_ms": round(median(provider_ms), 2),
    }


def benchmark(repeats, directory):
    report = directory / "report.json"
    large_suite = directory / "large.json"
    large_metrics = make_large_suite(large_suite)
    workloads = {name: SMOKE / f"{name}.json" for name in ("review", "coding", "docs")}
    workloads["large"] = large_suite
    result = {
        "platform": platform.platform(), "processor": platform.processor(), "python": platform.python_version(),
        "repeats": repeats, "median_interpreter_start_ms": measure(lambda: process(["-c", "pass"]), repeats),
        "large_suite": {
            "cases": LARGE_CASES, "calls_per_case": CALLS_PER_CASE, "metrics": large_metrics,
            "bytes": large_suite.stat().st_size,
        },
        "offline": {},
    }
    for name, suite in workloads.items():
        args = ["--suite", str(suite), "--report", str(report)]
        command = ["-m", "agent_eval", "--no-history", *args]
        result["offline"][name] = {
            "command": ["python", *command],
            "median_cli_ms": measure(lambda: process(command), repeats),
            "median_in_process_ms": measure(lambda: run_cli(args), repeats),
            "peak_process_mib": peak_for(args),
            "report_bytes": report.stat().st_size,
        }
    slowest = max(result["offline"], key=lambda name: result["offline"][name]["median_in_process_ms"])
    profile = cProfile.Profile()
    profile.runcall(run_cli, ["--suite", str(workloads[slowest]), "--report", str(report)])
    output = io.StringIO()
    pstats.Stats(profile, stream=output).strip_dirs().sort_stats("cumulative").print_stats(30)
    result["profile"] = {"workload": slowest, "cumulative": output.getvalue()}
    result["live"] = measure_live(report, repeats)
    return result


def main():
    parser = argparse.ArgumentParser(description="Measure offline replay and simulated judge latency.")
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be a positive integer")
    with tempfile.TemporaryDirectory(prefix="agent-eval-benchmark-") as directory:
        print(json.dumps(benchmark(args.repeats, Path(directory)), indent=2))


if __name__ == "__main__":
    main()
