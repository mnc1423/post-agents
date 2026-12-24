import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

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
    @patch("local_models.os.access", return_value=True)
    @patch("local_models.socket.socket")
    @patch("local_models.subprocess.Popen")
    def test_occupied_port(self, launch, sock, access, files):
        sock.return_value.__enter__.return_value.bind.side_effect = OSError()
        with self.assertRaisesRegex(ValueError, "busy"):
            local_models.LocalServer().change("model")
        launch.assert_not_called()

    @patch.object(local_models.llm, "LOCAL_BASE", local_models.DEFAULTS[0])
    @patch.object(local_models.llm, "models", return_value=["model"])
    @patch.object(local_models, "downloads", return_value={"model": Path("model.gguf")})
    @patch("local_models.os.access", return_value=True)
    @patch("local_models.socket.socket")
    @patch("local_models.subprocess.Popen")
    def test_context_size(self, launch, sock, access, files, models):
        launch.return_value.poll.return_value = None
        server = local_models.LocalServer()
        for invalid in (0, "8192", True, 2_000_000):
            with self.assertRaisesRegex(ValueError, "context size"):
                server.change("model", invalid)
        launch.assert_not_called()
        for context, launches in ((4096, 1), (4096, 1), (32768, 2)):
            server.change("model", context)
            self.assertEqual(launch.call_count, launches)
        command = launch.call_args.args[0]
        self.assertEqual(command[command.index("-c") + 1], "32768")
        self.assertEqual(server.state()["context"], 32768)
        server.close()
        self.assertIsNone(server.state()["context"])
