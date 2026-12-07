"""Main CLI daemon entrypoint (`python -m engine.daemon`) for HydraDesk Control."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import signal
import sys
import threading
from typing import Any

from aiohttp import web

from engine.constants import (
    APP_VERSION,
    DEFAULT_HTTP_HOST,
    DEFAULT_HTTP_PORT,
    DEFAULT_PIPE_NAME,
    UI_DIST_DIR,
    pipe_full_path,
    resolve_data_dir,
)
from engine.core_app import HydraEngineApp
from engine.ipc.auth import TokenAuthenticator
from engine.ipc.http_server import create_http_app
from engine.ipc.named_pipe import NamedPipeRpcServer
from engine.models import utc_now_iso


class HydraDaemon:
    """Lifecycle wrapper combining HydraEngineApp, aiohttp HTTP/WS, Named Pipe RPC, and runtime.json."""

    def __init__(
        self,
        host: str = DEFAULT_HTTP_HOST,
        port: int = DEFAULT_HTTP_PORT,
        pipe_name: str = DEFAULT_PIPE_NAME,
        data_dir: str | Path | None = None,
        enable_raw_input: bool = True,
        enable_pnp_monitor: bool = True,
        ui_dist_dir: Path | None = None,
        token_override: str | None = None,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.pipe_name = pipe_name
        self.data_dir = resolve_data_dir(data_dir)
        self.ui_dist_dir = ui_dist_dir or UI_DIST_DIR
        self.runtime_file = self.data_dir / "runtime.json"

        self.auth = TokenAuthenticator(self.data_dir, token_override=token_override)
        self.engine = HydraEngineApp(
            data_dir=self.data_dir,
            enable_raw_input=enable_raw_input,
            enable_pnp_monitor=enable_pnp_monitor,
        )
        self.pipe_server = NamedPipeRpcServer(
            engine=self.engine,
            auth=self.auth,
            pipe_name=self.pipe_name,
        )

        self._stop_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._runner: web.AppRunner | None = None

    def _write_runtime_file(self) -> None:
        payload: dict[str, Any] = {
            "pid": os.getpid(),
            "version": APP_VERSION,
            "host": self.host,
            "port": self.port,
            "url": f"http://{self.host}:{self.port}",
            "pipe_name": self.pipe_name,
            "pipe_path": pipe_full_path(self.pipe_name),
            "token_file": str(self.auth.token_path),
            "data_dir": str(self.data_dir),
            "mode": self.engine.orchestrator.runtime_mode,
            "started_at": self.engine.started_at_iso,
            "updated_at": utc_now_iso(),
        }
        tmp = self.runtime_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.runtime_file)

    def _cleanup_runtime_file(self) -> None:
        try:
            if self.runtime_file.exists():
                raw = json.loads(self.runtime_file.read_text(encoding="utf-8"))
                if int(raw.get("pid", 0)) == os.getpid():
                    self.runtime_file.unlink()
        except Exception:
            pass

    def request_stop(self) -> None:
        loop = self._loop
        ev = self._stop_event
        if loop and ev and not loop.is_closed():
            loop.call_soon_threadsafe(ev.set)

    async def run_async(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event()

        app = create_http_app(self.engine, self.auth, ui_dist_dir=self.ui_dist_dir)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, self.host, self.port)
        await site.start()

        self.pipe_server.start()
        self.engine.start_background_monitors()
        self._write_runtime_file()

        print(
            f"[HydraDesk Control v{APP_VERSION}] Daemon listening on http://{self.host}:{self.port} "
            f"| Pipe: {pipe_full_path(self.pipe_name)} "
            f"| Mode: {self.engine.orchestrator.runtime_mode} "
            f"| DataDir: {self.data_dir}",
            flush=True,
        )

        # Auto-start workplaces if configured for system_boot
        cfg = self.engine.config.get_committed()
        if cfg.general.hydra_enabled and cfg.general.startup_mode == "system_boot":
            self.engine.start_workplaces()

        try:
            await self._stop_event.wait()
        finally:
            self.pipe_server.stop()
            self.engine.shutdown()
            await self._runner.cleanup()
            self._cleanup_runtime_file()

    def run_forever(self) -> None:
        def _sig_handler(_signum: int, _frame: Any) -> None:
            self.request_stop()

        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):
                try:
                    signal.signal(sig, _sig_handler)
                except Exception:
                    pass

        try:
            asyncio.run(self.run_async())
        except KeyboardInterrupt:
            pass


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m engine.daemon",
        description="HydraDesk Control Multiseat Engine Daemon (HTTP REST + WebSocket + Named Pipe RPC)",
    )
    parser.add_argument("--host", default=DEFAULT_HTTP_HOST, help="Bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT, help="Bind TCP port (default 47821)")
    parser.add_argument("--pipe-name", default=DEFAULT_PIPE_NAME, help="Named Pipe name (default HydraDeskIPC)")
    parser.add_argument("--data-dir", default=None, help="Override persistent data directory")
    parser.add_argument("--no-raw-input", action="store_true", help="Disable live Win32 WM_INPUT listener")
    parser.add_argument("--no-pnp", action="store_true", help="Disable live WM_DEVICECHANGE PnP monitor")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    daemon = HydraDaemon(
        host=args.host,
        port=args.port,
        pipe_name=args.pipe_name,
        data_dir=args.data_dir,
        enable_raw_input=not args.no_raw_input,
        enable_pnp_monitor=not args.no_pnp,
    )
    daemon.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
