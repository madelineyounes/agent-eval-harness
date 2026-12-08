from importlib import import_module

from agent_eval.judge_providers import grade_input, judge_api_key, ollama_origin


JUDGE_BACKEND_VERSION = "baml-v1"


def make_baml_judge(provider, model, rubric, *, temperature=None):
    try:
        runtime = import_module("baml_py")
        grade_trajectory = import_module("baml_client").b.GradeTrajectoryV1
    except (ImportError, AttributeError) as error:
        raise ValueError("Set up the BAML judge with python -m pip install -r requirements-baml.txt "
                         "and baml-cli generate") from error

    if provider == "ollama":
        client = "openai-generic"
        options = {"base_url": f"{ollama_origin()}/v1", "finish_reason_allow_list": ["stop"]}
    elif provider == "anthropic":
        client = "anthropic"
        options = {"api_key": judge_api_key(provider), "max_tokens": 2000, "finish_reason_allow_list": ["end_turn"]}
    else:
        client = "openai-responses"
        options = {"api_key": judge_api_key(provider), "store": False, "max_output_tokens": 2000}
    if temperature is not None:
        options["temperature"] = temperature

    registry = runtime.ClientRegistry()
    timeout_ms = 120_000 if provider == "ollama" else 60_000
    registry.add_llm_client(
        name="TrajectoryJudge", provider=client,
        options={**options, "model": model, "http": {"request_timeout_ms": timeout_ms}},
    )
    registry.set_primary("TrajectoryJudge")

    def score(run):
        collector = runtime.Collector()
        try:
            grade = grade_trajectory(rubric, grade_input(run),
                                     baml_options={"client_registry": registry, "collector": collector})
            result = {"score": grade.score, "reason": grade.reason}
        except Exception as error:
            result = {"error": f"BAML judge call failed ({type(error).__name__})"}
        totals = collector.usage
        usage = {
            name: count for name in ("input_tokens", "output_tokens", "cached_input_tokens")
            if (count := getattr(totals, name)) is not None
        }
        if usage:
            result["usage"] = usage
        log = collector.last
        if log is not None:
            result["trace"] = {"id": log.id, "duration_ms": log.timing.duration_ms, "model_calls": len(log.calls)}
        return result

    return score
