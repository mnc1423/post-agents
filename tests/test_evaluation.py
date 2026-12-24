import json
import unittest
from unittest.mock import patch

from evaluation import evaluate, questions


class EvaluationTests(unittest.TestCase):
    @patch("llm.request")
    def test_local_truncation_in_each_action(self, request):
        request.return_value = {"choices": [{"finish_reason": "length", "message": {"content": "Partial"}}]}
        options = dict(provider="local", model="test")
        for data in (
            dict(action="questions", source="City: Seoul", count=1, difficulty="easy"),
            dict(action="answer", prompt="Which city?"),
            dict(action="grade", question="Which city?", expected="Seoul", answer="Paris"),
        ):
            with self.subTest(action=data["action"]), self.assertRaisesRegex(ValueError, "truncated"):
                evaluate(data, options)

    @patch("evaluation.llm.complete")
    def test_generation_uses_original_and_checks_evidence(self, complete):
        item = dict(question="Which city?", expected="Seoul", quote="City: Seoul")
        source = "City:\r\n  Seoul"
        complete.return_value = json.dumps([{}, dict(item, quote="city: Seoul"), item,
                                             dict(item, question="which  CITY?")])
        result = evaluate(dict(action="questions", source=source, count=4, difficulty="easy",
                               temperature=1, llm=dict(temperature=2)), dict(temperature=2))
        self.assertEqual(result, dict(questions=[dict(item, quote=source)], dropped=[
            "missing question, reference or quote", "unsupported quote", "duplicate question",
        ]))
        self.assertEqual(json.loads(complete.call_args.args[1]), {"source": source})
        self.assertNotIn("temperature", complete.call_args.args[0])

    @patch("evaluation.llm.complete")
    def test_question_count_and_invalid_batches(self, complete):
        item = dict(question="Which city?", expected="Seoul", quote="City: Seoul")
        complete.return_value = json.dumps([item])
        self.assertEqual(questions({}, item["quote"], 2, "easy"),
                         dict(questions=[item], dropped=["model returned too few questions"]))
        complete.return_value = json.dumps([item, dict(item, question="Name the city.")])
        self.assertEqual(questions({}, item["quote"], 1, "easy"),
                         dict(questions=[item], dropped=["over requested count"]))
        for response, message in (({}, "Expected an array"), ([], "No valid questions"),
                                  ([dict(item, quote="City, Seoul")], "No valid questions")):
            with self.subTest(response=response), self.assertRaisesRegex(ValueError, message):
                complete.return_value = json.dumps(response)
                questions({}, item["quote"], 1, "easy")

    @patch("evaluation.llm.complete")
    def test_answer_is_blind_and_exact_match_is_local(self, complete):
        complete.return_value = "Seoul"
        data = dict(action="answer", prompt="Which city?", expected="Seoul", question="Which city?",
                    temperature=1, llm=dict(temperature=2))
        result = evaluate(data, dict(temperature=2))
        self.assertNotIn("Seoul", str(complete.call_args))
        self.assertEqual(complete.call_args.args[0]["temperature"], 0)
        data.update(action="grade", answer=result["answer"])
        self.assertTrue(evaluate(data, {})["correct"])
        complete.assert_called_once()

    @patch("evaluation.llm.complete")
    def test_strict_verdict(self, complete):
        data = dict(action="grade", question="Which city?", expected="Seoul", answer="Paris",
                    temperature=1, llm=dict(temperature=2))
        complete.return_value = '{"correct":false,"reason":"Different city"}'
        self.assertFalse(evaluate(data, dict(temperature=2))["correct"])
        self.assertEqual(complete.call_args.args[0]["temperature"], 0)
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
        data = dict(action="answer", prompt="Which city?", answer_temperature=0.7, seed=2)
        self.assertEqual(evaluate(data, {})["inputTokens"], 42)
        self.assertEqual(complete.call_args.args[0],
                         dict(temperature=0.7, seed=2, reject_truncated=True))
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
