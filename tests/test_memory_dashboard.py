import io
import json
import select
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from memory_dashboard import DEMO, DEMO_FILES, HARBOR, MemoryHandler, compare, parse
from preprocessing.sliding_window.agent import excerpt, shorten


class MemoryDashboardTests(unittest.TestCase):
    @patch("llm.request")
    def test_answer_limit(self, request):
        def post(action="answer", **fields):
            body = json.dumps(dict(llm=dict(model="test"), prompt="City?", action=action, **fields)).encode()
            handler = MemoryHandler.__new__(MemoryHandler)
            handler.server = Mock(server_port=8768)
            handler.command, handler.path = "POST", "/evaluate"
            handler.headers = {"Host": "localhost:8768", "X-Editor": "1", "Content-Length": str(len(body))}
            handler.rfile, handler.respond = io.BytesIO(body), Mock()
            handler.do_POST()
            return handler.respond.call_args.args

        request.return_value = dict(choices=[dict(finish_reason="stop", message=dict(content="Seoul"))])
        for fields, limit in (({}, 1000), (dict(max_tokens=1), 1), (dict(max_tokens=32768), 32768)):
            self.assertEqual(post(**fields)[0]["answer"], "Seoul")
            self.assertEqual(request.call_args.args[2]["max_tokens"], limit)
        request.reset_mock()
        for bad in (0, -1, 32769, True, 1.5, None, "3"):
            self.assertEqual(post(max_tokens=bad)[1], 400)
        request.assert_not_called()
        for usage, message in (({}, "context window"), (dict(completion_tokens=3), "truncated its response"),
                               (dict(completion_tokens=8), "The answer reached the 8-token limit.")):
            request.return_value = dict(choices=[dict(finish_reason="length")], usage=usage)
            response, status = post(max_tokens=8)
            self.assertEqual(status, 400)
            self.assertIn(message, response["error"])
        with patch("memory_dashboard.evaluate", return_value={}) as evaluate:
            for action in ("grade", "questions"):
                post(action=action, max_tokens=0)
                self.assertNotIn("max_tokens", evaluate.call_args.args[1])

    def test_reduce_endpoint(self):
        turn = dict(user="가", assistant="OK")
        for history, keep, limit, status in (([turn], 100, None, 200), ([], 80, None, 400),
                                             ([turn], True, None, 400), ([turn], "auto", 1, 200),
                                             ([turn], "auto", False, 400), ([turn], 80, 1, 400)):
            body = json.dumps(dict(history=history, keep=keep, limit=limit)).encode()
            handler = MemoryHandler.__new__(MemoryHandler)
            handler.server = Mock(server_port=8768)
            handler.command, handler.path = "POST", "/reduce"
            handler.headers = {"Host": "localhost:8768", "X-Editor": "1", "Content-Length": str(len(body))}
            handler.rfile, handler.respond = io.BytesIO(body), Mock()
            handler.do_POST()
            args = handler.respond.call_args.args
            if status == 200 and limit:
                self.assertEqual(args[0]["reason"], "limit")
                self.assertLessEqual(args[0]["after"], limit)
            elif status == 200:
                self.assertEqual(args[0]["text"], "User: 가\nAssistant: OK")
            else:
                self.assertEqual(args[1], status)

    @patch("memory_dashboard.launcher")
    def test_load_model_context(self, launcher):
        for data, context in ((dict(key="test"), 4096), (dict(key="test", context=8192), 8192)):
            with self.subTest(data=data):
                body = json.dumps(data).encode()
                handler = MemoryHandler.__new__(MemoryHandler)
                handler.server = Mock(server_port=8768)
                handler.command, handler.path = "POST", "/load-model"
                handler.headers = {"Host": "localhost:8768", "X-Editor": "1", "Content-Length": str(len(body))}
                handler.rfile, handler.respond = io.BytesIO(body), Mock()
                handler.do_POST()
                launcher.change.assert_called_once_with("test", context=context)
                handler.respond.assert_called_once_with(dict(ok=True))
                launcher.reset_mock()

    @patch("llm.request")
    def test_local_truncation_without_output_limit(self, request):
        request.return_value = {"choices": [{"finish_reason": "length", "message": {"content": "Partial"}}]}
        for path, data in (
            ("/answer", dict(model="test", prompt="Which city?")),
            ("/graph-extract", dict(model="test", first_turn=1,
                                    turns=[dict(user="City: Seoul", assistant="OK")])),
            ("/graph", dict(model="test", files=[dict(name="source.txt", text="City: Seoul")])),
        ):
            with self.subTest(path=path):
                body = json.dumps(data).encode()
                handler = MemoryHandler.__new__(MemoryHandler)
                handler.server = Mock(server_port=8768)
                handler.command, handler.path = "POST", path
                handler.headers = {"Host": "localhost:8768", "X-Editor": "1", "Content-Length": str(len(body))}
                handler.rfile, handler.respond = io.BytesIO(body), Mock()
                handler.do_POST()
                response, status = handler.respond.call_args.args
                self.assertEqual(status, 400)
                self.assertIn("truncated", response["error"])
                self.assertNotIn("max_tokens", request.call_args.args[2])

    @patch("llm.request")
    def test_conversation_graph_endpoints(self, request):
        item = dict(subject="City", relation="is", object="Seoul", quote="City: Seoul")
        request.return_value = {"choices": [{"finish_reason": "stop",
                                             "message": {"content": json.dumps([item])}}]}

        def post(path, data):
            body = json.dumps(data).encode()
            handler = MemoryHandler.__new__(MemoryHandler)
            handler.server = Mock(server_port=8768)
            handler.command, handler.path = "POST", path
            handler.headers = {"Host": "localhost:8768", "X-Editor": "1", "Content-Length": str(len(body))}
            handler.rfile, handler.respond = io.BytesIO(body), Mock()
            handler.do_POST()
            handler.respond.assert_called_once()
            return handler.respond.call_args.args

        facts = [dict(item, turn=7, speaker="user")]
        self.assertEqual(post("/graph-extract", dict(
            turns=[dict(user="City: Seoul", assistant="OK")], first_turn=7, model="test",
            provider="remote",
        )), (dict(facts=facts, skipped=[]),))
        self.assertEqual(request.call_args.args[0], dict(provider="local", model="test", reject_truncated=True))
        self.assertEqual(post("/graph-merge", dict(facts=facts))[0]["facts"], facts)
        self.assertEqual(post("/graph-merge", dict(facts=[None]))[1], 400)
        data = dict(history=[dict(user="City: Seoul", assistant="OK")]*7, facts=facts,
                    level="custom", question="City?", limit=100, recent=0, quotes=False)
        self.assertEqual(post("/graph-context", data)[0]["context"], "Facts:\nCity is Seoul [t7]")
        for invalid in (dict(history=[]), dict(facts=[None]), dict(question=""), dict(limit=True),
                        dict(quotes=1), dict(recent=51), dict(level="other")):
            self.assertEqual(post("/graph-context", {**data, **invalid})[1], 400)
        request.assert_called_once()

    def test_demo(self):
        turns = parse(DEMO.read_text())
        self.assertEqual(len(turns), 22)
        self.assertIn("twelve companies", turns[10]["user"])
        self.assertNotIn("End of demo", turns[-1]["assistant"])
        with self.assertRaises(ValueError):
            parse("Turn 01 — User\nHi\nTurn 02 — Agent\nHello")

    def test_harbor_corrections_and_cutoff(self):
        pairs = parse(HARBOR.read_text(encoding="utf8"))
        self.assertEqual(len(pairs), 52)
        settings = dict(dictionary_summary=dict(enabled=True))
        data = dict(history=pairs[:14], prompt="Which venue?", settings=settings)
        early = compare(data)
        self.assertIn("Pier Warehouse", early["optimized"])
        self.assertNotIn("Beacon Hall", early["original"])
        data["history"] = pairs
        final = compare(data)
        self.assertIn("Beacon Hall", final["optimized"])
        self.assertIn("North ramp", final["optimized"])
        self.assertNotIn("East courtyard", final["optimized"])
        self.assertNotIn("Pier Warehouse", final["optimized"])
        self.assertIn("Pier Warehouse", final["original"])

    def test_same_question_separate_histories(self):
        turns = parse("Turn 1 - User\r\nCity: Seoul\r\nTurn 1 - Assistant\r\nOK\r\n"
                      "Turn 2 - User\nHi\nTurn 2 - Agent\nHello")
        data = dict(history=turns, prompt="Which city?", settings={})
        result = compare(data)
        self.assertEqual(result["optimized"], data["prompt"])
        self.assertIn("City: Seoul", result["original"])
        data["settings"] = dict(sliding_window=dict(enabled=True, max_messages=2))
        window = compare(data)
        self.assertEqual(window["original"], result["original"])
        self.assertNotIn("Seoul", window["optimized"])
        self.assertIn("Hello", window["optimized"])
        data["settings"]["dictionary_summary"] = dict(enabled=True)
        both = compare(data)
        self.assertEqual(both["facts"], 1)
        self.assertIn("Seoul", both["optimized"])
        self.assertTrue(both["optimized"].endswith(data["prompt"]))

    def test_keep_all_dictionary_facts(self):
        facts = dict(enabled=True, max_tokens=1)
        data = dict(history=[
            dict(user="City: Madrid\nProject: Atlas", assistant="Color: green"),
            dict(user="City: Seoul", assistant="OK")],
            prompt="Where?", settings=dict(budget=4, dictionary_summary=facts))
        self.assertEqual(compare(data)["facts"], 0)
        facts["keep_all"] = True
        result = compare(data)
        self.assertEqual(result["facts"], 2)
        self.assertGreater(result["after"], 4)
        self.assertIn("Seoul", result["optimized"])
        self.assertIn("Atlas", result["optimized"])
        self.assertNotIn("Madrid", result["optimized"])
        self.assertNotIn("green", result["optimized"])
        data["settings"].update(budget=64, sliding_window=dict(enabled=True, max_messages=2))
        hybrid = compare(data)
        self.assertEqual((hybrid["retained"], hybrid["facts"]), (1, 1))
        self.assertEqual(hybrid["optimized"].count("Seoul"), 1)
        self.assertNotIn("Madrid", hybrid["optimized"])
        facts["keep_all"] = "false"
        with self.assertRaises(ValueError):
            compare(data)

    def test_oversized_newest_turn_is_shortened(self):
        for name in ("/harbor-extended", "/production-migration"):
            history = parse(DEMO_FILES[name].read_text(encoding="utf8"))
            window = dict(enabled=True, max_tokens=1024, max_messages=8)
            settings = dict(budget=1024, sliding_window=window)
            data = dict(history=history, prompt="What is the plan?", settings=settings)
            with self.subTest(name):
                self.assertEqual(compare(data)["retained"], 0)
                window["shorten_newest"] = True
                settings["dictionary_summary"] = dict(enabled=True, max_tokens=256, cite_turns=True)
                result = compare(data)
                self.assertEqual((result["retained"], result["shortened"]), (1, True))
                self.assertLessEqual(result["after"], 1024)
                self.assertIn("[…]", result["optimized"])
                self.assertIn("\nAssistant: ", result["optimized"])
                self.assertEqual("[turn 1]" in result["optimized"], name == "/harbor-extended")

    def test_newest_excerpt_takes_priority_over_facts(self):
        history = [dict(user="City: Seoul", assistant="OK"),
                   dict(user="Actually, we moved to Paris. " + "word " * 300, assistant="OK")]
        for budget, facts in ((80, 0), (100, 1)):
            settings = dict(budget=budget, sliding_window=dict(enabled=True, shorten_newest=True),
                            dictionary_summary=dict(enabled=True, cite_turns=True))
            result = compare(dict(history=history, prompt="Where?", settings=settings))
            self.assertTrue(result["shortened"])
            self.assertIn("moved to Paris", result["optimized"])
            self.assertEqual(result["facts"], facts)
            self.assertLessEqual(result["after"], budget)

    def test_facts_from_a_shortened_turn_stay_in_the_dictionary(self):
        history = [dict(user="word " * 400 + "\nCity: Seoul\n" + "word " * 400, assistant="OK")]
        data = dict(history=history, prompt="Where?", settings=dict(
            budget=256, sliding_window=dict(enabled=True, shorten_newest=True),
            dictionary_summary=dict(enabled=True)))
        result = compare(data)
        self.assertTrue(result["shortened"])
        self.assertIn('"city": "Seoul"', result["optimized"])
        self.assertLessEqual(result["after"], 256)

    def test_excerpt_limits(self):
        self.assertEqual(excerpt("short", 5), "short")
        self.assertEqual(shorten(dict(user="a " * 500, assistant="b"), 50), "")
        numbers = " ".join(str(n) for n in range(10000, 10400))
        for text in (numbers, "서울 회의 " * 200, "漢字" * 400 + "\n" + "漢字" * 400):
            for limit in range(20, 300, 7):
                result = excerpt(text, limit)
                self.assertLessEqual(len(result.encode()), limit)
                if text is numbers:
                    self.assertLessEqual(set(result.split()) - {"[…]"}, set(numbers.split()))
        # Text without spaces must not be dropped back to its last line break.
        self.assertGreater(len(excerpt("漢字\n" + "漢字" * 400, 600)), 180)

    def test_prose_corrections_are_visible_beside_cited_facts(self):
        history = parse(DEMO_FILES["/corrections"].read_text(encoding="utf8"))
        settings = dict(dictionary_summary=dict(enabled=True, cite_turns=True))
        facts = compare(dict(history=history, prompt="Where?", settings=settings))["optimized"]
        self.assertIn("2 pm", history[9]["user"])
        self.assertNotIn(":", history[9]["user"])
        self.assertNotIn("[turn 10]", facts)
        # The rule-based dictionary misses prose, so its facts must show their age.
        self.assertIn("Pier 9 [turn 1]", facts)
        self.assertIn("36 [turn 12]", facts)
        self.assertNotIn("Hall 4", facts)
        settings["sliding_window"] = dict(enabled=True, max_messages=18)
        both = compare(dict(history=history, prompt="Where?", settings=settings))["optimized"]
        self.assertIn("Recent conversation (turns 4–12):", both)
        self.assertIn("moving to Hall 4", both)

    @unittest.skipUnless(hasattr(signal, "SIGHUP"), "SIGHUP is unavailable")
    def test_sighup_runs_cleanup_despite_repeated_signals(self):
        self.check_signal_cleanup()

    @unittest.skipUnless(hasattr(signal, "SIGHUP"), "SIGHUP is unavailable")
    def test_inherited_ignored_sighup_stays_ignored(self):
        self.check_signal_cleanup(ignore_hup=True)

    def check_signal_cleanup(self, ignore_hup=False):
        script = """
import signal
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch
import memory_dashboard as dashboard

class Launcher:
    def close(self):
        print("cleanup started", flush=True)
        sys.stdin.readline()
        Path(sys.argv[1]).touch()

dashboard.launcher = Launcher()
with patch.object(dashboard, "ThreadingHTTPServer", return_value=MagicMock()) as server:
    def handle_request():
        if sys.argv[2] == "True":
            assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
        time.sleep(.02)

    server.return_value.__enter__.return_value.handle_request.side_effect = handle_request
    dashboard.main()
"""
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "closed"
            args = [sys.executable, "-c", script, str(marker), str(ignore_hup)]
            if ignore_hup:
                args = [sys.executable, "-c", """
import os
import signal
import sys
signal.signal(signal.SIGHUP, signal.SIG_IGN)
os.execv(sys.executable, sys.argv[1:])
""", *args]
            with subprocess.Popen(args,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
                try:
                    self.assertTrue(select.select([proc.stdout], [], [], 2)[0])
                    self.assertTrue(proc.stdout.readline().startswith("Open "))
                    proc.send_signal(signal.SIGHUP)
                    if ignore_hup:
                        self.assertFalse(select.select([proc.stdout], [], [], .1)[0])
                        proc.send_signal(signal.SIGTERM)
                    self.assertTrue(select.select([proc.stdout], [], [], 2)[0])
                    self.assertEqual(proc.stdout.readline().strip(), "cleanup started")
                    for signum in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
                        proc.send_signal(signum)
                    proc.stdin.write("\n")
                    proc.stdin.flush()
                    self.assertEqual(proc.wait(timeout=2), 0)
                    self.assertTrue(marker.exists())
                finally:
                    if proc.poll() is None:
                        proc.kill()
