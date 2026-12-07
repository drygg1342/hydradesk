"""Live Windows Display, GPU, CCD, and EDID discovery using Win32 APIs."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import re
from typing import Any

import win32api
import win32con

from engine.models import (
    HardwareDevice,
    MonitorSplitConfig,
    VideoAdapterInfo,
    VirtualDisplayConfig,
)

# Display device state flags
DISPLAY_DEVICE_ATTACHED_TO_DESKTOP = 0x00000001
DISPLAY_DEVICE_PRIMARY_DEVICE = 0x00000004
DISPLAY_DEVICE_MIRRORING_DRIVER = 0x00000008
DISPLAY_DEVICE_ACTIVE = 0x00000001

# CCD QueryDisplayConfig constants
QDC_ALL_PATHS = 0x00000001
QDC_ONLY_ACTIVE_PATHS = 0x00000002
DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME = 1
DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME = 2
DISPLAYCONFIG_DEVICE_INFO_GET_ADAPTER_NAME = 4

OUTPUT_TECH_MAP: dict[int, str] = {
    -1: "OTHER",
    0: "VGA",
    1: "SVIDEO",
    2: "COMPOSITE",
    3: "COMPONENT",
    4: "DVI",
    5: "HDMI",
    6: "LVDS",
    8: "D_JPN",
    9: "SDI",
    10: "DP",
    11: "eDP",
    12: "UDI",
    13: "UDI_INT",
    14: "SDTV",
    15: "MIRACAST",
    16: "INDIRECT_WIRED",
    17: "VIRTUAL",
    0x80000000: "INTERNAL",
}


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class DISPLAYCONFIG_RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", wintypes.UINT), ("Denominator", wintypes.UINT)]


class DISPLAYCONFIG_PATH_SOURCE_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID),
        ("id", wintypes.UINT),
        ("modeInfoIdx", wintypes.UINT),
        ("statusFlags", wintypes.UINT),
    ]


class DISPLAYCONFIG_PATH_TARGET_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID),
        ("id", wintypes.UINT),
        ("modeInfoIdx", wintypes.UINT),
        ("outputTechnology", wintypes.UINT),
        ("rotation", wintypes.UINT),
        ("scaling", wintypes.UINT),
        ("refreshRate", DISPLAYCONFIG_RATIONAL),
        ("scanLineOrdering", wintypes.UINT),
        ("targetAvailable", wintypes.BOOL),
        ("statusFlags", wintypes.UINT),
    ]


class DISPLAYCONFIG_PATH_INFO(ctypes.Structure):
    _fields_ = [
        ("sourceInfo", DISPLAYCONFIG_PATH_SOURCE_INFO),
        ("targetInfo", DISPLAYCONFIG_PATH_TARGET_INFO),
        ("flags", wintypes.UINT),
    ]


class DISPLAYCONFIG_MODE_INFO(ctypes.Structure):
    _fields_ = [
        ("infoType", wintypes.UINT),
        ("id", wintypes.UINT),
        ("adapterId", LUID),
        ("data", ctypes.c_byte * 48),
    ]


class DISPLAYCONFIG_DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.UINT),
        ("size", wintypes.UINT),
        ("adapterId", LUID),
        ("id", wintypes.UINT),
    ]


class DISPLAYCONFIG_SOURCE_DEVICE_NAME(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("viewGdiDeviceName", wintypes.WCHAR * 32),
    ]


class DISPLAYCONFIG_TARGET_DEVICE_NAME(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("flags", wintypes.UINT),
        ("outputTechnology", wintypes.UINT),
        ("edidManufactureId", wintypes.WORD),
        ("edidProductCodeId", wintypes.WORD),
        ("connectorInstance", wintypes.UINT),
        ("monitorFriendlyDeviceName", wintypes.WCHAR * 64),
        ("monitorDevicePath", wintypes.WCHAR * 128),
    ]


def _query_ccd_active_targets() -> dict[str, dict[str, Any]]:
    """Query Windows CCD (QueryDisplayConfig) for active GDI output -> connector/target info."""
    result: dict[str, dict[str, Any]] = {}
    try:
        user32 = ctypes.windll.user32
        num_paths = wintypes.UINT(0)
        num_modes = wintypes.UINT(0)
        rc = user32.GetDisplayConfigBufferSizes(
            QDC_ONLY_ACTIVE_PATHS, ctypes.byref(num_paths), ctypes.byref(num_modes)
        )
        if rc != 0 or num_paths.value == 0:
            return result

        paths = (DISPLAYCONFIG_PATH_INFO * num_paths.value)()
        modes = (DISPLAYCONFIG_MODE_INFO * max(num_modes.value, 1))()
        rc = user32.QueryDisplayConfig(
            QDC_ONLY_ACTIVE_PATHS,
            ctypes.byref(num_paths),
            paths,
            ctypes.byref(num_modes),
            modes,
            None,
        )
        if rc != 0:
            return result

        for i in range(num_paths.value):
            p = paths[i]
            src_name = DISPLAYCONFIG_SOURCE_DEVICE_NAME()
            src_name.header.type = DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME
            src_name.header.size = ctypes.sizeof(src_name)
            src_name.header.adapterId = p.sourceInfo.adapterId
            src_name.header.id = p.sourceInfo.id
            if user32.DisplayConfigGetDeviceInfo(ctypes.byref(src_name)) != 0:
                continue
            gdi_name = src_name.viewGdiDeviceName.strip()
            if not gdi_name:
                continue

            tgt_name = DISPLAYCONFIG_TARGET_DEVICE_NAME()
            tgt_name.header.type = DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME
            tgt_name.header.size = ctypes.sizeof(tgt_name)
            tgt_name.header.adapterId = p.targetInfo.adapterId
            tgt_name.header.id = p.targetInfo.id
            friendly = ""
            dev_path = ""
            tech_code = p.targetInfo.outputTechnology
            connector_instance = 0
            if user32.DisplayConfigGetDeviceInfo(ctypes.byref(tgt_name)) == 0:
                friendly = tgt_name.monitorFriendlyDeviceName.strip()
                dev_path = tgt_name.monitorDevicePath.strip()
                tech_code = tgt_name.outputTechnology
                connector_instance = int(tgt_name.connectorInstance)

            connector_type = OUTPUT_TECH_MAP.get(tech_code, "DISPLAY")
            if connector_instance > 0 and connector_type in ("HDMI", "DP", "DVI", "VGA"):
                connector_label = f"{connector_type}-{connector_instance}"
            else:
                connector_label = connector_type

            result[gdi_name.upper()] = {
                "friendly_name": friendly,
                "device_path": dev_path,
                "connector_type": connector_label,
                "raw_connector_type": connector_type,
                "target_id": int(p.targetInfo.id),
                "source_id": int(p.sourceInfo.id),
            }
    except Exception:
        pass
    return result


def _decode_wmi_uint16_chars(arr: Any) -> str:
    if not arr:
        return ""
    chars: list[str] = []
    for code in arr:
        val = int(code)
        if val == 0:
            break
        if 32 <= val <= 126:
            chars.append(chr(val))
    return "".join(chars).strip()


def _query_wmi_edid() -> dict[str, dict[str, str]]:
    """Query WMI root\\wmi WmiMonitorID for real monitor EDID manufacturer, model, serial."""
    edid_map: dict[str, dict[str, str]] = {}
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            wmi = win32com.client.GetObject(r"winmgmts:\\.\root\wmi")
            monitors = wmi.ExecQuery("SELECT * FROM WmiMonitorID")
            for mon in monitors:
                instance = str(getattr(mon, "InstanceName", "") or "")
                norm_instance = instance.upper()
                if norm_instance.endswith("_0"):
                    norm_instance = norm_instance[:-2]
                mfg = _decode_wmi_uint16_chars(getattr(mon, "ManufacturerName", None))
                model = _decode_wmi_uint16_chars(getattr(mon, "UserFriendlyName", None))
                serial = _decode_wmi_uint16_chars(getattr(mon, "SerialNumberID", None))
                active = bool(getattr(mon, "Active", True))
                entry = {
                    "instance": norm_instance,
                    "manufacturer": mfg,
                    "model": model,
                    "serial": serial,
                    "active": str(active),
                }
                edid_map[norm_instance] = entry
                # Also index by monitor PnP code e.g. SAM0523
                m = re.search(r"DISPLAY\\([^\\]+)", norm_instance)
                if m:
                    edid_map[m.group(1)] = entry
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass
    return edid_map


def _extract_monitor_key(device_id: str) -> str:
    """Extract normalized DISPLAY\\<CODE>\\<INSTANCE> key from monitor DeviceID."""
    upper = device_id.upper()
    if upper.startswith("MONITOR\\"):
        return "DISPLAY\\" + upper[len("MONITOR\\") :]
    return upper


def enumerate_displays(
    monitor_splits: list[MonitorSplitConfig] | None = None,
    virtual_displays: list[VirtualDisplayConfig] | None = None,
) -> tuple[list[HardwareDevice], list[HardwareDevice], list[VideoAdapterInfo]]:
    """Enumerate real GPUs, active physical monitors, unconnected outputs, virtual & split zones."""
    ccd_map = _query_ccd_active_targets()
    edid_map = _query_wmi_edid()

    active_displays: list[HardwareDevice] = []
    unconnected_displays: list[HardwareDevice] = []
    adapters_by_key: dict[str, VideoAdapterInfo] = {}
    adapter_surface_counter: dict[int, int] = {}

    dev_idx = 0
    while True:
        try:
            disp_dev = win32api.EnumDisplayDevices(None, dev_idx, 0)
        except Exception:
            break
        dev_idx += 1

        gdi_name = disp_dev.DeviceName  # e.g. \\.\DISPLAY1
        gpu_name = (disp_dev.DeviceString or "Video Adapter").strip()
        gpu_pnp_id = (disp_dev.DeviceID or "").strip()
        state_flags = int(disp_dev.StateFlags)

        if state_flags & DISPLAY_DEVICE_MIRRORING_DRIVER:
            continue

        adapter_key = f"{gpu_pnp_id.upper() or gpu_name.upper()}"
        if adapter_key not in adapters_by_key:
            adapter_num = len(adapters_by_key) + 1
            adapters_by_key[adapter_key] = VideoAdapterInfo(
                adapter_index=adapter_num,
                name=gpu_name,
                device_name=gdi_name,
                pnp_id=gpu_pnp_id,
                outputs=[],
                active_monitors=0,
            )
        adapter_info = adapters_by_key[adapter_key]
        adapter_info.outputs.append(gdi_name)
        adapter_num = adapter_info.adapter_index

        attached = bool(state_flags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP)
        is_primary = bool(state_flags & DISPLAY_DEVICE_PRIMARY_DEVICE)

        width = 0
        height = 0
        refresh_hz = 0
        pos_x = 0
        pos_y = 0
        if attached:
            try:
                mode = win32api.EnumDisplaySettingsEx(
                    gdi_name, win32con.ENUM_CURRENT_SETTINGS, 0
                )
                width = int(mode.PelsWidth)
                height = int(mode.PelsHeight)
                refresh_hz = int(mode.DisplayFrequency)
                pos_x = int(mode.Position_x)
                pos_y = int(mode.Position_y)
            except Exception:
                pass

        # Enumerate attached monitors on this display output
        monitors_found = 0
        mon_idx = 0
        while True:
            try:
                mon_dev = win32api.EnumDisplayDevices(gdi_name, mon_idx, 0)
            except Exception:
                break
            mon_idx += 1
            mon_flags = int(mon_dev.StateFlags)
            if not (mon_flags & DISPLAY_DEVICE_ACTIVE) and not attached:
                continue

            monitors_found += 1
            surface_idx = adapter_surface_counter.get(adapter_num, 0) + 1
            adapter_surface_counter[adapter_num] = surface_idx
            surface_code = f"{adapter_num}.{surface_idx}"

            mon_pnp = (mon_dev.DeviceID or "").strip()
            mon_string = (mon_dev.DeviceString or "Generic PnP Monitor").strip()

            # Enrich with CCD and WMI EDID
            ccd = ccd_map.get(gdi_name.upper(), {})
            edid_entry: dict[str, str] = {}
            norm_key = _extract_monitor_key(mon_pnp)
            for k, v in edid_map.items():
                if k and (k in norm_key or norm_key.startswith(k)):
                    edid_entry = v
                    break

            edid_mfg = edid_entry.get("manufacturer", "")
            edid_model = edid_entry.get("model", "") or ccd.get("friendly_name", "")
            edid_serial = edid_entry.get("serial", "")
            connector_type = ccd.get("connector_type", "DISPLAY")

            display_model = edid_model or mon_string
            friendly = (
                f"{display_model} ({surface_code})"
                if display_model
                else f"Monitor {surface_code}"
            )
            canonical_id = mon_pnp if mon_pnp else f"DISPLAY\\{gdi_name.replace('\\\\.\\', '')}\\MON{mon_idx}"

            device = HardwareDevice(
                id=canonical_id,
                device_class="display",
                name=display_model,
                friendly_name=friendly,
                shareable=False,
                connected=True,
                is_default=is_primary,
                can_indicate=True,
                surface_code=surface_code,
                adapter_index=adapter_num,
                surface_index=surface_idx,
                adapter_name=gpu_name,
                gpu_name=gpu_name,
                gpu_pnp_id=gpu_pnp_id,
                output_name=gdi_name,
                connector_type=connector_type,
                edid_manufacturer=edid_mfg,
                edid_model=edid_model or display_model,
                edid_serial=edid_serial,
                width=width,
                height=height,
                refresh_hz=refresh_hz,
                bounds={"x": pos_x, "y": pos_y, "width": width, "height": height},
                is_primary=is_primary,
                is_virtual=False,
                is_split_zone=False,
                hardware_cursor=True,
                pnp_instance_id=mon_pnp,
                extra={
                    "monitor_device_name": mon_dev.DeviceName,
                    "ccd_target_id": ccd.get("target_id", 0),
                    "ccd_device_path": ccd.get("device_path", ""),
                },
            )
            active_displays.append(device)
            adapter_info.active_monitors += 1

        if monitors_found == 0:
            surface_idx = adapter_surface_counter.get(adapter_num, 0) + 1
            adapter_surface_counter[adapter_num] = surface_idx
            surface_code = f"{adapter_num}.{surface_idx}"
            short_out = gdi_name.replace("\\\\.\\", "")
            unconnected_displays.append(
                HardwareDevice(
                    id=f"OUTPUT\\{short_out}",
                    device_class="display",
                    name=f"{short_out} ({gpu_name})",
                    friendly_name=f"{short_out} — Нет монитора ({surface_code})",
                    shareable=False,
                    connected=False,
                    is_default=False,
                    can_indicate=False,
                    surface_code=surface_code,
                    adapter_index=adapter_num,
                    surface_index=surface_idx,
                    adapter_name=gpu_name,
                    gpu_name=gpu_name,
                    gpu_pnp_id=gpu_pnp_id,
                    output_name=gdi_name,
                    connector_type="UNCONNECTED",
                    width=0,
                    height=0,
                    refresh_hz=0,
                    bounds={"x": 0, "y": 0, "width": 0, "height": 0},
                    is_primary=False,
                    is_virtual=False,
                    is_split_zone=False,
                    pnp_instance_id=f"{gpu_pnp_id}\\{short_out}",
                )
            )

    # Append active Split-Monitor virtual zones if enabled in config
    if monitor_splits:
        for split in monitor_splits:
            if not split.enabled:
                continue
            parent_disp = next(
                (d for d in active_displays if d.output_name.upper() == split.source_display.upper()),
                None,
            )
            adapter_num = parent_disp.adapter_index if parent_disp else 1
            gpu_name = parent_disp.gpu_name if parent_disp else "Split Display"
            for z_idx, zone in enumerate(split.zones, start=1):
                surface_idx = adapter_surface_counter.get(adapter_num, 0) + 1
                adapter_surface_counter[adapter_num] = surface_idx
                surface_code = f"{adapter_num}.{surface_idx}"
                active_displays.append(
                    HardwareDevice(
                        id=f"SPLIT\\{split.id}\\{zone.zone_id}",
                        device_class="display",
                        name=f"Split Zone {z_idx} ({split.layout})",
                        friendly_name=f"Split {split.layout} #{z_idx} ({zone.width}x{zone.height})",
                        shareable=False,
                        connected=True,
                        can_indicate=True,
                        surface_code=surface_code,
                        adapter_index=adapter_num,
                        surface_index=surface_idx,
                        adapter_name=gpu_name,
                        gpu_name=gpu_name,
                        output_name=split.source_display,
                        connector_type=f"SPLIT-{split.layout}",
                        width=zone.width,
                        height=zone.height,
                        refresh_hz=parent_disp.refresh_hz if parent_disp else 60,
                        bounds={
                            "x": zone.x,
                            "y": zone.y,
                            "width": zone.width,
                            "height": zone.height,
                        },
                        is_virtual=True,
                        is_split_zone=True,
                        assigned_seat=zone.seat_id,
                        extra={"split_id": split.id, "zone_id": zone.zone_id},
                    )
                )

    # Append configured IddCx virtual displays
    if virtual_displays:
        virt_adapter_idx = len(adapters_by_key) + 1
        v_counter = 0
        for vd in virtual_displays:
            if not vd.enabled:
                continue
            v_counter += 1
            surface_code = f"{virt_adapter_idx}.{v_counter}"
            active_displays.append(
                HardwareDevice(
                    id=f"VDISP\\{vd.id}",
                    device_class="display",
                    name=vd.name or f"HydraDesk Virtual #{v_counter}",
                    friendly_name=f"{vd.name} ({vd.width}x{vd.height}@{vd.refresh_hz}Hz)",
                    shareable=False,
                    connected=True,
                    can_indicate=True,
                    surface_code=surface_code,
                    adapter_index=virt_adapter_idx,
                    surface_index=v_counter,
                    adapter_name="HydraDesk IddCx Virtual Adapter",
                    gpu_name="HydraDesk IddCx Virtual Adapter",
                    output_name=f"\\\\.\\VDISP{vd.connector_index + 1}",
                    connector_type="VIRTUAL",
                    width=vd.width,
                    height=vd.height,
                    refresh_hz=vd.refresh_hz,
                    bounds={"x": 0, "y": 0, "width": vd.width, "height": vd.height},
                    is_virtual=True,
                    is_split_zone=False,
                    assigned_seat=vd.assigned_seat,
                    extra={"connector_index": vd.connector_index, "vdisp_id": vd.id},
                )
            )

    return active_displays, unconnected_displays, list(adapters_by_key.values())
