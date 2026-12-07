"""Real Windows Named Pipe (win32pipe) 4-byte LE length-prefixed JSON-RPC 2.0 server."""

from __future__ import annotations

import json
import struct
import threading
from typing import Any

import pywintypes
import win32file
import win32pipe

from engine.constants import DEFAULT_PIPE_NAME, pipe_full_path
from engine.core_app import HydraEngineApp
from engine.ipc.auth import TokenAuthenticator

MAX_FRAME_BYTES = 8 * 1024 * 1024


def _read_exact(handle: Any, length: int) -> bytes:
    buf = bytearray()
    while len(buf) < length:
        _hr, chunk = win32file.ReadFile(handle, length - len(buf))
        if not chunk:
            raise EOFError("Pipe closed while reading frame")
        buf.extend(chunk)
    return bytes(buf)


def write_pipe_frame(handle: Any, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    header = struct.pack("<I", len(body))
    win32file.WriteFile(handle, header + body)


def read_pipe_frame(handle: Any) -> dict[str, Any]:
    hdr = _read_exact(handle, 4)
    (length,) = struct.unpack("<I", hdr)
    if length == 0 or length > MAX_FRAME_BYTES:
        raise ValueError(f"Invalid IPC frame length: {length}")
    raw = _read_exact(handle, length)
    obj = json.loads(raw.decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("JSON-RPC frame must be a JSON object")
    return obj


def call_named_pipe_rpc(
    method: str,
    params: dict[str, Any] | None = None,
    token: str = "",
    pipe_name: str = DEFAULT_PIPE_NAME,
    request_id: int | str = 1,
    timeout_ms: int = 3000,
) -> dict[str, Any]:
    """Client helper for 4-byte LE framed JSON-RPC 2.0 calls over Windows Named Pipe."""
    full_path = pipe_full_path(pipe_name)
    win32pipe.WaitNamedPipe(full_path, timeout_ms)
    handle = win32file.CreateFile(
        full_path,
        win32file.GENERIC_READ | win32file.GENERIC_WRITE,
        0,
        None,
        win32file.OPEN_EXISTING,
        0,
        None,
    )
    try:
        req = {
            "jsonrpc": "2.0",
            "id": request_id,
            "token": token,
            "method": method,
            "params": params or {},
        }
        write_pipe_frame(handle, req)
        return read_pipe_frame(handle)
    finally:
        win32file.CloseHandle(handle)


class NamedPipeRpcServer:
    """Multi-client Windows Named Pipe JSON-RPC 2.0 server mapping 1:1 to HydraEngineApp."""

    def __init__(
        self,
        engine: HydraEngineApp,
        auth: TokenAuthenticator,
        pipe_name: str = DEFAULT_PIPE_NAME,
    ) -> None:
        self._engine = engine
        self._auth = auth
        self._pipe_name = pipe_name
        self._full_path = pipe_full_path(pipe_name)
        self._stop_event = threading.Event()
        self._accept_thread: threading.Thread | None = None

    @property
    def pipe_name(self) -> str:
        return self._pipe_name

    @property
    def full_path(self) -> str:
        return self._full_path

    def start(self) -> None:
        if self._accept_thread and self._accept_thread.is_alive():
            return
        self._stop_event.clear()
        self._accept_thread = threading.Thread(
            target=self._accept_loop, name="HydraNamedPipeServer", daemon=True
        )
        self._accept_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        # Connect briefly to unblock pending ConnectNamedPipe cleanly
        try:
            h = win32file.CreateFile(
                self._full_path,
                win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                0,
                None,
                win32file.OPEN_EXISTING,
                0,
                None,
            )
            win32file.CloseHandle(h)
        except Exception:
            pass
        if self._accept_thread and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=2.5)

    def _create_pipe_instance(self) -> Any:
        return win32pipe.CreateNamedPipe(
            self._full_path,
            win32pipe.PIPE_ACCESS_DUPLEX,
            win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE | win32pipe.PIPE_WAIT,
            win32pipe.PIPE_UNLIMITED_INSTANCES,
            65536,
            65536,
            0,
            None,
        )

    def _accept_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                pipe_handle = self._create_pipe_instance()
            except pywintypes.error:
                if self._stop_event.wait(0.2):
                    break
                continue

            try:
                win32pipe.ConnectNamedPipe(pipe_handle, None)
            except pywintypes.error as exc:
                # ERROR_PIPE_CONNECTED (535) means client connected before ConnectNamedPipe call
                if exc.winerror != 535:
                    try:
                        win32file.CloseHandle(pipe_handle)
                    except Exception:
                        pass
                    continue

            if self._stop_event.is_set():
                try:
                    win32pipe.DisconnectNamedPipe(pipe_handle)
                    win32file.CloseHandle(pipe_handle)
                except Exception:
                    pass
                break

            t = threading.Thread(
                target=self._serve_client,
                args=(pipe_handle,),
                name="HydraPipeClient",
                daemon=True,
            )
            t.start()

    def _serve_client(self, handle: Any) -> None:
        try:
            while not self._stop_event.is_set():
                try:
                    req = read_pipe_frame(handle)
                except (EOFError, pywintypes.error):
                    break
                resp = self._handle_rpc_request(req)
                write_pipe_frame(handle, resp)
        except Exception:
            pass
        finally:
            try:
                win32pipe.FlushFileBuffers(handle)
            except Exception:
                pass
            try:
                win32pipe.DisconnectNamedPipe(handle)
            except Exception:
                pass
            try:
                win32file.CloseHandle(handle)
            except Exception:
                pass

    def _handle_rpc_request(self, req: dict[str, Any]) -> dict[str, Any]:
        req_id = req.get("id")
        method = str(req.get("method") or "")
        params = req.get("params") or {}
        token = req.get("token")

        if method.lower() not in ("health.get", "health"):
            if not self._auth.verify(str(token or "")):
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32001, "message": "UNAUTHORIZED: Valid token required."},
                }

        try:
            result = self._engine.dispatch_rpc(method, params if isinstance(params, dict) else {})
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "ok": True,
                    "data": result,
                    "meta": self._engine.meta(),
                },
            }
        except PermissionError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32003, "message": str(exc)},
            }
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": str(exc)},
            }
        except (ValueError, FileNotFoundError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": str(exc)},
            }
        except Exception as exc:
            self._engine.audit.log("ERROR", "pipe", f"JSON-RPC error on {method}: {exc}")
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": str(exc)},
            }
