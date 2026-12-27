"""One resumable search sharing Memory lab's model controls."""
import copy
import math
import threading
from contextlib import contextmanager
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import sweetspot
from strategy_builder import validate_history

ROOT = Path(__file__).parent
BENCHMARK = ROOT / "memory_benchmark"
RESULTS = ROOT / "sweetspot-results"


class Busy(ValueError):
    pass


def sources():
    counts = {}
    for name, folder in (("benchmark", BENCHMARK), ("demos", None)):
        try:
            counts[name] = len(sweetspot.load(folder)[0])
        except (ValueError, OSError, KeyError):
            counts[name] = 0
    return counts


def transcript(data):
    history = validate_history(data.get("history"))
    if any(not turn[field].strip() for turn in history for field in ("user", "assistant")):
        raise ValueError("Complete both sides of every turn.")
    items = data.get("questions")
    if not isinstance(items, list) or not 1 <= len(items) <= 500:
        raise ValueError("Provide 1–500 questions.")
    questions = {}
    for i, item in enumerate(items, 1):
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip()
                                             for k in ("question", "expected")):
            raise ValueError(f"Question {i} needs question and expected text.")
        turn = item.get("turn", len(history))
        if type(turn) is not int or not 1 <= turn <= len(history):
            raise ValueError(f"Invalid turn for question {i}.")
        questions[str(i)] = dict(id=str(i), conversation_id="current", question=item["question"],
                                 answer=item["expected"], as_of_turn=turn)
    return questions, {"current": history}, None


def scoring(data, args):
    margin = data.get("margin", args.margin)
    worth = data.get("point_worth", args.point_worth)
    if type(margin) not in (int, float) or not 0 <= margin <= 100:
        raise ValueError("Use a margin from 0 to 100.")
    if type(worth) not in (int, float) or not 0 <= worth < math.inf:
        raise ValueError("Use a finite nonnegative point worth.")
    return margin, worth


class Job:
    def __init__(self, launcher):
        self.launcher = launcher
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.status = dict(state="idle", progress={}, elapsed=0, coarse=None, detailed=None, error="")
        self.thread = None
        self.users = 0
        self.closed = False

    def snapshot(self):
        with self.lock:
            result = copy.deepcopy(self.status)
            if self.thread:
                result.update(elapsed=monotonic()-self.started, stopping=self.cancel.is_set())
            return result

    def available(self):
        if self.thread:
            raise Busy("Sweet spot search is running. Stop it first.")
        if self.closed:
            raise Busy("Dashboard is shutting down.")

    @contextmanager
    def model_access(self):
        with self.lock:
            self.available()
            self.users += 1
        try:
            yield
        finally:
            with self.lock:
                self.users -= 1

    def start(self, data):
        with self.lock:
            self.available()
            if self.users:
                raise Busy("Model controls are busy.")
            state = self.launcher.state()
            if state.get("loading") is not None:
                raise Busy("Wait for the model to finish loading.")
            if not state.get("enabled", True):
                raise ValueError("Use the default local endpoint.")
            options = []
            for role in ("model", "grader"):
                if not isinstance(data.get(role), str) or data[role] not in state["files"]:
                    raise ValueError(f"Choose a downloaded {role}.")
                options.append(dict(provider="local", model=data[role]))
            args = SimpleNamespace(context=data.get("context", 20480), sample=data.get("sample", 40),
                                   running=False, margin=3, point_worth=5)
            if type(args.context) is not int or not 512 <= args.context <= 1048576:
                raise ValueError("Context must be an integer from 512 to 1048576.")
            if type(args.sample) is not int or args.sample < 1:
                raise ValueError("Use a positive integer sample.")
            args.margin, args.point_worth = scoring(data, args)
            source = data.get("source")
            if source == "transcript":
                questions, histories, texts = transcript(data)
            elif source in ("benchmark", "demos"):
                questions, histories, texts = sweetspot.load(BENCHMARK if source == "benchmark" else None)
            else:
                raise ValueError("Choose benchmark, demos or transcript.")
            search = sweetspot.Search(args, self, questions=questions, histories=histories, texts=texts,
                                      options=options, progress=self.progress, stopped=self.cancel.is_set,
                                      directory=RESULTS)
            self.search = search
            self.status = dict(coarse=None, detailed=None, source=source, model=data["model"], grader=data["grader"],
                               context=args.context, sample=args.sample, margin=args.margin, point_worth=args.point_worth,
                               count=len(questions), fingerprint=search.data["fingerprint"])
            return self.launch("coarse")

    def proceed(self, data):
        with self.lock:
            self.available()
            if self.status["state"] not in ("ready", "done"):
                raise Busy("Finish the quick look first.")
            if type(data.get("recompute", False)) is not bool:
                raise ValueError("Use a boolean for recompute.")
            if data.get("recompute") and self.status["state"] != "done":
                raise Busy("Finish the detailed search before rescoring.")
            args = self.search.args
            score = scoring(data, args)
            changed = score != (args.margin, args.point_worth)
            # The quick look's range depends on the margin. Its answers are all saved.
            rescore = self.status["state"] == "ready" and score[0] != args.margin
            cached_only = self.status["state"] == "done" and (changed or data.get("recompute") is True)
            args.margin, args.point_worth = score
            self.status.update(margin=args.margin, point_worth=args.point_worth)
            return self.launch("detailed", cached_only, rescore)

    def launch(self, stage, cached_only=False, rescore=False):
        self.cancel.clear()
        # The previous stage unloaded its model.
        self.search.active = None
        self.loaded = False
        self.started = monotonic()
        self.status.update(state=stage, progress={}, error="", elapsed=0)
        params = (stage, self.status["coarse"], self.status["detailed"], cached_only, rescore)
        self.thread = threading.Thread(target=self.work, args=params, daemon=True)
        self.thread.start()
        return self.snapshot()

    def progress(self, value):
        with self.lock:
            stage = "coarse" if value["stage"] == "coarse" else "detailed"
            self.status.update(state=stage, progress=value)

    def change(self, key, context):
        """Share the cancellation event across the handoff to LocalServer."""
        with self.lock:
            self.search.check()
            self.status["state"] = "loading"
        self.launcher.change(key, context=context, cancel=self.cancel)
        with self.lock:
            self.loaded = True
            self.progress(self.status["progress"])

    def work(self, stage, coarse, previous, cached_only, rescore):
        state, error, result = "error", "", None
        try:
            if stage == "coarse":
                result = self.search.coarse()
                state = "ready"
            else:
                if rescore:
                    coarse = self.search.coarse()
                    with self.lock:
                        self.status["coarse"] = coarse
                result = self.search.detailed(coarse, previous, cached_only)
                state = "done"
        except sweetspot.Stopped:
            state = "stopped"
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        finally:
            try:
                with self.lock:
                    loaded = self.loaded
                if loaded:
                    self.launcher.change(None)
            except Exception as exc:
                state, error = "error", str(exc)
            with self.lock:
                if self.cancel.is_set():
                    state, error = "stopped", ""
                elif result:
                    self.status[stage] = result
                self.status.update(state=state, error=error, elapsed=monotonic()-self.started)
                self.thread = None

    def stop(self):
        with self.lock:
            self.cancel.set()
            if not self.thread and self.status["state"] == "ready":
                self.status["state"] = "stopped"
            return self.snapshot()

    def close(self):
        with self.lock:
            self.closed = True
            self.stop()
            thread = self.thread
        if thread:
            # Closing the model server afterwards ends a request that is still running.
            thread.join(timeout=2)
