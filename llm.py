"""Local Ollama and OpenAI-compatible chat generation."""
import http.client
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

API_BASE = os.getenv("API_BASE_URL","https://api.openai.com/v1").rstrip("/")
LOCAL_BASE = os.getenv("LOCAL_BASE_URL","http://127.0.0.1:1234/v1").rstrip("/")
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
            if provider == "ollama":
                url = urlsplit(os.getenv("OLLAMA_URL","http://127.0.0.1:11434").rstrip("/"))
            elif provider in ("local", "api"):
                url = urlsplit(options["base"].strip().rstrip("/"))
                if url.username is not None or url.query or url.fragment or not url.hostname:
                    raise ValueError("Enter a base URL without credentials or query parameters.")
                if provider == "local":
                    if url.scheme != "http" or (url.hostname not in ("localhost","127.0.0.1","::1") and url.geturl() != LOCAL_BASE):
                        raise ValueError("Local mode requires HTTP loopback or the configured local endpoint.")
                else:
                    if url.scheme != "https":
                        raise ValueError("API mode requires HTTPS.")
                    key = options.get("key","").strip()
                    if not key and options["base"].strip().rstrip("/") == API_BASE:
                        key = os.getenv("API_KEY","").strip()
                    if not key or not key.isascii() or not key.isprintable():
                        raise ValueError("Enter an API key.")
                    headers["Authorization"] = "Bearer "+key
            else:
                raise ValueError("Select a provider.")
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
    return [item["name" if native else "id"] for item in data["models" if native else "data"]]


def complete(options, prompt, system=""):
    model = options["model"].strip()
    if not model or not prompt.strip():
        raise ValueError("Enter a model and prompt.")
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
