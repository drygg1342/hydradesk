"""Dual-mode (Kernel / User-Mode) Multiseat Workplace Orchestrator."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from engine.drivers.bridge import DriverBridge
from engine.hardware.audio import play_audio_indication, set_default_audio_endpoint
from engine.hardware.users_sessions import get_current_session_id
from engine.input.hotkeys import HotkeyEngine
from engine.input.raw_input import RawInputEvent
from engine.models import (
    HydraConfig,
    HardwareSnapshot,
    MonitorSplitConfig,
    SplitZone,
    WorkplaceRuntimeState,
)
from engine.runtime.affinity import SeatAffinityManager
from engine.runtime.multicursor import MultiCursorEngine
from engine.runtime.overlays import Win32OverlayManager
from engine.runtime.sessions import launch_seat_autostart_apps, relogin_wts_session


def compute_split_zones(
    source_bounds: dict[str, int],
    layout: str,
    seat_ids: list[int] | None = None,
) -> list[SplitZone]:
    """Compute exact pixel sub-rectangles for 2x1, 1x2, or 2x2 monitor splitting."""
    bx = int(source_bounds.get("x", 0))
    by = int(source_bounds.get("y", 0))
    bw = max(640, int(source_bounds.get("width", 1920)))
    bh = max(480, int(source_bounds.get("height", 1080)))

    if layout == "1x2":
        h1 = bh // 2
        seats = seat_ids or [1, 2]
        return [
            SplitZone(zone_id="zone-1", seat_id=seats[0], x=bx, y=by, width=bw, height=h1),
            SplitZone(zone_id="zone-2", seat_id=seats[1], x=bx, y=by + h1, width=bw, height=bh - h1),
        ]
    if layout == "2x2":
        w1 = bw // 2
        h1 = bh // 2
        seats = seat_ids or [1, 2, 3, 4]
        while len(seats) < 4:
            seats.append(len(seats) + 1)
        return [
            SplitZone(zone_id="zone-1", seat_id=seats[0], x=bx, y=by, width=w1, height=h1),
            SplitZone(zone_id="zone-2", seat_id=seats[1], x=bx + w1, y=by, width=bw - w1, height=h1),
            SplitZone(zone_id="zone-3", seat_id=seats[2], x=bx, y=by + h1, width=w1, height=bh - h1),
            SplitZone(zone_id="zone-4", seat_id=seats[3], x=bx + w1, y=by + h1, width=bw - w1, height=bh - h1),
        ]
    # Default 2x1 (side-by-side)
    w1 = bw // 2
    seats = seat_ids or [1, 2]
    return [
        SplitZone(zone_id="zone-1", seat_id=seats[0], x=bx, y=by, width=w1, height=bh),
        SplitZone(zone_id="zone-2", seat_id=seats[1], x=bx + w1, y=by, width=bw - w1, height=bh),
    ]


class MultiseatOrchestrator:
    """Coordinates Kernel IOCTL drivers and immediate User-Mode Multiseat Runtime."""

    def __init__(
        self,
        driver_bridge: DriverBridge,
        emit_event: Callable[[str, dict[str, Any]], None],
    ) -> None:
        self._lock = threading.RLock()
        self._driver_bridge = driver_bridge
        self._emit = emit_event
        self.overlays = Win32OverlayManager()
        self.multicursor = MultiCursorEngine()
        self.affinity = SeatAffinityManager()
        self.hotkeys = HotkeyEngine(
            on_switch_input=self._on_hotkey_switch,
            on_lock_toggle=self._on_hotkey_lock_toggle,
            on_emergency_reset=self._on_hotkey_emergency_reset,
        )

        self._config: HydraConfig | None = None
        self._snapshot: HardwareSnapshot | None = None
        self._running_seats: set[int] = set()
        self._locked_seats: set[int] = set()
        self._runtime_device_seat_override: dict[str, int] = {}
        self._current_session_id = get_current_session_id()
        self._active_mode: str = "usermode"

    @property
    def runtime_mode(self) -> str:
        return self._active_mode

    @property
    def workplaces_running(self) -> bool:
        with self._lock:
            return len(self._running_seats) > 0

    def sync_state(self, config: HydraConfig, snapshot: HardwareSnapshot) -> dict[str, Any]:
        """Synchronize orchestrator, hotkeys, CPU affinity jobs, and kernel drivers with committed config."""
        with self._lock:
            self._config = config
            self._snapshot = snapshot
            self.hotkeys.update_settings(config.hotkeys)

            drv_status = self._driver_bridge.get_full_status()
            pref = config.general.runtime_preference
            if pref == "usermode":
                self._active_mode = "usermode"
            elif pref == "kernel" and drv_status["kernel_available"]:
                self._active_mode = "kernel"
            else:
                self._active_mode = drv_status["runtime_mode"]

            # Sync lock states from config
            for wp in config.workplaces[: config.general.seat_count]:
                if wp.input_locked:
                    self._locked_seats.add(wp.id)
                else:
                    self._locked_seats.discard(wp.id)
                if wp.cpu_affinity:
                    self.affinity.configure_seat(wp.id, wp.cpu_affinity)

        # Push to kernel drivers if loaded
        drv_results: dict[str, Any] = {}
        if self._active_mode == "kernel":
            drv_results["input_routes"] = self._driver_bridge.push_input_routes(config, snapshot)
            drv_results["hotkey"] = self._driver_bridge.push_hotkey_config(config)
            drv_results["net_rules"] = self._driver_bridge.push_network_rules(config)

        return {"runtime_mode": self._active_mode, "driver_push": drv_results}

    def compute_seat_bounds(
        self, config: HydraConfig, snapshot: HardwareSnapshot
    ) -> dict[int, dict[str, int]]:
        """Compute screen bounds per workplace from physical displays, virtual displays, or split zones."""
        bounds_map: dict[int, dict[str, int]] = {}
        # 1. Explicit active split zones take precedence when enabled
        for split in config.monitor_splits:
            if not split.enabled:
                continue
            for z in split.zones:
                bounds_map[z.seat_id] = {
                    "x": z.x,
                    "y": z.y,
                    "width": z.width,
                    "height": z.height,
                }
        # 2. Physical & virtual assigned displays
        for disp in snapshot.displays:
            if disp.assigned_seat > 0 and disp.assigned_seat not in bounds_map and disp.bounds:
                if disp.bounds.get("width", 0) > 0:
                    bounds_map[disp.assigned_seat] = dict(disp.bounds)
        # 3. Ensure Seat 1 always has primary display bounds if available
        if 1 not in bounds_map and snapshot.displays:
            prim = next((d for d in snapshot.displays if d.is_primary), snapshot.displays[0])
            if prim.bounds:
                bounds_map[1] = dict(prim.bounds)
        return bounds_map

    def get_workplace_states(
        self, config: HydraConfig, snapshot: HardwareSnapshot
    ) -> list[WorkplaceRuntimeState]:
        """Compute rich status for workplaces 1..seat_count (drives UI LEDs & CLI tables)."""
        bounds_map = self.compute_seat_bounds(config, snapshot)
        cursors = self.multicursor.get_cursor_positions()
        states: list[WorkplaceRuntimeState] = []

        with self._lock:
            running_copy = set(self._running_seats)
            locked_copy = set(self._locked_seats)

        for wp in config.workplaces[: config.general.seat_count]:
            sid = wp.id
            disp_ids = [d.id for d in snapshot.displays if d.assigned_seat == sid]
            kbd_ids = [d.id for d in snapshot.keyboards if self._effective_device_seat(d.id, d.assigned_seat) == sid]
            mou_ids = [d.id for d in snapshot.mice if self._effective_device_seat(d.id, d.assigned_seat) == sid]
            aud_r = [
                d.id
                for d in snapshot.audio_render
                if d.assigned_seat == sid or sid in d.shared_seats
            ]
            aud_c = [
                d.id
                for d in snapshot.audio_capture
                if d.assigned_seat == sid or sid in d.shared_seats
            ]
            has_conflict = any(d.conflict for d in snapshot.displays if d.assigned_seat == sid)
            conflict_reason = next(
                (d.conflict_reason for d in snapshot.displays if d.assigned_seat == sid and d.conflict),
                "",
            )
            has_display = bool(disp_ids) or (sid in bounds_map)

            if not wp.enabled:
                st = "disabled"
            elif has_conflict:
                st = "conflict"
            elif sid in locked_copy:
                st = "locked"
            elif sid in running_copy:
                st = "running"
            elif not config.general.hydra_enabled:
                st = "stopped"
            elif has_display:
                st = "ready"
            else:
                st = "not_configured"

            active_user = wp.autologon.username if wp.autologon.mode == "autologon" else ""
            if sid == 1 and not active_user and snapshot.wts_sessions:
                console = next((s for s in snapshot.wts_sessions if s.state == "Active"), None)
                if console:
                    active_user = console.username

            states.append(
                WorkplaceRuntimeState(
                    id=sid,
                    name=wp.name or f"Место {sid}",
                    enabled=wp.enabled,
                    state=st,  # type: ignore[arg-type]
                    assigned_displays=disp_ids,
                    assigned_keyboards=kbd_ids,
                    assigned_mice=mou_ids,
                    assigned_audio_render=aud_r,
                    assigned_audio_capture=aud_c,
                    input_locked=sid in locked_copy,
                    cursor_pos=cursors.get(sid),
                    bounds=bounds_map.get(sid),
                    session_id=self._current_session_id if sid == 1 else None,
                    active_user=active_user,
                    ipv4=wp.network.ipv4,
                    cpu_affinity=list(wp.cpu_affinity),
                    conflict_reason=conflict_reason,
                )
            )
        return states

    def start_workplaces(
        self,
        config: HydraConfig,
        snapshot: HardwareSnapshot,
        seat_id: int | None = None,
        show_overlays: bool = True,
    ) -> dict[str, Any]:
        """Start all enabled workplaces (or a single workplace if seat_id is given)."""
        if not config.general.hydra_enabled:
            return {
                "ok": False,
                "error": "HydraDesk is currently disabled. Enable HydraDesk before starting workplaces.",
            }

        self.sync_state(config, snapshot)
        bounds_map = self.compute_seat_bounds(config, snapshot)

        target_wps = [
            wp
            for wp in config.workplaces[: config.general.seat_count]
            if wp.enabled and (seat_id is None or wp.id == seat_id)
        ]
        started: list[int] = []
        autostart_results: dict[int, list[dict[str, Any]]] = {}

        with self._lock:
            for wp in target_wps:
                if wp.id in bounds_map or wp.id == 1:
                    self._running_seats.add(wp.id)
                    started.append(wp.id)
                    if wp.cpu_affinity:
                        self.affinity.configure_seat(wp.id, wp.cpu_affinity)

        # In user-mode runtime: spin up independent secondary cursors + split borders if enabled
        if self._active_mode == "usermode":
            active_bounds = {sid: bounds_map[sid] for sid in self._running_seats if sid in bounds_map}
            if any(sid >= 2 for sid in active_bounds):
                self.multicursor.start(active_bounds)
            if show_overlays:
                border_zones: list[dict[str, Any]] = []
                for split in config.monitor_splits:
                    if split.enabled and split.show_borders:
                        for z in split.zones:
                            if z.seat_id in self._running_seats:
                                wp_obj = config.workplaces[z.seat_id - 1]
                                border_zones.append(
                                    {
                                        "x": z.x,
                                        "y": z.y,
                                        "width": z.width,
                                        "height": z.height,
                                        "seat_id": z.seat_id,
                                        "label": wp_obj.name or f"Место {z.seat_id}",
                                    }
                                )
                if border_zones:
                    self.overlays.show_split_borders(border_zones)

        # Apply Seat 1 configured default audio endpoint if explicitly configured
        for wp in target_wps:
            if wp.id == 1 and wp.audio.default_render_id:
                set_default_audio_endpoint(wp.audio.default_render_id)
            if wp.autostart_apps:
                autostart_results[wp.id] = launch_seat_autostart_apps(wp, self.affinity)
            self._emit(
                "workplace.state",
                {
                    "workplace_id": wp.id,
                    "state": "running",
                    "bounds": bounds_map.get(wp.id),
                },
            )

        return {
            "ok": True,
            "started_seats": started,
            "runtime_mode": self._active_mode,
            "autostart": autostart_results,
        }

    def stop_workplaces(self, seat_id: int | None = None) -> dict[str, Any]:
        """Cleanly stop all workplaces or a single seat, tearing down cursors & overlays."""
        with self._lock:
            if seat_id is None:
                stopped = sorted(self._running_seats)
                self._running_seats.clear()
                self._runtime_device_seat_override.clear()
            else:
                stopped = [seat_id] if seat_id in self._running_seats else []
                self._running_seats.discard(seat_id)
            still_running = set(self._running_seats)

        if not still_running or all(s == 1 for s in still_running):
            self.multicursor.stop()
            self.overlays.hide_split_borders()

        for sid in stopped:
            self._emit("workplace.state", {"workplace_id": sid, "state": "stopped"})

        return {"ok": True, "stopped_seats": stopped, "running_seats": sorted(still_running)}

    def relogin_workplace(self, seat_id: int) -> dict[str, Any]:
        """Relogin / restart individual workplace `seat_id`."""
        self._emit("workplace.state", {"workplace_id": seat_id, "state": "relogging"})
        wts_res = relogin_wts_session(
            session_id=self._current_session_id if seat_id == 1 else 0,
            current_session_id=self._current_session_id,
        )
        with self._lock:
            new_state = "running" if seat_id in self._running_seats else "ready"
        self._emit("workplace.state", {"workplace_id": seat_id, "state": new_state})
        return {"ok": bool(wts_res.get("ok")), "workplace_id": seat_id, "detail": wts_res}

    def set_seat_lock(self, seat_id: int, locked: bool) -> dict[str, Any]:
        """Lock or unlock keyboard/mouse input for a specific workplace."""
        with self._lock:
            if locked:
                self._locked_seats.add(seat_id)
            else:
                self._locked_seats.discard(seat_id)
        if self._active_mode == "kernel":
            self._driver_bridge.push_seat_lock(seat_id, locked)
        state = "locked" if locked else ("running" if seat_id in self._running_seats else "ready")
        self._emit("workplace.state", {"workplace_id": seat_id, "state": state})
        self.overlays.show_osd_toast(
            f"Место {seat_id}: ввод {'заблокирован' if locked else 'разблокирован'}",
            f"Workplace {seat_id}: input {'locked' if locked else 'unlocked'}",
            duration_s=1.4,
        )
        return {"ok": True, "workplace_id": seat_id, "locked": locked}

    def trigger_input_switch(
        self, device_id: str | None = None, show_osd: bool = True
    ) -> dict[str, Any]:
        """Rotate input device(s) to the next enabled/running workplace (same as Ctrl+F12)."""
        with self._lock:
            cfg = self._config
            snap = self._snapshot
            seat_count = cfg.general.seat_count if cfg else 2
            enabled_seats = (
                [wp.id for wp in cfg.workplaces[:seat_count] if wp.enabled]
                if cfg
                else [1, 2]
            )
            if not enabled_seats:
                enabled_seats = [1]

            target_dev = device_id
            if not target_dev and snap and snap.keyboards:
                target_dev = snap.keyboards[0].id
            target_dev = target_dev or "PRIMARY_INPUT"

            base_seat = 1
            if snap:
                d_obj = next((d for d in snap.devices if d.id.upper() == target_dev.upper()), None)
                if d_obj and d_obj.assigned_seat > 0:
                    base_seat = d_obj.assigned_seat
            cur_seat = self._runtime_device_seat_override.get(target_dev.upper(), base_seat)
            try:
                next_idx = (enabled_seats.index(cur_seat) + 1) % len(enabled_seats)
            except ValueError:
                next_idx = 0
            next_seat = enabled_seats[next_idx]
            self._runtime_device_seat_override[target_dev.upper()] = next_seat

            # Switch default audio if target workplace has a configured default render endpoint
            if cfg and 1 <= next_seat <= len(cfg.workplaces):
                render_id = cfg.workplaces[next_seat - 1].audio.default_render_id
                if render_id:
                    set_default_audio_endpoint(render_id)

        hotkey_str = f"Ctrl+{cfg.hotkeys.switch_input_key}" if cfg else "Ctrl+F12"
        payload = {
            "hotkey": hotkey_str,
            "device_id": target_dev,
            "from_seat": cur_seat,
            "to_seat": next_seat,
        }
        self._emit("hotkey.triggered", payload)
        if show_osd:
            self.overlays.show_osd_toast(
                f"Ввод переключён → Место {next_seat}",
                f"Input switched → Workplace {next_seat} ({hotkey_str})",
                duration_s=1.6,
            )
        return {"ok": True, **payload}

    def emergency_reset_all_to_seat1(self, show_osd: bool = True) -> dict[str, Any]:
        """Emergency Ctrl+Alt+F12: unlock all seats and restore all input devices to Seat 1."""
        with self._lock:
            self._locked_seats.clear()
            snap = self._snapshot
            if snap:
                for dev in [*snap.keyboards, *snap.mice]:
                    self._runtime_device_seat_override[dev.id.upper()] = 1
        self._emit(
            "hotkey.triggered",
            {
                "hotkey": "Ctrl+Alt+F12",
                "device_id": "ALL",
                "from_seat": 0,
                "to_seat": 1,
                "emergency_reset": True,
            },
        )
        if show_osd:
            self.overlays.show_osd_toast(
                "Аварийный сброс ввода → Место 1",
                "Emergency Reset: all keyboards & mice returned to Workplace 1",
                duration_s=2.0,
            )
        return {"ok": True, "to_seat": 1, "emergency_reset": True}

    def identify_displays(
        self,
        config: HydraConfig,
        snapshot: HardwareSnapshot,
        device_id: str | None = None,
        duration_s: float = 4.0,
    ) -> dict[str, Any]:
        """Trigger real native Win32 Monitor Identify overlay on one or all displays."""
        targets = []
        for d in snapshot.displays:
            if device_id and d.id.upper() != device_id.upper() and d.surface_code != device_id:
                continue
            if not d.connected:
                continue
            seat_label = ""
            if 1 <= d.assigned_seat <= len(config.workplaces):
                seat_label = config.workplaces[d.assigned_seat - 1].name or f"Место {d.assigned_seat}"
            targets.append(
                {
                    "surface_code": d.surface_code or "1.1",
                    "model": d.edid_model or d.name,
                    "seat_label": seat_label,
                    "bounds": d.bounds,
                }
            )
        if not targets:
            targets.append(
                {
                    "surface_code": "1.1",
                    "model": "Primary Display",
                    "seat_label": config.workplaces[0].name or "Место 1",
                    "bounds": {"x": 0, "y": 0, "width": 1920, "height": 1080},
                }
            )
        return self.overlays.show_monitor_identify(
            targets, duration_s=duration_s, forced_red=bool(device_id)
        )

    def indicate_device(
        self,
        config: HydraConfig,
        snapshot: HardwareSnapshot,
        device_id: str,
        device_type: str = "",
        duration_s: float = 3.5,
    ) -> dict[str, Any]:
        """Forced device self-indication: red A.S overlay for display, stereo chime for audio, highlight for input."""
        dev = next((d for d in snapshot.devices if d.id.upper() == device_id.upper()), None)
        dtype = (device_type or (dev.device_class if dev else "")).lower()

        if dtype == "display":
            return self.identify_displays(config, snapshot, device_id=device_id, duration_s=duration_s)
        if dtype in ("audio", "audio_render"):
            return play_audio_indication(endpoint_id=device_id, async_play=True)
        # Keyboard / mouse / HID / USB hub -> emit live blink event to UI
        self._emit(
            "device.activity",
            {
                "device_id": device_id,
                "device_type": dtype or "hid",
                "detail": "Forced Device Indication",
                "duration_s": config.view_settings.insert_indication_duration,
            },
        )
        return {"ok": True, "device_id": device_id, "device_type": dtype or "hid", "indicated": True}

    def handle_raw_input_event(self, ev: RawInputEvent) -> None:
        """Process live WM_INPUT event: check hotkeys and route secondary seat mouse/keyboard events."""
        if ev.device_type == "keyboard":
            action = self.hotkeys.handle_key_event(ev.device_id, ev.vkey, ev.is_key_up)
            if action:
                return

        with self._lock:
            snap = self._snapshot
            if not snap or not self._running_seats:
                return
            dev = next((d for d in snap.devices if d.id.upper() == ev.device_id.upper()), None)
            base_seat = dev.assigned_seat if dev else 1
            seat_id = self._effective_device_seat(ev.device_id, base_seat)
            if seat_id in self._locked_seats:
                return

        if seat_id >= 2 and self._active_mode == "usermode":
            if ev.device_type == "mouse":
                self.multicursor.handle_mouse_delta(
                    seat_id, ev.dx, ev.dy, ev.button_flags, ev.wheel_delta
                )
            elif ev.device_type == "keyboard":
                self.multicursor.handle_key_to_seat(seat_id, ev.vkey, ev.is_key_up)

    def _effective_device_seat(self, device_id: str, configured_seat: int) -> int:
        override = self._runtime_device_seat_override.get(device_id.upper())
        return override if override is not None else configured_seat

    def _on_hotkey_switch(self, device_id: str) -> None:
        self.trigger_input_switch(device_id=device_id, show_osd=True)

    def _on_hotkey_lock_toggle(self, device_id: str) -> None:
        with self._lock:
            snap = self._snapshot
            dev = next((d for d in snap.devices if d.id.upper() == device_id.upper()), None) if snap else None
            seat_id = self._effective_device_seat(device_id, dev.assigned_seat if dev else 1)
            if seat_id <= 0:
                seat_id = 1
            currently_locked = seat_id in self._locked_seats
        self.set_seat_lock(seat_id, not currently_locked)

    def _on_hotkey_emergency_reset(self, _device_id: str) -> None:
        self.emergency_reset_all_to_seat1(show_osd=True)

    def shutdown(self) -> None:
        self.multicursor.stop()
        self.overlays.close_all()
        self.affinity.close_all()
