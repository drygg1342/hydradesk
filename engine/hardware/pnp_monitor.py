"""Real Windows PnP WM_DEVICECHANGE listener + periodic hardware reconciliation."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, Structure, byref, wintypes
import threading
import time
from typing import Callable

import win32con
import win32gui

WM_DEVICECHANGE = 0x0219
DBT_DEVICEARRIVAL = 0x8000
DBT_DEVICEREMOVECOMPLETE = 0x8004
DBT_DEVNODES_CHANGED = 0x0007
DBT_DEVTYP_DEVICEINTERFACE = 0x00000005
DEVICE_NOTIFY_WINDOW_HANDLE = 0x00000000


class GUID_STRUCT(Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class DEV_BROADCAST_DEVICEINTERFACE_W(Structure):
    _fields_ = [
        ("dbcc_size", wintypes.DWORD),
        ("dbcc_devicetype", wintypes.DWORD),
        ("dbcc_reserved", wintypes.DWORD),
        ("dbcc_classguid", GUID_STRUCT),
        ("dbcc_name", wintypes.WCHAR * 1),
    ]


def _make_guid(d1: int, d2: int, d3: int, d4: tuple[int, ...]) -> GUID_STRUCT:
    g = GUID_STRUCT()
    g.Data1 = d1
    g.Data2 = d2
    g.Data3 = d3
    for i, b in enumerate(d4[:8]):
        g.Data4[i] = b
    return g


# Device Interface Class GUIDs: USB Device, HID, Monitor, Audio Render/Capture
GUID_DEVINTERFACE_USB_DEVICE = _make_guid(
    0xA5DCBF10, 0x6530, 0x11D2, (0x90, 0x1F, 0x00, 0xC0, 0x4F, 0xB9, 0x51, 0xED)
)
GUID_DEVINTERFACE_HID = _make_guid(
    0x4D1E55B2, 0xF16F, 0x11CF, (0x88, 0xCB, 0x00, 0x11, 0x11, 0x00, 0x00, 0x30)
)
GUID_DEVINTERFACE_MONITOR = _make_guid(
    0xE6F07B5F, 0xEE97, 0x4A90, (0xB0, 0x76, 0x33, 0xF5, 0x7B, 0xF4, 0xEA, 0xA7)
)
GUID_DEVINTERFACE_AUDIO_RENDER = _make_guid(
    0xE6327CAD, 0xDCEC, 0x4949, (0xAE, 0x8A, 0x99, 0x1E, 0x97, 0x6A, 0x79, 0xD2)
)

_user32 = ctypes.windll.user32
_user32.RegisterDeviceNotificationW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
_user32.RegisterDeviceNotificationW.restype = wintypes.HANDLE
_user32.UnregisterDeviceNotification.argtypes = [wintypes.HANDLE]
_user32.UnregisterDeviceNotification.restype = wintypes.BOOL


class PnPMonitor:
    """Listens to Win32 WM_DEVICECHANGE + debounced reconciliation for real-time hardware hotplug."""

    def __init__(
        self,
        on_change: Callable[[str], None],
        reconcile_interval_s: float = 12.0,
    ) -> None:
        self._on_change = on_change
        self._reconcile_interval_s = reconcile_interval_s
        self._stop_event = threading.Event()
        self._hwnd: int | None = None
        self._thread: threading.Thread | None = None
        self._reconcile_thread: threading.Thread | None = None
        self._last_fire = 0.0
        self._lock = threading.Lock()
        self._notify_handles: list[int] = []

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_window_loop, name="HydraPnPMonitor", daemon=True)
        self._thread.start()
        self._reconcile_thread = threading.Thread(
            target=self._run_periodic_reconcile, name="HydraPnPReconcile", daemon=True
        )
        self._reconcile_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        hwnd = self._hwnd
        if hwnd:
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        if self._reconcile_thread and self._reconcile_thread.is_alive():
            self._reconcile_thread.join(timeout=1.5)

    def _trigger_debounced(self, reason: str) -> None:
        now = time.monotonic()
        with self._lock:
            if now - self._last_fire < 0.75:
                return
            self._last_fire = now
        try:
            self._on_change(reason)
        except Exception:
            pass

    def _wnd_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_DEVICECHANGE:
            if wparam in (DBT_DEVICEARRIVAL, DBT_DEVICEREMOVECOMPLETE, DBT_DEVNODES_CHANGED):
                action = (
                    "arrival"
                    if wparam == DBT_DEVICEARRIVAL
                    else ("removal" if wparam == DBT_DEVICEREMOVECOMPLETE else "devnodes_changed")
                )
                threading.Thread(
                    target=self._trigger_debounced,
                    args=(action,),
                    daemon=True,
                ).start()
            return 1
        if msg == win32con.WM_CLOSE:
            win32gui.DestroyWindow(hwnd)
            return 0
        if msg == win32con.WM_DESTROY:
            for h in self._notify_handles:
                try:
                    _user32.UnregisterDeviceNotification(h)
                except Exception:
                    pass
            self._notify_handles.clear()
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _run_window_loop(self) -> None:
        cls_name = f"HydraPnPListener_{id(self)}"
        wc = win32gui.WNDCLASS()
        wc.lpfnWndProc = self._wnd_proc
        wc.lpszClassName = cls_name
        wc.hInstance = win32gui.GetModuleHandle(None)
        try:
            atom = win32gui.RegisterClass(wc)
        except Exception:
            return
        try:
            hwnd = win32gui.CreateWindow(
                atom,
                "HydraPnPMonitor",
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                wc.hInstance,
                None,
            )
            self._hwnd = hwnd
            for guid in (
                GUID_DEVINTERFACE_USB_DEVICE,
                GUID_DEVINTERFACE_HID,
                GUID_DEVINTERFACE_MONITOR,
                GUID_DEVINTERFACE_AUDIO_RENDER,
            ):
                filt = DEV_BROADCAST_DEVICEINTERFACE_W()
                filt.dbcc_size = ctypes.sizeof(DEV_BROADCAST_DEVICEINTERFACE_W)
                filt.dbcc_devicetype = DBT_DEVTYP_DEVICEINTERFACE
                filt.dbcc_classguid = guid
                h = _user32.RegisterDeviceNotificationW(
                    hwnd, byref(filt), DEVICE_NOTIFY_WINDOW_HANDLE
                )
                if h:
                    self._notify_handles.append(int(h))

            win32gui.PumpMessages()
        except Exception:
            pass
        finally:
            self._hwnd = None
            try:
                win32gui.UnregisterClass(atom, wc.hInstance)
            except Exception:
                pass

    def _run_periodic_reconcile(self) -> None:
        while not self._stop_event.wait(self._reconcile_interval_s):
            try:
                self._on_change("periodic")
            except Exception:
                pass
