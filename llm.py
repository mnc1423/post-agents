"""Gemini, Claude and OpenAI-compatible text generation."""
import http.client
import json
import os
import re
import unicodedata
from urllib.parse import urlsplit

API_BASE = os.getenv("API_BASE_URL","https://api.openai.com/v1").rstrip("/")
LOCAL_BASE = os.getenv("LOCAL_BASE_URL","http://127.0.0.1:1234/v1").rstrip("/")
HF_BASE = os.getenv("HF_BASE_URL", "https://router.huggingface.co/v1").rstrip("/")
BASES = {
    "api": API_BASE,
    "local": LOCAL_BASE,
    "gemini": os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/"),
    "claude": os.getenv("CLAUDE_BASE_URL", "https://api.anthropic.com/v1").rstrip("/"),
    "huggingface": HF_BASE,
}
KEYS = {"api": "API_KEY", "gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY",
        "huggingface": "HF_TOKEN"}


def local_error_detail(result):
    try:
        body = json.loads(result.read(8192))
    except (ValueError, TypeError, RecursionError, OSError, http.client.HTTPException):
        return ""
    error = body.get("error") if isinstance(body, dict) else None
    message = error.get("message") if isinstance(error, dict) else error
    if not isinstance(message, str):
        return ""
    message = " ".join("".join(" " if unicodedata.category(char).startswith("C") else char
                               for char in message).split())
    return message if len(message) <= 300 else message[:299].rstrip() + "…"


def request(options, path, payload=None):
    provider = options["provider"]
    body = json.dumps(payload).encode() if payload else None
    timeout = 180 if body else 12
    headers = {"Content-Type": "application/json"}
    try:
        if provider not in BASES:
            raise ValueError("Select a provider.")
        base = options.get("base", BASES[provider]).strip().rstrip("/")
        url = urlsplit(base)
        if url.username is not None or url.query or url.fragment or not url.hostname:
            raise ValueError("Enter a base URL without credentials or query parameters.")
        if provider in KEYS:
            if url.scheme != "https":
                raise ValueError("API mode requires HTTPS.")
            key = options.get("key", "").strip()
            if not key and base == BASES[provider]:
                key = os.getenv(KEYS[provider], "").strip()
            if not key or not key.isascii() or not key.isprintable():
                raise ValueError("Enter an API key for this endpoint.")
            if provider == "gemini":
                headers["x-goog-api-key"] = key
            elif provider == "claude":
                headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
            else:
                headers["Authorization"] = "Bearer " + key
        elif url.scheme != "http" or (url.hostname not in ("localhost","127.0.0.1","::1")
                                      and base != BASES[provider]):
            raise ValueError("Use HTTP loopback or the configured local endpoint.")
        client = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        conn = client(url.hostname, url.port, timeout=timeout)
        try:
            conn.request("POST" if body else "GET", url.path+path, body, headers)
            result = conn.getresponse()
            if result.status != 200:
                error = f"Model server returned HTTP {result.status}."
                if provider == "local":
                    detail = local_error_detail(result)
                    raise ValueError(f"{error} Check the endpoint and model." + (f" {detail}" if detail else ""))
                raise ValueError(f"{error} Check the endpoint, model and credentials.")
            response = result.read()
        finally:
            conn.close()
        return json.loads(response)
    except (OSError, http.client.HTTPException, json.JSONDecodeError):
        raise ValueError("Model request failed. Check the server, model and connection.") from None


def context_limits(options):
    """Return the loaded context size of each model that reports one (llama.cpp or vLLM)."""
    limits = {}
    for item in request(options, "/models")["data"]:
        meta = item.get("meta")
        limit = item.get("max_model_len") or (meta.get("n_ctx") if isinstance(meta, dict) else None)
        if type(limit) is int and limit > 0:
            limits[item["id"]] = limit
    return limits


def models(options):
    data = request(options, "/models")
    if options["provider"] == "gemini":
        return [item["name"].removeprefix("models/") for item in data.get("models", [])
                if "generateContent" in item.get("supportedGenerationMethods", [])]
    return [item["id"] for item in data["data"]]


def complete(options, prompt, system="", stats=None):
    """Return the reply. A stats dict receives token counts when a compatible server reports them."""
    model = options["model"].strip()
    if not model or not prompt.strip():
        raise ValueError("Enter a model and prompt.")
    provider = options["provider"]
    if provider == "gemini":
        model = model.removeprefix("models/")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", model):
            raise ValueError("Enter a Gemini model ID.")
        payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if options.get("planner_temperature") is not None:
            payload["generationConfig"] = dict(temperature=options["planner_temperature"])
        data = request(options, f"/models/{model}:generateContent", payload)
        candidates = data.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    elif provider == "claude":
        payload = dict(model=model, max_tokens=2048, messages=[{"role":"user","content":prompt}])
        if system:
            payload["system"] = system
        if options.get("planner_temperature") is not None:
            payload["temperature"] = options["planner_temperature"]
        data = request(options, "/messages", payload)
        text = "\n".join(p["text"] for p in data.get("content", []) if p.get("type") == "text")
    else:
        messages = [{"role":"system", "content":system}] if system else []
        messages.append({"role":"user","content":prompt})
        payload = dict(model=model, messages=messages, stream=False)
        if provider == "local" and options.get("temperature") is not None:
            temperature = options["temperature"]
            if type(temperature) not in (int, float) or not 0 <= temperature <= 2:
                raise ValueError("Temperature must be a number between 0 and 2.")
            payload["temperature"] = temperature
        if options.get("planner_temperature") is not None:
            payload["temperature"] = options["planner_temperature"]
        if provider == "local" and options.get("seed") is not None:
            seed = options["seed"]
            if type(seed) is not int or not 0 <= seed < 2**31:
                raise ValueError("Seed must be a nonnegative whole number.")
            payload["seed"] = seed
        if provider == "local" and options.get("max_tokens") is not None:
            limit = options["max_tokens"]
            if type(limit) is not int or limit < 1:
                raise ValueError("Choose a positive output token limit.")
            payload["max_tokens"] = limit
        data = request(options, "/chat/completions", payload)
        choices = data["choices"]
        usage = data.get("usage")
        if stats is not None and isinstance(usage, dict):
            for name, key in (("inputTokens", "prompt_tokens"), ("outputTokens", "completion_tokens")):
                if type(usage.get(key)) is int:
                    stats[name] = usage[key]
        if not choices:
            raise ValueError("No completion returned.")
        if (provider == "local" and (options.get("reject_truncated") or "max_tokens" in options)
                and choices[0].get("finish_reason") == "length"):
            if options.get("answer_limit"):
                limit = options["max_tokens"]
                used = usage.get("completion_tokens") if isinstance(usage, dict) else None
                if type(used) is not int:
                    raise ValueError(f"The model truncated its response at the {limit}-token answer limit or the context window limit.")
                if used >= limit:
                    raise ValueError(f"The answer reached the {limit}-token limit.")
            raise ValueError("The model truncated its response. Shorten the input, use a larger context window, "
                             "or increase the output limit if one is set.")
        message = choices[0]["message"]
        text = message.get("content")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The model returned no text.")
    return text
