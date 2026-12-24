import json
import unittest
from unittest.mock import patch

from evaluation import evaluate, questions


class EvaluationTests(unittest.TestCase):
    @patch("llm.request")
    def test_truncated_answer_is_not_graded(self, request):
        import llm
        request.return_value = {"choices": [dict(finish_reason="length", message=dict(content="Partial"))]}
        options = dict(provider="local", model="test")
        with self.assertRaisesRegex(ValueError, "truncated"):
            evaluate(dict(action="answer", prompt="Q"), options)
        self.assertEqual(llm.complete(options, "Q"), "Partial")

    @patch("evaluation.llm.complete")
    def test_generation_uses_original_and_checks_evidence(self, complete):
        item = dict(question="Which city?", expected="Seoul", quote="City: Seoul")
        complete.return_value = json.dumps([item])
        self.assertEqual(questions({}, "City: Seoul", 1, "easy"), [item])
        self.assertEqual(json.loads(complete.call_args.args[1]), {"source": "City: Seoul"})
        with self.assertRaises(ValueError):
            questions({}, "City: Paris", 1, "easy")
        complete.return_value = json.dumps([item, item])
        with self.assertRaises(ValueError):
            questions({}, "City: Seoul", 2, "hard")

    @patch("evaluation.llm.complete")
    def test_answer_is_blind_and_exact_match_is_local(self, complete):
        complete.return_value = "Seoul"
        data = dict(action="answer", prompt="Which city?", expected="Seoul", question="Which city?")
        result = evaluate(data, {})
        self.assertNotIn("Seoul", str(complete.call_args))
        data.update(action="grade", answer=result["answer"])
        self.assertTrue(evaluate(data, {})["correct"])
        complete.assert_called_once()

    @patch("evaluation.llm.complete")
    def test_strict_verdict(self, complete):
        data = dict(action="grade", question="Which city?", expected="Seoul", answer="Paris")
        complete.return_value = '{"correct":false,"reason":"Different city"}'
        self.assertFalse(evaluate(data, {})["correct"])
        for invalid in ('{"correct":"false","reason":"?"}', 'invalid'):
            complete.return_value = invalid
            with self.assertRaises(ValueError):
                evaluate(data, {})

    @patch("evaluation.llm.complete")
    def test_sampling_and_measured_tokens(self, complete):
        def reply(options, prompt, system="", stats=None):
            if stats is not None:
                stats.update(inputTokens=42, outputTokens=3)
            return "Seoul"
        complete.side_effect = reply
        data = dict(action="answer", prompt="Which city?", temperature=0.7, seed=2)
        self.assertEqual(evaluate(data, {})["inputTokens"], 42)
        self.assertEqual(complete.call_args.args[0], dict(temperature=0.7, seed=2))
        for invalid in (dict(temperature=3), dict(temperature="0"), dict(temperature=True),
                        dict(temperature=float("nan")), dict(seed=-1), dict(seed=1.5)):
            with self.assertRaises(ValueError):
                evaluate(dict(data, **invalid), {})
        complete.side_effect = None
        complete.return_value = '{"correct":true,"reason":"Same city"}'
        evaluate(dict(action="grade", question="Q", expected="Seoul", answer="In Seoul", temperature=1), {})
        self.assertEqual(complete.call_args.args[0]["temperature"], 0)


class DashboardEvaluationTests(unittest.TestCase):
    @patch("evaluation.llm.complete")
    def test_only_memory_dashboard_serves_evaluation(self, complete):
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen

        from dashboard import Handler
        from memory_dashboard import MemoryHandler

        complete.return_value = "Seoul"
        for handler in (Handler, MemoryHandler):
            with self.subTest(handler=handler), ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
                thread = Thread(target=server.serve_forever, args=(0.01,))
                thread.start()
                try:
                    url = f"http://127.0.0.1:{server.server_port}/"
                    with urlopen(url, timeout=3) as response:
                        self.assertEqual(b"Batch accuracy" in response.read(), handler is MemoryHandler)
                    body = dict(action="answer", prompt="Which city?", llm=dict(provider="api", model="test"))
                    req = Request(url+"evaluate", json.dumps(body).encode(), {"X-Editor": "1"})
                    if handler is Handler:
                        with self.assertRaises(HTTPError) as error:
                            urlopen(req, timeout=3)
                        self.assertEqual(error.exception.code, 404)
                        complete.assert_not_called()
                        continue
                    with urlopen(req, timeout=3) as response:
                        self.assertEqual(json.load(response)["answer"], "Seoul")
                    self.assertEqual(complete.call_args.args[0]["provider"], "local")
                finally:
                    server.shutdown()
                    thread.join()
