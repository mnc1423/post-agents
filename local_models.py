"""Manage one dashboard-owned llama.cpp process."""
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import llm


NO_SERVER = ("llama-server not found. Install llama.cpp in ~/.local/llama-b<build>, add it to PATH, "
             "or set LLAMA_SERVER to its full path.")
DEFAULTS = ("http://127.0.0.1:1234/v1", "http://localhost:1234/v1")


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


def server_binary():
    """Return the llama-server to launch: LLAMA_SERVER, the newest ~/.local/llama-b* build, then PATH."""
    chosen = os.getenv("LLAMA_SERVER")
    if chosen:
        candidates = [Path(chosen).expanduser()]
    else:
        builds = [(int(match[1]), folder / "llama-server") for folder in (Path.home() / ".local").glob("llama-b*")
                  if (match := re.fullmatch(r"llama-b(\d+)", folder.name))]
        candidates = [path for _, path in sorted(builds, reverse=True)]
        if shutil.which("llama-server"):
            candidates.append(Path(shutil.which("llama-server")))
    return next((path.resolve() for path in candidates if path.is_file() and os.access(path, os.X_OK)), None)


class LocalServer:
    def __init__(self):
        self.lock = threading.Condition()
        self.closing = False
        self.operation = self.loading = None
        self.child = self.key = self.context = None

    def state(self):
        files = list(downloads())
        with self.lock:
            active = self.key
            if self.child and (active is not None or self.operation is None) and self.child.poll() is not None:
                active = None
                if self.operation is None:
                    self.child = self.key = self.context = None
            return dict(files=files, active=active, loading=self.loading,
                        context=self.context if active is not None else None,
                        enabled=llm.LOCAL_BASE in DEFAULTS,
                        problem="" if server_binary() else NO_SERVER)

    def _stop(self):
        with self.lock:
            child = self.child
            self.child = self.key = self.context = None
        if child:
            child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

    def _finish(self):
        self.operation = self.loading = None
        self.lock.notify_all()

    def _unload(self, closing=False):
        with self.lock:
            self.closing |= closing
            operation = self.operation
            if operation is not None:
                operation.set()
                # Wait for this operation even if a new one starts before we wake.
                self.lock.wait_for(lambda: self.operation is not operation)
                return
            self.operation = threading.Event()
        try:
            self._stop()
        finally:
            with self.lock:
                self._finish()

    def close(self):
        self._unload(closing=True)

    def change(self, key, context=4096, cancel=None):
        if type(context) is not int or not 512 <= context <= 1048576:
            raise ValueError("Context size must be an integer from 512 to 1048576.")
        if key is None:
            return self._unload()
        with self.lock:
            if self.closing:
                raise ValueError("Dashboard is shutting down.")
            if self.operation is not None:
                raise ValueError("Model controls are busy. Refresh and try again.")
            self.operation = cancel = cancel or threading.Event()
            self.loading = key
            previous = self.child
        try:
            self._load(key, context, cancel)
            with self.lock:
                if cancel.is_set():
                    raise ValueError("Model startup was cancelled.")
                self.key, self.context = key, context
                self._finish()
        except BaseException:
            with self.lock:
                if not cancel.is_set() and self.child is previous:
                    self._finish()
                    raise
            try:
                self._stop()
            finally:
                with self.lock:
                    cancelled = cancel.is_set()
                    self._finish()
            if cancelled:
                raise ValueError("Model startup was cancelled.") from None
            raise

    def _load(self, key, context, cancel):
        if llm.LOCAL_BASE not in DEFAULTS:
            raise ValueError("Use the default local endpoint to launch models.")
        path = downloads().get(key)
        if not path:
            raise ValueError("Model unavailable. Refresh the list.")
        if self.key == key and self.context == context and self.child.poll() is None:
            return
        home = Path.home()
        binary = server_binary()
        if not binary:
            raise ValueError(NO_SERVER)
        folder = binary.parent
        self._stop()
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", 1234))
            except OSError as exc:
                raise ValueError("Port 1234 is busy. Stop the external server first.") from exc
        libs = [folder, folder / "runtime/nvidia/cu13/lib",
                home / "miniconda3/envs/qwen-vllm/lib/python3.13/site-packages/nvidia/cu13/lib",
                "/usr/lib/wsl/lib", *filter(None, os.getenv("LD_LIBRARY_PATH", "").split(":"))]
        env = dict(os.environ, LD_LIBRARY_PATH=":".join(map(str, libs)))
        alias = "Qwen3.5-9B" if path.name == "Qwen3.5-9B-Q4_K_M.gguf" else path.stem
        if cancel.is_set():
            raise ValueError("Model startup was cancelled.")
        self.child = subprocess.Popen(
            [str(binary), "-m", str(path), "--host", "127.0.0.1", "--port", "1234",
             "-c", str(context), "-np", "1", "-ngl", "auto", "--alias", alias, "--reasoning", "off",
             "--cors-origins", "http://127.0.0.1:1234,http://localhost:1234"],
            cwd=folder, env=env, start_new_session=True)
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline and not cancel.is_set():
            if self.child.poll() is not None:
                raise ValueError("llama-server exited. Check the dashboard terminal for details.")
            try:
                ready = alias in llm.models(dict(provider="local"))
            except (ValueError, OSError, KeyError):
                ready = False
            if ready and self.child.poll() is None:
                return
            cancel.wait(.4)
        raise ValueError("Model startup timed out.")
