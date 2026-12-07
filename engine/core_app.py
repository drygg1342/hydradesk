"""Central HydraEngineApp facade coordinating hardware, config, runtime, licensing, and events."""

from __future__ import annotations

import asyncio
from collections import deque
from pathlib import Path
import socket
import string
import threading
import time
from typing import Any, Callable

from engine.config.audit_db import AuditLogDB
from engine.config.store import ConfigStore
from engine.config.vault import DpapiVault
from engine.constants import APP_BUILD, APP_VERSION, is_process_elevated
from engine.diagnostics.bundle import (
    build_diagnostics_bundle,
    create_system_restore_point,
    scan_conflicting_software,
)
from engine.drivers.bridge import DriverBridge
from engine.hardware.audio import set_default_audio_endpoint
from engine.hardware.discovery import (
    HardwareDiscoveryService,
    find_composite_or_paired_siblings,
    validate_and_resolve_gpu_conflicts,
)
from engine.hardware.network import manage_static_ip_alias
from engine.hardware.pnp_monitor import PnPMonitor
from engine.hardware.users_sessions import get_current_session_id
from engine.input.raw_input import RawInputEvent, RawInputListener
from engine.licensing.license_mgr import LicenseManager
from engine.models import (
    HydraConfig,
    MonitorSplitConfig,
    VideoOutputMapping,
    VirtualDisplayConfig,
    utc_now_iso,
)
from engine.runtime.orchestrator import MultiseatOrchestrator, compute_split_zones
from engine.runtime.sessions import (
    apply_winlogon_autologon,
    open_windows_system_tool,
    request_system_reboot,
    trigger_video_subsystem_reset,
)


class HydraEngineApp:
    """Thread-safe application controller shared by HTTP REST, WebSocket, and Named Pipe RPC."""

    def __init__(
        self,
        data_dir: Path,
        enable_raw_input: bool = True,
        enable_pnp_monitor: bool = True,
    ) -> None:
        self.data_dir = data_dir
        self.started_at = time.monotonic()
        self.started_at_iso = utc_now_iso()
        self._enable_raw_input = enable_raw_input
        self._enable_pnp_monitor = enable_pnp_monitor

        self._event_lock = threading.RLock()
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=250)
        self._ws_subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = set()

        # Core subsystems
        self.audit = AuditLogDB(data_dir)
        self.vault = DpapiVault(data_dir)
        self.hardware = HardwareDiscoveryService()
        self.config = ConfigStore(data_dir, hwid=self.hardware.hwid)
        committed = self.config.get_committed()
        self.audit.set_verbosity(committed.special_settings.log_verbosity)
        self.licensing = LicenseManager(
            data_dir=data_dir,
            installation_id=committed.installation_id,
            hwid=self.hardware.hwid,
        )
        self.driver_bridge = DriverBridge()
        self.orchestrator = MultiseatOrchestrator(
            driver_bridge=self.driver_bridge,
            emit_event=self.emit_event,
        )

        # Initial live hardware scan & runtime sync
        snap = self.hardware.discover(config=self.config.get_draft())
        self.orchestrator.sync_state(committed, snap)

        # Live input & PnP listeners
        self.raw_input = RawInputListener(
            on_activity=self._on_raw_activity,
            on_raw_event=self._on_raw_event,
            on_device_change=lambda: self._on_pnp_change("raw_input_devchange"),
        )
        self.pnp_monitor = PnPMonitor(on_change=self._on_pnp_change, reconcile_interval_s=15.0)
        self.audit.log(
            "INFO",
            "engine",
            f"HydraDesk Control Engine initialized (mode={self.orchestrator.runtime_mode}, hwid={self.hardware.hwid})",
        )

    def start_background_monitors(self) -> None:
        if self._enable_raw_input:
            ok = self.raw_input.start()
            self.audit.log("INFO", "input", f"RawInput listener started={ok}")
        if self._enable_pnp_monitor:
            self.pnp_monitor.start()
            self.audit.log("INFO", "pnp", "PnP WM_DEVICECHANGE monitor started")

    def shutdown(self) -> None:
        self.audit.log("INFO", "engine", "Shutting down HydraDesk Control Engine")
        try:
            self.pnp_monitor.stop()
        except Exception:
            pass
        try:
            self.raw_input.stop()
        except Exception:
            pass
        try:
            self.orchestrator.shutdown()
        except Exception:
            pass

    # --- Event Bus (WebSocket + Recent History) ---

    def subscribe_events(
        self, loop: asyncio.AbstractEventLoop
    ) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        with self._event_lock:
            self._ws_subscribers.add((loop, q))
        return q

    def unsubscribe_events(
        self, loop: asyncio.AbstractEventLoop, q: asyncio.Queue[dict[str, Any]]
    ) -> None:
        with self._event_lock:
            self._ws_subscribers.discard((loop, q))

    def emit_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        envelope = {
            "event": event_type,
            "ts": utc_now_iso(),
            "payload": payload,
        }
        with self._event_lock:
            self._recent_events.append(envelope)
            subs = list(self._ws_subscribers)
        for loop, q in subs:
            if loop.is_closed():
                continue

            def _put(queue: asyncio.Queue[dict[str, Any]] = q, item: dict[str, Any] = envelope) -> None:
                try:
                    if queue.full():
                        queue.get_nowait()
                    queue.put_nowait(item)
                except Exception:
                    pass

            try:
                loop.call_soon_threadsafe(_put)
            except Exception:
                pass
        return envelope

    def get_recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(250, int(limit)))
        with self._event_lock:
            return list(self._recent_events)[-limit:]

    # --- Live Callbacks ---

    def _on_raw_activity(self, device_id: str, dev_type: str, detail: str) -> None:
        dur = self.config.get_draft().view_settings.insert_indication_duration
        self.emit_event(
            "device.activity",
            {
                "device_id": device_id,
                "device_type": dev_type,
                "detail": detail,
                "duration_s": dur,
            },
        )

    def _on_raw_event(self, ev: RawInputEvent) -> None:
        self.orchestrator.handle_raw_input_event(ev)

    def _on_pnp_change(self, reason: str) -> None:
        draft = self.config.get_draft()
        prev_snap = self.hardware.get_snapshot(config=draft, force_refresh=False)
        prev_ids = {d.id.upper() for d in prev_snap.devices}
        new_snap = self.hardware.discover(config=draft, include_network_ps=False)
        new_ids = {d.id.upper() for d in new_snap.devices}

        added = [d for d in new_snap.devices if d.id.upper() not in prev_ids]
        removed = [d for d in prev_snap.devices if d.id.upper() not in new_ids]

        for dev in added:
            auto_seat = dev.assigned_seat if dev.inherited_from_hub else 0
            self.emit_event(
                "hardware.changed",
                {
                    "action": "added",
                    "reason": reason,
                    "device": dev.model_dump(mode="json"),
                    "auto_assigned_seat": auto_seat,
                    "duration_s": draft.view_settings.insert_indication_duration,
                },
            )
            self.audit.log(
                "INFO",
                "pnp",
                f"Device connected: {dev.friendly_name}",
                {"device_id": dev.id, "auto_assigned_seat": auto_seat},
            )

        for dev in removed:
            self.emit_event(
                "hardware.changed",
                {
                    "action": "removed",
                    "reason": reason,
                    "device": dev.model_dump(mode="json"),
                    "auto_assigned_seat": 0,
                },
            )
            self.audit.log("INFO", "pnp", f"Device disconnected: {dev.friendly_name}", {"device_id": dev.id})

    # --- Envelope Meta Helper ---

    def meta(self) -> dict[str, Any]:
        mode = self.orchestrator.runtime_mode
        return {
            "dirty": self.config.is_dirty(),
            "requires_reboot": self.config.requires_reboot(runtime_mode=mode),
            "timestamp": utc_now_iso(),
        }

    # --- Unified API Operations (shared 1:1 by HTTP REST and Named Pipe JSON-RPC) ---

    def get_health(self) -> dict[str, Any]:
        return {
            "pid": __import__("os").getpid(),
            "version": APP_VERSION,
            "build": APP_BUILD,
            "runtime_mode": self.orchestrator.runtime_mode,
            "uptime_s": round(time.monotonic() - self.started_at, 2),
            "started_at": self.started_at_iso,
        }

    def get_status(self) -> dict[str, Any]:
        committed = self.config.get_committed()
        draft = self.config.get_draft()
        snap = self.hardware.get_snapshot(config=draft, force_refresh=False)
        drv = self.driver_bridge.get_full_status()
        lic = self.licensing.get_status()
        wp_states = self.orchestrator.get_workplace_states(draft, snap)
        wp_states_map = {
            w.id: {
                "id": w.id,
                "state": "unconfigured" if w.state == "not_configured" else w.state,
                "has_monitor": bool(w.assigned_displays) or bool(w.bounds),
                "input_locked": w.input_locked,
                "active_user": w.active_user,
                "session_id": w.session_id,
                "cursor": w.cursor_pos,
            }
            for w in wp_states
        }
        conflicts = scan_conflicting_software(
            hvci_enabled=bool(drv.get("preflight", {}).get("hvci_enabled"))
        )
        elevated = is_process_elevated()
        return {
            "version": APP_VERSION,
            "build": APP_BUILD,
            "hydra_enabled": committed.general.hydra_enabled,
            "workplaces_running": self.orchestrator.workplaces_running,
            "runtime_mode": self.orchestrator.runtime_mode,
            "current_workplace": 1,
            "current_session_id": get_current_session_id(),
            "elevated": elevated,
            "is_admin": elevated,
            "dirty": self.config.is_dirty(),
            "pending_count": len(self.config.get_diff(runtime_mode=self.orchestrator.runtime_mode)),
            "requires_reboot": self.config.requires_reboot(runtime_mode=self.orchestrator.runtime_mode),
            "installation_id": committed.installation_id,
            "hwid": self.hardware.hwid,
            "seat_count": committed.general.seat_count,
            "license_tier": lic["tier"],
            "license_label": lic["label"],
            "raw_input_active": self.raw_input.is_running,
            "raw_input_events": self.raw_input.event_count,
            "drivers": drv["drivers"],
            "preflight": drv["preflight"],
            "conflicting_software": conflicts,
            "workplaces": [w.model_dump(mode="json") for w in wp_states],
            "workplace_states": wp_states_map,
            "gpu_conflicts": [
                {
                    "gpu": d.gpu_name,
                    "device_ids": [d.id],
                    "message": d.conflict_reason,
                }
                for d in snap.displays
                if d.conflict
            ],
        }

    def get_hardware(self, refresh: bool = False) -> dict[str, Any]:
        draft = self.config.get_draft()
        snap = self.hardware.get_snapshot(config=draft, force_refresh=refresh)
        return snap.model_dump(mode="json")

    def get_config_state(self) -> dict[str, Any]:
        return self.config.get_state_payload(runtime_mode=self.orchestrator.runtime_mode)

    def get_config_diff(self, profile: str | None = None) -> dict[str, Any]:
        diffs = self.config.get_diff(
            against_profile=profile, runtime_mode=self.orchestrator.runtime_mode
        )
        return {
            "against": profile or "committed",
            "count": len(diffs),
            "diffs": [d.model_dump(mode="json") for d in diffs],
        }

    def _check_admin_lock(self) -> None:
        if self.config.get_committed().general.admin_only_settings and not is_process_elevated():
            raise PermissionError(
                "Changing HydraDesk settings is restricted to system administrators (admin_only_settings=true)."
            )

    def patch_config_draft(self, patch: dict[str, Any]) -> dict[str, Any]:
        self._check_admin_lock()
        # Handle proxy password plaintext securely via DPAPI vault before staging
        if isinstance(patch.get("proxy"), dict) and "password" in patch["proxy"]:
            plain_pw = str(patch["proxy"].pop("password") or "")
            if plain_pw:
                patch["proxy"]["password_ref"] = self.vault.store_secret(plain_pw, ref_id="vault:proxy")
            else:
                self.vault.delete_secret("vault:proxy")
                patch["proxy"]["password_ref"] = ""

        self.config.patch_draft(patch)
        state = self.get_config_state()
        self.emit_event(
            "config.staged",
            {
                "dirty": state["dirty"],
                "requires_reboot": state["requires_reboot"],
                "pending_count": state["pending_count"],
            },
        )
        return state

    def apply_config(self) -> dict[str, Any]:
        self._check_admin_lock()
        mode = self.orchestrator.runtime_mode
        res = self.config.apply(runtime_mode=mode)
        committed = self.config.get_committed()
        self.audit.set_verbosity(committed.special_settings.log_verbosity)
        snap = self.hardware.get_snapshot(config=committed, force_refresh=False)
        sync_res = self.orchestrator.sync_state(committed, snap)
        self.audit.log(
            "INFO",
            "config",
            f"Applied configuration ({len(res['applied_changes'])} changes)",
            {"requires_reboot": res["requires_reboot"]},
        )
        self.emit_event(
            "config.applied",
            {
                "dirty": False,
                "requires_reboot": res["requires_reboot"],
                "runtime_mode": sync_res["runtime_mode"],
            },
        )
        return {**res, "sync": sync_res}

    def cancel_config(self) -> dict[str, Any]:
        self.config.cancel()
        state = self.get_config_state()
        self.emit_event(
            "config.staged",
            {"dirty": False, "requires_reboot": state["requires_reboot"], "pending_count": 0},
        )
        return state

    def reset_config(self) -> dict[str, Any]:
        self._check_admin_lock()
        self.orchestrator.stop_workplaces()
        fresh = self.config.reset_factory()
        snap = self.hardware.get_snapshot(config=fresh, force_refresh=False)
        self.orchestrator.sync_state(fresh, snap)
        self.audit.log("WARN", "config", "Configuration reset to factory defaults")
        self.emit_event("config.applied", {"dirty": False, "requires_reboot": False, "reset": True})
        return self.get_config_state()

    def assign_device(
        self,
        device_id: str,
        seat: int | None = None,
        shared_seats: list[int] | str | None = None,
        include_siblings: bool = False,
        apply_immediately: bool = False,
    ) -> dict[str, Any]:
        """Assign device(s) in staged draft, enforcing HydraDesk GPU exclusivity and USB hub rules."""
        self._check_admin_lock()
        draft = self.config.get_draft()
        snap = self.hardware.get_snapshot(config=draft, force_refresh=False)
        dev = next((d for d in snap.devices if d.id.upper() == device_id.upper()), None)
        if dev is None:
            dev = next(
                (d for d in snap.displays_without_monitors if d.id.upper() == device_id.upper()),
                None,
            )

        if dev is not None and dev.hub_locked:
            raise ValueError(
                f"Device '{dev.friendly_name}' is locked to its assigned USB hub ({dev.inherited_from_hub}). "
                "Reassign or unassign the parent USB hub first."
            )

        # Exclusive devices cannot be assigned as shared
        if shared_seats is not None and dev is not None and not dev.shareable:
            raise ValueError(
                f"Device '{dev.friendly_name}' ({dev.device_class}) is exclusive and cannot be placed in Common/Shared devices."
            )

        siblings = find_composite_or_paired_siblings(snap, device_id) if dev else []
        target_ids = [dev.id if dev else device_id]
        if include_siblings:
            for sib in siblings:
                if sib.id not in target_ids:
                    target_ids.append(sib.id)

        conflict_notices: list[dict[str, Any]] = []

        def _mutate(cfg: HydraConfig) -> None:
            nonlocal conflict_notices
            for tid in target_ids:
                # Clear existing entries case-insensitively
                for k in list(cfg.device_assignments.exclusive.keys()):
                    if k.upper() == tid.upper():
                        cfg.device_assignments.exclusive.pop(k, None)
                for k in list(cfg.device_assignments.shared.keys()):
                    if k.upper() == tid.upper():
                        cfg.device_assignments.shared.pop(k, None)

                if shared_seats is not None:
                    if isinstance(shared_seats, str) and shared_seats.lower() == "all":
                        seats_list = list(range(1, cfg.general.seat_count + 1))
                    elif isinstance(shared_seats, list):
                        seats_list = sorted({int(s) for s in shared_seats if 1 <= int(s) <= 12})
                    else:
                        seats_list = []
                    if seats_list:
                        cfg.device_assignments.shared[tid] = seats_list
                elif seat is not None and int(seat) > 0:
                    cfg.device_assignments.exclusive[tid] = int(seat)

            # Enforce HydraDesk GPU multi-monitor exclusivity invariant on physical displays
            if dev and dev.device_class == "display" and seat is not None:
                resolved_excl, notices = validate_and_resolve_gpu_conflicts(
                    displays=snap.displays,
                    exclusive_assignments=cfg.device_assignments.exclusive,
                    target_device_id=dev.id,
                    target_seat=int(seat),
                    auto_resolve=True,
                )
                cfg.device_assignments.exclusive = resolved_excl
                conflict_notices = [n.model_dump(mode="json") for n in notices]

        self.config.mutate_draft(_mutate)

        for n in conflict_notices:
            self.emit_event(
                "toast.notify",
                {
                    "level": "warn",
                    "title_ru": "Конфликт видеокарты устранён",
                    "title_en": "GPU Display Conflict Resolved",
                    "body_ru": n["reason_ru"],
                    "body_en": n["reason_en"],
                },
            )

        if apply_immediately:
            self.apply_config()
        else:
            st = self.get_config_state()
            self.emit_event(
                "config.staged",
                {
                    "dirty": st["dirty"],
                    "requires_reboot": st["requires_reboot"],
                    "pending_count": st["pending_count"],
                },
            )

        updated_snap = self.hardware.get_snapshot(config=self.config.get_draft(), force_refresh=False)
        displaced = [
            {
                "device_id": c["displaced_device_id"],
                "name": c["displaced_device_name"],
                "from_seat": c["from_seat"],
                "reason": c["reason_ru"],
            }
            for c in conflict_notices
        ]
        return {
            "ok": True,
            "assigned_ids": target_ids,
            "siblings": [s.model_dump(mode="json") for s in siblings],
            "conflicts_resolved": conflict_notices,
            "displaced_displays": displaced,
            "warnings": [c["reason_ru"] for c in conflict_notices],
            "draft": self.config.get_draft().model_dump(mode="json"),
            "dirty": self.config.is_dirty(),
            "hardware": updated_snap.model_dump(mode="json"),
        }

    def update_video_outputs(
        self,
        surface_id: str,
        output_id: str,
        allow_clone: bool = False,
        cloned_outputs: list[str] | None = None,
        hardware_cursor: bool | None = None,
    ) -> dict[str, Any]:
        self._check_admin_lock()

        def _mut(cfg: HydraConfig) -> None:
            existing = cfg.device_assignments.video_outputs.get(surface_id)
            hw_cur = (
                hardware_cursor
                if hardware_cursor is not None
                else (existing.hardware_cursor if existing else True)
            )
            cfg.device_assignments.video_outputs[surface_id] = VideoOutputMapping(
                output_id=output_id,
                allow_clone=allow_clone,
                cloned_outputs=list(cloned_outputs or []),
                hardware_cursor=hw_cur,
            )

        self.config.mutate_draft(_mut)
        st = self.get_config_state()
        self.emit_event(
            "config.staged",
            {"dirty": st["dirty"], "requires_reboot": st["requires_reboot"], "pending_count": st["pending_count"]},
        )
        return {"ok": True, "surface_id": surface_id, "config": st}

    def configure_display_split(
        self,
        action: str = "upsert",
        source_display: str = r"\\.\DISPLAY1",
        layout: str = "2x1",
        enabled: bool = True,
        show_borders: bool = True,
        seat_ids: list[int] | None = None,
        virtual_display: dict[str, Any] | None = None,
        vdisp_id: str | None = None,
    ) -> dict[str, Any]:
        """Create/toggle/remove Split-Monitor layouts or IddCx Virtual Displays."""
        self._check_admin_lock()
        draft = self.config.get_draft()
        snap = self.hardware.get_snapshot(config=draft, force_refresh=False)

        if action in ("add_virtual", "remove_virtual"):
            def _mut_vdisp(cfg: HydraConfig) -> None:
                if action == "add_virtual":
                    vd_data = virtual_display or {}
                    used_indices = {v.connector_index for v in cfg.virtual_displays}
                    next_idx = next((i for i in range(12) if i not in used_indices), len(cfg.virtual_displays))
                    vd = VirtualDisplayConfig(
                        connector_index=int(vd_data.get("connector_index", next_idx)),
                        width=int(vd_data.get("width", 1920)),
                        height=int(vd_data.get("height", 1080)),
                        refresh_hz=int(vd_data.get("refresh_hz", 60)),
                        assigned_seat=int(vd_data.get("assigned_seat", 2)),
                        name=str(vd_data.get("name") or f"HydraDesk Virtual #{next_idx + 1}"),
                        enabled=True,
                    )
                    cfg.virtual_displays.append(vd)
                    if self.orchestrator.runtime_mode == "kernel":
                        self.driver_bridge.add_virtual_monitor(
                            vd.connector_index, vd.assigned_seat, vd.width, vd.height, vd.refresh_hz, vd.name
                        )
                elif action == "remove_virtual" and vdisp_id:
                    target = next((v for v in cfg.virtual_displays if v.id == vdisp_id), None)
                    cfg.virtual_displays = [v for v in cfg.virtual_displays if v.id != vdisp_id]
                    if target and self.orchestrator.runtime_mode == "kernel":
                        self.driver_bridge.remove_virtual_monitor(target.connector_index)

            self.config.mutate_draft(_mut_vdisp)
            return {"ok": True, "hardware": self.get_hardware(), "config": self.get_config_state()}

        # Physical monitor split configuration
        parent = next(
            (d for d in snap.displays if d.output_name.upper() == source_display.upper() and not d.is_split_zone),
            snap.displays[0] if snap.displays else None,
        )
        src_name = parent.output_name if parent else source_display
        src_bounds = parent.bounds if (parent and parent.bounds) else {"x": 0, "y": 0, "width": 1920, "height": 1080}
        split_id = f"split-{src_name.replace('\\\\.\\', '').lower()}-{layout}"

        def _mut_split(cfg: HydraConfig) -> None:
            cfg.monitor_splits = [
                s for s in cfg.monitor_splits if s.source_display.upper() != src_name.upper()
            ]
            if action != "remove":
                zones = compute_split_zones(src_bounds, layout, seat_ids=seat_ids)
                cfg.monitor_splits.append(
                    MonitorSplitConfig(
                        id=split_id,
                        source_display=src_name,
                        layout=layout,  # type: ignore[arg-type]
                        enabled=enabled,
                        show_borders=show_borders,
                        zones=zones,
                    )
                )

        self.config.mutate_draft(_mut_split)
        st = self.get_config_state()
        self.emit_event(
            "config.staged",
            {"dirty": st["dirty"], "requires_reboot": st["requires_reboot"], "pending_count": st["pending_count"]},
        )
        return {"ok": True, "split_id": split_id, "hardware": self.get_hardware(), "config": st}

    def set_service_enabled(self, enabled: bool) -> dict[str, Any]:
        self._check_admin_lock()
        if not enabled:
            self.orchestrator.stop_workplaces()
        committed = self.config.commit_immediate(
            lambda cfg: setattr(cfg.general, "hydra_enabled", bool(enabled))
        )
        snap = self.hardware.get_snapshot(config=committed, force_refresh=False)
        self.orchestrator.sync_state(committed, snap)
        self.audit.log("INFO", "service", f"HydraDesk enabled={enabled}")
        return {
            "ok": True,
            "hydra_enabled": committed.general.hydra_enabled,
            "runtime_mode": self.orchestrator.runtime_mode,
        }

    def start_workplaces(self, seat_id: int | None = None, show_overlays: bool = True) -> dict[str, Any]:
        committed = self.config.get_committed()
        snap = self.hardware.get_snapshot(config=committed, force_refresh=False)
        res = self.orchestrator.start_workplaces(
            committed, snap, seat_id=seat_id, show_overlays=show_overlays
        )
        if res.get("ok"):
            self.config.commit_immediate(
                lambda cfg: setattr(cfg.general, "workplaces_running", True)
            )
            self.audit.log("INFO", "runtime", f"Started workplaces: {res.get('started_seats')}")
        return res

    def stop_workplaces(self, seat_id: int | None = None) -> dict[str, Any]:
        res = self.orchestrator.stop_workplaces(seat_id=seat_id)
        if not self.orchestrator.workplaces_running:
            self.config.commit_immediate(
                lambda cfg: setattr(cfg.general, "workplaces_running", False)
            )
        self.audit.log("INFO", "runtime", f"Stopped workplaces: {res.get('stopped_seats')}")
        return res

    def set_workplace_autologon(
        self,
        seat_id: int,
        mode: str = "prompt",
        account_type: str = "local",
        domain: str = "",
        username: str = "",
        password: str | None = None,
    ) -> dict[str, Any]:
        self._check_admin_lock()
        if not (1 <= seat_id <= 12):
            raise ValueError("Workplace ID must be between 1 and 12.")

        ref_id = f"vault:autologon:seat{seat_id}"
        stored_ref = ""
        is_auto = mode in ("autologon", "auto") and bool(username.strip())
        if is_auto:
            if password is not None:
                if password:
                    stored_ref = self.vault.store_secret(password, ref_id=ref_id)
                else:
                    self.vault.delete_secret(ref_id)
                    stored_ref = ""
            else:
                stored_ref = ref_id if self.vault.has_secret(ref_id) else ""
        else:
            self.vault.delete_secret(ref_id)

        def _mut(cfg: HydraConfig) -> None:
            wp = cfg.workplaces[seat_id - 1]
            wp.autologon.mode = ("auto" if mode == "auto" else "autologon") if is_auto else "prompt"
            wp.autologon.account_type = "domain" if account_type == "domain" else "local"
            wp.autologon.domain = domain.strip() if account_type == "domain" else ""
            wp.autologon.username = username.strip() if is_auto else ""
            wp.autologon.password_ref = stored_ref

        draft = self.config.mutate_draft(_mut)
        winlogon_status = apply_winlogon_autologon(draft.workplaces[seat_id - 1], password or "")
        st = self.get_config_state()
        self.emit_event(
            "config.staged",
            {"dirty": st["dirty"], "requires_reboot": st["requires_reboot"], "pending_count": st["pending_count"]},
        )
        self.audit.log("INFO", "autologon", f"Updated autologon for Seat {seat_id} (mode={mode})")
        return {
            "ok": True,
            "workplace_id": seat_id,
            "autologon": draft.workplaces[seat_id - 1].autologon.model_dump(mode="json"),
            "winlogon": winlogon_status,
        }

    def test_proxy(
        self, proxy_type: str, host: str, port: int, timeout_s: float = 3.0
    ) -> dict[str, Any]:
        if proxy_type.upper() == "NONE" or not host.strip():
            return {"ok": True, "reachable": True, "detail": "Direct connection (No proxy configured)."}
        t0 = time.monotonic()
        try:
            with socket.create_connection((host.strip(), int(port)), timeout=timeout_s):
                elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
                return {
                    "ok": True,
                    "reachable": True,
                    "latency_ms": elapsed_ms,
                    "detail": f"Connected to {proxy_type} proxy {host}:{port} in {elapsed_ms} ms.",
                }
        except OSError as exc:
            return {
                "ok": False,
                "reachable": False,
                "detail": f"Connection failed to {host}:{port}: {exc}",
            }

    def browse_filesystem(self, path: str = "") -> dict[str, Any]:
        """Safe read-only filesystem browser for HydraDesk `gui_selectappordir` (Applications and Folders)."""
        if not path.strip():
            drives: list[dict[str, Any]] = []
            for letter in string.ascii_uppercase:
                root = Path(f"{letter}:\\")
                if root.exists():
                    drives.append(
                        {
                            "name": f"{letter}:\\",
                            "path": f"{letter}:\\",
                            "kind": "drive",
                            "is_dir": True,
                            "is_exe": False,
                        }
                    )
            return {
                "path": "",
                "current_path": "",
                "parent": "",
                "parent_path": "",
                "entries": drives,
            }

        target = Path(path).expanduser()
        if not target.exists() or not target.is_dir():
            raise FileNotFoundError(f"Directory not found: {path}")

        entries: list[dict[str, Any]] = []
        try:
            for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                try:
                    is_dir = item.is_dir()
                    is_exe = (not is_dir) and (item.suffix.lower() == ".exe")
                    if not is_dir and not is_exe:
                        continue
                    entries.append(
                        {
                            "name": item.name,
                            "path": str(item),
                            "kind": "folder" if is_dir else "file",
                            "is_dir": is_dir,
                            "is_exe": is_exe,
                        }
                    )
                    if len(entries) >= 300:
                        break
                except OSError:
                    continue
        except PermissionError:
            pass

        parent = str(target.parent) if str(target.parent) != str(target) else ""
        return {
            "path": str(target),
            "current_path": str(target),
            "parent": parent,
            "parent_path": parent,
            "entries": entries,
        }

    def generate_diagnostics_report(self, params: dict[str, Any]) -> dict[str, Any]:
        committed = self.config.get_committed()
        snap = self.hardware.get_snapshot(config=committed, force_refresh=False)
        drv = self.driver_bridge.get_full_status()
        lic = self.licensing.get_status(reveal_full_keys=False)
        logs = self.audit.query(limit=300)
        extra_secrets: list[str] = []
        for ref in self.vault.list_refs():
            try:
                val = self.vault.retrieve_secret(ref)
                if val:
                    extra_secrets.append(val)
            except Exception:
                pass
        tok_file = self.data_dir / "auth.token"
        if tok_file.exists():
            try:
                tok_val = tok_file.read_text(encoding="utf-8").strip()
                if tok_val:
                    extra_secrets.append(tok_val)
            except Exception:
                pass
        res = build_diagnostics_bundle(
            data_dir=self.data_dir,
            config_dict=committed.model_dump(mode="json"),
            hardware_dict=snap.model_dump(mode="json"),
            driver_status=drv,
            license_status=lic,
            logs=logs,
            level=int(params.get("level", 3)),
            request_type=str(params.get("request_type", "general")),
            user_email=str(params.get("email") or params.get("user_email") or ""),
            description=str(params.get("description") or ""),
            attachments=params.get("attachments") or [],
            clipboard_text=str(params.get("clipboard_text") or ""),
            clipboard_image_b64=str(params.get("clipboard_image_base64") or ""),
            out_path=params.get("out_path"),
            extra_secrets=extra_secrets,
        )
        self.audit.log("INFO", "diagnostics", f"Generated technical report ZIP: {res['filename']}")
        return res

    # --- Generic RPC Dispatcher (1:1 mapping for Named Pipe JSON-RPC 2.0) ---

    def dispatch_rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        p = params or {}
        m = (method or "").strip().lower()

        if m in ("health.get", "health"):
            return self.get_health()
        if m in ("status.get", "status"):
            return self.get_status()
        if m in ("hardware.get", "hardware.list"):
            return self.get_hardware(refresh=bool(p.get("refresh", False)))
        if m == "hardware.refresh":
            return self.get_hardware(refresh=True)
        if m == "config.get":
            return self.get_config_state()
        if m == "config.diff":
            return self.get_config_diff(profile=p.get("profile"))
        if m in ("config.draft", "config.draft.patch", "config.patch"):
            return self.patch_config_draft(p.get("patch", p))
        if m == "config.apply":
            return self.apply_config()
        if m == "config.cancel":
            return self.cancel_config()
        if m == "config.reset":
            return self.reset_config()
        if m == "devices.assign":
            dev_ids = p.get("device_ids")
            dev_id = str(p.get("device_id") or (dev_ids[0] if isinstance(dev_ids, list) and dev_ids else ""))
            if not dev_id:
                raise ValueError("Missing required field 'device_id'")
            mode = str(p.get("mode") or "").lower()
            seat_val = p.get("seat") if p.get("seat") is not None else p.get("seat_id")
            shared_val = p.get("shared") if p.get("shared") is not None else p.get("seat_ids")
            if mode == "shared" and shared_val is None:
                shared_val = "all"
            if mode == "exclusive":
                shared_val = None
            res: dict[str, Any] = {}
            target_list = dev_ids if (isinstance(dev_ids, list) and len(dev_ids) > 1) else [dev_id]
            for tid in target_list:
                res = self.assign_device(
                    device_id=str(tid),
                    seat=seat_val,
                    shared_seats=shared_val,
                    include_siblings=bool(p.get("include_siblings", False)),
                    apply_immediately=bool(p.get("apply", False)),
                )
            return res
        if m == "devices.video_outputs":
            return self.update_video_outputs(
                surface_id=str(p["surface_id"]),
                output_id=str(p["output_id"]),
                allow_clone=bool(p.get("allow_clone", False)),
                cloned_outputs=p.get("cloned_outputs"),
                hardware_cursor=p.get("hardware_cursor"),
            )
        if m == "devices.indicate":
            draft = self.config.get_draft()
            snap = self.hardware.get_snapshot(config=draft, force_refresh=False)
            return self.orchestrator.indicate_device(
                draft,
                snap,
                device_id=str(p["device_id"]),
                device_type=str(p.get("device_type", "")),
                duration_s=float(p.get("duration_s", 3.5)),
            )
        if m == "devices.custom_icon":
            return self.config.save_custom_icon(
                str(p["target"]), str(p["filename"]), str(p["data_base64"])
            )
        if m == "devices.custom_icons":
            return self.config.list_custom_icons()
        if m == "displays.split":
            return self.configure_display_split(
                action=str(p.get("action", "upsert")),
                source_display=str(p.get("source_display", r"\\.\DISPLAY1")),
                layout=str(p.get("layout", "2x1")),
                enabled=bool(p.get("enabled", True)),
                show_borders=bool(p.get("show_borders", True)),
                seat_ids=p.get("seat_ids"),
                virtual_display=p.get("virtual_display"),
                vdisp_id=p.get("vdisp_id"),
            )
        if m == "displays.identify":
            draft = self.config.get_draft()
            snap = self.hardware.get_snapshot(config=draft, force_refresh=False)
            return self.orchestrator.identify_displays(
                draft,
                snap,
                device_id=p.get("device_id") or p.get("display_id"),
                duration_s=float(p.get("duration_s", 4.0)),
            )
        if m == "displays.reset_video":
            return trigger_video_subsystem_reset()
        if m == "input.simulate_activity":
            dev_id = str(p.get("device_id") or "")
            dev_type = str(p.get("device_type") or "keyboard")
            detail = str(p.get("detail") or "Simulated input activity")
            self._on_raw_activity(dev_id, dev_type, detail)
            return {"ok": True, "device_id": dev_id, "device_type": dev_type}
        if m == "input.switch":
            return self.orchestrator.trigger_input_switch(
                device_id=p.get("device_id"), show_osd=bool(p.get("show_osd", True))
            )
        if m == "service.enable":
            return self.set_service_enabled(bool(p.get("enabled", True)))
        if m in ("workplaces.start", "workplaces.start_one"):
            return self.start_workplaces(
                seat_id=p.get("id") or p.get("seat_id") or p.get("workplace_id"),
                show_overlays=bool(p.get("show_overlays", True)),
            )
        if m in ("workplaces.stop", "workplaces.stop_one"):
            return self.stop_workplaces(seat_id=p.get("id") or p.get("seat_id") or p.get("workplace_id"))
        if m == "workplaces.relogin":
            return self.orchestrator.relogin_workplace(
                int(p.get("id") or p.get("seat_id") or p.get("workplace_id") or 1)
            )
        if m == "workplaces.lock":
            sid = int(p.get("id") or p.get("seat_id") or p.get("workplace_id") or 1)
            locked = bool(p.get("locked", True))
            self.config.commit_immediate(lambda cfg: setattr(cfg.workplaces[sid - 1], "input_locked", locked))
            return self.orchestrator.set_seat_lock(sid, locked)
        if m == "workplaces.autologon":
            return self.set_workplace_autologon(
                seat_id=int(p.get("id") or p.get("seat_id") or 1),
                mode=str(p.get("mode", "prompt")),
                account_type=str(p.get("account_type", "local")),
                domain=str(p.get("domain", "")),
                username=str(p.get("username", "")),
                password=p.get("password"),
            )
        if m == "audio.set_default":
            return set_default_audio_endpoint(str(p.get("device_id") or p.get("endpoint_id") or ""))
        if m == "network.ip_alias":
            return manage_static_ip_alias(
                adapter_alias=str(p.get("adapter_alias") or p.get("adapter") or ""),
                ipv4=str(p.get("ipv4", "")),
                action=str(p.get("action", "add")),
                netmask=str(p.get("netmask") or p.get("subnet_mask") or "255.255.255.0"),
                dry_run=bool(p.get("dry_run", False)),
            )
        if m == "proxy.test":
            return self.test_proxy(
                str(p.get("type", "HTTP")),
                str(p.get("host", "")),
                int(p.get("port", 8080)),
            )
        if m == "profiles.list":
            return {"profiles": self.config.list_profiles()}
        if m == "profiles.save":
            return {"profile": self.config.save_profile(str(p["name"]), str(p.get("description", "")))}
        if m == "profiles.load":
            self.config.load_profile_to_draft(str(p["name"]))
            return self.get_config_state()
        if m == "profiles.delete":
            return {"deleted": self.config.delete_profile(str(p["name"]))}
        if m == "backup.export":
            out = self.config.export_backup(p.get("path"))
            return {"ok": True, "path": str(out), "filename": out.name, "size_bytes": out.stat().st_size}
        if m == "backup.import":
            return self.config.import_backup(str(p["path"]), apply_immediately=bool(p.get("apply", False)))
        if m == "system.restore_point":
            return create_system_restore_point(str(p.get("description") or "HydraDesk Control Checkpoint"))
        if m == "system.open_tool":
            return open_windows_system_tool(str(p.get("tool", "")))
        if m == "system.reboot":
            return request_system_reboot(confirm=bool(p.get("confirm", False)), dry_run=bool(p.get("dry_run", True)))
        if m == "drivers.status":
            drv = self.driver_bridge.get_full_status()
            drv["preflight"]["conflicting_software"] = [
                {
                    "name": c["name"],
                    "severity": c["severity"],
                    "reason": c["reason_ru"],
                    "reason_ru": c["reason_ru"],
                    "reason_en": c["reason_en"],
                }
                for c in scan_conflicting_software(
                    hvci_enabled=bool(drv.get("preflight", {}).get("hvci_enabled"))
                )
            ]
            return drv
        if m in ("license.get", "license.status"):
            return self.licensing.get_status()
        if m == "license.activate":
            action = str(p.get("action") or "").lower()
            tier = p.get("tier")
            gen_local = bool(p.get("generate_local", False))
            if action in ("activate_trial", "activate_extra_trial"):
                tier = "TRIAL14"
                gen_local = True
            elif action == "generate_demo":
                tier = tier or "PRO12"
                gen_local = True
            return self.licensing.activate(
                key=str(p.get("key", "")),
                tier=tier,
                client_name=str(p.get("client_name", "")),
                client_email=str(p.get("client_email", "")),
                generate_local=gen_local,
            )
        if m == "license.deactivate":
            return self.licensing.deactivate(
                key_ids=p.get("key_ids"),
                email=str(p.get("email", "")),
                reason=str(p.get("reason", "")),
            )
        if m == "license.clear":
            return self.licensing.clear_licenses()
        if m == "license.make_master":
            return self.licensing.make_master_license(
                package_id=str(p.get("package_id") or p.get("package_key") or ""),
                password=str(p.get("password", "")),
                seats=int(p.get("seats", 12)),
            )
        if m == "license.check_updates":
            return self.licensing.check_updates()
        if m == "diagnostics.report":
            return self.generate_diagnostics_report(p)
        if m == "filesystem.browse":
            return self.browse_filesystem(str(p.get("path", "")))
        if m == "logs.get":
            return {
                "logs": self.audit.query(
                    limit=int(p.get("limit", 100)),
                    min_level=p.get("level"),
                    category=p.get("category"),
                )
            }
        if m == "events.recent":
            return {"events": self.get_recent_events(limit=int(p.get("limit", 50)))}

        raise KeyError(f"Unknown RPC method: {method}")
