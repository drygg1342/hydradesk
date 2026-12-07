"""Real native Win32 click-through layered overlays (Monitor Identify, Forced A.S, Split Borders, OSD)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
import time
from typing import Any

import win32api
import win32con
import win32gui

WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
LWA_COLORKEY = 0x00000001
LWA_ALPHA = 0x00000002

TRANSPARENT_KEY_RGB = win32api.RGB(255, 0, 255)  # Magenta chroma key for crisp transparent cutouts

SEAT_BORDER_COLORS: dict[int, int] = {
    1: win32api.RGB(43, 149, 255),   # HydraDesk Blue
    2: win32api.RGB(245, 158, 11),   # Amber/Orange
    3: win32api.RGB(34, 197, 94),    # Green
    4: win32api.RGB(168, 85, 247),   # Purple
    5: win32api.RGB(239, 68, 68),    # Red
    6: win32api.RGB(20, 184, 166),   # Teal
}


def _create_font(height: int, bold: bool = True, face: str = "Segoe UI") -> int:
    lf = win32gui.LOGFONT()
    lf.lfHeight = -abs(height)
    lf.lfWeight = win32con.FW_BOLD if bold else win32con.FW_NORMAL
    lf.lfQuality = win32con.CLEARTYPE_QUALITY
    lf.lfFaceName = face
    return win32gui.CreateFontIndirect(lf)


class _OverlayWindowSpec:
    def __init__(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        paint_fn: Any,
        alpha: int = 235,
        use_colorkey: bool = False,
        duration_s: float | None = 4.0,
    ) -> None:
        self.x = int(x)
        self.y = int(y)
        self.w = max(40, int(w))
        self.h = max(30, int(h))
        self.paint_fn = paint_fn
        self.alpha = max(30, min(255, int(alpha)))
        self.use_colorkey = use_colorkey
        self.duration_s = duration_s


class _ManagedOverlayGroup:
    """Runs one or more native Win32 click-through overlay windows on a dedicated thread with clean teardown."""

    def __init__(self, specs: list[_OverlayWindowSpec], group_name: str) -> None:
        self._specs = specs
        self._group_name = group_name
        self._hwnds: list[int] = []
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None

    def start(self) -> int:
        self._thread = threading.Thread(
            target=self._run, name=f"HydraOverlay_{self._group_name}", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=2.5)
        with self._lock:
            return len(self._hwnds)

    def close(self) -> None:
        if self._timer:
            self._timer.cancel()
        with self._lock:
            hwnds = list(self._hwnds)
        for hwnd in hwnds:
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)

    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._closed.is_set())

    def _run(self) -> None:
        cls_name = f"HydraOverlayCls_{self._group_name}_{id(self)}"
        spec_by_hwnd: dict[int, _OverlayWindowSpec] = {}
        active_count = [0]

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == win32con.WM_PAINT:
                spec = spec_by_hwnd.get(hwnd)
                hdc, ps = win32gui.BeginPaint(hwnd)
                try:
                    if spec:
                        spec.paint_fn(hdc, spec.w, spec.h)
                finally:
                    win32gui.EndPaint(hwnd, ps)
                return 0
            if msg == win32con.WM_ERASEBKGND:
                return 1
            if msg == win32con.WM_CLOSE:
                win32gui.DestroyWindow(hwnd)
                return 0
            if msg == win32con.WM_DESTROY:
                spec_by_hwnd.pop(hwnd, None)
                active_count[0] -= 1
                if active_count[0] <= 0:
                    win32gui.PostQuitMessage(0)
                return 0
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        wc = win32gui.WNDCLASS()
        wc.lpfnWndProc = wnd_proc
        wc.lpszClassName = cls_name
        wc.hInstance = win32gui.GetModuleHandle(None)
        wc.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
        try:
            atom = win32gui.RegisterClass(wc)
        except Exception:
            self._ready.set()
            self._closed.set()
            return

        ex_style = (
            WS_EX_LAYERED
            | WS_EX_TRANSPARENT
            | WS_EX_TOPMOST
            | WS_EX_TOOLWINDOW
            | WS_EX_NOACTIVATE
        )
        style = win32con.WS_POPUP | win32con.WS_VISIBLE

        max_duration: float | None = None
        try:
            for spec in self._specs:
                hwnd = win32gui.CreateWindowEx(
                    ex_style,
                    atom,
                    f"HydraOverlay_{self._group_name}",
                    style,
                    spec.x,
                    spec.y,
                    spec.w,
                    spec.h,
                    0,
                    0,
                    wc.hInstance,
                    None,
                )
                spec_by_hwnd[hwnd] = spec
                active_count[0] += 1
                with self._lock:
                    self._hwnds.append(hwnd)

                if spec.use_colorkey:
                    win32gui.SetLayeredWindowAttributes(
                        hwnd, TRANSPARENT_KEY_RGB, spec.alpha, LWA_COLORKEY | LWA_ALPHA
                    )
                else:
                    win32gui.SetLayeredWindowAttributes(hwnd, 0, spec.alpha, LWA_ALPHA)
                win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
                win32gui.UpdateWindow(hwnd)

                if spec.duration_s is not None:
                    max_duration = (
                        spec.duration_s
                        if max_duration is None
                        else max(max_duration, spec.duration_s)
                    )

            if max_duration is not None and max_duration > 0:
                self._timer = threading.Timer(max_duration, self.close)
                self._timer.daemon = True
                self._timer.start()

            self._ready.set()
            if active_count[0] > 0:
                win32gui.PumpMessages()
        except Exception:
            self._ready.set()
        finally:
            if self._timer:
                self._timer.cancel()
            with self._lock:
                self._hwnds.clear()
            try:
                win32gui.UnregisterClass(atom, wc.hInstance)
            except Exception:
                pass
            self._closed.set()


class Win32OverlayManager:
    """Manages all native Win32 overlays cleanly with zero orphan windows."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._identify_group: _ManagedOverlayGroup | None = None
        self._osd_group: _ManagedOverlayGroup | None = None
        self._split_group: _ManagedOverlayGroup | None = None

    def show_monitor_identify(
        self,
        items: list[dict[str, Any]],
        duration_s: float = 4.0,
        forced_red: bool = False,
    ) -> dict[str, Any]:
        """Show giant HydraDesk '1.1' / '1.2' monitor identify overlays on each display/split zone."""
        duration_s = max(0.3, min(20.0, float(duration_s)))
        specs: list[_OverlayWindowSpec] = []

        for item in items:
            bounds = item.get("bounds") or {}
            bx = int(bounds.get("x", 0))
            by = int(bounds.get("y", 0))
            bw = int(bounds.get("width", 1920)) or 1920
            bh = int(bounds.get("height", 1080)) or 1080

            surface_code = str(item.get("surface_code") or "1.1")
            model = str(item.get("model") or "Display")
            seat_label = str(item.get("seat_label") or "")
            res_text = f"{bw}x{bh}"

            # Centered card (~420x260) on the monitor
            ow = min(480, max(280, int(bw * 0.34)))
            oh = min(280, max(190, int(bh * 0.30)))
            ox = bx + (bw - ow) // 2
            oy = by + (bh - oh) // 2

            def make_painter(
                code: str = surface_code,
                mdl: str = model,
                seat: str = seat_label,
                res: str = res_text,
                is_red: bool = forced_red,
            ) -> Any:
                def _paint(hdc: int, w: int, h: int) -> None:
                    bg_brush = win32gui.CreateSolidBrush(win32api.RGB(18, 22, 31))
                    border_col = win32api.RGB(239, 68, 68) if is_red else win32api.RGB(43, 149, 255)
                    border_pen = win32gui.CreatePen(win32con.PS_SOLID, 4, border_col)
                    old_brush = win32gui.SelectObject(hdc, bg_brush)
                    old_pen = win32gui.SelectObject(hdc, border_pen)
                    try:
                        win32gui.Rectangle(hdc, 2, 2, w - 2, h - 2)
                        win32gui.SetBkMode(hdc, win32con.TRANSPARENT)

                        # Big A.S code in crisp HydraDesk red (#EF4444)
                        f_big = _create_font(int(h * 0.46), bold=True)
                        old_f = win32gui.SelectObject(hdc, f_big)
                        win32gui.SetTextColor(hdc, win32api.RGB(239, 68, 68))
                        win32gui.DrawText(
                            hdc,
                            code,
                            -1,
                            (10, 12, w - 10, int(h * 0.62)),
                            win32con.DT_CENTER | win32con.DT_VCENTER | win32con.DT_SINGLELINE,
                        )
                        win32gui.SelectObject(hdc, old_f)
                        win32gui.DeleteObject(f_big)

                        # Subtitle pill: seat + model + resolution
                        f_sub = _create_font(20, bold=True)
                        old_f = win32gui.SelectObject(hdc, f_sub)
                        win32gui.SetTextColor(hdc, win32api.RGB(241, 245, 249))
                        line1 = f"{seat} — {mdl}" if seat else mdl
                        win32gui.DrawText(
                            hdc,
                            line1,
                            -1,
                            (14, int(h * 0.64), w - 14, int(h * 0.80)),
                            win32con.DT_CENTER | win32con.DT_SINGLELINE | win32con.DT_END_ELLIPSIS,
                        )
                        win32gui.SelectObject(hdc, old_f)
                        win32gui.DeleteObject(f_sub)

                        f_small = _create_font(16, bold=False)
                        old_f = win32gui.SelectObject(hdc, f_small)
                        win32gui.SetTextColor(hdc, win32api.RGB(148, 163, 184))
                        win32gui.DrawText(
                            hdc,
                            f"HydraDesk Control · {res}",
                            -1,
                            (14, int(h * 0.80), w - 14, h - 10),
                            win32con.DT_CENTER | win32con.DT_SINGLELINE,
                        )
                        win32gui.SelectObject(hdc, old_f)
                        win32gui.DeleteObject(f_small)
                    finally:
                        win32gui.SelectObject(hdc, old_brush)
                        win32gui.SelectObject(hdc, old_pen)
                        win32gui.DeleteObject(bg_brush)
                        win32gui.DeleteObject(border_pen)

                return _paint

            specs.append(
                _OverlayWindowSpec(
                    x=ox,
                    y=oy,
                    w=ow,
                    h=oh,
                    paint_fn=make_painter(),
                    alpha=232,
                    use_colorkey=False,
                    duration_s=duration_s,
                )
            )

        with self._lock:
            if self._identify_group:
                self._identify_group.close()
            grp = _ManagedOverlayGroup(specs, "Identify")
            self._identify_group = grp
        shown = grp.start()
        return {"ok": True, "windows_shown": shown, "duration_s": duration_s}

    def show_osd_toast(self, title: str, subtitle: str = "", duration_s: float = 1.8) -> dict[str, Any]:
        """Show compact centered floating Win32 OSD toast (e.g. Ctrl+F12 input switcher HUD)."""
        sw = win32api.GetSystemMetrics(0)
        sh = win32api.GetSystemMetrics(1)
        ow, oh = 440, 86
        ox = (sw - ow) // 2
        oy = max(40, int(sh * 0.12))

        def _paint(hdc: int, w: int, h: int) -> None:
            bg = win32gui.CreateSolidBrush(win32api.RGB(20, 26, 38))
            pen = win32gui.CreatePen(win32con.PS_SOLID, 3, win32api.RGB(245, 158, 11))
            ob = win32gui.SelectObject(hdc, bg)
            op = win32gui.SelectObject(hdc, pen)
            try:
                win32gui.Rectangle(hdc, 1, 1, w - 1, h - 1)
                win32gui.SetBkMode(hdc, win32con.TRANSPARENT)
                f1 = _create_font(22, bold=True)
                of = win32gui.SelectObject(hdc, f1)
                win32gui.SetTextColor(hdc, win32api.RGB(248, 250, 252))
                win32gui.DrawText(
                    hdc,
                    title,
                    -1,
                    (14, 10, w - 14, 46),
                    win32con.DT_CENTER | win32con.DT_SINGLELINE | win32con.DT_END_ELLIPSIS,
                )
                win32gui.SelectObject(hdc, of)
                win32gui.DeleteObject(f1)

                if subtitle:
                    f2 = _create_font(15, bold=False)
                    of = win32gui.SelectObject(hdc, f2)
                    win32gui.SetTextColor(hdc, win32api.RGB(251, 191, 36))
                    win32gui.DrawText(
                        hdc,
                        subtitle,
                        -1,
                        (14, 48, w - 14, h - 8),
                        win32con.DT_CENTER | win32con.DT_SINGLELINE | win32con.DT_END_ELLIPSIS,
                    )
                    win32gui.SelectObject(hdc, of)
                    win32gui.DeleteObject(f2)
            finally:
                win32gui.SelectObject(hdc, ob)
                win32gui.SelectObject(hdc, op)
                win32gui.DeleteObject(bg)
                win32gui.DeleteObject(pen)

        spec = _OverlayWindowSpec(
            x=ox,
            y=oy,
            w=ow,
            h=oh,
            paint_fn=_paint,
            alpha=235,
            use_colorkey=False,
            duration_s=max(0.4, float(duration_s)),
        )
        with self._lock:
            if self._osd_group:
                self._osd_group.close()
            grp = _ManagedOverlayGroup([spec], "OSD")
            self._osd_group = grp
        shown = grp.start()
        return {"ok": True, "windows_shown": shown}

    def show_split_borders(self, zones: list[dict[str, Any]]) -> dict[str, Any]:
        """Render persistent click-through colored borders + corner badges for Split-Monitor zones."""
        self.hide_split_borders()
        if not zones:
            return {"ok": True, "windows_shown": 0}

        specs: list[_OverlayWindowSpec] = []
        for z in zones:
            x = int(z.get("x", 0))
            y = int(z.get("y", 0))
            w = int(z.get("width", 960))
            h = int(z.get("height", 1080))
            seat_id = int(z.get("seat_id", 1))
            label = str(z.get("label") or f"Место {seat_id}")
            color = SEAT_BORDER_COLORS.get(seat_id, win32api.RGB(43, 149, 255))

            def make_border_painter(col: int = color, lbl: str = label) -> Any:
                def _paint(hdc: int, ww: int, hh: int) -> None:
                    # Fill interior with magenta chroma key so entire desktop inside border stays clear
                    key_brush = win32gui.CreateSolidBrush(TRANSPARENT_KEY_RGB)
                    win32gui.FillRect(hdc, (0, 0, ww, hh), key_brush)
                    win32gui.DeleteObject(key_brush)

                    # Draw crisp 3px border frame
                    pen = win32gui.CreatePen(win32con.PS_SOLID, 3, col)
                    null_brush = win32gui.GetStockObject(win32con.NULL_BRUSH)
                    op = win32gui.SelectObject(hdc, pen)
                    ob = win32gui.SelectObject(hdc, null_brush)
                    win32gui.Rectangle(hdc, 2, 2, ww - 2, hh - 2)
                    win32gui.SelectObject(hdc, op)
                    win32gui.SelectObject(hdc, ob)
                    win32gui.DeleteObject(pen)

                    # Draw compact top-left corner seat pill
                    pill_brush = win32gui.CreateSolidBrush(col)
                    win32gui.FillRect(hdc, (4, 4, 148, 30), pill_brush)
                    win32gui.DeleteObject(pill_brush)

                    win32gui.SetBkMode(hdc, win32con.TRANSPARENT)
                    f = _create_font(15, bold=True)
                    of = win32gui.SelectObject(hdc, f)
                    win32gui.SetTextColor(hdc, win32api.RGB(255, 255, 255))
                    win32gui.DrawText(
                        hdc,
                        lbl,
                        -1,
                        (10, 5, 144, 29),
                        win32con.DT_LEFT | win32con.DT_VCENTER | win32con.DT_SINGLELINE,
                    )
                    win32gui.SelectObject(hdc, of)
                    win32gui.DeleteObject(f)

                return _paint

            specs.append(
                _OverlayWindowSpec(
                    x=x,
                    y=y,
                    w=w,
                    h=h,
                    paint_fn=make_border_painter(),
                    alpha=220,
                    use_colorkey=True,
                    duration_s=None,
                )
            )

        with self._lock:
            grp = _ManagedOverlayGroup(specs, "SplitBorders")
            self._split_group = grp
        shown = grp.start()
        return {"ok": True, "windows_shown": shown}

    def hide_split_borders(self) -> None:
        with self._lock:
            if self._split_group:
                self._split_group.close()
                self._split_group = None

    def close_all(self) -> None:
        with self._lock:
            for attr in ("_identify_group", "_osd_group", "_split_group"):
                grp = getattr(self, attr)
                if grp:
                    grp.close()
                    setattr(self, attr, None)
