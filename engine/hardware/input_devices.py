"""Real Windows Raw Input (Keyboards, Mice, HID), Webcams, and SmartCard enumeration."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import re
from typing import Any

from engine.hardware.usb_topology import (
    extract_vid_pid,
    get_ancestor_chain,
    list_present_devices_by_enumerator,
    read_pnp_registry_info,
)
from engine.models import HardwareDevice

RIM_TYPEMOUSE = 0
RIM_TYPEKEYBOARD = 1
RIM_TYPEHID = 2

RIDI_DEVICENAME = 0x20000007
RIDI_DEVICEINFO = 0x2000000B


class RAWINPUTDEVICELIST(ctypes.Structure):
    _fields_ = [
        ("hDevice", wintypes.HANDLE),
        ("dwType", wintypes.DWORD),
    ]


class RID_DEVICE_INFO_MOUSE(ctypes.Structure):
    _fields_ = [
        ("dwId", wintypes.DWORD),
        ("dwNumberOfButtons", wintypes.DWORD),
        ("dwSampleRate", wintypes.DWORD),
        ("fHasHorizontalWheel", wintypes.BOOL),
    ]


class RID_DEVICE_INFO_KEYBOARD(ctypes.Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSubType", wintypes.DWORD),
        ("dwKeyboardMode", wintypes.DWORD),
        ("dwNumberOfFunctionKeys", wintypes.DWORD),
        ("dwNumberOfIndicators", wintypes.DWORD),
        ("dwNumberOfKeysTotal", wintypes.DWORD),
    ]


class RID_DEVICE_INFO_HID(ctypes.Structure):
    _fields_ = [
        ("dwVendorId", wintypes.DWORD),
        ("dwProductId", wintypes.DWORD),
        ("dwVersionNumber", wintypes.DWORD),
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
    ]


class _RID_INFO_UNION(ctypes.Union):
    _fields_ = [
        ("mouse", RID_DEVICE_INFO_MOUSE),
        ("keyboard", RID_DEVICE_INFO_KEYBOARD),
        ("hid", RID_DEVICE_INFO_HID),
    ]


class RID_DEVICE_INFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("dwType", wintypes.DWORD),
        ("u", _RID_INFO_UNION),
    ]


_user32 = ctypes.windll.user32
_user32.GetRawInputDeviceList.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.UINT),
    wintypes.UINT,
]
_user32.GetRawInputDeviceList.restype = wintypes.UINT

_user32.GetRawInputDeviceInfoW.argtypes = [
    wintypes.HANDLE,
    wintypes.UINT,
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.UINT),
]
_user32.GetRawInputDeviceInfoW.restype = wintypes.UINT


def raw_path_to_pnp_instance_id(raw_path: str) -> str:
    """Convert \\\\?\\HID#VID_3151&PID_3020&MI_00#8&409ed8c&0&0000#{guid} to HID\\VID_3151..."""
    path = raw_path.strip()
    if path.startswith("\\\\?\\") or path.startswith("\\??\\"):
        path = path[4:]
    parts = path.split("#")
    if len(parts) >= 3:
        # Strip trailing interface GUID segment ({...})
        core = parts[:3]
        return "\\".join(core).upper()
    return path.replace("#", "\\").upper()


def _find_parent_hub_and_composite(
    pnp_id: str, device_to_parent_hub: dict[str, str]
) -> tuple[str, str]:
    parent_hub = device_to_parent_hub.get(pnp_id.upper(), "")
    composite_group = ""
    chain = get_ancestor_chain(pnp_id, max_depth=8)
    for anc in chain:
        anc_u = anc.upper()
        if not parent_hub and anc_u in device_to_parent_hub:
            parent_hub = device_to_parent_hub[anc_u]
        if not parent_hub and ("ROOT_HUB" in anc_u or "USBHUB" in read_pnp_registry_info(anc).get("service", "").upper()):
            parent_hub = anc
        if not composite_group and anc_u.startswith("USB\\VID_") and "&MI_" not in anc_u:
            composite_group = anc_u
    return parent_hub, composite_group


def enumerate_input_devices(
    device_to_parent_hub: dict[str, str] | None = None,
) -> tuple[list[HardwareDevice], list[HardwareDevice], list[HardwareDevice]]:
    """Enumerate real physical keyboards, mice, and HID/touch devices via GetRawInputDeviceList."""
    hub_map = device_to_parent_hub or {}
    keyboards: list[HardwareDevice] = []
    mice: list[HardwareDevice] = []
    hid_devices: list[HardwareDevice] = []

    count = wintypes.UINT(0)
    struct_size = ctypes.sizeof(RAWINPUTDEVICELIST)
    if _user32.GetRawInputDeviceList(None, ctypes.byref(count), struct_size) != 0:
        return keyboards, mice, hid_devices
    if count.value == 0:
        return keyboards, mice, hid_devices

    entries = (RAWINPUTDEVICELIST * count.value)()
    written = _user32.GetRawInputDeviceList(entries, ctypes.byref(count), struct_size)
    if written == 0xFFFFFFFF:
        return keyboards, mice, hid_devices

    seen_ids: set[str] = set()
    kbd_seq = 0
    mouse_seq = 0
    hid_seq = 0

    for i in range(written):
        hdev = entries[i].hDevice
        dw_type = int(entries[i].dwType)

        # Query device path
        name_len = wintypes.UINT(0)
        _user32.GetRawInputDeviceInfoW(hdev, RIDI_DEVICENAME, None, ctypes.byref(name_len))
        if name_len.value == 0:
            continue
        name_buf = ctypes.create_unicode_buffer(name_len.value + 1)
        if (
            _user32.GetRawInputDeviceInfoW(hdev, RIDI_DEVICENAME, name_buf, ctypes.byref(name_len))
            == 0xFFFFFFFF
        ):
            continue
        raw_path = name_buf.value.strip()
        if not raw_path:
            continue
        # Skip RDP synthetic root devices unless no physical devices exist
        if "ROOT#RDP_" in raw_path.upper():
            continue

        pnp_id = raw_path_to_pnp_instance_id(raw_path)
        if pnp_id in seen_ids:
            continue
        seen_ids.add(pnp_id)

        # Query RID_DEVICE_INFO
        info = RID_DEVICE_INFO()
        info.cbSize = ctypes.sizeof(RID_DEVICE_INFO)
        info_size = wintypes.UINT(info.cbSize)
        extra: dict[str, Any] = {"raw_handle": int(hdev)}
        if (
            _user32.GetRawInputDeviceInfoW(
                hdev, RIDI_DEVICEINFO, ctypes.byref(info), ctypes.byref(info_size)
            )
            != 0xFFFFFFFF
        ):
            if dw_type == RIM_TYPEKEYBOARD:
                extra["keys_total"] = int(info.u.keyboard.dwNumberOfKeysTotal)
                extra["function_keys"] = int(info.u.keyboard.dwNumberOfFunctionKeys)
            elif dw_type == RIM_TYPEMOUSE:
                extra["buttons"] = int(info.u.mouse.dwNumberOfButtons)
                extra["sample_rate"] = int(info.u.mouse.dwSampleRate)
                extra["horizontal_wheel"] = bool(info.u.mouse.fHasHorizontalWheel)
            elif dw_type == RIM_TYPEHID:
                extra["usage_page"] = int(info.u.hid.usUsagePage)
                extra["usage"] = int(info.u.hid.usUsage)

        meta = read_pnp_registry_info(pnp_id)
        vid, pid = extract_vid_pid(pnp_id)
        parent_hub, composite_group = _find_parent_hub_and_composite(pnp_id, hub_map)
        container_id = meta.get("container_id", "")
        if not composite_group and container_id and container_id != "{00000000-0000-0000-FFFF-FFFFFFFFFFFF}":
            composite_group = container_id.upper()

        base_name = meta.get("friendly_name") or meta.get("device_desc") or ""
        vid_pid_tag = f"VID_{vid}&PID_{pid}" if vid and pid else ""

        if dw_type == RIM_TYPEKEYBOARD:
            kbd_seq += 1
            label = base_name or "HID Keyboard Device"
            friendly = f"{label} #{kbd_seq}" + (f" [{vid_pid_tag}]" if vid_pid_tag else "")
            keyboards.append(
                HardwareDevice(
                    id=pnp_id,
                    device_class="keyboard",
                    name=label,
                    friendly_name=friendly,
                    shareable=False,
                    connected=True,
                    can_indicate=False,
                    pnp_instance_id=pnp_id,
                    raw_device_path=raw_path,
                    vid=vid,
                    pid=pid,
                    container_id=container_id,
                    composite_group_id=composite_group,
                    parent_hub_id=parent_hub,
                    extra=extra,
                )
            )
        elif dw_type == RIM_TYPEMOUSE:
            mouse_seq += 1
            label = base_name or "HID-compliant mouse"
            friendly = f"{label} #{mouse_seq}" + (f" [{vid_pid_tag}]" if vid_pid_tag else "")
            mice.append(
                HardwareDevice(
                    id=pnp_id,
                    device_class="mouse",
                    name=label,
                    friendly_name=friendly,
                    shareable=False,
                    connected=True,
                    can_indicate=False,
                    pnp_instance_id=pnp_id,
                    raw_device_path=raw_path,
                    vid=vid,
                    pid=pid,
                    container_id=container_id,
                    composite_group_id=composite_group,
                    parent_hub_id=parent_hub,
                    extra=extra,
                )
            )
        elif dw_type == RIM_TYPEHID:
            hid_seq += 1
            usage_page = extra.get("usage_page", 0)
            usage = extra.get("usage", 0)
            is_touch = usage_page == 0x0D and usage in (0x04, 0x05)
            is_gamepad = usage_page == 0x01 and usage in (0x04, 0x05)
            default_label = (
                "Touchscreen Digitizer"
                if is_touch
                else ("Game Controller" if is_gamepad else "HID Device")
            )
            label = base_name or default_label
            friendly = f"{label} #{hid_seq}" + (f" [{vid_pid_tag}]" if vid_pid_tag else "")
            extra["is_touchscreen"] = is_touch
            extra["is_gamepad"] = is_gamepad
            hid_devices.append(
                HardwareDevice(
                    id=pnp_id,
                    device_class="hid",
                    name=label,
                    friendly_name=friendly,
                    shareable=False,
                    connected=True,
                    can_indicate=False,
                    pnp_instance_id=pnp_id,
                    raw_device_path=raw_path,
                    vid=vid,
                    pid=pid,
                    container_id=container_id,
                    composite_group_id=composite_group,
                    parent_hub_id=parent_hub,
                    extra=extra,
                )
            )

    return keyboards, mice, hid_devices


def enumerate_cameras_and_smartcards(
    device_to_parent_hub: dict[str, str] | None = None,
) -> tuple[list[HardwareDevice], list[HardwareDevice]]:
    """Enumerate present UVC webcams (Camera/Image PnP class) and SmartCardReader PnP devices."""
    hub_map = device_to_parent_hub or {}
    cameras: list[HardwareDevice] = []
    smartcards: list[HardwareDevice] = []

    for inst in list_present_devices_by_enumerator("USB"):
        meta = read_pnp_registry_info(inst)
        pnp_class = meta.get("pnp_class", "").upper()
        if pnp_class in ("CAMERA", "IMAGE"):
            vid, pid = extract_vid_pid(inst)
            parent_hub, composite_group = _find_parent_hub_and_composite(inst, hub_map)
            name = meta.get("friendly_name") or meta.get("device_desc") or "USB Camera"
            cameras.append(
                HardwareDevice(
                    id=inst.upper(),
                    device_class="camera",
                    name=name,
                    friendly_name=name,
                    shareable=True,
                    connected=True,
                    can_indicate=True,
                    pnp_instance_id=inst.upper(),
                    vid=vid,
                    pid=pid,
                    container_id=meta.get("container_id", ""),
                    composite_group_id=composite_group,
                    parent_hub_id=parent_hub,
                )
            )
        elif pnp_class in ("SMARTCARDREADER", "SMARTCARD"):
            vid, pid = extract_vid_pid(inst)
            parent_hub, composite_group = _find_parent_hub_and_composite(inst, hub_map)
            name = meta.get("friendly_name") or meta.get("device_desc") or "Smart Card Reader"
            smartcards.append(
                HardwareDevice(
                    id=inst.upper(),
                    device_class="smartcard",
                    name=name,
                    friendly_name=name,
                    shareable=False,
                    connected=True,
                    can_indicate=False,
                    pnp_instance_id=inst.upper(),
                    vid=vid,
                    pid=pid,
                    container_id=meta.get("container_id", ""),
                    composite_group_id=composite_group,
                    parent_hub_id=parent_hub,
                )
            )

    return cameras, smartcards
