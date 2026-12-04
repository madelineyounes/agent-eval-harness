import json
from functools import partial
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
        metadata = {"agent_model": model, "agent_temperature": {"requested": requested, "effective": None}}
        try:
            result = ollama_chat(url, model, [
                {"role": "system", "content": "Answer the question using only the supplied document lookup result. "
                                             "If the document was unavailable or the lookup timed out, say so."},
                {"role": "user", "content": json.dumps({"question": prompt, "lookup": lookup})},
            ], requested)
            message = result.get("message")
            answer = message.get("content") if isinstance(message, dict) else None
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("Ollama agent returned no answer")
        except (OSError, ValueError) as error:
            return None, {**metadata, "execution_error": str(error)}
        metadata["agent_model"] = result.get("model") or model
        metadata["agent_temperature"]["effective"] = reported_temperature(result.get("temperature"))
        return answer, metadata
    return generate


def capture_docs(suite, *, generate=None, attempts=1, emit=None):
    if not isinstance(suite, dict) or not isinstance(suite.get("cases"), list):
        raise ValueError("The docs adapter requires a suite with cases")
    documents = suite.get("documents")
    if not isinstance(documents, dict) or not all(isinstance(text, str) for text in documents.values()):
        raise ValueError("The docs adapter requires a documents mapping")

    requests = []
    for case in suite["cases"]:
        request = case.get("capture") if isinstance(case, dict) else None
        case_id = case.get("id") if isinstance(case, dict) else None
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError("Each docs case requires a nonempty ID")
        if (not isinstance(request, dict) or not isinstance(request.get("document_id"), str)
                or not request["document_id"].strip() or type(request.get("simulate_timeout", False)) is not bool):
            raise ValueError("Each docs case needs a capture document_id and an optional simulate_timeout boolean")
        requests.append(request)
    captured = []
    for case, request in zip(suite["cases"], requests, strict=True):
        runs = []
        for position in range(1, attempts + 1):
            run_id = str(uuid4())
            notify = partial(emit, case_id=case["id"], run_id=run_id, position=position) if emit else None
            if notify is not None:
                notify("attempt.started", state="running", prompt=case.get("prompt"))
            run = run_docs(documents, request, case.get("prompt"), generate, run_id=run_id, emit=notify)
            if notify is not None:
                notify("attempt.captured", state="error" if run.get("execution_error") else "completed", capture=run)
            runs.append(run)
        captured.append({**case, **({"run": runs[0]} if attempts == 1 else {"attempts": runs})})
    return {**suite, "cases": captured}


def run_docs(documents, request, prompt, generate=None, *, run_id, emit=None):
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
    if emit is not None:
        emit("attempt.tool", call=calls[-1])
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
        "id": run_id, "agent_version": "ollama-docs-v1" if generate is not None else "mock-docs-v1",
        "prompt": prompt, "final_response": answer, **agent,
        "tool_calls": calls, "stop_reason": "execution_error" if agent.get("execution_error") else found["status"],
        "telemetry": {"tool_calls": len(calls), "elapsed_ms": round((perf_counter() - start) * 1000),
                      "model_calls": int(generate is not None), "retries": 0},
    }
