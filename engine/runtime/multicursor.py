"""User-Mode Multi-Cursor Engine rendering real independent Win32 secondary seat cursors."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
from typing import Any

import win32api
import win32con
import win32gui

from engine.runtime.overlays import (
    LWA_ALPHA,
    LWA_COLORKEY,
    SEAT_BORDER_COLORS,
    TRANSPARENT_KEY_RGB,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST,
    WS_EX_TRANSPARENT,
)

# Raw mouse button flag bits
RI_MOUSE_LEFT_BUTTON_DOWN = 0x0001
RI_MOUSE_LEFT_BUTTON_UP = 0x0002
RI_MOUSE_RIGHT_BUTTON_DOWN = 0x0004
RI_MOUSE_RIGHT_BUTTON_UP = 0x0008
RI_MOUSE_WHEEL = 0x0400

CURSOR_W = 34
CURSOR_H = 34


class _SecondaryCursorState:
    def __init__(self, seat_id: int, bounds: dict[str, int]) -> None:
        self.seat_id = seat_id
        self.bounds = dict(bounds)
        self.x = int(bounds.get("x", 0)) + int(bounds.get("width", 960)) // 2
        self.y = int(bounds.get("y", 0)) + int(bounds.get("height", 1080)) // 2
        self.hwnd: int = 0
        self.focused_hwnd: int = 0
        self.color: int = SEAT_BORDER_COLORS.get(seat_id, win32api.RGB(245, 158, 11))


class MultiCursorEngine:
    """Drives independent Win32 layered topmost cursors for secondary workplaces from Raw Input deltas."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._seats: dict[int, _SecondaryCursorState] = {}
        self._running = False
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._msg_hwnd: int = 0

    def start(self, seat_bounds: dict[int, dict[str, int]]) -> None:
        """Start independent cursor windows for every secondary seat (seat_id >= 2)."""
        self.stop()
        secondary = {sid: b for sid, b in seat_bounds.items() if sid >= 2}
        if not secondary:
            return
        with self._lock:
            self._seats = {sid: _SecondaryCursorState(sid, b) for sid, b in secondary.items()}
            self._running = True
        self._ready.clear()
        self._thread = threading.Thread(
            target=self._run_cursor_loop, name="HydraMultiCursor", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def stop(self) -> None:
        with self._lock:
            self._running = False
            hwnds = [s.hwnd for s in self._seats.values() if s.hwnd]
            if self._msg_hwnd:
                hwnds.append(self._msg_hwnd)
        for h in hwnds:
            try:
                win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        with self._lock:
            self._seats.clear()
            self._msg_hwnd = 0

    def get_cursor_positions(self) -> dict[int, dict[str, int]]:
        with self._lock:
            return {sid: {"x": st.x, "y": st.y} for sid, st in self._seats.items()}

    def handle_mouse_delta(
        self,
        seat_id: int,
        dx: int,
        dy: int,
        button_flags: int = 0,
        wheel_delta: int = 0,
    ) -> dict[str, int] | None:
        with self._lock:
            st = self._seats.get(seat_id)
            if not st or not self._running:
                return None
            bx = int(st.bounds.get("x", 0))
            by = int(st.bounds.get("y", 0))
            bw = max(1, int(st.bounds.get("width", 960)))
            bh = max(1, int(st.bounds.get("height", 1080)))
            st.x = max(bx, min(bx + bw - 1, st.x + dx))
            st.y = max(by, min(by + bh - 1, st.y + dy))
            nx, ny = st.x, st.y
            hwnd = st.hwnd

        if hwnd:
            try:
                win32gui.SetWindowPos(
                    hwnd,
                    win32con.HWND_TOPMOST,
                    nx,
                    ny,
                    CURSOR_W,
                    CURSOR_H,
                    win32con.SWP_NOACTIVATE | win32con.SWP_NOSIZE | win32con.SWP_ASYNCWINDOWPOS,
                )
            except Exception:
                pass

        if button_flags or wheel_delta:
            self._dispatch_mouse_action(st, nx, ny, button_flags, wheel_delta)

        return {"x": nx, "y": ny}

    def handle_key_to_seat(self, seat_id: int, vkey: int, is_key_up: bool) -> None:
        with self._lock:
            st = self._seats.get(seat_id)
            target_hwnd = st.focused_hwnd if st else 0
        if not target_hwnd or not win32gui.IsWindow(target_hwnd):
            return
        try:
            msg = win32con.WM_KEYUP if is_key_up else win32con.WM_KEYDOWN
            win32gui.PostMessage(target_hwnd, msg, vkey, 0)
        except Exception:
            pass

    def _dispatch_mouse_action(
        self, st: _SecondaryCursorState, sx: int, sy: int, button_flags: int, wheel_delta: int
    ) -> None:
        try:
            target = win32gui.WindowFromPoint((sx, sy))
            if not target or target == st.hwnd:
                return
            st.focused_hwnd = target
            cx, cy = win32gui.ScreenToClient(target, (sx, sy))
            lparam = (cy << 16) | (cx & 0xFFFF)

            if button_flags & RI_MOUSE_LEFT_BUTTON_DOWN:
                win32gui.PostMessage(target, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lparam)
            if button_flags & RI_MOUSE_LEFT_BUTTON_UP:
                win32gui.PostMessage(target, win32con.WM_LBUTTONUP, 0, lparam)
            if button_flags & RI_MOUSE_RIGHT_BUTTON_DOWN:
                win32gui.PostMessage(target, win32con.WM_RBUTTONDOWN, win32con.MK_RBUTTON, lparam)
            if button_flags & RI_MOUSE_RIGHT_BUTTON_UP:
                win32gui.PostMessage(target, win32con.WM_RBUTTONUP, 0, lparam)
            if (button_flags & RI_MOUSE_WHEEL) and wheel_delta:
                wparam = ((wheel_delta & 0xFFFF) << 16)
                s_lparam = (sy << 16) | (sx & 0xFFFF)
                win32gui.PostMessage(target, win32con.WM_MOUSEWHEEL, wparam, s_lparam)
        except Exception:
            pass

    def _run_cursor_loop(self) -> None:
        cls_name = f"HydraCursorCls_{id(self)}"
        seat_by_hwnd: dict[int, _SecondaryCursorState] = {}
        active = [0]

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == win32con.WM_PAINT:
                st = seat_by_hwnd.get(hwnd)
                hdc, ps = win32gui.BeginPaint(hwnd)
                try:
                    bg = win32gui.CreateSolidBrush(TRANSPARENT_KEY_RGB)
                    win32gui.FillRect(hdc, (0, 0, CURSOR_W, CURSOR_H), bg)
                    win32gui.DeleteObject(bg)

                    if st:
                        # Draw crisp colored arrow cursor polygon + seat number badge
                        arrow = [(1, 1), (1, 22), (7, 17), (12, 26), (15, 24), (10, 15), (18, 15)]
                        fill = win32gui.CreateSolidBrush(st.color)
                        pen = win32gui.CreatePen(win32con.PS_SOLID, 2, win32api.RGB(15, 23, 42))
                        ob = win32gui.SelectObject(hdc, fill)
                        op = win32gui.SelectObject(hdc, pen)
                        win32gui.Polygon(hdc, arrow)
                        win32gui.SelectObject(hdc, ob)
                        win32gui.SelectObject(hdc, op)
                        win32gui.DeleteObject(fill)
                        win32gui.DeleteObject(pen)

                        # Seat badge circle bottom-right
                        badge_brush = win32gui.CreateSolidBrush(win32api.RGB(15, 23, 42))
                        win32gui.FillRect(hdc, (18, 18, 33, 33), badge_brush)
                        win32gui.DeleteObject(badge_brush)
                        win32gui.SetBkMode(hdc, win32con.TRANSPARENT)
                        win32gui.SetTextColor(hdc, win32api.RGB(255, 255, 255))
                        win32gui.DrawText(
                            hdc,
                            str(st.seat_id),
                            -1,
                            (18, 17, 33, 33),
                            win32con.DT_CENTER | win32con.DT_VCENTER | win32con.DT_SINGLELINE,
                        )
                finally:
                    win32gui.EndPaint(hwnd, ps)
                return 0
            if msg == win32con.WM_CLOSE:
                win32gui.DestroyWindow(hwnd)
                return 0
            if msg == win32con.WM_DESTROY:
                seat_by_hwnd.pop(hwnd, None)
                active[0] -= 1
                if active[0] <= 0:
                    win32gui.PostQuitMessage(0)
                return 0
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        wc = win32gui.WNDCLASS()
        wc.lpfnWndProc = wnd_proc
        wc.lpszClassName = cls_name
        wc.hInstance = win32gui.GetModuleHandle(None)
        try:
            atom = win32gui.RegisterClass(wc)
        except Exception:
            self._ready.set()
            return

        ex_style = (
            WS_EX_LAYERED
            | WS_EX_TRANSPARENT
            | WS_EX_TOPMOST
            | WS_EX_TOOLWINDOW
            | WS_EX_NOACTIVATE
        )
        style = win32con.WS_POPUP | win32con.WS_VISIBLE

        try:
            with self._lock:
                seats_list = list(self._seats.values())
            for st in seats_list:
                hwnd = win32gui.CreateWindowEx(
                    ex_style,
                    atom,
                    f"HydraCursor_{st.seat_id}",
                    style,
                    st.x,
                    st.y,
                    CURSOR_W,
                    CURSOR_H,
                    0,
                    0,
                    wc.hInstance,
                    None,
                )
                st.hwnd = hwnd
                seat_by_hwnd[hwnd] = st
                active[0] += 1
                win32gui.SetLayeredWindowAttributes(
                    hwnd, TRANSPARENT_KEY_RGB, 245, LWA_COLORKEY | LWA_ALPHA
                )
                win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
                win32gui.UpdateWindow(hwnd)

            self._ready.set()
            if active[0] > 0:
                win32gui.PumpMessages()
        except Exception:
            self._ready.set()
        finally:
            try:
                win32gui.UnregisterClass(atom, wc.hInstance)
            except Exception:
                pass
