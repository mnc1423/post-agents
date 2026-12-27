import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import memory_dashboard as dashboard
import sweetspot_job as jobs


class JobTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.launcher = Mock()
        self.launcher.state.return_value = dict(files=["A", "B"], enabled=True, loading=None)
        self.job = jobs.Job(self.launcher)
        self.data = dict(source="transcript", model="A", grader="B", sample=2,
                         history=[dict(user="Hello", assistant="Hi")],
                         questions=[dict(question=str(i), expected="yes") for i in range(4)])
        for target, value in [("sweetspot_job.RESULTS", Path(folder.name)), ("memory_dashboard.search", self.job),
                              ("llm.models", Mock(return_value=["served"])), ("evaluation.evaluate", Mock(side_effect=self.reply))]:
            stub = patch(target, value)
            self.addCleanup(stub.stop)
            self.evaluate = stub.start()
        self.addCleanup(self.job.close)

    def reply(self, payload, options):
        if payload["action"] == "answer":
            return dict(answer="yes", inputTokens=len(payload["prompt"]))
        return dict(correct=True)

    def request(self, path="sweetspot", data=None):
        handler = dashboard.MemoryHandler.__new__(dashboard.MemoryHandler)
        body = json.dumps(data).encode()
        handler.server = Mock(server_port=8768)
        handler.command = "GET" if data is None else "POST"
        handler.path = "/" + path
        handler.headers = {"Host": "localhost:8768", "X-Editor": "1", "Content-Length": str(len(body))}
        handler.rfile, handler.respond = io.BytesIO(body), Mock()
        handler.handle_request()
        return handler.respond.call_args.args

    def wait(self, state):
        with self.job.lock:
            worker = self.job.thread
        if worker:
            worker.join(5)
        result = self.job.snapshot()
        self.assertEqual(result["state"], state, result)
        return result

    def test_click_resume_and_rescore(self):
        self.request("sweetspot-start", self.data)
        ready = self.wait("ready")
        self.assertGreater(ready["coarse"]["missing"], 0)
        self.assertIsNone(ready["detailed"])
        self.assertEqual(self.request()[0]["coarse"], ready["coarse"])
        self.launcher.change.assert_called_with(None)
        self.request("sweetspot-continue", dict(margin=6))
        done = self.wait("done")
        self.assertEqual(done["margin"], 6)
        self.assertTrue(done["detailed"]["held_out"])
        self.evaluate.reset_mock()
        self.launcher.change.reset_mock()
        self.job.proceed(dict(margin=8, point_worth=9, recompute=True))
        self.assertEqual(self.wait("done")["margin"], 8)
        self.job.start(self.data)
        self.wait("ready")
        self.job.proceed({})
        self.wait("done")
        self.evaluate.assert_not_called()
        self.launcher.change.assert_not_called()
        self.assertEqual(len(list(jobs.RESULTS.glob("*.json"))), 1)

    def test_independent_files_and_stop_here(self):
        for source in ("benchmark", "demos"):
            with self.job.model_access(), self.assertRaises(jobs.Busy):
                self.job.start(dict(self.data, source=source))
        for setup in (self.data, dict(self.data, grader="A"),
                      dict(self.data, questions=[dict(question="Different", expected="yes")])):
            self.job.start(setup)
            snapshot = self.wait("ready")
            path = jobs.RESULTS / (snapshot["fingerprint"][:16] + ".json")
            self.assertEqual(json.loads(path.read_text())["fingerprint"], snapshot["fingerprint"])
            self.job.stop()
            self.wait("stopped")
            self.assertEqual(self.request("sweetspot-continue", {})[1], 409)
        self.assertEqual(len(list(jobs.RESULTS.glob("*.json"))), 3)

    def test_new_rate_needs_click(self):
        def reply(payload, options):
            progress = self.job.snapshot()["progress"]
            if payload["action"] == "answer":
                return dict(answer="yes" if progress["rate"] >= 80 else "no", inputTokens=len(payload["prompt"]))
            return dict(correct=payload["answer"] == "yes")

        self.evaluate.side_effect = reply
        self.job.start(self.data)
        self.wait("ready")
        self.job.proceed({})
        first = self.wait("done")["detailed"]
        self.assertEqual(first["safe"], 80)
        self.evaluate.reset_mock()
        self.job.proceed(dict(margin=100))
        changed = self.wait("done")["detailed"]
        self.assertTrue(changed["needs_check"])
        self.evaluate.assert_not_called()
        self.job.proceed({})
        checked = self.wait("done")["detailed"]
        self.assertTrue(checked["held_out"][changed["safe"]]["within_margin"])
        self.assertFalse(checked["needs_check"])
        self.assertEqual(self.evaluate.call_count, 2)

    def test_same_model_loads_again_for_detailed_search(self):
        self.job.start(dict(self.data, grader="A"))
        self.wait("ready")
        self.launcher.change.reset_mock()
        self.job.proceed({})
        self.wait("done")
        self.assertEqual([call.args[0] for call in self.launcher.change.call_args_list], ["A", None])

    def test_margin_change_updates_range_before_detailed_search(self):
        def reply(payload, options):
            if payload["action"] == "answer":
                return dict(answer="yes" if self.job.snapshot()["progress"]["rate"] >= 80 else "no", inputTokens=9)
            return dict(correct=payload["answer"] == "yes")

        self.evaluate.side_effect = reply
        self.job.start(self.data)
        self.assertEqual(self.wait("ready")["coarse"]["safe"], 80)
        self.job.proceed(dict(margin=100))
        done = self.wait("done")
        self.assertEqual(done["coarse"]["safe"], 20)
        self.assertEqual(min(done["detailed"]["rows"]), done["coarse"]["range"][0])

    def test_stop_during_load(self):
        started = threading.Event()

        def change(key, context=None, cancel=None):
            if key:
                started.set()
                cancel.wait(3)
                raise ValueError("Cancelled")

        self.launcher.change.side_effect = change
        self.job.start(self.data)
        self.assertTrue(started.wait(2))
        self.assertEqual(self.job.snapshot()["state"], "loading")
        self.job.stop()
        self.wait("stopped")
        self.evaluate.assert_not_called()

    def test_stop_and_block(self):
        started, release = threading.Event(), threading.Event()

        def reply(payload, options):
            started.set()
            release.wait(3)
            return self.reply(payload, options)

        self.evaluate.side_effect = reply
        self.job.start(self.data)
        try:
            self.assertTrue(started.wait(2))
            state = self.request()[0]
            self.assertEqual(state["progress"]["action"], "answer")
            state["progress"].clear()
            self.assertTrue(self.job.snapshot()["progress"])
            for path in ("load-model", "unload-model", "evaluate", "answer", "graph-extract", "graph",
                         "strategy-suggest", "sweetspot-start", "sweetspot-continue"):
                self.assertEqual(self.request(path, dict(model="A", planner=dict(provider="local"))),
                                 (dict(error="Sweet spot search is running. Stop it first."), 409))
            self.request("sweetspot-stop", {})
        finally:
            release.set()
        self.wait("stopped")
        self.assertEqual(self.evaluate.call_count, 1)
        self.launcher.change.assert_called_with(None)

    def test_errors(self):
        self.evaluate.side_effect = ValueError("broken")
        self.job.start(self.data)
        self.assertIn("broken", self.wait("error")["error"])
        self.launcher.change.assert_called_with(None)

    def test_validation(self):
        for change in [dict(source="bad"), dict(model="a"), dict(grader=""), dict(sample=True),
                       dict(context=511), dict(point_worth=float("inf")), dict(margin=-1),
                       dict(questions=[]), dict(questions=[dict(question="a", expected="b", turn=2)]),
                       dict(history=[])]:
            self.assertEqual(self.request("sweetspot-start", dict(self.data, **change))[1], 400)
        self.launcher.state.return_value["loading"] = "A"
        self.assertEqual(self.request("sweetspot-start", self.data)[1], 409)
        self.assertEqual(self.request("sweetspot-continue", {})[1], 409)
        self.evaluate.assert_not_called()
