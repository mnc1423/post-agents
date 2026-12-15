import json
import unittest
from unittest.mock import patch

import llm
from dashboard import generate_post, load


class GenerationTests(unittest.TestCase):
    @patch("llm.complete", return_value="Hello")
    def test_plain(self, complete):
        result = generate_post(dict(llm={}, prompt="Hi", review=False, chain=load()))
        complete.assert_called_once_with({}, "Hi", "")
        self.assertNotIn("report", result)

    @patch("llm.complete", return_value="password=demo")
    def test_hold(self, complete):
        state = load()
        result = generate_post(dict(llm={}, prompt="Hi", review=True, chain=state))
        self.assertIn(state["configs"]["style"]["persona"], complete.call_args.args[2])
        self.assertEqual(result["report"]["decision"], "hold")
        self.assertIsNone(result["report"]["facts"])

    @patch("llm.complete")
    def test_invalid_chain(self, complete):
        with self.assertRaises(ValueError):
            generate_post(dict(llm={}, prompt="Hi", review=True, chain=dict(load(), links=[])))
        complete.assert_not_called()

    @patch("http.client.HTTPSConnection")
    def test_api(self, connection):
        conn = connection.return_value
        result = conn.getresponse.return_value
        result.status = 200
        result.read.return_value = b'{"choices":[{"message":{"content":"Hi"}}]}'
        options = dict(provider="api", model="example", base="https://example.com/v1", key="demo")
        self.assertEqual(llm.complete(options, "Hello"), "Hi")
        method, path, body, headers = conn.request.call_args.args
        self.assertEqual((method,path), ("POST","/v1/chat/completions"))
        self.assertEqual(headers["Authorization"], "Bearer demo")
        self.assertNotIn("key",json.loads(body))
        with self.assertRaises(ValueError):
            llm.models(dict(options,base="http://example.com"))

    @patch.dict("os.environ", {"API_KEY": "test-secret"})
    @patch("http.client.HTTPSConnection")
    def test_environment_key(self, connection):
        result = connection.return_value.getresponse.return_value
        result.status = 200
        result.read.return_value = b'{"data":[]}'
        self.assertNotIn("test-secret", json.dumps(load()))
        llm.models(dict(provider="api", base=llm.API_BASE))
        headers = connection.return_value.request.call_args.args[-1]
        self.assertEqual(headers["Authorization"], "Bearer test-secret")
        with self.assertRaises(ValueError):
            llm.models(dict(provider="api", base="https://other.example/v1"))
