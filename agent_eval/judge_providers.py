import json
import os
from sys import float_info
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


PROVIDERS = ("openai", "anthropic", "ollama")
GRADE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["score", "reason"],
    "properties": {"score": {"type": "number"}, "reason": {"type": "string"}},
}


def grade_input(run):
    return json.dumps({
        "task": run.get("prompt"),
        "final_response": run["final_response"],
        "tool_calls": [{"step": step, "call": call} for step, call in enumerate(run["tool_calls"], 1)],
    })


def reported_temperature(value):
    if type(value) in (int, float) and 0 <= value <= float_info.max:
        return float(value)
    return None


def validate_temperature(value, label, maximum=None):
    if value is None:
        return None
    number = reported_temperature(value)
    if number is None or (maximum is not None and number > maximum):
        limit = "nonnegative and finite" if maximum is None else f"between 0 and {maximum}"
        raise ValueError(f"{label} must be numeric and {limit}")
    return number


def post(provider, url, headers, payload, timeout=60):
    request = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", **headers})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        options = payload.get("options", {})
        if error.code in (400, 422) and ("temperature" in payload or "temperature" in options):
            with error:
                detail = error.read(4096).lower()
            if b"temperature" in detail:
                raise ValueError(f"{provider} API rejected temperature for {payload['model']} (HTTP {error.code})") from error
        raise ValueError(f"{provider} API returned HTTP {error.code}") from error


def parse_grade(texts, usage):
    if len(texts) != 1:
        raise ValueError("Judge returned no single structured grade")
    grade = json.loads(texts[0])
    if not isinstance(grade, dict):
        raise ValueError("Judge grade must be an object")
    return {**grade, "usage": usage}


def openai_score(model, rubric, evidence, key, temperature):
    result = post("OpenAI", "https://api.openai.com/v1/responses", {"Authorization": f"Bearer {key}"}, {
        "model": model, "instructions": rubric, "input": evidence, "store": False, "max_output_tokens": 2000,
        **({"temperature": temperature} if temperature is not None else {}),
        "text": {"format": {"type": "json_schema", "name": "trajectory_grade", "strict": True, "schema": GRADE_SCHEMA}},
    })
    if result.get("status") != "completed":
        raise ValueError("OpenAI judge response did not complete")
    texts = [
        content["text"] for item in result.get("output", []) if item.get("type") == "message"
        for content in item.get("content", []) if content.get("type") == "output_text"
    ]
    return {**parse_grade(texts, result.get("usage")), "effective_temperature": reported_temperature(result.get("temperature"))}


def anthropic_score(model, rubric, evidence, key, temperature):
    result = post("Anthropic", "https://api.anthropic.com/v1/messages", {
        "x-api-key": key, "anthropic-version": "2023-06-01",
    }, {
        "model": model, "system": rubric, "messages": [{"role": "user", "content": evidence}], "max_tokens": 2000,
        **({"temperature": temperature} if temperature is not None else {}),
        "output_config": {"format": {"type": "json_schema", "schema": GRADE_SCHEMA}},
    })
    if result.get("stop_reason") != "end_turn":
        raise ValueError("Anthropic judge response did not complete")
    return parse_grade([item["text"] for item in result.get("content", []) if item.get("type") == "text"], result.get("usage"))


def ollama_origin():
    base = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    parts = urlsplit(base)
    if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
            or parts.path or parts.query or parts.fragment):
        raise ValueError("OLLAMA_BASE_URL must be an HTTP origin")
    return base


def ollama_url():
    return f"{ollama_origin()}/api/chat"


def ollama_chat(url, model, messages, temperature, *, schema=None):
    payload = {"model": model, "stream": False, "think": False, "messages": messages}
    if temperature is not None:
        payload["options"] = {"temperature": temperature}
    if schema is not None:
        payload["format"] = schema
    result = post("Ollama", url, {}, payload, timeout=120)
    if not isinstance(result, dict) or result.get("done") is not True or result.get("done_reason") not in (None, "stop"):
        raise ValueError("Ollama response did not complete")
    return result


def ollama_score(model, rubric, evidence, url, temperature):
    messages = [{"role": "system", "content": rubric}, {"role": "user", "content": evidence}]
    result = ollama_chat(url, model, messages, temperature, schema=GRADE_SCHEMA)
    usage = {field: result[name] for field, name in (("input_tokens", "prompt_eval_count"), ("output_tokens", "eval_count"))
             if result.get(name) is not None}
    return parse_grade([result.get("message", {}).get("content", "")], usage or None)


def judge_api_key(provider):
    variable = f"{provider.upper()}_API_KEY"
    key = os.environ.get(variable)
    if not key:
        raise ValueError(f"{variable} is required for {provider} judging")
    return key


def make_judge(provider, model, rubric, *, temperature=None):
    if provider == "ollama":
        url = ollama_url()
        return lambda run: ollama_score(model, rubric, grade_input(run), url, temperature)
    if provider not in PROVIDERS:
        raise ValueError(f"Unknown judge provider {provider!r}")
    scorer = openai_score if provider == "openai" else anthropic_score
    key = judge_api_key(provider)
    return lambda run: scorer(model, rubric, grade_input(run), key, temperature)
