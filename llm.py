"""Ollama, Gemini, Claude and OpenAI-compatible text generation."""
import http.client
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

API_BASE = os.getenv("API_BASE_URL","https://api.openai.com/v1").rstrip("/")
LOCAL_BASE = os.getenv("LOCAL_BASE_URL","http://127.0.0.1:1234/v1").rstrip("/")
BASES = {
    "api": API_BASE,
    "local": LOCAL_BASE,
    "ollama": os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
    "gemini": os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/"),
    "claude": os.getenv("CLAUDE_BASE_URL", "https://api.anthropic.com/v1").rstrip("/"),
}
KEYS = {"api": "API_KEY", "gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY"}
WIN_CURL = Path("/mnt/c/Windows/System32/curl.exe")


def request(options, path, payload=None):
    provider = options["provider"]
    body = json.dumps(payload).encode() if payload else None
    timeout = 180 if body else 12
    headers = {"Content-Type": "application/json"}
    try:
        if provider == "windows":
            command = [str(WIN_CURL), "-q", "-fsS", "--noproxy", "*",
                       "--max-time", str(timeout), "http://127.0.0.1:11434"+path]
            if body:
                command.extend(["-H", "Content-Type: application/json", "--data-binary", "@-"])
            response = subprocess.run(command, input=body, capture_output=True,
                                      timeout=timeout+3, check=True).stdout
        else:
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
                    raise ValueError(f"Model server returned HTTP {result.status}. Check the endpoint, model and credentials.")
                response = result.read()
            finally:
                conn.close()
        return json.loads(response)
    except (OSError, subprocess.SubprocessError, http.client.HTTPException, json.JSONDecodeError):
        raise ValueError("Model request failed. Check the server, model and connection.") from None


def models(options):
    native = options["provider"] in ("windows", "ollama")
    data = request(options, "/api/tags" if native else "/models")
    if options["provider"] == "gemini":
        return [item["name"].removeprefix("models/") for item in data.get("models", [])
                if "generateContent" in item.get("supportedGenerationMethods", [])]
    return [item["name" if native else "id"] for item in data["models" if native else "data"]]


def complete(options, prompt, system=""):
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
        data = request(options, f"/models/{model}:generateContent", payload)
        candidates = data.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    elif provider == "claude":
        payload = dict(model=model, max_tokens=2048, messages=[{"role":"user","content":prompt}])
        if system:
            payload["system"] = system
        data = request(options, "/messages", payload)
        text = "\n".join(p["text"] for p in data.get("content", []) if p.get("type") == "text")
    else:
        messages = [{"role":"system", "content":system}] if system else []
        messages.append({"role":"user","content":prompt})
        payload = dict(model=model, messages=messages, stream=False)
        if options["provider"] in ("windows", "ollama"):
            if model.startswith("qwen3.5"):
                payload["think"] = False
            message = request(options, "/api/chat", payload)["message"]
        else:
            choices = request(options, "/chat/completions", payload)["choices"]
            if not choices:
                raise ValueError("No completion returned.")
            message = choices[0]["message"]
        text = message.get("content")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The model returned no text.")
    return text
