"""Unified live hardware discovery aggregator, GPU conflict auto-resolver, and PnP diff tracker."""

from __future__ import annotations

import socket
import threading
from typing import Any

from engine.hardware.audio import enumerate_audio_endpoints
from engine.hardware.displays import enumerate_displays
from engine.hardware.input_devices import (
    enumerate_cameras_and_smartcards,
    enumerate_input_devices,
)
from engine.hardware.network import enumerate_network_adapters
from engine.hardware.usb_topology import enumerate_usb_topology, resolve_usb_hub_cascade
from engine.hardware.users_sessions import (
    compute_hardware_fingerprint,
    enumerate_local_users,
    enumerate_wts_sessions,
    get_cpu_topology,
    get_os_version_string,
)
from engine.models import (
    HydraConfig,
    ConflictNotice,
    HardwareDevice,
    HardwareSnapshot,
    utc_now_iso,
)


def validate_and_resolve_gpu_conflicts(
    displays: list[HardwareDevice],
    exclusive_assignments: dict[str, int],
    target_device_id: str | None = None,
    target_seat: int | None = None,
    auto_resolve: bool = True,
) -> tuple[dict[str, int], list[ConflictNotice]]:
    """Enforce exact HydraDesk GPU multi-monitor exclusivity invariant (SPEC.md §4.6.2).

    Invariant:
    A workplace that owns >= 2 monitors CANNOT share any of its GPUs (`adapter_index`)
    with any other workplace. Conversely, a single GPU can be shared across multiple
    workplaces ONLY if every workplace sharing that GPU owns at most 1 monitor on it.
    (Split-monitor virtual zones on the same physical monitor are exempted.)
    """
    updated = dict(exclusive_assignments)
    notices: list[ConflictNotice] = []

    if target_device_id is not None and target_seat is not None:
        if target_seat <= 0:
            updated.pop(target_device_id, None)
        else:
            updated[target_device_id] = target_seat

    # Group physical connected displays by adapter_index
    phys_displays = [
        d for d in displays if d.device_class == "display" and not d.is_split_zone and not d.is_virtual
    ]
    by_gpu: dict[int, list[HardwareDevice]] = {}
    for d in phys_displays:
        by_gpu.setdefault(d.adapter_index, []).append(d)

    for adapter_idx, gpu_displays in by_gpu.items():
        # Map seat -> list of displays assigned on this GPU
        seat_to_displays: dict[int, list[HardwareDevice]] = {}
        for d in gpu_displays:
            seat = updated.get(d.id, 0)
            if seat > 0:
                seat_to_displays.setdefault(seat, []).append(d)

        if len(seat_to_displays) <= 1:
            # Single seat owns this GPU — multi-monitor is allowed!
            continue

        # GPU is shared across >= 2 seats -> every seat may hold AT MOST 1 display on this GPU!
        for seat, disp_list in list(seat_to_displays.items()):
            if len(disp_list) <= 1:
                continue
            # Choose which display to KEEP on `seat`: prefer newly dropped target_device_id if in disp_list
            keep_disp = disp_list[0]
            if target_device_id and any(d.id == target_device_id for d in disp_list):
                keep_disp = next(d for d in disp_list if d.id == target_device_id)

            for d in disp_list:
                if d.id == keep_disp.id:
                    continue
                if auto_resolve:
                    updated.pop(d.id, None)
                notices.append(
                    ConflictNotice(
                        displaced_device_id=d.id,
                        displaced_device_name=d.friendly_name or d.name,
                        from_seat=seat,
                        gpu_name=d.gpu_name or f"GPU {adapter_idx}",
                        reason_ru=(
                            f"Дисплей «{d.friendly_name}» перемещён в «Система»: рабочее место с 2+ мониторами "
                            f"не может делить видеокарту «{d.gpu_name}» с другими рабочими местами."
                        ),
                        reason_en=(
                            f"Display '{d.friendly_name}' was moved back to System: a workplace with 2+ monitors "
                            f"cannot share GPU '{d.gpu_name}' with other workplaces."
                        ),
                    )
                )

    return updated, notices


def find_composite_or_paired_siblings(
    snapshot: HardwareSnapshot, device_id: str
) -> list[HardwareDevice]:
    """Return composite USB siblings or paired USB 3.0+2.0 enclosure companion hubs for drag confirmation."""
    target = next((d for d in snapshot.devices if d.id.upper() == device_id.upper()), None)
    if not target:
        return []

    siblings: list[HardwareDevice] = []
    if target.device_class == "usb_hub" and target.paired_hub_id:
        pair = next(
            (d for d in snapshot.devices if d.id.upper() == target.paired_hub_id.upper()),
            None,
        )
        if pair:
            siblings.append(pair)

    if target.composite_group_id:
        grp = target.composite_group_id.upper()
        for d in snapshot.devices:
            if d.id.upper() == target.id.upper():
                continue
            if d.composite_group_id and d.composite_group_id.upper() == grp:
                if d.id not in [s.id for s in siblings]:
                    siblings.append(d)

    return siblings


class HardwareDiscoveryService:
    """Thread-safe real Windows hardware discovery and assignment overlay service."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cached_snapshot: HardwareSnapshot | None = None
        self._hwid: str = compute_hardware_fingerprint()
        self._hostname: str = socket.gethostname()
        self._os_version: str = get_os_version_string()

    @property
    def hwid(self) -> str:
        return self._hwid

    def discover(
        self,
        config: HydraConfig | None = None,
        include_network_ps: bool = True,
    ) -> HardwareSnapshot:
        """Perform full real live Windows hardware enumeration and overlay current config assignments."""
        splits = config.monitor_splits if config else None
        vdisplays = config.virtual_displays if config else None

        usb_hubs, usb_tree, dev_to_hub = enumerate_usb_topology()
        displays, unconnected, adapters = enumerate_displays(
            monitor_splits=splits, virtual_displays=vdisplays
        )
        keyboards, mice, hid_devices = enumerate_input_devices(device_to_parent_hub=dev_to_hub)
        audio_render, audio_capture = enumerate_audio_endpoints(device_to_parent_hub=dev_to_hub)
        cameras, smartcards = enumerate_cameras_and_smartcards(device_to_parent_hub=dev_to_hub)
        net_adapters = enumerate_network_adapters(include_ps_origins=include_network_ps)
        local_users = enumerate_local_users()
        wts_sessions = enumerate_wts_sessions()
        cpu = get_cpu_topology()

        all_devices: list[HardwareDevice] = [
            *displays,
            *keyboards,
            *mice,
            *hid_devices,
            *audio_render,
            *audio_capture,
            *cameras,
            *smartcards,
            *usb_hubs,
        ]

        if config is not None:
            self._apply_config_overlay(all_devices, unconnected, config)

        snapshot = HardwareSnapshot(
            timestamp=utc_now_iso(),
            devices=all_devices,
            displays=displays,
            displays_without_monitors=unconnected,
            video_adapters=adapters,
            keyboards=keyboards,
            mice=mice,
            hid_devices=hid_devices,
            audio_render=audio_render,
            audio_capture=audio_capture,
            cameras=cameras,
            smartcards=smartcards,
            usb_hubs=usb_hubs,
            usb_tree=usb_tree,
            network_adapters=net_adapters,
            local_users=local_users,
            wts_sessions=wts_sessions,
            cpu=cpu,
            hwid=self._hwid,
            hostname=self._hostname,
            os_version=self._os_version,
        )

        with self._lock:
            self._cached_snapshot = snapshot
        return snapshot

    def get_snapshot(
        self,
        config: HydraConfig | None = None,
        force_refresh: bool = False,
    ) -> HardwareSnapshot:
        with self._lock:
            if self._cached_snapshot is not None and not force_refresh:
                snap = self._cached_snapshot.model_copy(deep=True)
                if config is not None:
                    self._apply_config_overlay(snap.devices, snap.displays_without_monitors, config)
                    self._sync_typed_lists(snap)
                return snap
        return self.discover(config=config)

    def diff_against_previous(
        self, new_snapshot: HardwareSnapshot
    ) -> tuple[list[HardwareDevice], list[HardwareDevice]]:
        """Compare a fresh snapshot against the previous cached one -> (added, removed)."""
        with self._lock:
            prev = self._cached_snapshot
        if prev is None:
            return [], []
        prev_map = {d.id.upper(): d for d in prev.devices}
        new_map = {d.id.upper(): d for d in new_snapshot.devices}
        added = [d for k, d in new_map.items() if k not in prev_map]
        removed = [d for k, d in prev_map.items() if k not in new_map]
        return added, removed

    def _apply_config_overlay(
        self,
        devices: list[HardwareDevice],
        unconnected: list[HardwareDevice],
        config: HydraConfig,
    ) -> None:
        excl = config.device_assignments.exclusive
        shared = config.device_assignments.shared
        custom_icons = config.device_assignments.custom_icons
        video_outputs = config.device_assignments.video_outputs
        seat_count = config.general.seat_count

        excl_ci = {k.upper(): v for k, v in excl.items()}
        shared_ci = {k.upper(): list(v) for k, v in shared.items()}

        # Default Seat 1 assignment for primary monitor if no displays assigned yet
        has_any_display_assigned = any(
            d.device_class == "display" and d.id.upper() in excl_ci for d in devices
        )

        for dev in [*devices, *unconnected]:
            key = dev.id.upper()
            dev.inherited_from_hub = ""
            dev.hub_locked = False
            dev.conflict = False
            dev.conflict_reason = ""

            if not dev.is_split_zone and not dev.is_virtual:
                dev.assigned_seat = excl_ci.get(key, 0)
                dev.shared_seats = shared_ci.get(key, [])
                if dev.device_class == "display" and dev.is_primary and not has_any_display_assigned:
                    dev.assigned_seat = 1

            # Video output / hardware cursor overlay
            if dev.device_class == "display":
                vo = video_outputs.get(dev.surface_code) or video_outputs.get(dev.id)
                if vo is not None:
                    dev.hardware_cursor = vo.hardware_cursor
                for wp in config.workplaces:
                    if dev.id in wp.hw_cursor_per_monitor:
                        dev.hardware_cursor = wp.hw_cursor_per_monitor[dev.id]
                    elif dev.surface_code in wp.hw_cursor_per_monitor:
                        dev.hardware_cursor = wp.hw_cursor_per_monitor[dev.surface_code]

            # Custom icon lookup (by exact device ID or device class)
            dev.custom_icon = (
                custom_icons.get(dev.id)
                or custom_icons.get(dev.device_class)
                or ""
            )

        # Apply USB hub cascading auto-assignment
        resolve_usb_hub_cascade(
            devices=devices,
            exclusive_assignments=excl,
            shared_assignments=shared,
            usb_hub_auto_assign=config.special_settings.usb_hub_auto_assign,
        )

        # Mark GPU conflicts if any exist in current staged config
        _, notices = validate_and_resolve_gpu_conflicts(
            displays=[d for d in devices if d.device_class == "display"],
            exclusive_assignments={
                d.id: d.assigned_seat
                for d in devices
                if d.device_class == "display" and d.assigned_seat > 0
            },
            auto_resolve=False,
        )
        notice_by_id = {n.displaced_device_id.upper(): n for n in notices}
        for dev in devices:
            n = notice_by_id.get(dev.id.upper())
            if n:
                dev.conflict = True
                dev.conflict_reason = n.reason_ru
            if dev.assigned_seat > seat_count:
                dev.extra["arrested"] = True
            else:
                dev.extra["arrested"] = False

    def _sync_typed_lists(self, snap: HardwareSnapshot) -> None:
        by_class: dict[str, list[HardwareDevice]] = {}
        for d in snap.devices:
            by_class.setdefault(d.device_class, []).append(d)
        snap.displays = by_class.get("display", [])
        snap.keyboards = by_class.get("keyboard", [])
        snap.mice = by_class.get("mouse", [])
        snap.hid_devices = by_class.get("hid", [])
        snap.audio_render = by_class.get("audio_render", [])
        snap.audio_capture = by_class.get("audio_capture", [])
        snap.cameras = by_class.get("camera", [])
        snap.smartcards = by_class.get("smartcard", [])
        snap.usb_hubs = by_class.get("usb_hub", [])
