"""Shared non-mocked test fixtures and helpers for HydraDesk Control verification."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = PROJECT_ROOT / "tests" / "artifacts"
SCREENSHOTS_DIR = ARTIFACTS_DIR / "screenshots"

# Ensure project root is importable
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def find_free_port(host: str = "127.0.0.1") -> int:
    """Allocate an available ephemeral localhost TCP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(s.getsockname()[1])


def unique_pipe_name(prefix: str = "HydraTestIPC") -> str:
    """Return a unique Windows Named Pipe name for test isolation."""
    return f"{prefix}_{os.getpid()}_{uuid.uuid4().hex[:8]}"


class LiveDaemonFixture:
    """Context manager spawning a real isolated `python -m engine.daemon` instance."""

    def __init__(
        self,
        *,
        enable_raw_input: bool = False,
        enable_pnp: bool = False,
        startup_timeout: float = 20.0,
    ) -> None:
        self.enable_raw_input = enable_raw_input
        self.enable_pnp = enable_pnp
        self.startup_timeout = startup_timeout

        self.host = "127.0.0.1"
        self.port = 0
        self.pipe_name = ""
        self._tmpdir: tempfile.TemporaryDirectory[str] | None = None
        self.data_dir: Path | None = None
        self.token: str = ""
        self.base_url: str = ""
        self.ws_url: str = ""
        self.proc: subprocess.Popen[bytes] | None = None
        self._log_file: Any = None
        self.log_path: Path | None = None

    def __enter__(self) -> "LiveDaemonFixture":
        self.port = find_free_port(self.host)
        self.pipe_name = unique_pipe_name()
        self._tmpdir = tempfile.TemporaryDirectory(prefix="hydra_test_daemon_")
        self.data_dir = Path(self._tmpdir.name)
        self.log_path = self.data_dir / "daemon_stdout.log"
        self._log_file = open(self.log_path, "wb")

        cmd = [
            sys.executable,
            "-m",
            "engine.daemon",
            "--host",
            self.host,
            "--port",
            str(self.port),
            "--pipe-name",
            self.pipe_name,
            "--data-dir",
            str(self.data_dir),
        ]
        if not self.enable_raw_input:
            cmd.append("--no-raw-input")
        if not self.enable_pnp:
            cmd.append("--no-pnp")

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        self.proc = subprocess.Popen(
            cmd,
            cwd=str(PROJECT_ROOT),
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
            env=env,
        )
        self.base_url = f"http://{self.host}:{self.port}"
        self.ws_url = f"ws://{self.host}:{self.port}/ws/v1/events"

        self._wait_ready()
        return self

    def _wait_ready(self) -> None:
        assert self.data_dir is not None
        assert self.proc is not None
        deadline = time.monotonic() + self.startup_timeout
        runtime_file = self.data_dir / "runtime.json"
        token_file = self.data_dir / "auth.token"

        last_err: str = ""
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                log_tail = self.read_logs()
                raise RuntimeError(
                    f"Daemon exited prematurely with code {self.proc.returncode}.\nLogs:\n{log_tail}"
                )
            if runtime_file.is_file() and token_file.is_file():
                try:
                    status, payload = self.http_request("GET", "/api/v1/health", auth=False)
                    if status == 200 and payload.get("ok"):
                        self.token = token_file.read_text(encoding="utf-8").strip()
                        if self.token:
                            return
                except Exception as exc:
                    last_err = str(exc)
            time.sleep(0.15)

        log_tail = self.read_logs()
        self.__exit__(None, None, None)
        raise TimeoutError(
            f"Timed out waiting for daemon on {self.base_url} (last error: {last_err}).\nLogs:\n{log_tail}"
        )

    def read_logs(self) -> str:
        if self.log_path and self.log_path.is_file():
            try:
                return self.log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
            except Exception:
                return ""
        return ""

    def http_request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        auth: bool = True,
        timeout: float = 15.0,
    ) -> tuple[int, dict[str, Any]]:
        url = f"{self.base_url}{path}"
        headers: dict[str, str] = {"Accept": "application/json"}
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                parsed = json.loads(raw) if raw.strip() else {}
                return int(resp.status), parsed
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw.strip() else {}
            except Exception:
                parsed = {"raw": raw}
            return int(exc.code), parsed

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.proc is not None:
            if self.proc.poll() is None:
                try:
                    self.proc.terminate()
                    self.proc.wait(timeout=5.0)
                except Exception:
                    try:
                        self.proc.kill()
                        self.proc.wait(timeout=3.0)
                    except Exception:
                        pass
            self.proc = None
        if self._log_file is not None:
            try:
                self._log_file.close()
            except Exception:
                pass
            self._log_file = None
        if self._tmpdir is not None:
            # Retry cleanup briefly on Windows in case handles are closing
            for _ in range(5):
                try:
                    self._tmpdir.cleanup()
                    break
                except Exception:
                    time.sleep(0.2)
            self._tmpdir = None
