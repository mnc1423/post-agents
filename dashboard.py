"""Local editor for trusted agent configurations."""
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import perf_counter

import llm
from preprocessing.client import optimize
from preprocessing.settings import settings as optimizer_settings
from agents.style.agent import system_prompt
from chain import stages
from review import ROOT, discover, review

BASE = ROOT.parent


def read(path):
    return json.loads(path.read_text())


def load():
    settings = read(BASE / "settings.json")
    agents = discover()
    order = settings.get("order", [])
    def rank(n):
        return (not agents[n]["blocking"], order.index(n) if n in order else len(order),
                agents[n]["loading_order"], n)
    return dict(optimizer=optimizer_settings(settings.get("optimizer")), defaults=dict(provider=os.getenv("LLM_PROVIDER"), model=os.getenv("LLM_MODEL",""),
                              bases=llm.BASES, keys={p:bool(os.getenv(k)) for p,k in llm.KEYS.items()}),
                windows=llm.WIN_CURL.exists(), links=settings.get("links"), positions=settings.get("positions", {}),
                mode=settings.get("mode", "sequential"), order=sorted(agents, key=rank),
                agents=agents, configs={n: read(ROOT/n/"config.json") for n in agents},
                draft=(BASE/"draft.txt").read_text())


def validate(data):
    agents = discover()
    names = data["order"]
    if sorted(names) != sorted(agents) or data["mode"] not in ("parallel", "sequential"):
        raise ValueError("Invalid order or mode")
    enabled = []
    for n in names:
        flag = data["agents"][n]["enabled"]
        if type(flag) is not bool:
            raise ValueError("Invalid switch")
        if flag:
            enabled.append(n)
        cfg = data["configs"][n]
        if not isinstance(cfg, dict):
            raise ValueError("Expected a settings object")
        if n == "security":
            if not isinstance(cfg["rules"], list) or not cfg["rules"]:
                raise ValueError("Provide at least one security rule")
            for rule in cfg["rules"]:
                if not all(isinstance(rule[k], str) and rule[k].strip() for k in ("pattern","action")):
                    raise ValueError("Each rule needs a pattern and action")
                re.compile(rule["pattern"])
        if n == "style":
            if not isinstance(cfg["persona"], str) or not cfg["persona"].strip():
                raise ValueError("Describe the assistant persona")
            if type(cfg["max_questions"]) is not int or cfg["max_questions"] < 0:
                raise ValueError("Question limit must be a nonnegative integer")
            if type(cfg["writing_checks"]) is not bool or not isinstance(cfg["rules"], list):
                raise ValueError("Expected a writing switch and behavior rules")
            for rule in cfg["rules"]:
                if (not isinstance(rule["instruction"], str) or not rule["instruction"].strip()
                        or not isinstance(rule["phrases"], list)
                        or not all(isinstance(v, str) and v.strip() for v in rule["phrases"])):
                    raise ValueError("Each behavior rule needs an instruction and a phrase list")
        if n == "style" and (type(cfg["max_words"]) is not int or cfg["max_words"] < 1):
            raise ValueError("Word limit must be a positive integer")
        if n in ("style", "facts"):
            words = cfg["fillers" if n == "style" else "keywords"]
            if not isinstance(words, list) or not all(isinstance(w,str) and w.strip() for w in words):
                raise ValueError("Expected a list of words")
    if not enabled:
        raise ValueError("Enable at least one agent for review")
    if data.get("links") is not None:
        stages(enabled, agents, data["links"])
    positions = data.get("positions", {})
    if not isinstance(positions, dict):
        raise ValueError("Invalid layout")
    for key, point in positions.items():
        if (key not in {*agents, "$draft", "$report"} or not isinstance(point, list)
                or len(point) != 2 or not all(type(v) is int and 0 <= v <= 10000 for v in point)):
            raise ValueError("Invalid box position")
    return enabled


def process(data, save):
    enabled = validate(data)
    if not save:
        evidence = read(BASE/"evidence.json") if (BASE/"evidence.json").exists() else {}
        start = perf_counter()
        result = review(data["draft"], evidence, only=enabled, order=data["order"],
                        links=data.get("links"), mode=data["mode"], overrides=data["configs"])
        return dict(report=result, ms=round(1000*(perf_counter()-start), 3))
    files = {BASE/"settings.json": {**read(BASE/"settings.json"), "mode":data["mode"], "order":data["order"],
                                      "optimizer":optimizer_settings(data.get("optimizer")),
                                      "positions":data.get("positions", {}), "links":data.get("links")}}
    for n, meta in discover().items():
        files[ROOT/n/"manifest.json"] = dict(meta, enabled=n in enabled)
        files[ROOT/n/"config.json"] = data["configs"][n]
    for path, value in files.items():
        if read(path) != value:
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False)+"\n")
            tmp.replace(path)
    return {"saved": True}


def prepare(data):
    chain = data["chain"]
    enabled = validate(chain) if data["review"] else []
    system = system_prompt(chain["configs"]["style"]) if "style" in enabled else ""
    config = optimizer_settings(chain.get("optimizer"))
    # Preview and generation share this call; disabled requests skip the service.
    if config.pop("enabled"):
        preview = optimize(data["prompt"], data.get("context", ""), system=system, history=data.get("history"), **config)
    else:
        preview = {"prompt": data["prompt"]}
    return preview, system, enabled


def generate_post(data):
    preview, system, enabled = prepare(data)
    chain = data["chain"]
    start = perf_counter()
    draft = llm.complete(data["llm"], preview["prompt"], system)
    elapsed = round(1000*(perf_counter()-start), 3)
    result = dict(draft=draft, generation_ms=elapsed)
    if "after" in preview:
        result["optimization"] = preview
    if enabled:
        result.update(process(dict(chain, draft=draft), False))
    return result


class Handler(BaseHTTPRequestHandler):
    def respond(self, value, status=200):
        html = isinstance(value, bytes)
        body = value if html else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        addr = self.headers.get("Host","")
        if addr not in {f"{h}:{self.server.server_port}" for h in ("localhost","127.0.0.1")}:
            return self.send_error(403)
        if self.headers.get("Origin", "http://"+addr) != "http://"+addr:
            return self.send_error(403)
        try:
            if self.command == "GET":
                if self.path == "/":
                    return self.respond(Path(__file__).with_name("dashboard.html").read_bytes())
                if self.path == "/state":
                    return self.respond(load())
            elif self.path in ("/save","/run","/models","/generate","/preview") and self.headers.get("X-Editor") == "1":
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 1000000:
                    return self.send_error(413)
                data = json.loads(self.rfile.read(size))
                if self.path == "/models":
                    return self.respond({"models": llm.models(data)})
                if self.path == "/preview":
                    return self.respond(prepare(data)[0])
                if self.path == "/generate":
                    return self.respond(generate_post(data))
                return self.respond(process(data, self.path == "/save"))
            self.send_error(404)
        except (ValueError, TypeError, KeyError, OSError, re.error) as error:
            self.respond({"error": str(error)}, 400)

    do_GET = do_POST = handle_request


if __name__ == "__main__":
    port = int(os.getenv("DASHBOARD_PORT", "8765"))
    with ThreadingHTTPServer((os.getenv("DASHBOARD_BIND", "127.0.0.1"), port), Handler) as server:
        print(f"Open http://127.0.0.1:{port}", flush=True)
        server.serve_forever()
