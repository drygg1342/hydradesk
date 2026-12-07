r"""HydraDesk Control Command-Line Interface (`hydractl`).

Communicates with the running HydraDesk Control daemon over Windows Named Pipe
(`\\.\pipe\HydraDeskIPC`, 4-byte little-endian uint32 length-prefixed
JSON-RPC 2.0) with automatic fallback to Localhost HTTP REST
(`http://127.0.0.1:<port>/api/v1/...`), auto-discovering port, pipe name,
and Bearer token from `runtime.json`.

Implements 100% HydraDesk legacy CLI compatibility (`-wpn`, `-autostart`,
`--make-master`, `--clean-license`) plus full administrative subcommands with
human-readable tables and `--json` machine-readable output.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import ipaddress
import json
import locale
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

APP_NAME = "HydraDesk Control"
APP_VERSION = "1.0.0"
DEFAULT_HTTP_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 47821
DEFAULT_PIPE_NAME = "HydraDeskIPC"
SERVICE_NAME = "HydraDeskSvc"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Console Encoding & Bilingual Helpers
# ---------------------------------------------------------------------------


def _configure_console_utf8() -> None:
    """Ensure stdout/stderr never fail on Russian/Unicode characters on Windows."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                try:
                    stream.reconfigure(errors="replace")
                except Exception:
                    pass


def _detect_language(explicit: str = "auto") -> str:
    if explicit in ("ru", "en"):
        return explicit
    env_lang = (os.environ.get("HYDRA_LANG") or "").strip().lower()
    if env_lang.startswith("ru"):
        return "ru"
    if env_lang.startswith("en"):
        return "en"
    try:
        loc = locale.getlocale()[0] or ""
        if loc.lower().startswith("ru"):
            return "ru"
    except Exception:
        pass
    return "en"


def _tr(lang: str, en: str, ru: str) -> str:
    return ru if lang == "ru" else en


# ---------------------------------------------------------------------------
# Win32 Helpers (Admin Check, PID Liveness, WTS Session, Named Pipe)
# ---------------------------------------------------------------------------


def _is_windows() -> bool:
    return os.name == "nt"


def _is_admin() -> bool:
    if not _is_windows():
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _current_wts_session_id() -> int:
    """Return current Windows Terminal Services session ID (0=Services, 1+=Interactive)."""
    if not _is_windows():
        return 1
    try:
        sid = wintypes.DWORD(0)
        ok = ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
        if ok:
            return int(sid.value)
    except Exception:
        pass
    return 1


def _is_pid_running(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if not _is_windows():
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    k32.GetExitCodeProcess.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = wintypes.BOOL
    handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return False
    try:
        code = wintypes.DWORD(0)
        if k32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return int(code.value) == STILL_ACTIVE
        return True
    finally:
        k32.CloseHandle(handle)


def _normalize_pipe_path(pipe_name: str) -> str:
    cleaned = (pipe_name or DEFAULT_PIPE_NAME).strip()
    prefix = "\\\\.\\pipe\\"
    if cleaned.lower().startswith(prefix):
        return cleaned
    return prefix + cleaned.lstrip("\\")


class CliError(Exception):
    """Structured CLI error carrying exit code and optional machine code."""

    def __init__(
        self,
        message: str,
        code: str = "CLI_ERROR",
        exit_code: int = 1,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.exit_code = exit_code
        self.details = details


class PipeTransportUnavailable(Exception):
    """Raised when Named Pipe cannot be reached or method is unmapped so HTTP fallback runs."""


class NamedPipeRpcClient:
    """Pure Win32 ctypes client for 4-byte LE length-prefixed JSON-RPC 2.0 Named Pipe."""

    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    OPEN_EXISTING = 3
    ERROR_FILE_NOT_FOUND = 2
    ERROR_PIPE_BUSY = 231
    ERROR_SEM_TIMEOUT = 121
    MAX_FRAME_BYTES = 32 * 1024 * 1024

    def __init__(self, pipe_name: str, token: str = "", timeout: float = 15.0) -> None:
        self.pipe_path = _normalize_pipe_path(pipe_name)
        self.token = token
        self.timeout = max(0.5, float(timeout))
        self._req_id = 0

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not _is_windows():
            raise PipeTransportUnavailable("Windows Named Pipes are only available on Windows")

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        k32.CreateFileW.restype = ctypes.c_void_p
        k32.WaitNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
        k32.WaitNamedPipeW.restype = wintypes.BOOL
        k32.WriteFile.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
        ]
        k32.WriteFile.restype = wintypes.BOOL
        k32.ReadFile.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
        ]
        k32.ReadFile.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.restype = wintypes.BOOL

        invalid_handle = (1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1
        deadline = time.monotonic() + min(self.timeout, 3.0)
        handle = None

        while True:
            h = k32.CreateFileW(
                self.pipe_path,
                self.GENERIC_READ | self.GENERIC_WRITE,
                0,
                None,
                self.OPEN_EXISTING,
                0,
                None,
            )
            if h and h != invalid_handle:
                handle = h
                break
            err = ctypes.get_last_error()
            if err == self.ERROR_PIPE_BUSY and time.monotonic() < deadline:
                wait_ms = max(50, int((deadline - time.monotonic()) * 1000))
                k32.WaitNamedPipeW(self.pipe_path, min(wait_ms, 1000))
                continue
            raise PipeTransportUnavailable(
                f"Cannot open Named Pipe {self.pipe_path} (WinError {err})"
            )

        try:
            self._req_id += 1
            request_obj = {
                "jsonrpc": "2.0",
                "id": self._req_id,
                "token": self.token,
                "method": method,
                "params": params or {},
            }
            body = json.dumps(request_obj, ensure_ascii=False).encode("utf-8")
            frame = struct.pack("<I", len(body)) + body

            # Write entire frame
            view = memoryview(frame)
            written_total = 0
            while written_total < len(frame):
                chunk = bytes(view[written_total:])
                written = wintypes.DWORD(0)
                ok = k32.WriteFile(
                    handle,
                    ctypes.c_char_p(chunk),
                    len(chunk),
                    ctypes.byref(written),
                    None,
                )
                if not ok:
                    err = ctypes.get_last_error()
                    raise PipeTransportUnavailable(
                        f"Named Pipe write failed on {self.pipe_path} (WinError {err})"
                    )
                if written.value == 0:
                    raise PipeTransportUnavailable("Named Pipe closed during write")
                written_total += int(written.value)

            # Read 4-byte LE length prefix
            hdr = self._read_exact(k32, handle, 4)
            (resp_len,) = struct.unpack("<I", hdr)
            if resp_len == 0 or resp_len > self.MAX_FRAME_BYTES:
                raise PipeTransportUnavailable(f"Invalid Named Pipe frame size: {resp_len}")

            resp_bytes = self._read_exact(k32, handle, resp_len)
            try:
                resp = json.loads(resp_bytes.decode("utf-8"))
            except Exception as exc:
                raise PipeTransportUnavailable(f"Invalid JSON from Named Pipe: {exc}") from exc

            if isinstance(resp, dict) and "error" in resp and resp["error"] is not None:
                err_obj = resp["error"]
                if isinstance(err_obj, dict):
                    rpc_code = err_obj.get("code")
                    msg = str(err_obj.get("message") or "RPC error")
                    # Method not found -> allow seamless HTTP REST fallback
                    if rpc_code == -32601 or "method not found" in msg.lower():
                        raise PipeTransportUnavailable(f"RPC method not mapped: {method}")
                    raise CliError(
                        message=msg,
                        code=str(err_obj.get("data", {}).get("code") if isinstance(err_obj.get("data"), dict) else rpc_code or "RPC_ERROR"),
                        details=err_obj.get("data"),
                    )
                raise CliError(message=str(err_obj), code="RPC_ERROR")

            result = resp.get("result", resp) if isinstance(resp, dict) else resp
            if isinstance(result, dict) and "ok" in result:
                if not result.get("ok"):
                    err = result.get("error") or {}
                    raise CliError(
                        message=str(err.get("message") or "Operation failed"),
                        code=str(err.get("code") or "DAEMON_ERROR"),
                        details=err.get("details"),
                    )
                return result
            return {"ok": True, "data": result, "meta": {}}
        finally:
            k32.CloseHandle(handle)

    @staticmethod
    def _read_exact(k32: Any, handle: Any, size: int) -> bytes:
        chunks: list[bytes] = []
        remaining = size
        while remaining > 0:
            buf = ctypes.create_string_buffer(remaining)
            read_n = wintypes.DWORD(0)
            ok = k32.ReadFile(handle, buf, remaining, ctypes.byref(read_n), None)
            if not ok:
                err = ctypes.get_last_error()
                raise PipeTransportUnavailable(f"Named Pipe read failed (WinError {err})")
            if read_n.value == 0:
                raise PipeTransportUnavailable("Named Pipe closed unexpectedly (EOF)")
            chunks.append(buf.raw[: int(read_n.value)])
            remaining -= int(read_n.value)
        return b"".join(chunks)


# ---------------------------------------------------------------------------
# Runtime Discovery & Unified Dual-Transport Client
# ---------------------------------------------------------------------------


def _candidate_data_dirs(explicit_data_dir: str | None = None) -> list[Path]:
    dirs: list[Path] = []
    if explicit_data_dir:
        dirs.append(Path(explicit_data_dir).expanduser().resolve())
    env_dir = os.environ.get("HYDRADESK_DATA_DIR")
    if env_dir:
        p = Path(env_dir).expanduser().resolve()
        if p not in dirs:
            dirs.append(p)
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    p_local = (Path(local_app) / "HydraDesk").resolve()
    if p_local not in dirs:
        dirs.append(p_local)
    prog_data = os.environ.get("PROGRAMDATA") or r"C:\ProgramData"
    p_prog = (Path(prog_data) / "HydraDesk").resolve()
    if p_prog not in dirs:
        dirs.append(p_prog)
    return dirs


def _read_token_file(path: Path) -> str:
    try:
        if path.is_file():
            return path.read_text(encoding="utf-8-sig").strip()
    except Exception:
        pass
    return ""


def discover_runtime(
    data_dir: str | None = None,
    url: str | None = None,
    token: str | None = None,
    pipe_name: str | None = None,
) -> dict[str, Any]:
    """Auto-discover daemon HTTP URL, Named Pipe path, Bearer token, and data dir."""
    explicit_url = (url or os.environ.get("HYDRA_URL") or "").strip().rstrip("/")
    explicit_token = (token or os.environ.get("HYDRA_TOKEN") or "").strip()
    explicit_pipe = (pipe_name or os.environ.get("HYDRA_PIPE_NAME") or "").strip()

    chosen_runtime: dict[str, Any] | None = None
    chosen_dir: Path | None = None
    fallback_runtime: dict[str, Any] | None = None
    fallback_dir: Path | None = None

    candidates = _candidate_data_dirs(data_dir)
    for cdir in candidates:
        rt_file = cdir / "runtime.json"
        if rt_file.is_file():
            try:
                rt = json.loads(rt_file.read_text(encoding="utf-8-sig"))
                if not isinstance(rt, dict):
                    continue
                pid = int(rt.get("pid") or 0)
                if fallback_runtime is None:
                    fallback_runtime = rt
                    fallback_dir = cdir
                # Prefer a runtime.json whose daemon PID is currently alive
                if _is_pid_running(pid):
                    chosen_runtime = rt
                    chosen_dir = cdir
                    break
            except Exception:
                continue

    if chosen_runtime is None:
        chosen_runtime = fallback_runtime or {}
        chosen_dir = fallback_dir or candidates[0]

    assert chosen_dir is not None
    host = str(chosen_runtime.get("host") or DEFAULT_HTTP_HOST)
    port = int(chosen_runtime.get("port") or DEFAULT_HTTP_PORT)
    resolved_url = explicit_url or f"http://{host}:{port}"
    resolved_pipe = explicit_pipe or str(chosen_runtime.get("pipe_name") or DEFAULT_PIPE_NAME)

    resolved_token = explicit_token
    if not resolved_token:
        tf = chosen_runtime.get("token_file")
        if tf:
            tf_path = Path(str(tf))
            if not tf_path.is_absolute():
                tf_path = chosen_dir / tf_path
            resolved_token = _read_token_file(tf_path)
    if not resolved_token:
        resolved_token = _read_token_file(chosen_dir / "auth.token")
    if not resolved_token and data_dir:
        resolved_token = _read_token_file(Path(data_dir).expanduser().resolve() / "auth.token")

    return {
        "data_dir": str(chosen_dir),
        "url": resolved_url,
        "host": host,
        "port": port,
        "pipe_name": _normalize_pipe_path(resolved_pipe),
        "token": resolved_token,
        "pid": int(chosen_runtime.get("pid") or 0),
        "mode": str(chosen_runtime.get("mode") or ""),
        "explicit_url": bool(explicit_url),
        "explicit_pipe": bool(explicit_pipe),
        "runtime_found": bool(chosen_runtime),
    }


class HydraClient:
    """Unified IPC client: tries Named Pipe JSON-RPC 2.0 first, falls back to HTTP REST."""

    def __init__(
        self,
        runtime: dict[str, Any],
        transport: str = "auto",
        timeout: float = 15.0,
        verbose: bool = False,
    ) -> None:
        self.runtime = runtime
        self.transport = transport
        self.timeout = timeout
        self.verbose = verbose
        self.last_transport_used = ""
        self._pipe = NamedPipeRpcClient(
            pipe_name=runtime["pipe_name"],
            token=runtime["token"],
            timeout=timeout,
        )

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"[hydractl] {msg}", file=sys.stderr)

    def request(
        self,
        http_method: str,
        http_path: str,
        rpc_method: str | None = None,
        params: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
        require_auth: bool = True,
    ) -> dict[str, Any]:
        # Determine whether to try Named Pipe first
        try_pipe = False
        if self.transport == "pipe":
            try_pipe = True
        elif self.transport == "auto":
            # If user explicitly supplied --url without --pipe-name, honor HTTP directly
            if self.runtime.get("explicit_url") and not self.runtime.get("explicit_pipe"):
                try_pipe = False
            elif rpc_method is not None and _is_windows():
                try_pipe = True

        pipe_error: str | None = None
        if try_pipe and rpc_method:
            rpc_params = dict(params or {})
            if query:
                for k, v in query.items():
                    if v is not None and k not in rpc_params:
                        rpc_params[k] = v
            try:
                self._log(f"PIPE {self.runtime['pipe_name']} -> {rpc_method}")
                res = self._pipe.call(rpc_method, rpc_params)
                self.last_transport_used = "pipe"
                return res
            except PipeTransportUnavailable as exc:
                pipe_error = str(exc)
                self._log(f"Pipe unavailable ({pipe_error}); falling back to HTTP")
                if self.transport == "pipe":
                    raise CliError(
                        message=f"Named Pipe transport failed: {pipe_error}",
                        code="PIPE_UNAVAILABLE",
                        exit_code=2,
                    ) from exc

        # HTTP REST fallback / primary
        return self._http_request(
            method=http_method,
            path=http_path,
            body=params if http_method.upper() not in ("GET", "DELETE") else None,
            query=query,
            require_auth=require_auth,
            pipe_error=pipe_error,
        )

    def _http_request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
        require_auth: bool = True,
        pipe_error: str | None = None,
    ) -> dict[str, Any]:
        base = self.runtime["url"].rstrip("/")
        url = f"{base}{path}"
        if query:
            filtered = {k: v for k, v in query.items() if v is not None and v != ""}
            if filtered:
                url = f"{url}?{urllib.parse.urlencode(filtered)}"

        headers: dict[str, str] = {"Accept": "application/json"}
        if require_auth and self.runtime.get("token"):
            headers["Authorization"] = f"Bearer {self.runtime['token']}"

        data_bytes: bytes | None = None
        if body is not None:
            data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        self._log(f"HTTP {method} {url}")
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                self.last_transport_used = "http"
                parsed = json.loads(raw) if raw.strip() else {"ok": True, "data": {}}
                if isinstance(parsed, dict) and "ok" in parsed:
                    if not parsed.get("ok"):
                        err = parsed.get("error") or {}
                        raise CliError(
                            message=str(err.get("message") or "Request failed"),
                            code=str(err.get("code") or "DAEMON_ERROR"),
                            details=err.get("details"),
                        )
                    return parsed
                return {"ok": True, "data": parsed, "meta": {}}
        except urllib.error.HTTPError as exc:
            raw = ""
            try:
                raw = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            parsed_err: dict[str, Any] = {}
            try:
                parsed_err = json.loads(raw) if raw.strip() else {}
            except Exception:
                parsed_err = {}
            err_obj = parsed_err.get("error") if isinstance(parsed_err, dict) else None
            if isinstance(err_obj, dict):
                raise CliError(
                    message=str(err_obj.get("message") or f"HTTP {exc.code}: {exc.reason}"),
                    code=str(err_obj.get("code") or f"HTTP_{exc.code}"),
                    exit_code=1,
                    details=err_obj.get("details"),
                ) from exc
            raise CliError(
                message=f"HTTP {exc.code} {exc.reason}: {raw or url}",
                code=f"HTTP_{exc.code}",
                exit_code=1,
            ) from exc
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
            detail = f"Daemon unreachable at {url}"
            if pipe_error:
                detail += f" (and {pipe_error})"
            detail += ". Start the daemon with: hydractl service start-daemon"
            raise CliError(
                message=detail,
                code="DAEMON_UNREACHABLE",
                exit_code=2,
                details={"url": url, "pipe": self.runtime.get("pipe_name"), "cause": str(exc)},
            ) from exc


# ---------------------------------------------------------------------------
# Formatting Helpers (Clean Tables & Key-Value Cards)
# ---------------------------------------------------------------------------


def _truncate(val: Any, max_len: int) -> str:
    s = "" if val is None else str(val)
    s = s.replace("\r", " ").replace("\n", " ")
    if len(s) <= max_len:
        return s
    return s[: max(1, max_len - 3)] + "..."


def _print_table(headers: list[str], rows: list[list[Any]], empty_msg: str = "(none)") -> None:
    if not rows:
        print(empty_msg)
        return
    str_rows = [["" if cell is None else str(cell) for cell in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in str_rows:
        for i, cell in enumerate(row):
            if i < len(widths):
                widths[i] = max(widths[i], len(cell))
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers))
    print("  ".join("-" * w for w in widths))
    for row in str_rows:
        padded = row + [""] * max(0, len(headers) - len(row))
        print(fmt.format(*padded[: len(headers)]))


def _print_kv(title: str, pairs: list[tuple[str, Any]]) -> None:
    if title:
        print(title)
        print("=" * len(title))
    key_width = max((len(k) for k, _ in pairs), default=12)
    for k, v in pairs:
        print(f"{k:<{key_width}} : {v}")


def _emit_json(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# Value Parsers (CPU Cores, Config Dotted Keys, Shared Seats)
# ---------------------------------------------------------------------------


def _parse_cores(spec: str) -> list[int]:
    cleaned = spec.strip().lower()
    if cleaned in ("all", "auto", "none", ""):
        return []
    cores: set[int] = set()
    for part in cleaned.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            bounds = token.split("-", 1)
            try:
                start = int(bounds[0].strip())
                end = int(bounds[1].strip())
            except ValueError as exc:
                raise CliError(f"Invalid CPU core range: {token}", "VALIDATION_ERROR") from exc
            if start < 0 or end < start or end > 255:
                raise CliError(f"CPU core range out of bounds: {token}", "VALIDATION_ERROR")
            cores.update(range(start, end + 1))
        else:
            try:
                idx = int(token)
            except ValueError as exc:
                raise CliError(f"Invalid CPU core index: {token}", "VALIDATION_ERROR") from exc
            if idx < 0 or idx > 255:
                raise CliError(f"CPU core index out of bounds: {idx}", "VALIDATION_ERROR")
            cores.add(idx)
    return sorted(cores)


def _parse_config_value(raw: str) -> Any:
    s = raw.strip()
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "none"):
        return None
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    if (s.startswith("[") and s.endswith("]")) or (s.startswith("{") and s.endswith("}")):
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            pass
    return raw


def _build_nested_patch(dotted_key: str, value: Any) -> dict[str, Any]:
    parts = [p.strip() for p in dotted_key.split(".") if p.strip()]
    if not parts:
        raise CliError("Config key cannot be empty", "VALIDATION_ERROR")
    root: dict[str, Any] = {}
    cur = root
    for part in parts[:-1]:
        nxt: dict[str, Any] = {}
        cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value
    return root


def _parse_shared_seats(spec: str) -> list[int] | str:
    cleaned = spec.strip().lower()
    if cleaned == "all":
        return "all"
    seats: list[int] = []
    for part in cleaned.split(","):
        p = part.strip()
        if not p:
            continue
        try:
            n = int(p)
        except ValueError as exc:
            raise CliError(f"Invalid shared seat list: {spec}", "VALIDATION_ERROR") from exc
        if n < 1 or n > 12:
            raise CliError(f"Seat number must be between 1 and 12: {n}", "VALIDATION_ERROR")
        if n not in seats:
            seats.append(n)
    if not seats:
        raise CliError("Shared seats list cannot be empty", "VALIDATION_ERROR")
    return sorted(seats)


# ---------------------------------------------------------------------------
# HydraDesk Legacy Flags (-wpn, -autostart, --make-master, --clean-license)
# ---------------------------------------------------------------------------


def _detect_workplace_number(client: HydraClient, runtime: dict[str, Any]) -> dict[str, Any]:
    """Detect active HydraDesk workplace number (1..12) or 0 if HydraDesk is inactive."""
    session_id = _current_wts_session_id()
    try:
        resp = client.request("GET", "/api/v1/status", rpc_method="status.get")
        data = resp.get("data") or {}
        hydra_enabled = bool(data.get("hydra_enabled", False))
        running = bool(data.get("workplaces_running", False))
        if not hydra_enabled and not running:
            return {
                "workplace": 0,
                "session_id": session_id,
                "hydra_enabled": False,
                "workplaces_running": False,
                "source": "daemon",
            }
        # Match by current session_id across workplaces/seats first
        seats = data.get("workplaces") or data.get("seats") or []
        for seat in seats:
            if isinstance(seat, dict) and seat.get("session_id") == session_id:
                wp_id = int(seat.get("id") or 0)
                if 1 <= wp_id <= 12:
                    return {
                        "workplace": wp_id,
                        "session_id": session_id,
                        "hydra_enabled": hydra_enabled,
                        "workplaces_running": running,
                        "source": "daemon-session",
                    }
        # Explicit current_workplace / current_seat from daemon
        for key in ("current_workplace", "current_seat", "workplace_number"):
            val = data.get(key)
            if isinstance(val, int) and 0 <= val <= 12:
                return {
                    "workplace": val,
                    "session_id": session_id,
                    "hydra_enabled": hydra_enabled,
                    "workplaces_running": running,
                    "source": "daemon",
                }
        # Active console session with HydraDesk enabled defaults to Workplace 1
        wpn = 1 if (hydra_enabled or running) and session_id >= 1 else 0
        return {
            "workplace": wpn,
            "session_id": session_id,
            "hydra_enabled": hydra_enabled,
            "workplaces_running": running,
            "source": "daemon-console",
        }
    except CliError:
        # Offline fallback: inspect local config.json
        data_dir = Path(runtime["data_dir"])
        cfg_file = data_dir / "config.json"
        if cfg_file.is_file():
            try:
                cfg = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
                gen = cfg.get("general") if isinstance(cfg, dict) else {}
                enabled = bool(gen.get("hydra_enabled", False)) if isinstance(gen, dict) else False
                wpn = 1 if enabled and session_id >= 1 else 0
                return {
                    "workplace": wpn,
                    "session_id": session_id,
                    "hydra_enabled": enabled,
                    "workplaces_running": False,
                    "source": "offline-config",
                }
            except Exception:
                pass
        return {
            "workplace": 0,
            "session_id": session_id,
            "hydra_enabled": False,
            "workplaces_running": False,
            "source": "inactive",
        }


def _cmd_wpn(args: argparse.Namespace, client: HydraClient, runtime: dict[str, Any]) -> int:
    info = _detect_workplace_number(client, runtime)
    wpn = max(0, min(12, int(info["workplace"])))
    if args.json:
        _emit_json({"ok": True, **info, "workplace": wpn})
    else:
        print(wpn)
    return wpn


def _matches_runonlogin(filename: str, wpn: int) -> bool:
    """Match HydraDesk `runonlogin*` scripts for workplace `wpn` without triggering other seats."""
    stem, ext = os.path.splitext(filename)
    if ext.lower() not in (".bat", ".cmd", ".ps1", ".exe", ".vbs"):
        return False
    low = stem.lower()
    if not low.startswith("runonlogin"):
        return False
    suffix = low[len("runonlogin") :]
    if suffix == "":
        return True
    # Seat-specific forms: runonlogin1, runonlogin_1, runonlogin-1, runonlogin01
    m = re.fullmatch(r"[_-]?(\d{1,2})(?:[_-].*)?", suffix)
    if m:
        return int(m.group(1)) == wpn
    # Generic descriptive runonlogin_common.cmd etc. runs on all seats
    return True


def _cmd_autostart(args: argparse.Namespace, client: HydraClient, runtime: dict[str, Any]) -> int:
    if getattr(args, "seat", None) is not None:
        wpn = int(args.seat)
    else:
        info = _detect_workplace_number(client, runtime)
        wpn = int(info["workplace"]) or 1

    search_dirs: list[Path] = []
    if getattr(args, "scripts_dir", None):
        search_dirs.append(Path(args.scripts_dir).expanduser().resolve())
    data_dir = Path(runtime["data_dir"])
    for candidate in (data_dir / "scripts", data_dir, PROJECT_ROOT, PROJECT_ROOT / "scripts"):
        if candidate not in search_dirs:
            search_dirs.append(candidate)

    matched_scripts: list[Path] = []
    seen_paths: set[str] = set()
    for sdir in search_dirs:
        if not sdir.is_dir():
            continue
        try:
            for item in sorted(sdir.iterdir(), key=lambda p: p.name.lower()):
                if item.is_file() and _matches_runonlogin(item.name, wpn):
                    key = str(item.resolve()).lower()
                    if key not in seen_paths:
                        seen_paths.add(key)
                        matched_scripts.append(item.resolve())
        except OSError:
            continue

    # Also gather per-seat autostart_apps from daemon or local config.json
    configured_apps: list[dict[str, str]] = []
    cfg_data: dict[str, Any] = {}
    try:
        cfg_resp = client.request("GET", "/api/v1/config", rpc_method="config.get")
        raw_cfg = cfg_resp.get("data") or {}
        cfg_data = raw_cfg.get("committed") or raw_cfg.get("config") or raw_cfg
    except CliError:
        cfg_file = data_dir / "config.json"
        if cfg_file.is_file():
            try:
                cfg_data = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
            except Exception:
                cfg_data = {}

    for wp in cfg_data.get("workplaces") or []:
        if isinstance(wp, dict) and int(wp.get("id") or 0) == wpn:
            for entry in wp.get("autostart_apps") or []:
                if isinstance(entry, str) and entry.strip():
                    configured_apps.append({"path": entry.strip(), "args": ""})
                elif isinstance(entry, dict) and entry.get("enabled", True) and entry.get("path"):
                    configured_apps.append(
                        {
                            "path": str(entry["path"]).replace("{wpn}", str(wpn)),
                            "args": str(entry.get("args") or "").replace("{wpn}", str(wpn)),
                        }
                    )
            break

    launched: list[dict[str, Any]] = []
    dry_run = bool(getattr(args, "dry_run", False))
    wait_flag = bool(getattr(args, "wait", False))

    for script in matched_scripts:
        ext = script.suffix.lower()
        if ext in (".bat", ".cmd"):
            # Exact HydraDesk autostart invocation contract (SPEC.md §11.1)
            cmd: list[str] | str = (
                f'cmd.exe /s /c "start /b "" "{script}" {wpn}"'
                if not wait_flag
                else ["cmd.exe", "/c", str(script), str(wpn)]
            )
        elif ext == ".ps1":
            cmd = [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                str(wpn),
            ]
        elif ext == ".vbs":
            cmd = ["wscript.exe", "//Nologo", str(script), str(wpn)]
        else:
            cmd = [str(script), str(wpn)]

        entry_result: dict[str, Any] = {
            "kind": "script",
            "path": str(script),
            "workplace": wpn,
            "dry_run": dry_run,
            "launched": False,
        }
        if not dry_run:
            try:
                creationflags = (
                    getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    if not wait_flag and _is_windows()
                    else 0
                )
                if isinstance(cmd, str):
                    proc = subprocess.Popen(cmd, shell=False, creationflags=creationflags)
                else:
                    proc = subprocess.Popen(cmd, creationflags=creationflags)
                if wait_flag:
                    entry_result["exit_code"] = proc.wait()
                entry_result["pid"] = proc.pid
                entry_result["launched"] = True
            except Exception as exc:
                entry_result["error"] = str(exc)
        launched.append(entry_result)

    for app in configured_apps:
        app_path = app["path"]
        app_args = app["args"]
        entry_result = {
            "kind": "app",
            "path": app_path,
            "args": app_args,
            "workplace": wpn,
            "dry_run": dry_run,
            "launched": False,
        }
        if not dry_run:
            try:
                cmdline = f'"{app_path}" {app_args}'.strip() if app_args else [app_path]
                proc = subprocess.Popen(cmdline, shell=False)
                entry_result["pid"] = proc.pid
                entry_result["launched"] = True
            except Exception as exc:
                entry_result["error"] = str(exc)
        launched.append(entry_result)

    if args.json:
        _emit_json({"ok": True, "workplace": wpn, "count": len(launched), "items": launched})
    else:
        lang = _detect_language(args.lang)
        if not launched:
            print(
                _tr(
                    lang,
                    f"Autostart (Workplace {wpn}): no runonlogin* scripts or startup apps configured.",
                    f"Автозапуск (Место {wpn}): скрипты runonlogin* и приложения автозапуска не найдены.",
                )
            )
        else:
            _print_table(
                ["KIND", "WORKPLACE", "STATUS", "PATH"],
                [
                    [
                        item["kind"],
                        item["workplace"],
                        "dry-run"
                        if item["dry_run"]
                        else ("launched" if item["launched"] else f"error: {item.get('error')}"),
                        item["path"],
                    ]
                    for item in launched
                ],
            )
    return 0


def _local_make_master_fallback(
    runtime: dict[str, Any],
    package_id: str,
    password: str,
    seats: int,
    out_path: str | None,
) -> dict[str, Any]:
    """Create a deterministic local master-license package JSON when daemon is offline."""
    data_dir = Path(runtime["data_dir"])
    data_dir.mkdir(parents=True, exist_ok=True)
    host_seed = f"{socket.gethostname()}|{os.environ.get('PROCESSOR_IDENTIFIER', '')}".encode("utf-8")
    hwid = hashlib.sha256(host_seed).hexdigest()[:32].upper()
    pkg = package_id.strip() or f"HYDRA-MHYDRA-{hashlib.sha256(f'{hwid}:{time.time()}'.encode()).hexdigest()[:12].upper()}"
    pwd_hash = hashlib.sha256(password.encode("utf-8")).hexdigest() if password else ""
    record = {
        "package_id": pkg,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "has_password": bool(password),
        "password_hash": pwd_hash,
        "hwid_bound": hwid,
        "seats": max(2, min(12, int(seats))),
        "active": True,
        "source": "local-fallback",
    }
    target = Path(out_path).expanduser().resolve() if out_path else (data_dir / "master_license.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    record["file_path"] = str(target)
    return record


def _cmd_make_master(args: argparse.Namespace, client: HydraClient, runtime: dict[str, Any]) -> int:
    package_id = getattr(args, "package_id", None) or ""
    password = getattr(args, "password", None) or ""
    seats = int(getattr(args, "seats", 12) or 12)
    out_path = getattr(args, "out", None)

    payload = {
        "package_id": package_id,
        "password": password,
        "seats": seats,
    }
    try:
        resp = client.request(
            "POST",
            "/api/v1/license/make-master",
            rpc_method="license.make_master",
            params=payload,
        )
        data = resp.get("data") or {}
        if out_path:
            target = Path(out_path).expanduser().resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            data["exported_to"] = str(target)
    except CliError as exc:
        if exc.code != "DAEMON_UNREACHABLE":
            raise
        data = _local_make_master_fallback(runtime, package_id, password, seats, out_path)

    if args.json:
        _emit_json({"ok": True, "data": data})
    else:
        lang = _detect_language(args.lang)
        _print_kv(
            _tr(lang, "Master License Created", "МHydraDesk-лицензия создана"),
            [
                ("Package ID", data.get("package_id", "")),
                ("Seats", data.get("seats", seats)),
                ("Password Protected", data.get("has_password", bool(password))),
                ("HWID", data.get("hwid_bound") or data.get("hwid") or ""),
                ("File", data.get("exported_to") or data.get("file_path") or "(daemon store)"),
            ],
        )
    return 0


def _cmd_clean_license(args: argparse.Namespace, client: HydraClient, runtime: dict[str, Any]) -> int:
    try:
        resp = client.request("POST", "/api/v1/license/clear", rpc_method="license.clear", params={})
        data = resp.get("data") or {"cleared": True}
    except CliError as exc:
        if exc.code != "DAEMON_UNREACHABLE":
            raise
        data_dir = Path(runtime["data_dir"])
        removed: list[str] = []
        for fname in ("license.json", "master_license.json"):
            fpath = data_dir / fname
            if fpath.is_file():
                fpath.unlink()
                removed.append(str(fpath))
        data = {"cleared": True, "source": "local-fallback", "removed_files": removed}

    if args.json:
        _emit_json({"ok": True, "data": data})
    else:
        lang = _detect_language(args.lang)
        print(_tr(lang, "All local licenses cleared.", "Все локальные лицензии очищены."))
    return 0


# ---------------------------------------------------------------------------
# Subcommand Handlers
# ---------------------------------------------------------------------------


def _cmd_status(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    resp = client.request("GET", "/api/v1/status", rpc_method="status.get")
    data = resp.get("data") or {}
    meta = resp.get("meta") or {}
    if args.json:
        _emit_json({"ok": True, "transport": client.last_transport_used, "data": data, "meta": meta})
        return 0

    lang = _detect_language(args.lang)
    seats = data.get("workplaces") or data.get("seats") or []
    running_seats = sum(1 for s in seats if isinstance(s, dict) and s.get("state") == "running")
    enabled_seats = sum(1 for s in seats if isinstance(s, dict) and s.get("enabled"))
    dirty = data.get("dirty", meta.get("dirty", False))
    requires_reboot = data.get("requires_reboot", meta.get("requires_reboot", False))

    _print_kv(
        _tr(lang, f"{APP_NAME} Status", f"Состояние {APP_NAME}"),
        [
            ("Version", data.get("version") or APP_VERSION),
            ("HydraDesk Enabled", data.get("hydra_enabled")),
            ("Workplaces Running", data.get("workplaces_running")),
            ("Runtime Mode", data.get("runtime_mode") or "usermode"),
            ("Active Seats", f"{running_seats} running / {enabled_seats} enabled (max {data.get('seat_count', len(seats))})"),
            ("Config Dirty", dirty),
            ("Requires Reboot", requires_reboot),
            ("HWID", data.get("hwid") or data.get("hardware_fingerprint") or ""),
            ("Installation ID", data.get("installation_id") or ""),
            ("Admin Elevated", data.get("is_admin", _is_admin())),
            ("Transport", client.last_transport_used),
        ],
    )
    if seats:
        print()
        _print_table(
            ["SEAT", "NAME", "STATE", "USER", "IP", "LOCKED"],
            [
                [
                    s.get("id"),
                    s.get("name", f"Seat {s.get('id')}"),
                    s.get("state", "stopped"),
                    s.get("active_user") or "-",
                    s.get("ipv4") or "-",
                    "yes" if s.get("input_locked") else "no",
                ]
                for s in seats
                if isinstance(s, dict) and (s.get("enabled") or s.get("id", 99) <= int(data.get("seat_count") or 2))
            ],
        )
    return 0


def _collect_hardware_devices(hw: dict[str, Any]) -> list[dict[str, Any]]:
    devices = hw.get("devices")
    if isinstance(devices, list) and devices:
        return [d for d in devices if isinstance(d, dict)]
    combined: list[dict[str, Any]] = []
    for key in (
        "displays",
        "keyboards",
        "mice",
        "hid_devices",
        "audio_render",
        "audio_capture",
        "cameras",
        "usb_hubs",
        "smartcards",
    ):
        items = hw.get(key)
        if isinstance(items, list):
            combined.extend(d for d in items if isinstance(d, dict))
    return combined


def _matches_device_type(dev: dict[str, Any], dtype: str | None) -> bool:
    if not dtype or dtype == "all":
        return True
    cls = str(dev.get("device_class") or dev.get("type") or "").lower()
    want = dtype.lower()
    if want == "audio":
        return cls in ("audio", "audio_render", "audio_capture")
    if want == "usb":
        return cls in ("usb", "usb_hub")
    return cls == want


def _cmd_devices(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.devices_cmd
    if sub == "list":
        resp = client.request("GET", "/api/v1/hardware", rpc_method="hardware.get")
        hw = resp.get("data") or {}
        all_devs = _collect_hardware_devices(hw)
        dtype = getattr(args, "type", None) or getattr(args, "device_class", None)
        filtered = [d for d in all_devs if _matches_device_type(d, dtype)]
        if args.json:
            _emit_json({"ok": True, "count": len(filtered), "devices": filtered})
            return 0
        rows = []
        for d in filtered:
            seat = d.get("assigned_seat") or 0
            shared = d.get("shared_seats") or []
            if shared:
                assign = "shared:" + ",".join(str(x) for x in shared)
            elif seat:
                assign = f"seat {seat}"
            else:
                assign = "system"
            status = "connected" if d.get("connected", True) else "offline"
            if d.get("conflict"):
                status = "CONFLICT"
            elif d.get("hub_locked"):
                status += " (hub)"
            rows.append(
                [
                    d.get("device_class", "?"),
                    _truncate(d.get("id", ""), 42),
                    _truncate(d.get("friendly_name") or d.get("name") or "", 40),
                    assign,
                    status,
                ]
            )
        _print_table(["TYPE", "DEVICE ID", "NAME", "ASSIGNMENT", "STATUS"], rows, "No devices found.")
        return 0

    if sub == "refresh":
        resp = client.request("POST", "/api/v1/hardware/refresh", rpc_method="hardware.refresh", params={})
        data = resp.get("data") or {}
        if args.json:
            _emit_json({"ok": True, "data": data})
            return 0
        devs = _collect_hardware_devices(data)
        print(f"Hardware refreshed: {len(devs)} devices discovered.")
        return 0

    if sub == "assign":
        payload: dict[str, Any] = {"device_id": args.device_id}
        if args.shared is not None:
            shared_val = _parse_shared_seats(args.shared)
            payload["mode"] = "shared"
            payload["shared"] = shared_val
            payload["seat_ids"] = shared_val
            payload["shared_seats"] = shared_val
            payload["seats"] = shared_val
        else:
            seat_raw = str(args.seat).strip().lower()
            if seat_raw in ("none", "system", "0"):
                seat_num = 0
            else:
                try:
                    seat_num = int(seat_raw)
                except ValueError as exc:
                    raise CliError(f"Invalid seat value: {args.seat}", "VALIDATION_ERROR") from exc
                if seat_num < 0 or seat_num > 12:
                    raise CliError("Seat must be 0..12", "VALIDATION_ERROR")
            payload["mode"] = "exclusive"
            payload["seat_id"] = seat_num
            payload["seat"] = seat_num

        resp = client.request("POST", "/api/v1/devices/assign", rpc_method="devices.assign", params=payload)
        applied = False
        if getattr(args, "apply", False):
            client.request("POST", "/api/v1/config/apply", rpc_method="config.apply", params={})
            applied = True
        if args.json:
            _emit_json({"ok": True, "applied": applied, "data": resp.get("data"), "meta": resp.get("meta")})
            return 0
        suffix = " (applied)" if applied else " (staged; run 'hydractl config apply' to commit)"
        print(f"Assigned {args.device_id}{suffix}.")
        return 0

    if sub == "indicate":
        payload = {
            "device_id": args.device_id,
            "device_type": args.device_type or "auto",
            "duration_s": float(args.duration),
        }
        resp = client.request("POST", "/api/v1/devices/indicate", rpc_method="devices.indicate", params=payload)
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Indication triggered for {args.device_id}.")
        return 0

    raise CliError(f"Unknown devices subcommand: {sub}", "USAGE_ERROR", 2)


def _update_workplace_field(
    client: HydraClient,
    seat_id: int,
    mutator: Any,
    apply_now: bool = False,
) -> dict[str, Any]:
    if seat_id < 1 or seat_id > 12:
        raise CliError("Workplace ID must be between 1 and 12", "VALIDATION_ERROR")
    cfg_resp = client.request("GET", "/api/v1/config", rpc_method="config.get")
    cfg_data = cfg_resp.get("data") or {}
    base_cfg = cfg_data.get("draft") or cfg_data.get("committed") or cfg_data.get("config") or {}
    workplaces = list(base_cfg.get("workplaces") or [])
    target: dict[str, Any] | None = None
    for wp in workplaces:
        if isinstance(wp, dict) and int(wp.get("id") or 0) == seat_id:
            target = dict(wp)
            break
    if target is None:
        target = {"id": seat_id, "name": f"Место {seat_id}", "enabled": True}
        workplaces.append(target)
    mutator(target)
    # Replace target in workplaces list
    new_wps = []
    replaced = False
    for wp in workplaces:
        if isinstance(wp, dict) and int(wp.get("id") or 0) == seat_id:
            new_wps.append(target)
            replaced = True
        else:
            new_wps.append(wp)
    if not replaced:
        new_wps.append(target)
    patch_resp = client.request(
        "PATCH",
        "/api/v1/config/draft",
        rpc_method="config.draft",
        params={"workplaces": new_wps},
    )
    if apply_now:
        return client.request("POST", "/api/v1/config/apply", rpc_method="config.apply", params={})
    return patch_resp


def _cmd_workplaces(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.workplaces_cmd

    if sub == "list":
        status_resp = client.request("GET", "/api/v1/status", rpc_method="status.get")
        status_data = status_resp.get("data") or {}
        cfg_resp = client.request("GET", "/api/v1/config", rpc_method="config.get")
        cfg_data = cfg_resp.get("data") or {}
        active_cfg = cfg_data.get("draft") or cfg_data.get("committed") or {}

        runtime_by_id = {
            int(s["id"]): s
            for s in (status_data.get("workplaces") or status_data.get("seats") or [])
            if isinstance(s, dict) and "id" in s
        }
        seat_count = int((active_cfg.get("general") or {}).get("seat_count") or status_data.get("seat_count") or 2)
        wps = active_cfg.get("workplaces") or list(runtime_by_id.values())

        merged: list[dict[str, Any]] = []
        for wp in wps:
            if not isinstance(wp, dict):
                continue
            wid = int(wp.get("id") or 0)
            if not getattr(args, "all", False) and wid > seat_count and not wp.get("enabled"):
                continue
            rt = runtime_by_id.get(wid, {})
            merged.append(
                {
                    "id": wid,
                    "name": wp.get("name") or rt.get("name") or f"Место {wid}",
                    "enabled": bool(wp.get("enabled", rt.get("enabled", False))),
                    "state": rt.get("state") or ("enabled" if wp.get("enabled") else "disabled"),
                    "user": (wp.get("autologon") or {}).get("username") or rt.get("active_user") or "prompt",
                    "ipv4": (wp.get("network") or {}).get("ipv4") or rt.get("ipv4") or "-",
                    "cpu_affinity": wp.get("cpu_affinity") or rt.get("cpu_affinity") or [],
                    "input_locked": bool(rt.get("input_locked", wp.get("input_locked", False))),
                }
            )
        if args.json:
            _emit_json({"ok": True, "seat_count": seat_count, "workplaces": merged})
            return 0
        _print_table(
            ["ID", "NAME", "ENABLED", "STATE", "USER", "IP", "CPU CORES", "LOCKED"],
            [
                [
                    w["id"],
                    w["name"],
                    "yes" if w["enabled"] else "no",
                    w["state"],
                    w["user"],
                    w["ipv4"],
                    ",".join(str(c) for c in w["cpu_affinity"]) if w["cpu_affinity"] else "all",
                    "yes" if w["input_locked"] else "no",
                ]
                for w in merged
            ],
            "No workplaces configured.",
        )
        return 0

    if sub == "start":
        if args.id is not None:
            resp = client.request(
                "POST",
                f"/api/v1/workplaces/{args.id}/start",
                rpc_method="workplaces.start_one",
                params={"workplace_id": args.id, "id": args.id},
            )
        else:
            resp = client.request("POST", "/api/v1/workplaces/start", rpc_method="workplaces.start", params={})
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Started workplace {args.id}." if args.id is not None else "Started HydraDesk workplaces.")
        return 0

    if sub == "stop":
        if args.id is not None:
            resp = client.request(
                "POST",
                f"/api/v1/workplaces/{args.id}/stop",
                rpc_method="workplaces.stop_one",
                params={"workplace_id": args.id, "id": args.id},
            )
        else:
            resp = client.request("POST", "/api/v1/workplaces/stop", rpc_method="workplaces.stop", params={})
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Stopped workplace {args.id}." if args.id is not None else "Stopped HydraDesk workplaces.")
        return 0

    if sub == "relogin":
        resp = client.request(
            "POST",
            f"/api/v1/workplaces/{args.id}/relogin",
            rpc_method="workplaces.relogin",
            params={"workplace_id": args.id, "id": args.id},
        )
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Relogin triggered for workplace {args.id}.")
        return 0

    if sub == "lock":
        locked = bool(args.on)
        resp = client.request(
            "POST",
            f"/api/v1/workplaces/{args.id}/lock",
            rpc_method="workplaces.lock",
            params={"workplace_id": args.id, "id": args.id, "locked": locked},
        )
        if args.json:
            _emit_json({"ok": True, "locked": locked, "data": resp.get("data")})
            return 0
        print(f"Workplace {args.id} input {'locked' if locked else 'unlocked'}.")
        return 0

    if sub == "rename":
        resp = _update_workplace_field(
            client,
            args.id,
            lambda wp: wp.__setitem__("name", args.name),
            apply_now=bool(getattr(args, "apply", False)),
        )
        if args.json:
            _emit_json({"ok": True, "id": args.id, "name": args.name, "data": resp.get("data")})
            return 0
        print(f"Workplace {args.id} renamed to '{args.name}'.")
        return 0

    if sub == "set-ip":
        raw_ip = args.ipv4.strip()
        if raw_ip.lower() in ("none", "clear", "auto", ""):
            ip_val = ""
        else:
            try:
                ipaddress.IPv4Address(raw_ip)
            except ipaddress.AddressValueError as exc:
                raise CliError(f"Invalid IPv4 address: {raw_ip}", "VALIDATION_ERROR") from exc
            ip_val = raw_ip

        def _mutate_ip(wp: dict[str, Any]) -> None:
            net = dict(wp.get("network") or {})
            net["ipv4"] = ip_val
            if getattr(args, "mode", None):
                net["binding_mode"] = args.mode
            if getattr(args, "adapter", None) is not None:
                net["adapter_alias"] = args.adapter
            wp["network"] = net

        resp = _update_workplace_field(
            client,
            args.id,
            _mutate_ip,
            apply_now=bool(getattr(args, "apply", False)),
        )
        if args.json:
            _emit_json({"ok": True, "id": args.id, "ipv4": ip_val, "data": resp.get("data")})
            return 0
        print(f"Workplace {args.id} IP set to {ip_val or '(cleared)'}.")
        return 0

    if sub == "set-cpu":
        cores = _parse_cores(args.cores)
        resp = _update_workplace_field(
            client,
            args.id,
            lambda wp: wp.__setitem__("cpu_affinity", cores),
            apply_now=bool(getattr(args, "apply", False)),
        )
        if args.json:
            _emit_json({"ok": True, "id": args.id, "cpu_affinity": cores, "data": resp.get("data")})
            return 0
        print(f"Workplace {args.id} CPU affinity set to {cores or 'all'}.")
        return 0

    raise CliError(f"Unknown workplaces subcommand: {sub}", "USAGE_ERROR", 2)


def _cmd_config(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.config_cmd

    if sub == "show":
        resp = client.request("GET", "/api/v1/config", rpc_method="config.get")
        data = resp.get("data") or {}
        which = "committed" if getattr(args, "committed", False) else "draft"
        cfg = data.get(which) or data.get("committed") or data
        if args.json:
            _emit_json({"ok": True, "which": which, "config": cfg, "data": data, "meta": resp.get("meta")})
            return 0
        gen = cfg.get("general") or {}
        hk = cfg.get("hotkeys") or {}
        sp = cfg.get("special_settings") or {}
        _print_kv(
            f"Configuration ({which})",
            [
                ("Dirty", data.get("dirty", False)),
                ("Requires Reboot", data.get("requires_reboot", False)),
                ("HydraDesk Enabled", gen.get("hydra_enabled")),
                ("Startup Mode", gen.get("startup_mode")),
                ("Language", gen.get("language")),
                ("Style / Theme", f"{gen.get('interface_style')} / {gen.get('color_scheme')}"),
                ("Seat Count", gen.get("seat_count")),
                ("Runtime Preference", gen.get("runtime_preference")),
                ("Switch Hotkey", f"{'+'.join(hk.get('switch_input_modifiers') or ['Ctrl'])}+{hk.get('switch_input_key', 'F12')}"),
                ("Log Verbosity", sp.get("log_verbosity")),
                ("USB Hub Auto-Assign", sp.get("usb_hub_auto_assign")),
            ],
        )
        return 0

    if sub == "diff":
        query = {"profile": args.profile} if getattr(args, "profile", None) else None
        resp = client.request("GET", "/api/v1/config/diff", rpc_method="config.diff", query=query)
        data = resp.get("data") or {}
        if isinstance(data, list):
            items = data
        else:
            items = data.get("diffs") if data.get("diffs") is not None else (data.get("items") or data.get("diff") or [])
        if args.json:
            _emit_json(
                {
                    "ok": True,
                    "against": data.get("against", args.profile or "committed") if isinstance(data, dict) else "committed",
                    "count": len(items),
                    "items": items,
                    "diffs": items,
                }
            )
            return 0
        _print_table(
            ["PATH", "SAVED", "CURRENT", "STATUS", "REBOOT"],
            [
                [
                    it.get("path", ""),
                    _truncate(it.get("saved_value"), 28),
                    _truncate(it.get("current_value"), 28),
                    it.get("status", "changed"),
                    "yes" if it.get("requires_reboot") else "no",
                ]
                for it in items
                if isinstance(it, dict)
            ],
            "No configuration differences.",
        )
        return 0

    if sub == "apply":
        resp = client.request("POST", "/api/v1/config/apply", rpc_method="config.apply", params={})
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data"), "meta": resp.get("meta")})
            return 0
        meta = resp.get("meta") or {}
        print("Configuration applied." + (" System reboot required." if meta.get("requires_reboot") else ""))
        return 0

    if sub == "cancel":
        resp = client.request("POST", "/api/v1/config/cancel", rpc_method="config.cancel", params={})
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data"), "meta": resp.get("meta")})
            return 0
        print("Staged configuration changes cancelled.")
        return 0

    if sub == "reset":
        resp = client.request("POST", "/api/v1/config/reset", rpc_method="config.reset", params={})
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data"), "meta": resp.get("meta")})
            return 0
        print("Configuration reset to factory defaults.")
        return 0

    if sub == "set":
        val = _parse_config_value(args.value)
        patch = _build_nested_patch(args.key, val)
        resp = client.request("PATCH", "/api/v1/config/draft", rpc_method="config.draft", params=patch)
        applied = False
        if getattr(args, "apply", False):
            resp = client.request("POST", "/api/v1/config/apply", rpc_method="config.apply", params={})
            applied = True
        if args.json:
            _emit_json({"ok": True, "key": args.key, "value": val, "applied": applied, "data": resp.get("data")})
            return 0
        suffix = " (applied)" if applied else " (staged)"
        print(f"Set {args.key} = {val!r}{suffix}.")
        return 0

    raise CliError(f"Unknown config subcommand: {sub}", "USAGE_ERROR", 2)


def _health_check_url(url: str, timeout: float = 1.5) -> dict[str, Any] | None:
    try:
        req = urllib.request.Request(f"{url.rstrip('/')}/api/v1/health", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


def _cmd_service(args: argparse.Namespace, client: HydraClient, runtime: dict[str, Any]) -> int:
    sub = args.service_cmd

    if sub in ("enable", "disable"):
        enabled = sub == "enable"
        resp = client.request(
            "POST",
            "/api/v1/service/enable",
            rpc_method="service.enable",
            params={"enabled": enabled},
        )
        if args.json:
            _emit_json({"ok": True, "enabled": enabled, "data": resp.get("data"), "meta": resp.get("meta")})
            return 0
        print(f"HydraDesk service {'enabled' if enabled else 'disabled'}.")
        return 0

    if sub == "start-daemon":
        host = getattr(args, "host", None) or DEFAULT_HTTP_HOST
        port = int(getattr(args, "port", None) or runtime.get("port") or DEFAULT_HTTP_PORT)
        pipe_nm = getattr(args, "pipe_name", None) or DEFAULT_PIPE_NAME
        target_url = f"http://{host}:{port}"
        existing = _health_check_url(target_url, timeout=1.0)
        if existing:
            if args.json:
                _emit_json({"ok": True, "already_running": True, "url": target_url, "health": existing})
            else:
                print(f"Daemon already running at {target_url}.")
            return 0

        cmd = [
            sys.executable,
            "-m",
            "engine.daemon",
            "--host",
            host,
            "--port",
            str(port),
            "--pipe-name",
            pipe_nm.replace("\\\\.\\pipe\\", ""),
        ]
        if getattr(args, "data_dir", None):
            cmd.extend(["--data-dir", str(Path(args.data_dir).expanduser().resolve())])
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PROJECT_ROOT) + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
        )
        creationflags = 0
        if _is_windows():
            creationflags = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        proc = subprocess.Popen(
            cmd,
            cwd=str(PROJECT_ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        wait_s = float(getattr(args, "wait", 10.0))
        deadline = time.monotonic() + wait_s
        health: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            health = _health_check_url(target_url, timeout=0.8)
            if health:
                break
            if proc.poll() is not None:
                raise CliError(
                    f"Daemon exited immediately with code {proc.returncode}",
                    "DAEMON_START_FAILED",
                )
            time.sleep(0.25)
        if not health:
            raise CliError(
                f"Daemon started (PID {proc.pid}) but did not answer /api/v1/health within {wait_s:.0f}s",
                "DAEMON_TIMEOUT",
            )
        if args.json:
            _emit_json({"ok": True, "pid": proc.pid, "url": target_url, "health": health})
        else:
            print(f"HydraDesk daemon started (PID {proc.pid}) at {target_url}.")
        return 0

    if sub == "stop-daemon":
        pid = int(runtime.get("pid") or 0)
        if not pid:
            h = _health_check_url(runtime["url"], timeout=1.0)
            if isinstance(h, dict):
                d = h.get("data") if isinstance(h.get("data"), dict) else h
                pid = int(d.get("pid") or 0)
        if not pid or not _is_pid_running(pid):
            if args.json:
                _emit_json({"ok": True, "stopped": False, "message": "Daemon is not running"})
            else:
                print("HydraDesk daemon is not running.")
            return 0
        if _is_windows():
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                check=False,
            )
        else:
            os.kill(pid, 15)
        if args.json:
            _emit_json({"ok": True, "stopped": True, "pid": pid})
        else:
            print(f"Stopped HydraDesk daemon (PID {pid}).")
        return 0

    if sub in ("install-service", "uninstall-service"):
        svc_script = PROJECT_ROOT / "service" / "hydra_service.py"
        if not svc_script.is_file():
            raise CliError(f"Service script not found: {svc_script}", "FILE_NOT_FOUND")
        if sub == "install-service":
            cmd = [sys.executable, str(svc_script), "--startup", "auto", "install"]
        else:
            cmd = [sys.executable, str(svc_script), "remove"]

        if getattr(args, "dry_run", False):
            if args.json:
                _emit_json({"ok": True, "dry_run": True, "elevated": _is_admin(), "command": cmd})
            else:
                print("Dry run:", " ".join(cmd))
            return 0

        if not _is_admin():
            raise CliError(
                f"Administrator privileges required for '{sub}'. Re-run from an elevated PowerShell/CMD window.",
                "ELEVATION_REQUIRED",
                exit_code=5,
                details={"command": cmd},
            )
        if sub == "uninstall-service":
            subprocess.run([sys.executable, str(svc_script), "stop"], capture_output=True, check=False)
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise CliError(
                (proc.stderr or proc.stdout or f"{sub} failed").strip(),
                "SERVICE_ERROR",
                exit_code=proc.returncode,
            )
        if args.json:
            _emit_json({"ok": True, "action": sub, "output": proc.stdout.strip()})
        else:
            print(proc.stdout.strip() or f"Service {sub} succeeded.")
        return 0

    raise CliError(f"Unknown service subcommand: {sub}", "USAGE_ERROR", 2)


def _cmd_displays(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.displays_cmd
    if sub == "identify":
        payload: dict[str, Any] = {"duration_s": float(args.duration)}
        if getattr(args, "display", None):
            payload["display_id"] = args.display
        resp = client.request("POST", "/api/v1/displays/identify", rpc_method="displays.identify", params=payload)
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Monitor identification overlay displayed for {args.duration}s.")
        return 0

    if sub == "split":
        enabled = False if getattr(args, "disable", False) else True
        payload = {
            "source_display": args.display,
            "layout": args.layout,
            "enabled": enabled,
        }
        resp = client.request("POST", "/api/v1/displays/split", rpc_method="displays.split", params=payload)
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        state_str = "enabled" if enabled else "disabled"
        print(f"Monitor split {args.layout} on {args.display} {state_str}.")
        return 0

    if sub == "reset-video":
        resp = client.request("POST", "/api/v1/displays/reset-video", rpc_method="displays.reset_video", params={})
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print("Video subsystem refresh triggered.")
        return 0

    raise CliError(f"Unknown displays subcommand: {sub}", "USAGE_ERROR", 2)


def _cmd_input(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.input_cmd
    if sub == "switch":
        resp = client.request("POST", "/api/v1/input/switch", rpc_method="input.switch", params={})
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print("Input devices switched to next workplace.")
        return 0

    if sub == "simulate":
        payload = {
            "device_id": args.device_id,
            "device_type": args.device_type or "keyboard",
            "detail": args.detail or "CLI simulated activity",
        }
        resp = client.request(
            "POST",
            "/api/v1/input/simulate-activity",
            rpc_method="input.simulate_activity",
            params=payload,
        )
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Simulated input activity for {args.device_id}.")
        return 0

    raise CliError(f"Unknown input subcommand: {sub}", "USAGE_ERROR", 2)


def _cmd_audio(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.audio_cmd
    if sub == "list":
        resp = client.request("GET", "/api/v1/hardware", rpc_method="hardware.get")
        hw = resp.get("data") or {}
        endpoints = [d for d in _collect_hardware_devices(hw) if _matches_device_type(d, "audio")]
        if args.json:
            _emit_json({"ok": True, "count": len(endpoints), "audio": endpoints})
            return 0
        _print_table(
            ["FLOW", "DEFAULT", "ID", "NAME", "ASSIGNMENT"],
            [
                [
                    d.get("audio_flow") or ("capture" if d.get("device_class") == "audio_capture" else "render"),
                    "*" if d.get("is_default") else "",
                    _truncate(d.get("id", ""), 42),
                    _truncate(d.get("friendly_name") or d.get("name") or "", 42),
                    (
                        "shared:" + ",".join(str(x) for x in d["shared_seats"])
                        if d.get("shared_seats")
                        else (f"seat {d['assigned_seat']}" if d.get("assigned_seat") else "system")
                    ),
                ]
                for d in endpoints
            ],
            "No audio endpoints discovered.",
        )
        return 0

    if sub == "set-default":
        payload = {"device_id": args.device_id, "role": args.role}
        resp = client.request("POST", "/api/v1/audio/set-default", rpc_method="audio.set_default", params=payload)
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Default audio endpoint set to {args.device_id}.")
        return 0

    raise CliError(f"Unknown audio subcommand: {sub}", "USAGE_ERROR", 2)


def _cmd_profiles(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.profiles_cmd
    if sub == "list":
        resp = client.request("GET", "/api/v1/profiles", rpc_method="profiles.list")
        data = resp.get("data") or {}
        profiles = data.get("profiles") if isinstance(data, dict) else data
        profiles = profiles if isinstance(profiles, list) else []
        if args.json:
            _emit_json({"ok": True, "count": len(profiles), "profiles": profiles})
            return 0
        rows = []
        for p in profiles:
            if isinstance(p, dict):
                rows.append([p.get("name", ""), p.get("saved_at") or p.get("updated_at") or "", p.get("description") or ""])
            else:
                rows.append([str(p), "", ""])
        _print_table(["NAME", "SAVED AT", "DESCRIPTION"], rows, "No saved hardware profiles.")
        return 0

    if sub == "save":
        payload = {"name": args.name, "description": getattr(args, "description", "") or ""}
        resp = client.request("POST", "/api/v1/profiles", rpc_method="profiles.save", params=payload)
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Saved hardware profile '{args.name}'.")
        return 0

    if sub == "load":
        enc = urllib.parse.quote(args.name, safe="")
        resp = client.request(
            "POST",
            f"/api/v1/profiles/{enc}/load",
            rpc_method="profiles.load",
            params={"name": args.name},
        )
        applied = False
        if getattr(args, "apply", False):
            client.request("POST", "/api/v1/config/apply", rpc_method="config.apply", params={})
            applied = True
        if args.json:
            _emit_json({"ok": True, "applied": applied, "data": resp.get("data")})
            return 0
        print(f"Loaded hardware profile '{args.name}'" + (" and applied." if applied else " into draft."))
        return 0

    if sub == "delete":
        enc = urllib.parse.quote(args.name, safe="")
        resp = client.request(
            "DELETE",
            f"/api/v1/profiles/{enc}",
            rpc_method="profiles.delete",
            params={"name": args.name},
        )
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Deleted hardware profile '{args.name}'.")
        return 0

    raise CliError(f"Unknown profiles subcommand: {sub}", "USAGE_ERROR", 2)


def _cmd_backup(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.backup_cmd
    target = Path(args.path).expanduser().resolve()
    if sub == "export":
        target.parent.mkdir(parents=True, exist_ok=True)
        resp = client.request(
            "POST",
            "/api/v1/backup/export",
            rpc_method="backup.export",
            params={"output_path": str(target), "path": str(target)},
        )
        data = resp.get("data") or {}
        produced = data.get("path") or data.get("file_path") or data.get("output_path")
        if produced:
            prod_path = Path(str(produced)).resolve()
            if prod_path.is_file() and prod_path != target:
                shutil.copy2(prod_path, target)
                data["copied_to"] = str(target)
        if args.json:
            _emit_json({"ok": True, "path": str(target), "data": data})
            return 0
        print(f"Backup exported to {target}")
        return 0

    if sub == "import":
        if not target.is_file():
            raise CliError(f"Backup file not found: {target}", "FILE_NOT_FOUND")
        resp = client.request(
            "POST",
            "/api/v1/backup/import",
            rpc_method="backup.import",
            params={"path": str(target), "input_path": str(target)},
        )
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"Backup imported from {target}")
        return 0

    raise CliError(f"Unknown backup subcommand: {sub}", "USAGE_ERROR", 2)


def _cmd_license(args: argparse.Namespace, client: HydraClient, runtime: dict[str, Any]) -> int:
    sub = args.license_cmd
    if sub == "status":
        resp = client.request("GET", "/api/v1/license", rpc_method="license.get")
        data = resp.get("data") or {}
        if args.json:
            _emit_json({"ok": True, "data": data})
            return 0
        _print_kv(
            "HydraDesk License Status",
            [
                ("Tier / Label", f"{data.get('tier', '')} ({data.get('label', '')})"),
                ("Max Seats", data.get("max_seats", 12)),
                ("Installation ID", data.get("installation_id", "")),
                ("HWID", data.get("hwid", "")),
                ("Client", f"{data.get('client_name', '')} <{data.get('client_email', '')}>"),
                ("Expires", data.get("expires_at") or "Never"),
                ("Master License", "Active" if data.get("master_license") else "None"),
                ("Keys Recorded", len(data.get("keys") or [])),
            ],
        )
        return 0

    if sub == "activate":
        payload = {
            "key": args.key,
            "client_name": getattr(args, "name", "") or "",
            "client_email": getattr(args, "email", "") or "",
        }
        resp = client.request("POST", "/api/v1/license/activate", rpc_method="license.activate", params=payload)
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print(f"License key activated: {args.key}")
        return 0

    if sub == "deactivate":
        key_val = getattr(args, "key", None) or ""
        payload = {
            "key_ids": [key_val] if key_val else None,
            "keys": [key_val] if key_val else [],
            "key": key_val,
            "reason": getattr(args, "reason", "") or "CLI deactivation",
            "email": getattr(args, "email", "") or "",
        }
        resp = client.request("POST", "/api/v1/license/deactivate", rpc_method="license.deactivate", params=payload)
        if args.json:
            _emit_json({"ok": True, "data": resp.get("data")})
            return 0
        print("License deactivated.")
        return 0

    if sub == "history":
        resp = client.request("GET", "/api/v1/license", rpc_method="license.get")
        data = resp.get("data") or {}
        keys = data.get("keys") or []
        if getattr(args, "out", None):
            out_file = Path(args.out).expanduser().resolve()
            out_file.parent.mkdir(parents=True, exist_ok=True)
            lines = [
                f"HydraDesk Control Activation History",
                f"Installation ID: {data.get('installation_id', '')}",
                f"HWID: {data.get('hwid', '')}",
                "",
            ]
            for k in keys:
                if isinstance(k, dict):
                    lines.append(
                        f"{k.get('masked_key') or k.get('key')} | {k.get('tier')} | "
                        f"seats={k.get('seats')} | status={k.get('status')} | "
                        f"activated={k.get('activated_at')} | transfers={k.get('transfers_used', 0)}/{k.get('transfers_limit', 4)}"
                    )
            out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if args.json:
            _emit_json({"ok": True, "installation_id": data.get("installation_id"), "keys": keys})
            return 0
        _print_table(
            ["KEY", "TIER", "SEATS", "STATUS", "EXPIRES", "TRANSFERS"],
            [
                [
                    k.get("masked_key") or k.get("key") or "",
                    k.get("tier", ""),
                    k.get("seats", ""),
                    k.get("status", ""),
                    k.get("expires_at") or "Never",
                    f"{k.get('transfers_used', 0)}/{k.get('transfers_limit', 4)}",
                ]
                for k in keys
                if isinstance(k, dict)
            ],
            "No license activations recorded.",
        )
        return 0

    if sub == "clear":
        return _cmd_clean_license(args, client, runtime)

    if sub == "make-master":
        return _cmd_make_master(args, client, runtime)

    raise CliError(f"Unknown license subcommand: {sub}", "USAGE_ERROR", 2)


def _run_local_driver_preflight() -> dict[str, Any]:
    script = PROJECT_ROOT / "drivers" / "scripts" / "driver-preflight.ps1"
    if script.is_file() and _is_windows():
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Json"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                return json.loads(proc.stdout)
            except Exception:
                pass
    return {
        "mode": "usermode",
        "is_admin": _is_admin(),
        "preflight_script": str(script),
        "preflight_script_present": script.is_file(),
    }


def _cmd_drivers(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.drivers_cmd
    if sub == "preflight":
        local_pf = _run_local_driver_preflight()
        daemon_data: dict[str, Any] = {}
        try:
            resp = client.request("GET", "/api/v1/drivers/status", rpc_method="drivers.status")
            daemon_data = resp.get("data") or {}
        except CliError:
            pass
        combined = {**daemon_data, "preflight": local_pf} if daemon_data else local_pf
        if args.json:
            _emit_json({"ok": True, "data": combined})
            return 0
        _print_kv(
            "Kernel Driver Preflight Audit",
            [(k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in combined.items()],
        )
        return 0

    if sub == "status":
        try:
            resp = client.request("GET", "/api/v1/drivers/status", rpc_method="drivers.status")
            data = resp.get("data") or {}
        except CliError as exc:
            if exc.code != "DAEMON_UNREACHABLE":
                raise
            data = _run_local_driver_preflight()
        if args.json:
            _emit_json({"ok": True, "data": data})
            return 0
        _print_kv(
            "Kernel Driver Status",
            [
                ("Runtime Mode", data.get("runtime_mode") or data.get("mode") or "usermode"),
                ("Admin Elevated", data.get("is_admin", _is_admin())),
                ("Test Signing", data.get("test_signing", data.get("testsigning", "unknown"))),
                ("Secure Boot", data.get("secure_boot", "unknown")),
                ("HVCI", data.get("hvci", "unknown")),
            ],
        )
        drivers = data.get("drivers")
        if isinstance(drivers, dict) and drivers:
            print()
            _print_table(
                ["DRIVER", "INSTALLED", "CONNECTED", "STATE"],
                [
                    [
                        name,
                        "yes" if isinstance(info, dict) and info.get("installed") else "no",
                        "yes" if isinstance(info, dict) and info.get("connected") else "no",
                        info.get("state", "not_installed") if isinstance(info, dict) else str(info),
                    ]
                    for name, info in drivers.items()
                ],
            )
        return 0

    raise CliError(f"Unknown drivers subcommand: {sub}", "USAGE_ERROR", 2)


def _cmd_diagnostics(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.diagnostics_cmd
    if sub != "report":
        raise CliError(f"Unknown diagnostics subcommand: {sub}", "USAGE_ERROR", 2)

    level = max(1, min(5, int(args.level)))
    out_path = str(Path(args.out).expanduser().resolve()) if getattr(args, "out", None) else ""
    payload: dict[str, Any] = {
        "level": level,
        "basic_hydra": level >= 1,
        "license_info": level >= 2,
        "basic_sysinfo": level >= 3,
        "detailed_sysinfo": level >= 4,
        "debug_minidumps": level >= 5,
        "request_type": getattr(args, "request_type", "other") or "other",
        "email": getattr(args, "email", "") or "",
        "description": getattr(args, "description", "") or "Generated via hydractl diagnostics report",
        "attachments": [str(Path(a).expanduser().resolve()) for a in (getattr(args, "attach", None) or [])],
    }
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        payload["output_path"] = out_path

    resp = client.request(
        "POST",
        "/api/v1/diagnostics/report",
        rpc_method="diagnostics.report",
        params=payload,
    )
    data = resp.get("data") or {}
    produced = data.get("path") or data.get("zip_path") or data.get("report_path") or ""
    if out_path and produced:
        prod_file = Path(str(produced)).resolve()
        dest_file = Path(out_path).resolve()
        if prod_file.is_file() and prod_file != dest_file:
            shutil.copy2(prod_file, dest_file)
            data["copied_to"] = str(dest_file)

    if args.json:
        _emit_json({"ok": True, "level": level, "data": data})
        return 0
    final_path = out_path or produced or "(created)"
    print(f"Diagnostics report (level {level}) created: {final_path}")
    return 0


def _cmd_logs(args: argparse.Namespace, client: HydraClient, _runtime: dict[str, Any]) -> int:
    sub = args.logs_cmd
    if sub != "tail":
        raise CliError(f"Unknown logs subcommand: {sub}", "USAGE_ERROR", 2)

    query = {"limit": int(args.lines), "level": str(args.level).upper()}
    resp = client.request("GET", "/api/v1/logs", rpc_method="logs.get", query=query)
    data = resp.get("data") or {}
    entries = data.get("entries") or data.get("logs") or (data if isinstance(data, list) else [])
    if args.json:
        _emit_json({"ok": True, "count": len(entries), "entries": entries})
        return 0
    _print_table(
        ["TIMESTAMP", "LEVEL", "CATEGORY", "MESSAGE"],
        [
            [
                _truncate(e.get("timestamp") or e.get("ts") or "", 24),
                e.get("level", "INFO"),
                _truncate(e.get("category") or e.get("source") or "", 18),
                _truncate(e.get("message") or "", 72),
            ]
            for e in entries
            if isinstance(e, dict)
        ],
        "No log entries found.",
    )
    return 0


# ---------------------------------------------------------------------------
# Argument Parser Builder (supports global flags before OR after subcommand)
# ---------------------------------------------------------------------------


def _normalize_legacy_argv(argv: list[str]) -> list[str]:
    """Translate HydraDesk single-dash legacy flags (-wpn, -autostart) for argparse."""
    mapping = {
        "-wpn": "--wpn",
        "-autostart": "--autostart",
        "-make-master": "--make-master",
        "-clean-license": "--clean-license",
    }
    return [mapping.get(tok.lower(), tok) if tok.startswith("-") and not tok.startswith("--") else tok for tok in argv]


def build_parser() -> argparse.ArgumentParser:
    # Shared global options (SUPPRESS default on subparsers so root flags aren't overwritten)
    common = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    common.add_argument("--data-dir", help="Override HydraDesk data directory containing runtime.json")
    common.add_argument("--url", help="Explicit daemon HTTP base URL (e.g. http://127.0.0.1:47821)")
    common.add_argument("--token", help="Explicit Bearer auth token")
    common.add_argument("--pipe-name", help="Explicit Windows Named Pipe name (default: HydraDeskIPC)")
    common.add_argument(
        "--transport",
        choices=["auto", "pipe", "http"],
        help="IPC transport: auto (Named Pipe -> HTTP fallback), pipe, or http",
    )
    common.add_argument("--timeout", type=float, help="IPC request timeout in seconds (default: 15)")
    common.add_argument("--lang", choices=["auto", "ru", "en"], help="Output language (auto|ru|en)")
    common.add_argument("-v", "--verbose", action="store_true", help="Verbose IPC diagnostics to stderr")

    parser = argparse.ArgumentParser(
        prog="hydractl",
        description=(
            f"{APP_NAME} CLI (v{APP_VERSION}) — Windows Multiseat Administration & HydraDesk Legacy Compatibility Tool.\n"
            "Connects via Named Pipe (\\\\.\\pipe\\HydraDeskIPC) with automatic HTTP REST fallback."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "HydraDesk Legacy Flags:\n"
            "  hydractl -wpn                    Print current workplace # and exit with code 1..12 (or 0)\n"
            "  hydractl -autostart              Execute runonlogin / runonloginN startup scripts\n"
            "  hydractl --make-master           Create Master License package record\n"
            "  hydractl --clean-license         Clear all local licenses\n\n"
            "Examples:\n"
            "  hydractl status --json\n"
            "  hydractl devices list --type keyboard\n"
            "  hydractl devices assign \"HID\\VID_0461...\" --seat 2 --apply\n"
            "  hydractl workplaces set-cpu 2 8-15 --apply\n"
            "  hydractl displays identify --duration 4\n"
            "  hydractl diagnostics report --level 3 --out C:\\temp\\HydraDesk-diag.zip\n"
        ),
    )
    # Set real defaults on root parser
    parser.add_argument("--json", action="store_true", default=False, help="Output machine-readable JSON")
    parser.add_argument("--data-dir", default=None, help="Override HydraDesk data directory containing runtime.json")
    parser.add_argument("--url", default=None, help="Explicit daemon HTTP base URL (e.g. http://127.0.0.1:47821)")
    parser.add_argument("--token", default=None, help="Explicit Bearer auth token")
    parser.add_argument("--pipe-name", default=None, help="Explicit Windows Named Pipe name (default: HydraDeskIPC)")
    parser.add_argument(
        "--transport",
        choices=["auto", "pipe", "http"],
        default="auto",
        help="IPC transport: auto (Named Pipe -> HTTP fallback), pipe, or http",
    )
    parser.add_argument("--timeout", type=float, default=15.0, help="IPC request timeout in seconds (default: 15)")
    parser.add_argument("--lang", choices=["auto", "ru", "en"], default="auto", help="Output language (auto|ru|en)")
    parser.add_argument("-v", "--verbose", action="store_true", default=False, help="Verbose IPC diagnostics to stderr")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} CLI (hydractl) v{APP_VERSION}")

    # HydraDesk Legacy Flags
    legacy = parser.add_argument_group("HydraDesk legacy compatibility flags")
    legacy.add_argument("--wpn", action="store_true", default=False, help="[-wpn] Print workplace # and exit with code = workplace # (0..12)")
    legacy.add_argument("--autostart", action="store_true", default=False, help="[-autostart] Run runonlogin* scripts and seat startup apps")
    legacy.add_argument("--make-master", action="store_true", default=False, help="Create Master License package record")
    legacy.add_argument("--clean-license", action="store_true", default=False, help="Clear all local licenses")
    # Optional modifiers for legacy flags
    legacy.add_argument("--seat", type=int, default=None, help="Workplace override for -autostart")
    legacy.add_argument("--scripts-dir", default=None, help="Extra directory to scan for runonlogin* scripts")
    legacy.add_argument("--dry-run", action="store_true", default=False, help="Dry run (for -autostart / service install)")
    legacy.add_argument("--wait", action="store_true", default=False, help="Wait for autostart scripts to finish")
    legacy.add_argument("--package-id", default="", help="Batch key / package ID for --make-master")
    legacy.add_argument("--password", default="", help="Optional password for --make-master")
    legacy.add_argument("--seats", type=int, default=12, help="Seat count for --make-master (default: 12)")
    legacy.add_argument("--out", default=None, help="Optional output file path for --make-master")

    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    # 1. status
    p_status = subparsers.add_parser("status", parents=[common], help="Show HydraDesk daemon, seats, dirty/reboot state & HWID")
    p_status.set_defaults(handler=_cmd_status)

    # 2. devices
    p_dev = subparsers.add_parser("devices", parents=[common], help="List, refresh, assign, and indicate hardware devices")
    dev_sub = p_dev.add_subparsers(dest="devices_cmd", required=True)
    p_dev_list = dev_sub.add_parser("list", parents=[common], help="List discovered Windows hardware devices")
    p_dev_list.add_argument(
        "--type",
        "--class",
        dest="type",
        choices=["all", "display", "keyboard", "mouse", "audio", "audio_render", "audio_capture", "usb", "usb_hub", "hid", "camera", "smartcard", "video_adapter"],
        default="all",
        help="Filter by device type",
    )
    dev_sub.add_parser("refresh", parents=[common], help="Trigger immediate live hardware re-enumeration")
    p_dev_assign = dev_sub.add_parser("assign", parents=[common], help="Assign device to a workplace or shared seats")
    p_dev_assign.add_argument("device_id", help="Canonical device ID / PnP instance ID")
    assign_grp = p_dev_assign.add_mutually_exclusive_group(required=True)
    assign_grp.add_argument("--seat", help="Exclusive seat number 1..12 (or 0/none to unassign)")
    assign_grp.add_argument("--shared", help="Shared seat list (e.g. 1,2 or all)")
    p_dev_assign.add_argument("--apply", action="store_true", default=False, help="Immediately apply draft config")
    p_dev_ind = dev_sub.add_parser("indicate", parents=[common], help="Trigger visual/audio self-indication for a device")
    p_dev_ind.add_argument("device_id", help="Device ID to indicate")
    p_dev_ind.add_argument("--type", dest="device_type", default="auto", help="Device type hint (display|audio|keyboard|mouse)")
    p_dev_ind.add_argument("--duration", type=float, default=4.0, help="Indication duration in seconds")
    p_dev.set_defaults(handler=_cmd_devices)

    # 3. workplaces
    p_wp = subparsers.add_parser("workplaces", parents=[common], help="Manage multiseat workplaces 1..12")
    wp_sub = p_wp.add_subparsers(dest="workplaces_cmd", required=True)
    p_wp_list = wp_sub.add_parser("list", parents=[common], help="List workplaces and runtime states")
    p_wp_list.add_argument("--all", action="store_true", default=False, help="Show all 12 slots including disabled")
    p_wp_start = wp_sub.add_parser("start", parents=[common], help="Start all workplaces or a specific workplace")
    p_wp_start.add_argument("id", nargs="?", type=int, default=None, help="Optional workplace ID (1..12)")
    p_wp_stop = wp_sub.add_parser("stop", parents=[common], help="Stop all workplaces or a specific workplace")
    p_wp_stop.add_argument("id", nargs="?", type=int, default=None, help="Optional workplace ID (1..12)")
    p_wp_relogin = wp_sub.add_parser("relogin", parents=[common], help="Force relogin/restart of a workplace")
    p_wp_relogin.add_argument("id", type=int, help="Workplace ID (1..12)")
    p_wp_lock = wp_sub.add_parser("lock", parents=[common], help="Lock or unlock keyboard/mouse input on a workplace")
    p_wp_lock.add_argument("id", type=int, help="Workplace ID (1..12)")
    lock_grp = p_wp_lock.add_mutually_exclusive_group(required=True)
    lock_grp.add_argument("--on", action="store_true", default=False, help="Lock input")
    lock_grp.add_argument("--off", action="store_true", default=False, help="Unlock input")
    p_wp_rename = wp_sub.add_parser("rename", parents=[common], help="Rename a workplace")
    p_wp_rename.add_argument("id", type=int, help="Workplace ID (1..12)")
    p_wp_rename.add_argument("name", help="New display name")
    p_wp_rename.add_argument("--apply", action="store_true", default=False, help="Immediately apply draft config")
    p_wp_ip = wp_sub.add_parser("set-ip", parents=[common], help="Assign static IPv4 address to a workplace")
    p_wp_ip.add_argument("id", type=int, help="Workplace ID (1..12)")
    p_wp_ip.add_argument("ipv4", help="Static IPv4 address (or 'none' to clear)")
    p_wp_ip.add_argument("--mode", choices=["all_apps", "selected_only", "all_except_selected"], default=None)
    p_wp_ip.add_argument("--adapter", default=None, help="Optional network adapter alias")
    p_wp_ip.add_argument("--apply", action="store_true", default=False, help="Immediately apply draft config")
    p_wp_cpu = wp_sub.add_parser("set-cpu", parents=[common], help="Assign logical CPU cores to a workplace")
    p_wp_cpu.add_argument("id", type=int, help="Workplace ID (1..12)")
    p_wp_cpu.add_argument("cores", help="Core list/ranges (e.g. 0,1,2,3 or 0-7 or 'all')")
    p_wp_cpu.add_argument("--apply", action="store_true", default=False, help="Immediately apply draft config")
    p_wp.set_defaults(handler=_cmd_workplaces)

    # 4. config
    p_cfg = subparsers.add_parser("config", parents=[common], help="Inspect, diff, edit, apply, cancel, or reset configuration")
    cfg_sub = p_cfg.add_subparsers(dest="config_cmd", required=True)
    p_cfg_show = cfg_sub.add_parser("show", parents=[common], help="Show active configuration summary")
    p_cfg_show.add_argument("--committed", action="store_true", default=False, help="Show committed instead of draft")
    p_cfg_diff = cfg_sub.add_parser("diff", parents=[common], help="Compare draft against saved config or profile")
    p_cfg_diff.add_argument("--profile", default=None, help="Compare against named hardware profile")
    cfg_sub.add_parser("apply", parents=[common], help="Commit staged draft configuration")
    cfg_sub.add_parser("cancel", parents=[common], help="Discard staged draft changes")
    p_cfg_reset = cfg_sub.add_parser("reset", parents=[common], help="Reset configuration to factory defaults")
    p_cfg_reset.add_argument("--yes", "-y", action="store_true", default=False, help="Skip confirmation")
    p_cfg_set = cfg_sub.add_parser("set", parents=[common], help="Set a dotted configuration key in draft")
    p_cfg_set.add_argument("key", help="Dotted key path (e.g. general.language or hotkeys.switch_input_key)")
    p_cfg_set.add_argument("value", help="Value (JSON/bool/int/string)")
    p_cfg_set.add_argument("--apply", action="store_true", default=False, help="Immediately apply draft config")
    p_cfg.set_defaults(handler=_cmd_config)

    # 5. service
    p_svc = subparsers.add_parser("service", parents=[common], help="Enable/disable HydraDesk and manage daemon or Windows service")
    svc_sub = p_svc.add_subparsers(dest="service_cmd", required=True)
    svc_sub.add_parser("enable", parents=[common], help="Enable HydraDesk multiseat")
    svc_sub.add_parser("disable", parents=[common], help="Disable HydraDesk multiseat")
    p_svc_start = svc_sub.add_parser("start-daemon", parents=[common], help="Start background user-mode daemon")
    p_svc_start.add_argument("--host", default=DEFAULT_HTTP_HOST, help="Bind host (default: 127.0.0.1)")
    p_svc_start.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT, help="Bind port (default: 47821)")
    p_svc_start.add_argument("--wait", type=float, default=10.0, help="Seconds to wait for /api/v1/health")
    svc_sub.add_parser("stop-daemon", parents=[common], help="Stop running user-mode daemon")
    p_svc_inst = svc_sub.add_parser("install-service", parents=[common], help="Install HydraDeskSvc Windows service (Admin)")
    p_svc_inst.add_argument("--dry-run", action="store_true", default=False, help="Print install command without executing")
    p_svc_uninst = svc_sub.add_parser("uninstall-service", parents=[common], help="Remove HydraDeskSvc Windows service (Admin)")
    p_svc_uninst.add_argument("--dry-run", action="store_true", default=False, help="Print uninstall command without executing")
    p_svc.set_defaults(handler=_cmd_service)

    # 6. displays
    p_disp = subparsers.add_parser("displays", parents=[common], help="Identify monitors, manage monitor splits, reset video")
    disp_sub = p_disp.add_subparsers(dest="displays_cmd", required=True)
    p_disp_id = disp_sub.add_parser("identify", parents=[common], help="Show on-screen Monitor Identify overlays (1.1, 1.2...)")
    p_disp_id.add_argument("--duration", type=float, default=4.0, help="Overlay duration in seconds (default: 4)")
    p_disp_id.add_argument("--display", default=None, help="Optional single display ID")
    p_disp_split = disp_sub.add_parser("split", parents=[common], help="Configure single-monitor split layout")
    p_disp_split.add_argument("display", help="Source display ID (e.g. \\\\.\\DISPLAY1)")
    p_disp_split.add_argument("--layout", choices=["2x1", "1x2", "2x2"], required=True, help="Split grid layout")
    split_grp = p_disp_split.add_mutually_exclusive_group()
    split_grp.add_argument("--enable", action="store_true", default=True, help="Enable split layout (default)")
    split_grp.add_argument("--disable", action="store_true", default=False, help="Disable split layout")
    disp_sub.add_parser("reset-video", parents=[common], help="Refresh/reset video subsystem")
    p_disp.set_defaults(handler=_cmd_displays)

    # 7. input
    p_inp = subparsers.add_parser("input", parents=[common], help="Control keyboard/mouse switcher and live activity tests")
    inp_sub = p_inp.add_subparsers(dest="input_cmd", required=True)
    inp_sub.add_parser("switch", parents=[common], help="Rotate input focus to next workplace (Ctrl+F12)")
    p_inp_sim = inp_sub.add_parser("simulate", parents=[common], help="Simulate device activity blink event")
    p_inp_sim.add_argument("device_id", help="Input device ID")
    p_inp_sim.add_argument("--type", dest="device_type", default="keyboard", help="keyboard|mouse|hid")
    p_inp_sim.add_argument("--detail", default="", help="Optional event detail text")
    p_inp.set_defaults(handler=_cmd_input)

    # 8. audio
    p_aud = subparsers.add_parser("audio", parents=[common], help="List WASAPI audio endpoints and set default endpoint")
    aud_sub = p_aud.add_subparsers(dest="audio_cmd", required=True)
    aud_sub.add_parser("list", parents=[common], help="List render & capture WASAPI audio endpoints")
    p_aud_def = aud_sub.add_parser("set-default", parents=[common], help="Set Windows default audio endpoint via PolicyConfig")
    p_aud_def.add_argument("device_id", help="WASAPI MMDevice endpoint ID")
    p_aud_def.add_argument("--role", choices=["all", "console", "multimedia", "communications"], default="all")
    p_aud.set_defaults(handler=_cmd_audio)

    # 9. profiles
    p_prof = subparsers.add_parser("profiles", parents=[common], help="Manage named hardware configuration profiles")
    prof_sub = p_prof.add_subparsers(dest="profiles_cmd", required=True)
    prof_sub.add_parser("list", parents=[common], help="List saved profiles")
    p_prof_save = prof_sub.add_parser("save", parents=[common], help="Save current config as profile")
    p_prof_save.add_argument("name", help="Profile name")
    p_prof_save.add_argument("--description", default="", help="Optional description")
    p_prof_load = prof_sub.add_parser("load", parents=[common], help="Load profile into draft")
    p_prof_load.add_argument("name", help="Profile name")
    p_prof_load.add_argument("--apply", action="store_true", default=False, help="Immediately apply loaded profile")
    p_prof_del = prof_sub.add_parser("delete", parents=[common], help="Delete saved profile")
    p_prof_del.add_argument("name", help="Profile name")
    p_prof.set_defaults(handler=_cmd_profiles)

    # 10. backup
    p_bak = subparsers.add_parser("backup", parents=[common], help="Export or import .hdbak configuration archives")
    bak_sub = p_bak.add_subparsers(dest="backup_cmd", required=True)
    p_bak_exp = bak_sub.add_parser("export", parents=[common], help="Export full configuration backup ZIP")
    p_bak_exp.add_argument("path", help="Destination .hdbak / .zip file path")
    p_bak_imp = bak_sub.add_parser("import", parents=[common], help="Import configuration backup ZIP")
    p_bak_imp.add_argument("path", help="Source .hdbak / .zip file path")
    p_bak.set_defaults(handler=_cmd_backup)

    # 11. license
    p_lic = subparsers.add_parser("license", parents=[common], help="Manage local licenses, activation history, and master keys")
    lic_sub = p_lic.add_subparsers(dest="license_cmd", required=True)
    lic_sub.add_parser("status", parents=[common], help="Show current license status and HWID")
    p_lic_act = lic_sub.add_parser("activate", parents=[common], help="Activate a license key")
    p_lic_act.add_argument("key", help="Activation key (e.g. HYDRA-PRO12-XXXX-XXXX-XXXX)")
    p_lic_act.add_argument("--name", default="", help="Registered user name")
    p_lic_act.add_argument("--email", default="", help="Registered email")
    p_lic_deact = lic_sub.add_parser("deactivate", parents=[common], help="Deactivate active license key")
    p_lic_deact.add_argument("--key", default="", help="Specific key to deactivate")
    p_lic_deact.add_argument("--reason", default="", help="Deactivation reason")
    p_lic_deact.add_argument("--email", default="", help="Notification email")
    p_lic_hist = lic_sub.add_parser("history", parents=[common], help="Show activation history on this PC")
    p_lic_hist.add_argument("--out", default=None, help="Optional .txt file to export history")
    p_lic_clr = lic_sub.add_parser("clear", parents=[common], help="Clear all local licenses")
    p_lic_clr.add_argument("--yes", "-y", action="store_true", default=False, help="Skip confirmation")
    p_lic_mm = lic_sub.add_parser("make-master", parents=[common], help="Create Master License package record")
    p_lic_mm.add_argument("--package-id", default="", help="Batch key / package ID")
    p_lic_mm.add_argument("--password", default="", help="Optional activation password")
    p_lic_mm.add_argument("--seats", type=int, default=12, help="Seat count (2..12)")
    p_lic_mm.add_argument("--out", default=None, help="Optional export JSON file path")
    p_lic.set_defaults(handler=_cmd_license)

    # 12. drivers
    p_drv = subparsers.add_parser("drivers", parents=[common], help="Inspect kernel driver status and WDK/boot preflight")
    drv_sub = p_drv.add_subparsers(dest="drivers_cmd", required=True)
    drv_sub.add_parser("status", parents=[common], help="Show kernel driver connection & IOCTL status")
    drv_sub.add_parser("preflight", parents=[common], help="Run WDK/SecureBoot/TestSigning/HVCI preflight audit")
    p_drv.set_defaults(handler=_cmd_drivers)

    # 13. diagnostics
    p_diag = subparsers.add_parser("diagnostics", parents=[common], help="Generate HydraDesk-compatible technical support ZIP report")
    diag_sub = p_diag.add_subparsers(dest="diagnostics_cmd", required=True)
    p_diag_rep = diag_sub.add_parser("report", parents=[common], help="Build sanitized diagnostics ZIP bundle")
    p_diag_rep.add_argument("--level", type=int, choices=[1, 2, 3, 4, 5], default=3, help="Report verbosity level 1..5 (default: 3)")
    p_diag_rep.add_argument("--out", default=None, help="Output ZIP file path")
    p_diag_rep.add_argument("--type", dest="request_type", default="other", help="Support request category")
    p_diag_rep.add_argument("--email", default="", help="Contact email")
    p_diag_rep.add_argument("--description", default="", help="Problem description")
    p_diag_rep.add_argument("--attach", action="append", default=[], help="Extra file to attach (repeatable)")
    p_diag.set_defaults(handler=_cmd_diagnostics)

    # 14. logs
    p_logs = subparsers.add_parser("logs", parents=[common], help="Inspect daemon and multiseat audit logs")
    logs_sub = p_logs.add_subparsers(dest="logs_cmd", required=True)
    p_logs_tail = logs_sub.add_parser("tail", parents=[common], help="Show recent log entries")
    p_logs_tail.add_argument("--lines", "-n", type=int, default=50, help="Number of log lines (default: 50)")
    p_logs_tail.add_argument(
        "--level",
        choices=["TRACE", "DEBUG", "INFO", "WARN", "ERROR"],
        default="INFO",
        help="Minimum severity level (default: INFO)",
    )
    p_logs.set_defaults(handler=_cmd_logs)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_console_utf8()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    normalized = _normalize_legacy_argv(raw_argv)
    parser = build_parser()
    args = parser.parse_args(normalized)

    runtime = discover_runtime(
        data_dir=args.data_dir,
        url=args.url,
        token=args.token,
        pipe_name=args.pipe_name,
    )
    client = HydraClient(
        runtime=runtime,
        transport=args.transport,
        timeout=args.timeout,
        verbose=args.verbose,
    )

    try:
        # Check HydraDesk legacy flags first
        if args.wpn:
            return _cmd_wpn(args, client, runtime)
        if args.autostart:
            return _cmd_autostart(args, client, runtime)
        if args.make_master:
            return _cmd_make_master(args, client, runtime)
        if args.clean_license:
            return _cmd_clean_license(args, client, runtime)

        handler = getattr(args, "handler", None)
        if handler is None:
            parser.print_help()
            return 0
        return int(handler(args, client, runtime))
    except CliError as exc:
        if args.json:
            _emit_json(
                {
                    "ok": False,
                    "error": {
                        "code": exc.code,
                        "message": exc.message,
                        "details": exc.details,
                    },
                }
            )
        else:
            print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return int(exc.exit_code)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
