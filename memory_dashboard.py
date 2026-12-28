"""Standalone local A/B test for conversation memory."""
import json
import os
import re
import signal
from pathlib import Path
from time import perf_counter
from http.server import ThreadingHTTPServer

import sweetspot_job
import graph_context
import llm
import strategy_builder as strategy
from strategy_builder import validate_history
from local_models import LocalServer
from conversation_graph import extract_turns, merge_facts
from evaluation import evaluate
from knowledge_graph import build_graph
from dashboard import Handler
from preprocessing.reduced_history.agent import reduce
from preprocessing.client import optimize
from preprocessing.settings import settings
from preprocessing.sliding_window.agent import render

launcher = LocalServer()
search = sweetspot_job.Job(launcher)
ROOT = Path(__file__).parent
DEMO = ROOT / "tests/conversation_memory_demo.txt"
HARBOR = ROOT / "tests/harbor_lights_demo.txt"
DEMO_FILES = {
    "/demo": DEMO,
    "/harbor": HARBOR,
    "/corrections": ROOT / "tests/prose_corrections_demo.txt",
    "/harbor-extended": ROOT / "tests/harbor_lights_conversation.txt",
    "/production-migration": ROOT / "tests/production_migration_conversation.txt",
}


def parse(text, limit=500):
    parts = re.split(r"(?im)^Turn +(\d+) +[—–-] +(User|Agent|Assistant)[ \t]*\n",
                     text.replace("\r\n", "\n").split("End of demo conversation.")[0])[1:]
    if not parts or len(parts) % 6 or (limit is not None and len(parts) > 6*limit):
        count = "at least 1" if limit is None else f"1–{limit}"
        raise ValueError(f"Use {count} paired turns in the demo format.")
    history = []
    for i in range(0, len(parts), 6):
        n, role, user, m, reply, answer = parts[i:i+6]
        if (int(n) != int(m) or role.lower() != "user" or reply.lower() == "user"
                or not user.strip() or not answer.strip()):
            raise ValueError(f"Check the user and assistant pair at turn {n}.")
        history.append(dict(user=user.strip(), assistant=answer.strip()))
    return history


def compare(data):
    history = validate_history(data["history"])
    prompt = data["prompt"].strip()
    cfg = settings(data["settings"])
    cfg.pop("enabled")
    result = optimize(prompt, "", history=history, **cfg)
    original = "Recent conversation:\n" + "\n\n".join(map(render, history)) + "\n\n" + prompt
    before = (len(original.encode()) + 3) // 4
    return dict(original=original, optimized=result["prompt"], before=before, after=result["after"],
                retained=result["retained_turns"], shortened=result.get("shortened_turn", False), facts=result["dictionary_entries"])


def graph(data):
    files = data["files"]
    if not isinstance(files, list) or not files:
        raise ValueError("Choose at least one source file.")
    sources = []
    names = set()
    for file in files:
        name, content = file["name"], file["text"]
        suffix = Path(name).suffix.lower()
        if suffix not in {".json", ".md", ".txt"} or not isinstance(content, str):
            raise ValueError("Choose JSON, Markdown or text files.")
        if name in names:
            raise ValueError(f"Source names must be distinct: {name}")
        names.add(name)
        sources.append((name, content, suffix == ".json"))
    model = data.get("model", "")
    options = dict(provider="local", model=model) if model else None
    return build_graph(sources, options=options)


def strategy_request(path, data):
    source = {k: data[k] for k in ("history", "text") if k in data}
    if path == "/strategy-search":
        return strategy.search(source, data["question"], data.get("top", 3), data.get("max_tokens", 600))
    if path == "/strategy-build":
        return strategy.build(source, data["parts"], data["budget"], data.get("facts"))
    options = data.get("planner")
    if options is None:
        return dict(strategy.suggest(source, data["budget"]), blocks=strategy.blocks(source))
    if (not isinstance(options, dict) or not all(isinstance(v, str) for v in options.values())
            or options.get("provider") not in llm.BASES
            or not options.get("model", "").strip()):
        raise ValueError("Choose a provider and model.")
    provider = options["provider"]
    if provider != "local" and not options.get("base", llm.BASES[provider]).strip().lower().startswith("https://"):
        raise ValueError("API planners require HTTPS.")
    key = options.get("key", "").strip()
    if not key and provider in llm.KEYS:
        key = os.getenv(llm.KEYS[provider], "").strip()
    try:
        result = strategy.suggest(source, data["budget"], {k: options[k] for k in
                                  ("provider", "model", "key", "base") if k in options})
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        detail = str(exc) if isinstance(exc, (OSError, ValueError)) else "Unexpected reply from the model."
        if key:
            detail = detail.replace(key, "[key]")
        raise ValueError("Planner failed. " + detail) from None
    if key and key in json.dumps(result, ensure_ascii=False):
        raise ValueError("Planner returned sensitive content.")
    return dict(result, blocks=strategy.blocks(source))


class MemoryHandler(Handler):
    def handle_request(self):
        host = self.headers.get("Host")
        if host not in {f"{h}:{self.server.server_port}" for h in ("localhost", "127.0.0.1")} or (
                self.headers.get("Origin", "http://" + host) != "http://" + host):
            return self.send_error(403)
        try:
            if self.command == "GET":
                if self.path == "/":
                    return self.respond((ROOT / "memory_dashboard.html").read_bytes())
                if self.path == "/extended-questions":
                    return self.respond(json.loads((ROOT / "tests/extended_demo_questions.json").read_text(encoding="utf8")))
                if self.path in DEMO_FILES:
                    return self.respond(parse(DEMO_FILES[self.path].read_text(encoding="utf8")))
                if self.path == "/sweetspot":
                    return self.respond(dict(search.snapshot(), sources=sweetspot_job.sources()))
                if self.path == "/downloads":
                    return self.respond(launcher.state())
                if self.path == "/models":
                    return self.respond(llm.models(dict(provider="local")))
                if self.path == "/limits":
                    return self.respond(llm.context_limits(dict(provider="local")))
            elif self.headers.get("X-Editor") == "1":
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 1000000:
                    return self.send_error(413)
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object.")
                if self.path == "/sweetspot-start":
                    return self.respond(search.start(data))
                if self.path == "/sweetspot-continue":
                    return self.respond(search.proceed(data))
                if self.path == "/sweetspot-stop":
                    return self.respond(search.stop())
                planner = data.get("planner") or {}
                uses_model = (self.path in ("/load-model", "/unload-model", "/evaluate", "/answer", "/graph-extract")
                              or self.path == "/graph" and data.get("model")
                              or self.path == "/strategy-suggest" and planner.get("provider") == "local")
                if uses_model:
                    with search.model_access():
                        return self.post(data)
                return self.post(data)
            self.send_error(404)
        except sweetspot_job.Busy as exc:
            self.respond(dict(error=str(exc)), 409)
        except (TypeError, ValueError, KeyError, OSError, AttributeError) as exc:
            self.respond(dict(error=str(exc)), 400)

    def post(self, data):
        if self.path in ("/strategy-suggest", "/strategy-build", "/strategy-search"):
            return self.respond(strategy_request(self.path, data))
        if self.path == "/load-model":
            launcher.change(data["key"], context=data.get("context", 4096))
            return self.respond(dict(ok=True))
        if self.path == "/unload-model":
            launcher.change(None)
            return self.respond(dict(ok=True))
        if self.path == "/parse":
            return self.respond(parse(data["text"]))
        if self.path == "/evaluate":
            options = dict(provider="local", model=data["llm"]["model"])
            if data["action"] == "answer":
                limit = data.get("max_tokens", 1000)
                if type(limit) is not int or not 1 <= limit <= 32768:
                    raise ValueError("Choose a whole answer limit from 1 to 32768 tokens.")
                options.update(max_tokens=limit, answer_limit=True)
            return self.respond(evaluate(data, options))
        if self.path == "/graph":
            return self.respond(graph(data))
        if self.path == "/graph-extract":
            model = data["model"]
            if not isinstance(model, str) or not model.strip():
                raise ValueError("Select a local model to extract conversation facts.")
            options = dict(provider="local", model=model)
            return self.respond(extract_turns(data["turns"], data["first_turn"], options))
        if self.path == "/graph-context":
            options = {k: data[k] for k in ("limit", "quotes", "recent") if k in data}
            return self.respond(graph_context.select(data["history"], data["facts"],
                                                     data["question"], data["level"], **options))
        if self.path == "/graph-merge":
            return self.respond(merge_facts(data["facts"]))
        if self.path == "/reduce":
            return self.respond(reduce(validate_history(data["history"]), data["keep"], data.get("limit")))
        if self.path == "/preview":
            return self.respond(compare(data))
        if self.path == "/answer":
            start = perf_counter()
            options = dict(provider="local", model=data["model"], reject_truncated=True)
            if "max_tokens" in data:
                options["max_tokens"] = data["max_tokens"]
            stats = {}
            answer = llm.complete(options, data["prompt"], stats=stats)
            return self.respond(dict(answer=answer, seconds=round(perf_counter()-start, 2), **stats))
        self.send_error(404)

    do_GET = do_POST = handle_request


def main():
    port = int(os.getenv("MEMORY_PORT", "8768"))
    with ThreadingHTTPServer((os.getenv("MEMORY_BIND", "127.0.0.1"), port), MemoryHandler) as server:
        stopping = False

        def shutdown(signum, frame):
            nonlocal stopping
            stopping = True

        for name in ("SIGTERM", "SIGINT", "SIGHUP"):
            signum = getattr(signal, name, None)
            if signum is not None and signal.getsignal(signum) != signal.SIG_IGN:
                signal.signal(signum, shutdown)
        print(f"Open http://127.0.0.1:{port}", flush=True)
        server.timeout = .2
        try:
            while not stopping:
                server.handle_request()
        finally:
            search.close()
            launcher.close()


if __name__ == "__main__":
    main()
