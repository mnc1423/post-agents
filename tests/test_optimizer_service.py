# Compare the HTTP service with native optimization and verify outage behavior.
import os
import unittest
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch
from urllib.request import urlopen

from dashboard import generate_post, load, prepare
from memory_dashboard import compare
from preprocessing.server import Handler


class OptimizerServiceTests(unittest.TestCase):
    @patch("llm.complete", return_value="Done")
    def test_remote_preview_generation_and_budget_error(self, complete):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}"
        with urlopen(url + "/health", timeout=2) as response:
            self.assertEqual(response.status, 200)
        chain = load()
        chain["optimizer"]["enabled"] = True
        data = dict(chain=chain, review=False, prompt="Lunch?", context="서울\n\n서울", llm={})
        memory = dict(history=[dict(user="Hello", assistant="Hi")], prompt="Q",
                      settings=dict(sliding_window=dict(enabled=True)))
        with patch.dict(os.environ, OPTIMIZER_URL=""):
            expected = prepare(data)[0]
            expected_memory = compare(memory)
        with patch.dict(os.environ, OPTIMIZER_URL=url):
            with patch("preprocessing.client.urlopen", wraps=urlopen) as request:
                self.assertEqual(compare(memory), expected_memory)
                request.assert_called_once()
            preview = prepare(data)[0]
            self.assertEqual(preview["prompt"], expected["prompt"])
            self.assertEqual(preview["changes"], expected["changes"])
            generate_post(data)
            chain["optimizer"]["budget"] = 1
            with self.assertRaises(ValueError):
                generate_post(data)
            complete.assert_called_once_with({}, preview["prompt"], "")

    @patch.dict(os.environ, OPTIMIZER_URL="http://optimizer:8767")
    @patch("preprocessing.client.urlopen", side_effect=OSError)
    @patch("llm.complete")
    def test_outage_and_bypass(self, complete, request):
        chain = load()
        data = dict(chain=chain, review=False, prompt="Q", llm={})
        chain["optimizer"]["enabled"] = True
        with self.assertRaisesRegex(OSError, "optimizer unavailable"):
            generate_post(data)
        complete.assert_not_called()
        chain["optimizer"]["enabled"] = False
        generate_post(data)
        request.assert_called_once()
        complete.assert_called_once_with({}, "Q", "")
