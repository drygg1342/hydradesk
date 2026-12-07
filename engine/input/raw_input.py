"""Real Win32 Raw Input (WM_INPUT / RIDEV_INPUTSINK) live device activity listener."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, Structure, Union, byref, wintypes
from dataclasses import dataclass
import threading
import time
from typing import Callable

import win32con
import win32gui

from engine.hardware.input_devices import (
    RIDI_DEVICENAME,
    RIM_TYPEHID,
    RIM_TYPEKEYBOARD,
    RIM_TYPEMOUSE,
    raw_path_to_pnp_instance_id,
)

WM_INPUT = 0x00FF
WM_INPUT_DEVICE_CHANGE = 0x00FE
HWND_MESSAGE = -3

RID_INPUT = 0x10000003
RIDEV_INPUTSINK = 0x00000100
RIDEV_DEVNOTIFY = 0x00002000

RI_KEY_BREAK = 0x0001
RI_MOUSE_WHEEL = 0x0400


class RAWINPUTDEVICE(Structure):
    _fields_ = [
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
        ("dwFlags", wintypes.DWORD),
        ("hwndTarget", wintypes.HWND),
    ]


class RAWINPUTHEADER(Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSize", wintypes.DWORD),
        ("hDevice", wintypes.HANDLE),
        ("wParam", wintypes.WPARAM),
    ]


class _RAWMOUSE_BUTTONS(Structure):
    _fields_ = [
        ("usButtonFlags", wintypes.USHORT),
        ("usButtonData", wintypes.USHORT),
    ]


class _RAWMOUSE_UNION(Union):
    _fields_ = [
        ("ulButtons", wintypes.ULONG),
        ("buttons", _RAWMOUSE_BUTTONS),
    ]


class RAWMOUSE(Structure):
    _fields_ = [
        ("usFlags", wintypes.USHORT),
        ("_pad", wintypes.USHORT),
        ("u", _RAWMOUSE_UNION),
        ("ulRawButtons", wintypes.ULONG),
        ("lLastX", wintypes.LONG),
        ("lLastY", wintypes.LONG),
        ("ulExtraInformation", wintypes.ULONG),
    ]


class RAWKEYBOARD(Structure):
    _fields_ = [
        ("MakeCode", wintypes.USHORT),
        ("Flags", wintypes.USHORT),
        ("Reserved", wintypes.USHORT),
        ("VKey", wintypes.USHORT),
        ("Message", wintypes.UINT),
        ("ExtraInformation", wintypes.ULONG),
    ]


class RAWHID(Structure):
    _fields_ = [
        ("dwSizeHid", wintypes.DWORD),
        ("dwCount", wintypes.DWORD),
        ("bRawData", ctypes.c_ubyte * 1),
    ]


class _RAWINPUT_DATA(Union):
    _fields_ = [
        ("mouse", RAWMOUSE),
        ("keyboard", RAWKEYBOARD),
        ("hid", RAWHID),
    ]


class RAWINPUT(Structure):
    _fields_ = [
        ("header", RAWINPUTHEADER),
        ("data", _RAWINPUT_DATA),
    ]


_user32 = ctypes.windll.user32
_user32.RegisterRawInputDevices.argtypes = [
    POINTER(RAWINPUTDEVICE),
    wintypes.UINT,
    wintypes.UINT,
]
_user32.RegisterRawInputDevices.restype = wintypes.BOOL

_user32.GetRawInputData.argtypes = [
    wintypes.HANDLE,
    wintypes.UINT,
    ctypes.c_void_p,
    POINTER(wintypes.UINT),
    wintypes.UINT,
]
_user32.GetRawInputData.restype = wintypes.UINT

_user32.GetRawInputDeviceInfoW.argtypes = [
    wintypes.HANDLE,
    wintypes.UINT,
    ctypes.c_void_p,
    POINTER(wintypes.UINT),
]
_user32.GetRawInputDeviceInfoW.restype = wintypes.UINT


@dataclass(slots=True)
class RawInputEvent:
    device_id: str
    device_type: str  # keyboard | mouse | hid
    event_kind: str  # key_down | key_up | mouse_move | mouse_button | mouse_wheel | hid
    vkey: int = 0
    make_code: int = 0
    is_key_up: bool = False
    dx: int = 0
    dy: int = 0
    button_flags: int = 0
    wheel_delta: int = 0
    timestamp: float = 0.0


class RawInputListener:
    """Dedicated Win32 message-only window capturing real WM_INPUT from every physical keyboard/mouse."""

    def __init__(
        self,
        on_activity: Callable[[str, str, str], None] | None = None,
        on_raw_event: Callable[[RawInputEvent], None] | None = None,
        on_device_change: Callable[[], None] | None = None,
        activity_throttle_s: float = 0.15,
    ) -> None:
        self._on_activity = on_activity
        self._on_raw_event = on_raw_event
        self._on_device_change = on_device_change
        self._activity_throttle_s = activity_throttle_s

        self._thread: threading.Thread | None = None
        self._hwnd: int | None = None
        self._running = False
        self._ready_event = threading.Event()
        self._handle_cache: dict[int, str] = {}
        self._last_activity_ts: dict[str, float] = {}
        self._event_count = 0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def event_count(self) -> int:
        return self._event_count

    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            return True
        self._ready_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="HydraRawInputListener", daemon=True
        )
        self._thread.start()
        self._ready_event.wait(timeout=3.0)
        return self._running

    def stop(self) -> None:
        self._running = False
        hwnd = self._hwnd
        if hwnd:
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _resolve_device_id(self, hdevice: int) -> str:
        if not hdevice:
            return ""
        cached = self._handle_cache.get(hdevice)
        if cached is not None:
            return cached
        size = wintypes.UINT(0)
        _user32.GetRawInputDeviceInfoW(hdevice, RIDI_DEVICENAME, None, byref(size))
        if size.value == 0:
            self._handle_cache[hdevice] = ""
            return ""
        buf = ctypes.create_unicode_buffer(size.value + 1)
        if _user32.GetRawInputDeviceInfoW(hdevice, RIDI_DEVICENAME, buf, byref(size)) == 0xFFFFFFFF:
            self._handle_cache[hdevice] = ""
            return ""
        pnp_id = raw_path_to_pnp_instance_id(buf.value)
        self._handle_cache[hdevice] = pnp_id
        return pnp_id

    def _emit_throttled_activity(self, device_id: str, dev_type: str, detail: str) -> None:
        if not self._on_activity or not device_id:
            return
        now = time.monotonic()
        last = self._last_activity_ts.get(device_id, 0.0)
        if now - last < self._activity_throttle_s:
            return
        self._last_activity_ts[device_id] = now
        try:
            self._on_activity(device_id, dev_type, detail)
        except Exception:
            pass

    def _handle_wm_input(self, lparam: int) -> None:
        size = wintypes.UINT(0)
        hdr_size = ctypes.sizeof(RAWINPUTHEADER)
        if _user32.GetRawInputData(lparam, RID_INPUT, None, byref(size), hdr_size) != 0:
            return
        if size.value == 0 or size.value > 4096:
            return
        buf = (ctypes.c_ubyte * size.value)()
        if _user32.GetRawInputData(lparam, RID_INPUT, buf, byref(size), hdr_size) == 0xFFFFFFFF:
            return

        raw = ctypes.cast(buf, POINTER(RAWINPUT)).contents
        hdev = int(raw.header.hDevice or 0)
        device_id = self._resolve_device_id(hdev)
        if not device_id:
            return

        self._event_count += 1
        now = time.monotonic()
        dw_type = int(raw.header.dwType)

        if dw_type == RIM_TYPEKEYBOARD:
            kbd = raw.data.keyboard
            is_up = bool(kbd.Flags & RI_KEY_BREAK)
            ev = RawInputEvent(
                device_id=device_id,
                device_type="keyboard",
                event_kind="key_up" if is_up else "key_down",
                vkey=int(kbd.VKey),
                make_code=int(kbd.MakeCode),
                is_key_up=is_up,
                timestamp=now,
            )
            if not is_up:
                self._emit_throttled_activity(device_id, "keyboard", f"KeyDown VK=0x{kbd.VKey:02X}")
            if self._on_raw_event:
                self._on_raw_event(ev)

        elif dw_type == RIM_TYPEMOUSE:
            mou = raw.data.mouse
            btn_flags = int(mou.u.buttons.usButtonFlags)
            wheel = 0
            if btn_flags & RI_MOUSE_WHEEL:
                wheel = ctypes.c_short(mou.u.buttons.usButtonData).value
            dx = int(mou.lLastX)
            dy = int(mou.lLastY)
            if btn_flags & RI_MOUSE_WHEEL:
                kind = "mouse_wheel"
                detail = f"Wheel {wheel}"
            elif btn_flags:
                kind = "mouse_button"
                detail = f"MouseBtn 0x{btn_flags:04X}"
            elif dx != 0 or dy != 0:
                kind = "mouse_move"
                detail = f"Move dx={dx} dy={dy}"
            else:
                return
            ev = RawInputEvent(
                device_id=device_id,
                device_type="mouse",
                event_kind=kind,
                dx=dx,
                dy=dy,
                button_flags=btn_flags,
                wheel_delta=wheel,
                timestamp=now,
            )
            self._emit_throttled_activity(device_id, "mouse", detail)
            if self._on_raw_event:
                self._on_raw_event(ev)

        elif dw_type == RIM_TYPEHID:
            ev = RawInputEvent(
                device_id=device_id,
                device_type="hid",
                event_kind="hid",
                timestamp=now,
            )
            self._emit_throttled_activity(device_id, "hid", "HID Report")
            if self._on_raw_event:
                self._on_raw_event(ev)

    def _wnd_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_INPUT:
            try:
                self._handle_wm_input(lparam)
            except Exception:
                pass
            return 0
        if msg == WM_INPUT_DEVICE_CHANGE:
            self._handle_cache.clear()
            if self._on_device_change:
                threading.Thread(target=self._on_device_change, daemon=True).start()
            return 0
        if msg == win32con.WM_CLOSE:
            win32gui.DestroyWindow(hwnd)
            return 0
        if msg == win32con.WM_DESTROY:
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _run_loop(self) -> None:
        cls_name = f"HydraRawInputWnd_{id(self)}"
        wc = win32gui.WNDCLASS()
        wc.lpfnWndProc = self._wnd_proc
        wc.lpszClassName = cls_name
        wc.hInstance = win32gui.GetModuleHandle(None)
        try:
            atom = win32gui.RegisterClass(wc)
        except Exception:
            self._ready_event.set()
            return

        try:
            hwnd = win32gui.CreateWindow(
                atom,
                "HydraRawInputSink",
                0,
                0,
                0,
                0,
                0,
                HWND_MESSAGE,
                0,
                wc.hInstance,
                None,
            )
            self._hwnd = hwnd

            flags = RIDEV_INPUTSINK | RIDEV_DEVNOTIFY
            devices = (RAWINPUTDEVICE * 3)(
                RAWINPUTDEVICE(0x01, 0x06, flags, hwnd),  # Keyboards
                RAWINPUTDEVICE(0x01, 0x02, flags, hwnd),  # Mice
                RAWINPUTDEVICE(0x0D, 0x04, flags, hwnd),  # Touchscreens
            )
            ok = _user32.RegisterRawInputDevices(devices, 3, ctypes.sizeof(RAWINPUTDEVICE))
            if not ok:
                # Fallback: register keyboard + mouse only (some hosts have no touch class)
                devices2 = (RAWINPUTDEVICE * 2)(
                    RAWINPUTDEVICE(0x01, 0x06, flags, hwnd),
                    RAWINPUTDEVICE(0x01, 0x02, flags, hwnd),
                )
                ok = _user32.RegisterRawInputDevices(devices2, 2, ctypes.sizeof(RAWINPUTDEVICE))

            self._running = bool(ok)
            self._ready_event.set()
            if self._running:
                win32gui.PumpMessages()
        except Exception:
            self._running = False
            self._ready_event.set()
        finally:
            self._running = False
            self._hwnd = None
            try:
                win32gui.UnregisterClass(atom, wc.hInstance)
            except Exception:
                pass
