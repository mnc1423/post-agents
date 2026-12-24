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

    @patch.dict("os.environ", {"GEMINI_API_KEY":"google-test", "ANTHROPIC_API_KEY":"claude-test", "HF_TOKEN":"hf-test"})
    @patch("http.client.HTTPSConnection")
    def test_provider_keys(self, connection):
        conn = connection.return_value
        reply = conn.getresponse.return_value
        reply.status = 200
        reply.read.return_value = b'{"models":[{"name":"models/demo","supportedGenerationMethods":["generateContent"]},{"name":"models/embed"}],"data":[{"id":"demo"}]}'
        for provider, header, key in [("gemini","x-goog-api-key","google-test"),
                                     ("claude","x-api-key","claude-test"),
                                     ("huggingface","Authorization","Bearer hf-test")]:
            self.assertEqual(llm.models(dict(provider=provider)), ["demo"])
            headers = conn.request.call_args.args[-1]
            self.assertEqual(headers[header],key)
            if provider != "huggingface":
                self.assertNotIn("Authorization",headers)
            self.assertNotIn(key,json.dumps(load()))
            with self.assertRaises(ValueError):
                llm.models(dict(provider=provider, base="https://other.example/v1"))

    @patch("llm.request")
    def test_gemini(self, request):
        request.return_value = {"candidates":[{"content":{"parts":[{"thought":True,"text":"omit"},{"text":"Hi"}]}}]}
        opts = dict(provider="gemini",model="models/demo")
        self.assertEqual(llm.complete(opts,"Question","Rules"),"Hi")
        _,path,payload=request.call_args.args
        self.assertEqual(path,"/models/demo:generateContent")
        self.assertEqual(payload["systemInstruction"]["parts"][0]["text"],"Rules")
        self.assertEqual(payload["contents"][0]["parts"][0]["text"],"Question")
        with self.assertRaises(ValueError):
            llm.complete(dict(opts, model="../other"),"Hi")

    @patch("llm.request")
    def test_claude(self,request):
        request.return_value={"content":[{"type":"thinking"},{"type":"text","text":"Hello"}]}
        self.assertEqual(llm.complete(dict(provider="claude",model="demo"),"Question","Rules"),"Hello")
        _,path,payload=request.call_args.args
        self.assertEqual(path,"/messages")
        self.assertEqual(payload["system"],"Rules")
        self.assertEqual(payload["messages"],[{"role":"user","content":"Question"}])

    @patch("http.client.HTTPConnection")
    def test_local_endpoint(self,connection):
        conn=connection.return_value
        reply=conn.getresponse.return_value
        reply.status=200
        reply.read.return_value=b'{"data":[]}'
        llm.models(dict(provider="local",base="http://127.0.0.1:12345",key="ignored"))
        connection.assert_called_once_with("127.0.0.1",12345,timeout=12)
        self.assertNotIn("Authorization",conn.request.call_args.args[-1])

    @patch("http.client.HTTPConnection")
    def test_local_http_error(self, connection):
        reply = connection.return_value.getresponse.return_value
        reply.status = 400
        generic = "Model server returned HTTP 400. Check the endpoint and model."
        for body, detail in (
            (b'{"error":{"message":"Prompt exceeds context size"}}', "Prompt exceeds context size"),
            (br'{"error":" model\n\u0000\t unavailable "}', "model unavailable"),
            (b'{"error":', ""),
            (b'{"error":{"message":[]}}', ""),
            (b'[]', ""),
            (b'', ""),
            (b'{"error":"' + b'x' * 1000 + b'"}', "x" * 299 + "…"),
        ):
            with self.subTest(detail=detail):
                reply.read.return_value = body
                with self.assertRaises(ValueError) as error:
                    llm.models(dict(provider="local"))
                self.assertEqual(str(error.exception), generic + (f" {detail}" if detail else ""))
                reply.read.assert_called_with(8192)

    @patch("http.client.HTTPSConnection")
    def test_remote_http_error_ignores_body(self, connection):
        reply = connection.return_value.getresponse.return_value
        reply.status = 400
        reply.read.return_value = b'{"error":"echoed-secret"}'
        with self.assertRaises(ValueError) as error:
            llm.models(dict(provider="api", key="echoed-secret"))
        self.assertEqual(str(error.exception),
                         "Model server returned HTTP 400. Check the endpoint, model and credentials.")
        reply.read.assert_not_called()

    @patch("llm.request")
    def test_editor_returns_truncated_local_reply(self, request):
        request.return_value = {"choices": [{"finish_reason": "length", "message": {"content": "Partial"}}]}
        options = dict(provider="local", model="test")
        result = generate_post(dict(llm=options, prompt="Hi", review=False, chain=load()))
        self.assertEqual(result["draft"], "Partial")

    @patch("llm.request")
    def test_local_temperature(self, request):
        request.return_value = {"choices": [{"message": {"content": "Hi"}}]}
        options = dict(provider="local", model="test")
        for extra in ({}, {"temperature": None}):
            llm.complete(dict(options, **extra), "Hi")
            self.assertEqual(request.call_args.args[2],
                             dict(model="test", messages=[{"role":"user","content":"Hi"}], stream=False))
        for temperature in (0, 0.5, 2):
            llm.complete(dict(options, temperature=temperature), "Hi")
            self.assertEqual(request.call_args.args[2]["temperature"], temperature)
        request.reset_mock()
        for temperature in (False, True, float("nan"), float("inf"), -0.1, 2.1, "0"):
            with self.subTest(temperature=temperature), self.assertRaisesRegex(ValueError, "Temperature"):
                llm.complete(dict(options, temperature=temperature), "Hi")
        request.assert_not_called()

    @patch("llm.request")
    def test_remote_temperature_is_ignored(self, request):
        request.return_value = {
            "choices": [{"message": {"content": "Hi"}}],
            "candidates": [{"content": {"parts": [{"text": "Hi"}]}}],
            "content": [{"type": "text", "text": "Hi"}],
        }
        for provider in ("api", "huggingface", "gemini", "claude"):
            with self.subTest(provider=provider):
                options = dict(provider=provider, model="test")
                llm.complete(options, "Hi")
                default = request.call_args.args[2]
                llm.complete(dict(options, temperature=False), "Hi")
                self.assertEqual(request.call_args.args[2], default)

    @patch("llm.request")
    def test_local_memory_output_limit(self, request):
        request.return_value = {"choices": [{"message": {"content": "summary"}}]}
        options = dict(provider="local", model="test", max_tokens=512)
        llm.complete(options, "notes")
        self.assertEqual(request.call_args.args[2]["max_tokens"], 512)
        llm.complete(dict(options, max_tokens=None), "notes")
        self.assertNotIn("max_tokens", request.call_args.args[2])
        with self.assertRaises(ValueError):
            llm.complete(dict(options, max_tokens=-1), "notes")
        request.return_value["choices"][0]["finish_reason"] = "length"
        with self.assertRaisesRegex(ValueError, "truncated"):
            llm.complete(options, "notes")

    @patch("llm.request")
    def test_local_sampling_and_usage(self, request):
        request.return_value = {"choices": [{"message": {"content": "Hi"}}],
                                "usage": {"prompt_tokens": 21, "completion_tokens": 2}}
        stats = {}
        options = dict(provider="local", model="test", temperature=0, seed=1)
        self.assertEqual(llm.complete(options, "Q", stats=stats), "Hi")
        payload = request.call_args.args[2]
        self.assertEqual((payload["temperature"], payload["seed"]), (0, 1))
        self.assertEqual(stats, dict(inputTokens=21, outputTokens=2))
        for seed in (-1, 1.5, True, "1", 2**31):
            with self.subTest(seed=seed), self.assertRaisesRegex(ValueError, "Seed"):
                llm.complete(dict(options, seed=seed), "Q")
        del request.return_value["usage"]
        stats = {}
        llm.complete(dict(provider="local", model="test"), "Q", stats=stats)
        self.assertNotIn("temperature", request.call_args.args[2])
        self.assertEqual(stats, {})

    @patch("llm.request")
    def test_context_limits(self, request):
        request.return_value = {"data": [dict(id="llama", meta=dict(n_ctx=4096, n_ctx_train=262144)),
                                         dict(id="vllm", max_model_len=8192), dict(id="other"),
                                         dict(id="empty", meta=None)]}
        self.assertEqual(llm.context_limits(dict(provider="local")), dict(llama=4096, vllm=8192))
