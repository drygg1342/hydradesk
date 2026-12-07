"""Real Windows Service (`HydraDeskSvc`) via pywin32 win32serviceutil.ServiceFramework."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import threading

import servicemanager
import win32event
import win32service
import win32serviceutil

# Ensure project root is importable when invoked by Windows SCM (pythonservice.exe)
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from engine.constants import (
    DEFAULT_HTTP_HOST,
    DEFAULT_HTTP_PORT,
    DEFAULT_PIPE_NAME,
    SERVICE_DESCRIPTION,
    SERVICE_DISPLAY_NAME,
    SERVICE_NAME,
)
from engine.daemon import HydraDaemon


class HydraDeskService(win32serviceutil.ServiceFramework):
    """Windows Service host running HydraDaemon under LocalSystem."""

    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = SERVICE_DISPLAY_NAME
    _svc_description_ = SERVICE_DESCRIPTION

    def __init__(self, args: list[str]) -> None:
        super().__init__(args)
        self._stop_event = win32event.CreateEvent(None, 0, 0, None)
        self._daemon: HydraDaemon | None = None
        self._daemon_thread: threading.Thread | None = None

    def SvcStop(self) -> None:
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        servicemanager.LogInfoMsg(f"{SERVICE_NAME}: Stop requested by Windows SCM.")
        if self._daemon is not None:
            self._daemon.request_stop()
        win32event.SetEvent(self._stop_event)

    def SvcDoRun(self) -> None:
        servicemanager.LogMsg(
            servicemanager.EVENTLOG_INFORMATION_TYPE,
            servicemanager.PYS_SERVICE_STARTED,
            (self._svc_name_, ""),
        )
        host = os.environ.get("HYDRA_HTTP_HOST", DEFAULT_HTTP_HOST)
        port = int(os.environ.get("HYDRA_HTTP_PORT", str(DEFAULT_HTTP_PORT)))
        pipe_name = os.environ.get("HYDRA_PIPE_NAME", DEFAULT_PIPE_NAME)
        data_dir = os.environ.get("HYDRADESK_DATA_DIR") or None

        self._daemon = HydraDaemon(
            host=host,
            port=port,
            pipe_name=pipe_name,
            data_dir=data_dir,
            enable_raw_input=False,  # Session 0 has no interactive desktop Raw Input; tray/GUI handles interactive sessions
            enable_pnp_monitor=True,
        )

        self._daemon_thread = threading.Thread(
            target=self._daemon.run_forever,
            name="HydraDeskSvcDaemon",
            daemon=True,
        )
        self._daemon_thread.start()

        # Block until SCM signals stop
        win32event.WaitForSingleObject(self._stop_event, win32event.INFINITE)
        if self._daemon_thread.is_alive():
            self._daemon_thread.join(timeout=8.0)

        servicemanager.LogInfoMsg(f"{SERVICE_NAME}: Stopped cleanly.")


def main() -> None:
    if len(sys.argv) == 1:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(HydraDeskService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(HydraDeskService)


if __name__ == "__main__":
    main()
