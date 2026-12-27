import tempfile
import unittest
from concurrent.futures import Future
from threading import Event, Thread
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import local_models


class LocalModelsTest(unittest.TestCase):
    def test_discovery(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Path, "home", return_value=Path(folder)), \
                patch.dict("os.environ", {"HF_HUB_CACHE": folder}):
            root = Path(folder) / "models--test/snapshots/revision"
            root.mkdir(parents=True)
            for name in ("model.gguf", "mmproj.gguf", "a-00001-of-00002.gguf", "a-00002-of-00002.gguf"):
                (root / name).touch()
            self.assertEqual({p.name for p in local_models.downloads().values()},
                             {"model.gguf", "a-00001-of-00002.gguf"})

    def test_server_binary(self):
        def make(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o755)
            return path

        with tempfile.TemporaryDirectory() as folder, patch.object(Path, "home", return_value=Path(folder)), \
                patch.dict("os.environ", {"PATH": folder + "/bin"}, clear=True):
            self.assertIsNone(local_models.server_binary())
            self.assertIn("LLAMA_SERVER", local_models.LocalServer().state()["problem"])
            found = make(Path(folder) / "bin/llama-server")
            self.assertEqual(local_models.server_binary(), found.resolve())
            for build in ("b9999", "b13435", "bnew"):
                make(Path(folder) / f".local/llama-{build}/llama-server")
            self.assertEqual(local_models.server_binary().parent.name, "llama-b13435")
            chosen = make(Path(folder) / "custom/llama-server")
            with patch.dict("os.environ", LLAMA_SERVER=str(chosen)):
                self.assertEqual(local_models.server_binary(), chosen.resolve())
                chosen.chmod(0o644)
                self.assertIsNone(local_models.server_binary())
            self.assertEqual(local_models.LocalServer().state()["problem"], "")

    @patch.object(local_models.llm, "LOCAL_BASE", local_models.DEFAULTS[0])
    @patch.object(local_models, "downloads", return_value={})
    def test_unknown_file_leaves_running_model_alone(self, files):
        server = local_models.LocalServer()
        child = server.child = Mock()
        with self.assertRaises(ValueError):
            server.change("/tmp/unknown.gguf")
        child.terminate.assert_not_called()
        server.close()
        child.terminate.assert_called_once()
        child.wait.assert_called_once()

    @patch.object(local_models.llm, "LOCAL_BASE", local_models.DEFAULTS[0])
    @patch.object(local_models, "downloads", return_value={"model": Path("model.gguf")})
    @patch("local_models.server_binary", return_value=Path("/opt/llama/llama-server"))
    @patch("local_models.socket.socket")
    @patch("local_models.subprocess.Popen")
    def test_occupied_port(self, launch, sock, access, files):
        sock.return_value.__enter__.return_value.bind.side_effect = OSError()
        with self.assertRaisesRegex(ValueError, "busy"):
            local_models.LocalServer().change("model")
        launch.assert_not_called()


class ModelStartupTest(unittest.TestCase):
    def setUp(self):
        self.server = local_models.LocalServer()
        self.child = Mock()
        self.child.poll.return_value = None
        self.release_probe = Event()
        self.probing = Event()
        for target, value in (
            ("llm.LOCAL_BASE", local_models.DEFAULTS[0]),
            ("downloads", Mock(return_value={"model": Path("model.gguf")})),
            ("server_binary", Mock(return_value=Path("/opt/llama/llama-server"))),
            ("socket.socket", MagicMock()),
            ("subprocess.Popen", Mock(return_value=self.child)),
            ("llm.models", Mock(side_effect=self.probe)),
        ):
            mock = patch("local_models." + target, value)
            mock.start()
            self.addCleanup(mock.stop)
        self.addCleanup(self.server.close)
        self.addCleanup(self.release_probe.set)

    def probe(self, options):
        self.probing.set()
        self.release_probe.wait(2)
        return ["model"]

    def submit(self, call, *args):
        result = Future()

        def run():
            try:
                result.set_result(call(*args))
            except BaseException as exc:
                result.set_exception(exc)

        Thread(target=run, daemon=True).start()
        return result

    def start_load(self):
        load = self.submit(self.server.change, "model")
        self.assertTrue(self.probing.wait(.5))
        return load

    def test_state_and_busy_during_load_then_success(self):
        load = self.start_load()
        self.assertEqual(self.submit(self.server.state).result(.5),
                         dict(files=["model"], active=None, loading="model", context=None, enabled=True, problem=""))
        with self.assertRaisesRegex(ValueError, "busy"):
            self.submit(self.server.change, "model").result(.5)
        self.release_probe.set()
        load.result(.5)
        self.assertEqual(self.server.state()["active"], "model")
        self.assertEqual(self.server.state()["context"], 4096)
        self.assertIsNone(self.server.state()["loading"])
        self.server.change("model")
        local_models.subprocess.Popen.assert_called_once()
        args = local_models.subprocess.Popen.call_args.args[0]
        self.assertEqual(args[args.index("-c") + 1], "4096")
        self.assertTrue(local_models.subprocess.Popen.call_args.kwargs["start_new_session"])
        self.child.poll.return_value = 1
        self.assertIsNone(self.server.state()["active"])
        self.assertIsNone(self.server.state()["context"])

    def test_context_change_restarts_same_model(self):
        self.release_probe.set()
        self.server.change("model")
        replacement = Mock()
        replacement.poll.return_value = None
        launch = local_models.subprocess.Popen
        launch.return_value = replacement
        self.server.change("model", context=8192)
        self.assertEqual(launch.call_count, 2)
        self.child.terminate.assert_called_once()
        args = launch.call_args.args[0]
        self.assertEqual(args[args.index("-c") + 1], "8192")
        self.assertEqual(self.server.state()["context"], 8192)
        self.server.change(None)
        replacement.terminate.assert_called_once()
        self.assertIsNone(self.server.state()["active"])
        self.assertIsNone(self.server.state()["context"])

    def test_invalid_context_leaves_running_model_alone(self):
        self.release_probe.set()
        self.server.change("model", context=512)
        for value in (True, False, "4096", 4096.0, None, 511, 1048577):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Context size"):
                self.server.change("model", context=value)
        self.child.terminate.assert_not_called()
        local_models.subprocess.Popen.assert_called_once()
        self.assertEqual(self.server.state(),
                         dict(files=["model"], active="model", loading=None, context=512, enabled=True, problem=""))
        self.assertIsNone(self.server.operation)

    def cancel_load(self, unload):
        load = self.start_load()
        operation = self.server.operation
        stop = self.submit(unload)
        self.assertTrue(operation.wait(.5))
        self.assertFalse(stop.done())
        self.release_probe.set()
        stop.result(.5)
        with self.assertRaisesRegex(ValueError, "cancelled"):
            load.result(.5)
        self.child.terminate.assert_called_once()
        self.child.wait.assert_called_once()
        self.assertIsNone(self.server.state()["active"])
        self.assertIsNone(self.server.state()["context"])
        self.assertIsNone(self.server.state()["loading"])

    def test_cancel_during_load(self):
        self.cancel_load(lambda: self.server.change(None))
        self.server.change("model")
        self.assertEqual(self.server.state()["active"], "model")

    def test_close_during_load(self):
        self.cancel_load(self.server.close)
        with self.assertRaisesRegex(ValueError, "shutting down"):
            self.server.change("model")

    def test_child_crashes_during_startup(self):
        self.child.poll.return_value = 1
        with self.assertRaisesRegex(ValueError, "exited"):
            self.server.change("model")
        self.child.wait.assert_called_once()
        self.assertIsNone(self.server.child)
        self.assertIsNone(self.server.state()["context"])
        self.assertIsNone(self.server.state()["loading"])

    def test_disk_scan_does_not_hold_state_lock(self):
        scanning, release = Event(), Event()
        files = local_models.downloads.return_value

        def scan():
            scanning.set()
            release.wait(2)
            return files

        local_models.downloads.side_effect = lambda: scan() if not scanning.is_set() else files
        state = self.submit(self.server.state)
        try:
            self.assertTrue(scanning.wait(.5))
            self.release_probe.set()
            self.submit(self.server.change, "model").result(.5)
        finally:
            release.set()
            state.result(.5)

    def test_state_and_busy_during_stop(self):
        self.server.child, self.server.key = self.child, "model"
        waiting, release = Event(), Event()

        def wait(timeout):
            waiting.set()
            release.wait(2)

        self.child.wait.side_effect = wait
        stop = self.submit(self.server.change, None)
        try:
            self.assertTrue(waiting.wait(.5))
            self.assertIsNone(self.submit(self.server.state).result(.5)["active"])
            with self.assertRaisesRegex(ValueError, "busy"):
                self.submit(self.server.change, "model").result(.5)
        finally:
            release.set()
            stop.result(.5)

    def test_cancel_before_popen(self):
        binding, release = Event(), Event()

        def bind(address):
            binding.set()
            release.wait(2)

        local_models.socket.socket.return_value.__enter__.return_value.bind.side_effect = bind
        load = self.submit(self.server.change, "model")
        try:
            self.assertTrue(binding.wait(.5))
            operation = self.server.operation
            stop = self.submit(self.server.change, None)
            self.assertTrue(operation.wait(.5))
        finally:
            release.set()
        stop.result(.5)
        with self.assertRaisesRegex(ValueError, "cancelled"):
            load.result(.5)
        local_models.subprocess.Popen.assert_not_called()
