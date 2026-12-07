"""Real Win32 CreateFileW / DeviceIoControl kernel driver client + security preflight checker."""

from __future__ import annotations

import ctypes
from ctypes import byref, wintypes
import ipaddress
import os
from pathlib import Path
import struct
import winreg
from typing import Any

from engine.constants import is_process_elevated
from engine.drivers.ioctl_defs import (
    HYDRA_DEV_HID,
    HYDRA_DEV_KEYBOARD,
    HYDRA_DEV_MOUSE,
    HYDRA_HOTKEY_CONFIG,
    HYDRA_INPUT_EVENT_BATCH,
    HYDRA_INPUT_ROUTE_TABLE,
    HYDRA_INPUT_STATS,
    HYDRA_INPUT_WIN32_LINK,
    HYDRA_IOCTL_ABI_VERSION,
    HYDRA_IP_MODE_ALL_APPS,
    HYDRA_IP_MODE_ALL_EXCEPT_SELECTED,
    HYDRA_IP_MODE_SELECTED_ONLY,
    HYDRA_MAX_DEVICES,
    HYDRA_MAX_IP_APPS,
    HYDRA_MAX_SEATS,
    HYDRA_MOD_CTRL,
    HYDRA_NET_RULE_FLAG_ENABLED,
    HYDRA_NET_RULE_KIND_APP,
    HYDRA_NET_RULE_KIND_FOLDER,
    HYDRA_NET_RULES_TABLE,
    HYDRA_NET_SEAT_FLAG_BIND,
    HYDRA_NET_SEAT_FLAG_CONNECT,
    HYDRA_NET_SEAT_FLAG_ENABLED,
    HYDRA_NET_STATS,
    HYDRA_NET_WIN32_LINK,
    HYDRA_ROUTE_FLAG_ENABLED,
    HYDRA_ROUTE_FLAG_MATCH_HASH,
    HYDRA_SEAT_LOCK_REQ,
    HYDRA_SPLIT_1X2,
    HYDRA_SPLIT_2X1,
    HYDRA_SPLIT_2X2,
    HYDRA_VDISP_CREATE_REQ,
    HYDRA_VDISP_FLAG_ACTIVE,
    HYDRA_VDISP_FLAG_CUSTOM_EDID,
    HYDRA_VDISP_LIST_RESP,
    HYDRA_VDISP_REMOVE_REQ,
    HYDRA_VDISP_SPLIT_REQ,
    HYDRA_VDISP_WIN32_LINK,
    HYDRA_VERSION_INFO,
    IOCTL_HYDRA_INPUT_GET_STATS,
    IOCTL_HYDRA_INPUT_GET_VERSION,
    IOCTL_HYDRA_INPUT_LOCK_SEAT,
    IOCTL_HYDRA_INPUT_POLL_EVENTS,
    IOCTL_HYDRA_INPUT_SET_HOTKEY,
    IOCTL_HYDRA_INPUT_SET_ROUTES,
    IOCTL_HYDRA_NET_CLEAR_RULES,
    IOCTL_HYDRA_NET_GET_STATS,
    IOCTL_HYDRA_NET_GET_VERSION,
    IOCTL_HYDRA_NET_SET_RULES,
    IOCTL_HYDRA_VDISP_ADD_MONITOR,
    IOCTL_HYDRA_VDISP_GET_VERSION,
    IOCTL_HYDRA_VDISP_LIST,
    IOCTL_HYDRA_VDISP_REMOVE_MONITOR,
    IOCTL_HYDRA_VDISP_SET_SPLIT,
    hydra_hash_wide_string_fnv1a,
    build_vesa_edid_14,
    pack_utf16_array,
)
from engine.input.hotkeys import key_name_to_vk_and_scancode
from engine.models import HydraConfig, HardwareSnapshot

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

_kernel32 = ctypes.windll.kernel32
_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
_kernel32.CreateFileW.restype = wintypes.HANDLE

_kernel32.DeviceIoControl.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p,
]
_kernel32.DeviceIoControl.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL


class SYSTEM_CODEINTEGRITY_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.ULONG),
        ("CodeIntegrityOptions", wintypes.ULONG),
    ]


def query_system_preflight() -> dict[str, Any]:
    """Read-only Windows boot/security/WDK/driver preflight audit (zero mutations)."""
    elevated = is_process_elevated()

    # Code Integrity via ntdll!NtQuerySystemInformation(SystemCodeIntegrityInformation = 103)
    ci_options = 0
    try:
        ci = SYSTEM_CODEINTEGRITY_INFORMATION()
        ci.Length = ctypes.sizeof(ci)
        ret_len = wintypes.ULONG(0)
        status = ctypes.windll.ntdll.NtQuerySystemInformation(
            103, byref(ci), ctypes.sizeof(ci), byref(ret_len)
        )
        if status == 0:
            ci_options = int(ci.CodeIntegrityOptions)
    except Exception:
        pass

    kmcs_enabled = bool(ci_options & 0x00000001)
    test_signing = bool(ci_options & 0x00000002)
    umci_enabled = bool(ci_options & 0x00000004)
    debug_mode = bool(ci_options & 0x00000080)
    hvci_kmci = bool(ci_options & 0x00000400)

    # Firmware type (1=BIOS, 2=UEFI)
    firmware = "Unknown"
    try:
        fw_type = wintypes.ULONG(0)
        if _kernel32.GetFirmwareType(byref(fw_type)):
            firmware = {1: "BIOS", 2: "UEFI"}.get(int(fw_type.value), "Unknown")
    except Exception:
        pass

    # Secure Boot registry state
    secure_boot: bool | None = None
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\SecureBoot\State",
            0,
            winreg.KEY_READ,
        ) as key:
            val, _ = winreg.QueryValueEx(key, "UEFISecureBootEnabled")
            secure_boot = bool(val)
    except OSError:
        secure_boot = None

    # Fast Startup (HiberbootEnabled)
    fast_startup: bool | None = None
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Session Manager\Power",
            0,
            winreg.KEY_READ,
        ) as key:
            val, _ = winreg.QueryValueEx(key, "HiberbootEnabled")
            fast_startup = bool(val)
    except OSError:
        fast_startup = None

    # WDK presence check
    kits_root = Path(r"C:\Program Files (x86)\Windows Kits\10\Include")
    wdk_installed = False
    if kits_root.exists():
        for child in kits_root.iterdir():
            if (child / "km" / "ntddk.h").exists():
                wdk_installed = True
                break

    # Driver service registration check (read-only HKLM\SYSTEM\CurrentControlSet\Services)
    driver_services: dict[str, bool] = {}
    for svc in ("hydra_input_filter", "hydra_vdisplay", "hydra_net_wfp"):
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                rf"SYSTEM\CurrentControlSet\Services\{svc}",
                0,
                winreg.KEY_READ,
            ):
                driver_services[svc] = True
        except OSError:
            driver_services[svc] = False

    return {
        "elevated": elevated,
        "firmware": firmware,
        "secure_boot": secure_boot,
        "code_integrity_options": f"0x{ci_options:08X}",
        "kmcs_enabled": kmcs_enabled,
        "test_signing": test_signing,
        "umci_enabled": umci_enabled,
        "debug_mode": debug_mode,
        "hvci_enabled": hvci_kmci,
        "fast_startup": fast_startup,
        "wdk_installed": wdk_installed,
        "driver_services_registered": driver_services,
    }


class DriverBridge:
    """Real Win32 DeviceIoControl bridge to HydraInputFilter, HydraVDisplay, and HydraNetWfp."""

    def __init__(self) -> None:
        self._driver_links = {
            "hydra_input_filter": HYDRA_INPUT_WIN32_LINK,
            "hydra_vdisplay": HYDRA_VDISP_WIN32_LINK,
            "hydra_net_wfp": HYDRA_NET_WIN32_LINK,
        }

    def _ioctl(
        self,
        device_link: str,
        ioctl_code: int,
        in_struct: ctypes.Structure | None = None,
        out_cls: type[ctypes.Structure] | None = None,
    ) -> tuple[bool, Any, str]:
        handle = _kernel32.CreateFileW(
            device_link,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if handle == INVALID_HANDLE_VALUE or not handle:
            err = ctypes.GetLastError()
            return False, None, f"CreateFileW({device_link}) failed with Win32 error {err}"

        try:
            in_ptr = byref(in_struct) if in_struct is not None else None
            in_size = ctypes.sizeof(in_struct) if in_struct is not None else 0
            out_obj = out_cls() if out_cls is not None else None
            out_ptr = byref(out_obj) if out_obj is not None else None
            out_size = ctypes.sizeof(out_obj) if out_obj is not None else 0
            bytes_ret = wintypes.DWORD(0)

            ok = _kernel32.DeviceIoControl(
                handle,
                ioctl_code,
                in_ptr,
                in_size,
                out_ptr,
                out_size,
                byref(bytes_ret),
                None,
            )
            if not ok:
                err = ctypes.GetLastError()
                return False, None, f"DeviceIoControl(0x{ioctl_code:08X}) failed with Win32 error {err}"
            return True, out_obj, ""
        finally:
            _kernel32.CloseHandle(handle)

    def probe_driver(self, name: str) -> dict[str, Any]:
        link = self._driver_links[name]
        ver_ioctl = {
            "hydra_input_filter": IOCTL_HYDRA_INPUT_GET_VERSION,
            "hydra_vdisplay": IOCTL_HYDRA_VDISP_GET_VERSION,
            "hydra_net_wfp": IOCTL_HYDRA_NET_GET_VERSION,
        }[name]
        ok, ver, err = self._ioctl(link, ver_ioctl, None, HYDRA_VERSION_INFO)
        if not ok or ver is None:
            return {
                "name": name,
                "device_link": link,
                "loaded": False,
                "status": "not_installed",
                "abi_version": None,
                "driver_version": None,
                "capabilities": 0,
                "stats": None,
                "detail": err,
            }

        stats_dict: dict[str, Any] | None = None
        if name == "hydra_input_filter":
            sok, st, _ = self._ioctl(link, IOCTL_HYDRA_INPUT_GET_STATS, None, HYDRA_INPUT_STATS)
            if sok and st:
                stats_dict = {
                    "kbd_packets_total": int(st.kbd_packets_total),
                    "mou_packets_total": int(st.mou_packets_total),
                    "packets_redirected": int(st.packets_redirected),
                    "packets_dropped_locked": int(st.packets_dropped_locked),
                    "hotkey_switches": int(st.hotkey_switches),
                    "attached_keyboards": int(st.attached_keyboards),
                    "attached_mice": int(st.attached_mice),
                    "active_route_count": int(st.active_route_count),
                    "safe_mode_bypass": bool(st.safe_mode_bypass),
                }
        elif name == "hydra_vdisplay":
            sok, lst, _ = self._ioctl(link, IOCTL_HYDRA_VDISP_LIST, None, HYDRA_VDISP_LIST_RESP)
            if sok and lst:
                stats_dict = {
                    "active_monitors": int(lst.count),
                    "max_connectors": int(lst.max_connectors),
                }
        elif name == "hydra_net_wfp":
            sok, st, _ = self._ioctl(link, IOCTL_HYDRA_NET_GET_STATS, None, HYDRA_NET_STATS)
            if sok and st:
                stats_dict = {
                    "bind_redirected_total": int(st.bind_redirected_total),
                    "connect_redirected_total": int(st.connect_redirected_total),
                    "flows_evaluated_total": int(st.flows_evaluated_total),
                    "active_seat_rules": int(st.active_seat_rules),
                    "active_app_rules": int(st.active_app_rules),
                    "callouts_registered": bool(st.callouts_registered),
                }

        return {
            "name": name,
            "device_link": link,
            "loaded": True,
            "status": "loaded",
            "abi_version": f"0x{ver.abi_version:08X}",
            "driver_version": f"0x{ver.driver_version:08X}",
            "capabilities": int(ver.capabilities),
            "stats": stats_dict,
            "detail": "Connected via DeviceIoControl",
        }

    def get_full_status(self) -> dict[str, Any]:
        preflight = query_system_preflight()
        binaries = {
            "hydra_input_filter": "hydra_input_filter.sys",
            "hydra_vdisplay": "hydra_vdisplay.dll",
            "hydra_net_wfp": "hydra_net_wfp.sys",
        }
        drivers_map: dict[str, dict[str, Any]] = {}
        drivers_list: list[dict[str, Any]] = []
        reg_map = preflight.get("driver_services_registered", {})

        for name in ("hydra_input_filter", "hydra_vdisplay", "hydra_net_wfp"):
            info = self.probe_driver(name)
            installed = bool(reg_map.get(name)) or bool(info["loaded"])
            if not info["loaded"] and installed:
                info["status"] = "installed"
            info["binary"] = binaries[name]
            info["state"] = info["status"]
            info["installed"] = installed
            info["connected"] = bool(info["loaded"])
            info["service_status"] = "running" if info["loaded"] else ("stopped" if installed else "not_installed")
            drivers_map[name] = info
            drivers_list.append(info)

        any_loaded = any(d["loaded"] for d in drivers_list)
        input_loaded = drivers_map["hydra_input_filter"]["loaded"]

        enriched_preflight = {
            **preflight,
            "is_admin": preflight["elevated"],
            "hvci": preflight["hvci_enabled"],
            "fast_boot": preflight["fast_startup"],
        }
        return {
            "runtime_mode": "kernel" if input_loaded else "usermode",
            "kernel_available": any_loaded,
            "abi_version": f"0x{HYDRA_IOCTL_ABI_VERSION:08X}",
            "is_admin": preflight["elevated"],
            "test_signing": preflight["test_signing"],
            "secure_boot": preflight["secure_boot"],
            "hvci": preflight["hvci_enabled"],
            "drivers": drivers_list,
            "drivers_by_name": drivers_map,
            "preflight": enriched_preflight,
        }

    # --- High-level IOCTL Push Methods (safe no-op returning status if driver unloaded) ---

    def push_input_routes(
        self, config: HydraConfig, snapshot: HardwareSnapshot
    ) -> dict[str, Any]:
        table = HYDRA_INPUT_ROUTE_TABLE()
        table.abi_version = HYDRA_IOCTL_ABI_VERSION
        active_mask = 0
        for wp in config.workplaces[: config.general.seat_count]:
            if wp.enabled:
                active_mask |= 1 << (wp.id - 1)
        table.active_seat_mask = active_mask

        idx = 0
        for dev in [*snapshot.keyboards, *snapshot.mice, *snapshot.hid_devices]:
            if idx >= HYDRA_MAX_DEVICES:
                break
            if dev.assigned_seat <= 0:
                continue
            entry = table.entries[idx]
            entry.device_hash = hydra_hash_wide_string_fnv1a(dev.pnp_instance_id or dev.id)
            entry.device_type = (
                HYDRA_DEV_KEYBOARD
                if dev.device_class == "keyboard"
                else (HYDRA_DEV_MOUSE if dev.device_class == "mouse" else HYDRA_DEV_HID)
            )
            entry.seat_id = dev.assigned_seat
            entry.target_session_id = dev.assigned_seat
            entry.flags = HYDRA_ROUTE_FLAG_ENABLED | HYDRA_ROUTE_FLAG_MATCH_HASH
            entry.instance_id = pack_utf16_array(dev.pnp_instance_id or dev.id)
            idx += 1
        table.entry_count = idx

        ok, _, err = self._ioctl(HYDRA_INPUT_WIN32_LINK, IOCTL_HYDRA_INPUT_SET_ROUTES, table, None)
        return {"ok": ok, "route_count": idx, "error": err}

    def push_seat_lock(self, seat_id: int, locked: bool) -> dict[str, Any]:
        req = HYDRA_SEAT_LOCK_REQ(seat_id=seat_id, locked=1 if locked else 0)
        ok, _, err = self._ioctl(HYDRA_INPUT_WIN32_LINK, IOCTL_HYDRA_INPUT_LOCK_SEAT, req, None)
        return {"ok": ok, "seat_id": seat_id, "locked": locked, "error": err}

    def push_hotkey_config(self, config: HydraConfig) -> dict[str, Any]:
        vk, sc = key_name_to_vk_and_scancode(config.hotkeys.switch_input_key)
        req = HYDRA_HOTKEY_CONFIG(
            enabled=1 if config.hotkeys.switch_input_enabled else 0,
            modifiers=HYDRA_MOD_CTRL,
            scan_code=sc,
            vkey=vk,
        )
        ok, _, err = self._ioctl(HYDRA_INPUT_WIN32_LINK, IOCTL_HYDRA_INPUT_SET_HOTKEY, req, None)
        return {"ok": ok, "vkey": vk, "scan_code": sc, "error": err}

    def poll_kernel_input_events(self) -> list[dict[str, Any]]:
        ok, batch, _ = self._ioctl(
            HYDRA_INPUT_WIN32_LINK, IOCTL_HYDRA_INPUT_POLL_EVENTS, None, HYDRA_INPUT_EVENT_BATCH
        )
        if not ok or batch is None:
            return []
        events: list[dict[str, Any]] = []
        for i in range(min(int(batch.event_count), 256)):
            ev = batch.events[i]
            events.append(
                {
                    "timestamp_qpc": int(ev.timestamp_qpc),
                    "device_hash": int(ev.device_hash),
                    "device_type": int(ev.device_type),
                    "seat_id": int(ev.seat_id),
                    "code": int(ev.code),
                    "flags": int(ev.flags),
                }
            )
        return events

    def add_virtual_monitor(
        self,
        connector_index: int,
        seat_id: int,
        width: int,
        height: int,
        refresh_hz: int = 60,
        name: str = "HydraDesk Virtual",
    ) -> dict[str, Any]:
        edid_bytes = build_vesa_edid_14(
            width=width,
            height=height,
            refresh_hz=refresh_hz,
            monitor_name=name,
            serial_num=connector_index + 1,
        )
        req = HYDRA_VDISP_CREATE_REQ(
            connector_index=connector_index,
            seat_id=seat_id,
            width=width,
            height=height,
            refresh_hz=refresh_hz,
            flags=HYDRA_VDISP_FLAG_ACTIVE | HYDRA_VDISP_FLAG_CUSTOM_EDID,
            parent_x=0,
            parent_y=0,
        )
        for i, b in enumerate(edid_bytes):
            req.edid[i] = b
        ok, _, err = self._ioctl(HYDRA_VDISP_WIN32_LINK, IOCTL_HYDRA_VDISP_ADD_MONITOR, req, None)
        return {"ok": ok, "connector_index": connector_index, "error": err}

    def remove_virtual_monitor(self, connector_index: int) -> dict[str, Any]:
        req = HYDRA_VDISP_REMOVE_REQ(connector_index=connector_index, flags=0)
        ok, _, err = self._ioctl(HYDRA_VDISP_WIN32_LINK, IOCTL_HYDRA_VDISP_REMOVE_MONITOR, req, None)
        return {"ok": ok, "connector_index": connector_index, "error": err}

    def set_virtual_split(
        self,
        layout: str,
        total_width: int,
        total_height: int,
        refresh_hz: int,
        seat_ids: list[int],
    ) -> dict[str, Any]:
        layout_code = {"2x1": HYDRA_SPLIT_2X1, "1x2": HYDRA_SPLIT_1X2, "2x2": HYDRA_SPLIT_2X2}.get(
            layout, HYDRA_SPLIT_2X1
        )
        req = HYDRA_VDISP_SPLIT_REQ(
            layout=layout_code,
            total_width=total_width,
            total_height=total_height,
            refresh_hz=refresh_hz,
            base_connector=0,
            flags=HYDRA_VDISP_FLAG_ACTIVE,
        )
        for i in range(min(4, len(seat_ids))):
            req.seat_ids[i] = seat_ids[i]
        ok, _, err = self._ioctl(HYDRA_VDISP_WIN32_LINK, IOCTL_HYDRA_VDISP_SET_SPLIT, req, None)
        return {"ok": ok, "layout": layout, "error": err}

    def push_network_rules(self, config: HydraConfig) -> dict[str, Any]:
        table = HYDRA_NET_RULES_TABLE()
        table.abi_version = HYDRA_IOCTL_ABI_VERSION

        mode_map = {
            "all_apps": HYDRA_IP_MODE_ALL_APPS,
            "selected_only": HYDRA_IP_MODE_SELECTED_ONLY,
            "all_except_selected": HYDRA_IP_MODE_ALL_EXCEPT_SELECTED,
        }

        s_idx = 0
        for wp in config.workplaces[: config.general.seat_count]:
            if s_idx >= HYDRA_MAX_SEATS:
                break
            ip_str = (wp.network.ipv4 or "").strip()
            if not ip_str:
                continue
            try:
                ip_int = struct.unpack("!I", ipaddress.IPv4Address(ip_str).packed)[0]
            except ValueError:
                continue
            sr = table.seat_rules[s_idx]
            sr.seat_id = wp.id
            sr.session_id = wp.id
            sr.ipv4_host_order = ip_int
            sr.binding_mode = mode_map.get(wp.network.binding_mode, HYDRA_IP_MODE_ALL_APPS)
            sr.flags = HYDRA_NET_SEAT_FLAG_ENABLED | HYDRA_NET_SEAT_FLAG_BIND | HYDRA_NET_SEAT_FLAG_CONNECT
            s_idx += 1
        table.seat_rule_count = s_idx

        a_idx = 0
        for rule in config.ip_binding.shared_rules:
            if a_idx >= HYDRA_MAX_IP_APPS:
                break
            ar = table.app_rules[a_idx]
            ar.kind = HYDRA_NET_RULE_KIND_FOLDER if rule.kind == "folder" else HYDRA_NET_RULE_KIND_APP
            ar.flags = HYDRA_NET_RULE_FLAG_ENABLED if rule.enabled else 0
            ar.path = pack_utf16_array(rule.path)
            a_idx += 1
        table.app_rule_count = a_idx

        if s_idx == 0:
            ok, _, err = self._ioctl(HYDRA_NET_WIN32_LINK, IOCTL_HYDRA_NET_CLEAR_RULES, None, None)
            return {"ok": ok, "seat_rules": 0, "app_rules": a_idx, "error": err}

        ok, _, err = self._ioctl(HYDRA_NET_WIN32_LINK, IOCTL_HYDRA_NET_SET_RULES, table, None)
        return {"ok": ok, "seat_rules": s_idx, "app_rules": a_idx, "error": err}
