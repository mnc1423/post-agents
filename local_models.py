"""Manage one dashboard-owned llama.cpp process."""
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path

import llm


DEFAULTS = ("http://127.0.0.1:1234/v1", "http://localhost:1234/v1")


DEFAULT_CONTEXT = 4096


def downloads():
    home = Path.home()
    cache = Path(os.getenv("HF_HOME", home / ".cache/huggingface"))
    hub = Path(os.getenv("HF_HUB_CACHE", cache / "hub")).expanduser()
    files = {}
    for root, pattern in [(hub, "models--*/snapshots/**/*.gguf"), (home / "models", "**/*.gguf")]:
        for path in sorted(root.glob(pattern)):
            name = path.name.lower()
            shard = re.search(r"-(\d+)-of-\d+\.gguf$", name)
            if "mmproj" in name or (shard and int(shard[1]) != 1) or not path.is_file():
                continue
            key = str(path.relative_to(root))
            files[key] = path
    return files


class LocalServer:
    def __init__(self):
        self.lock = threading.Lock()
        self.closing = threading.Event()
        self.child = self.key = self.context = None

    def state(self):
        with self.lock:
            if self.child and self.child.poll() is not None:
                self.child = self.key = None
            return dict(files=list(downloads()), active=self.key, context=self.context if self.child else None,
                        enabled=llm.LOCAL_BASE in DEFAULTS)

    def _stop(self):
        if self.child:
            self.child.terminate()
            try:
                self.child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
            self.child = self.key = None

    def close(self):
        self.closing.set()
        with self.lock:
            self._stop()

    def change(self, key, context=DEFAULT_CONTEXT):
        if type(context) is not int or not 512 <= context <= 1_048_576:
            raise ValueError("Choose a context size from 512 to 1,048,576 tokens.")
        if not self.lock.acquire(blocking=False):
            raise ValueError("Model controls are busy. Refresh and try again.")
        try:
            if self.closing.is_set():
                raise ValueError("Dashboard is shutting down.")
            if key is None:
                self._stop()
                return
            if llm.LOCAL_BASE not in DEFAULTS:
                raise ValueError("Use the default local endpoint to launch models.")
            path = downloads().get(key)
            if not path:
                raise ValueError("Model unavailable. Refresh the list.")
            if self.child and (self.key, self.context) == (key, context) and self.child.poll() is None:
                return
            home = Path.home()
            folder = home / ".local/llama-b13435"
            binary = folder / "llama-server"
            if not os.access(binary, os.X_OK):
                raise ValueError(f"Missing executable {binary}")
            self._stop()
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    probe.bind(("127.0.0.1", 1234))
                except OSError as exc:
                    raise ValueError("Port 1234 is busy. Stop the external server first.") from exc
            libs = [folder, folder / "runtime/nvidia/cu13/lib",
                    home / "miniconda3/envs/qwen-vllm/lib/python3.13/site-packages/nvidia/cu13/lib",
                    "/usr/lib/wsl/lib"]
            env = dict(os.environ, LD_LIBRARY_PATH=":".join(map(str, libs)))
            alias = "Qwen3.5-9B" if path.name == "Qwen3.5-9B-Q4_K_M.gguf" else path.stem
            self.child = subprocess.Popen(
                [str(binary), "-m", str(path), "--host", "127.0.0.1", "--port", "1234",
                 "-c", str(context), "-np", "1", "-ngl", "auto", "--alias", alias, "--reasoning", "off",
                 "--cors-origins", "http://127.0.0.1:1234,http://localhost:1234"],
                cwd=folder, env=env, start_new_session=True)
            try:
                deadline = time.monotonic() + 180
                while time.monotonic() < deadline and not self.closing.wait(.4):
                    if self.child.poll() is not None:
                        raise ValueError("llama-server exited. Check the dashboard terminal for details.")
                    try:
                        if alias in llm.models(dict(provider="local")):
                            self.key, self.context = key, context
                            return
                    except (ValueError, OSError, KeyError):
                        pass
                raise ValueError("Model startup timed out or was cancelled.")
            except BaseException:
                self._stop()
                raise
        finally:
            self.lock.release()
