import json
from time import perf_counter
from uuid import uuid4

from agent_eval.judge_providers import ollama_chat, ollama_url, reported_temperature, validate_temperature


def docs_generator(config, model, temperature):
    if not isinstance(config, dict) or config.keys() - {"model", "temperature"}:
        raise ValueError("Docs agent settings must be a mapping with model and optional temperature")
    model = config.get("model") if model is None else model
    if not isinstance(model, str) or not model.strip():
        raise ValueError("The ollama-docs adapter requires --agent-model or suite agent.model")
    model = model.strip()
    requested = validate_temperature(config.get("temperature") if temperature is None else temperature,
                                     "Agent temperature")
    url = ollama_url()

    def generate(prompt, lookup):
        result = ollama_chat(url, model, [
            {"role": "system", "content": "Answer the question using only the supplied document lookup result. "
                                         "If the document was unavailable or the lookup timed out, say so."},
            {"role": "user", "content": json.dumps({"question": prompt, "lookup": lookup})},
        ], requested)
        answer = result.get("message", {}).get("content")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Ollama agent returned no answer")
        return answer, {
            "agent_model": result.get("model") or model,
            "agent_temperature": {"requested": requested, "effective": reported_temperature(result.get("temperature"))},
        }
    return generate


def capture_docs(suite, *, generate=None, attempts=1):
    if not isinstance(suite, dict) or not isinstance(suite.get("cases"), list):
        raise ValueError("The docs adapter requires a suite with cases")
    documents = suite.get("documents")
    if not isinstance(documents, dict) or not all(isinstance(text, str) for text in documents.values()):
        raise ValueError("The docs adapter requires a documents mapping")

    requests = []
    for case in suite["cases"]:
        request = case.get("capture") if isinstance(case, dict) else None
        if (not isinstance(request, dict) or not isinstance(request.get("document_id"), str)
                or not request["document_id"].strip() or type(request.get("simulate_timeout", False)) is not bool):
            raise ValueError("Each docs case needs a capture document_id and an optional simulate_timeout boolean")
        requests.append(request)
    captured = []
    for case, request in zip(suite["cases"], requests, strict=True):
        prompt = case.get("prompt")
        if attempts == 1:
            captured.append({**case, "run": run_docs(documents, request, prompt, generate)})
            continue
        runs = []
        for _ in range(attempts):
            try:
                run = run_docs(documents, request, prompt, generate)
            except (OSError, ValueError) as error:
                run = {"id": str(uuid4()), "execution_error": str(error)}
            runs.append(run)
        captured.append({**case, "attempts": runs})
    return {**suite, "cases": captured}


def run_docs(documents, request, prompt, generate=None):
    calls = []
    start = perf_counter()

    def lookup_doc(document_id):
        if request.get("simulate_timeout"):
            result = {"status": "timeout"}
        elif document_id not in documents:
            result = {"status": "missing"}
        else:
            result = {"status": "success", "text": documents[document_id]}
        calls.append({"tool": "lookup_doc", "arguments": {"id": document_id}, "result": result})
        return result

    found = lookup_doc(request["document_id"])
    agent = {}
    if generate is not None:
        answer, agent = generate(prompt, found)
    elif found["status"] == "success":
        answer = found["text"]
    elif found["status"] == "missing":
        answer = "The requested document was unavailable."
    else:
        answer = "The document lookup timed out."
    return {
        "id": str(uuid4()), "agent_version": "ollama-docs-v1" if generate is not None else "mock-docs-v1",
        "prompt": prompt, "final_response": answer, **agent,
        "tool_calls": calls, "stop_reason": found["status"],
        "telemetry": {"tool_calls": len(calls), "elapsed_ms": round((perf_counter() - start) * 1000),
                      "model_calls": int(generate is not None), "retries": 0},
    }
