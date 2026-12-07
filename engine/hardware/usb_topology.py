"""Real Windows USB Host Controller -> Hub -> Device topology via CfgMgr32.dll."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import re
import winreg
from typing import Any

from engine.models import HardwareDevice, UsbHubNode

CR_SUCCESS = 0x00000000
CM_LOCATE_DEVNODE_NORMAL = 0x00000000
CM_GETIDLIST_FILTER_PRESENT = 0x00000100
CM_GETIDLIST_FILTER_ENUMERATOR = 0x00000001

_cfgmgr32 = ctypes.windll.cfgmgr32
_cfgmgr32.CM_Locate_DevNodeW.argtypes = [
    ctypes.POINTER(wintypes.DWORD),
    wintypes.LPCWSTR,
    wintypes.ULONG,
]
_cfgmgr32.CM_Locate_DevNodeW.restype = wintypes.DWORD

_cfgmgr32.CM_Get_Parent.argtypes = [
    ctypes.POINTER(wintypes.DWORD),
    wintypes.DWORD,
    wintypes.ULONG,
]
_cfgmgr32.CM_Get_Parent.restype = wintypes.DWORD

_cfgmgr32.CM_Get_Child.argtypes = [
    ctypes.POINTER(wintypes.DWORD),
    wintypes.DWORD,
    wintypes.ULONG,
]
_cfgmgr32.CM_Get_Child.restype = wintypes.DWORD

_cfgmgr32.CM_Get_Sibling.argtypes = [
    ctypes.POINTER(wintypes.DWORD),
    wintypes.DWORD,
    wintypes.ULONG,
]
_cfgmgr32.CM_Get_Sibling.restype = wintypes.DWORD

_cfgmgr32.CM_Get_Device_IDW.argtypes = [
    wintypes.DWORD,
    wintypes.LPWSTR,
    wintypes.ULONG,
    wintypes.ULONG,
]
_cfgmgr32.CM_Get_Device_IDW.restype = wintypes.DWORD

_cfgmgr32.CM_Get_Device_ID_List_SizeW.argtypes = [
    ctypes.POINTER(wintypes.ULONG),
    wintypes.LPCWSTR,
    wintypes.ULONG,
]
_cfgmgr32.CM_Get_Device_ID_List_SizeW.restype = wintypes.DWORD

_cfgmgr32.CM_Get_Device_ID_ListW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPWSTR,
    wintypes.ULONG,
    wintypes.ULONG,
]
_cfgmgr32.CM_Get_Device_ID_ListW.restype = wintypes.DWORD


def get_device_id(devinst: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    if _cfgmgr32.CM_Get_Device_IDW(devinst, buf, 512, 0) == CR_SUCCESS:
        return buf.value
    return ""


def locate_devnode(instance_id: str) -> int | None:
    devinst = wintypes.DWORD(0)
    rc = _cfgmgr32.CM_Locate_DevNodeW(
        ctypes.byref(devinst), instance_id, CM_LOCATE_DEVNODE_NORMAL
    )
    if rc == CR_SUCCESS:
        return int(devinst.value)
    return None


def get_parent_instance_id(instance_id: str) -> str:
    devinst = locate_devnode(instance_id)
    if devinst is None:
        return ""
    parent = wintypes.DWORD(0)
    if _cfgmgr32.CM_Get_Parent(ctypes.byref(parent), devinst, 0) == CR_SUCCESS:
        return get_device_id(int(parent.value))
    return ""


def get_ancestor_chain(instance_id: str, max_depth: int = 12) -> list[str]:
    """Return ordered list of parent PnP instance IDs walking upward toward HTREE\\ROOT\\0."""
    chain: list[str] = []
    devinst = locate_devnode(instance_id)
    if devinst is None:
        return chain
    seen: set[int] = {devinst}
    current = devinst
    for _ in range(max_depth):
        parent = wintypes.DWORD(0)
        if _cfgmgr32.CM_Get_Parent(ctypes.byref(parent), current, 0) != CR_SUCCESS:
            break
        p_val = int(parent.value)
        if p_val in seen:
            break
        seen.add(p_val)
        pid = get_device_id(p_val)
        if not pid or pid.upper().startswith("HTREE\\ROOT"):
            break
        chain.append(pid)
        current = p_val
    return chain


def read_pnp_registry_info(instance_id: str) -> dict[str, str]:
    """Read FriendlyName, DeviceDesc, Class, Service, ContainerID from HKLM\\SYSTEM\\CurrentControlSet\\Enum."""
    info: dict[str, str] = {
        "friendly_name": "",
        "device_desc": "",
        "pnp_class": "",
        "service": "",
        "container_id": "",
        "mfg": "",
    }
    if not instance_id:
        return info
    reg_path = rf"SYSTEM\CurrentControlSet\Enum\{instance_id}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path, 0, winreg.KEY_READ) as key:
            for reg_val, out_key in (
                ("FriendlyName", "friendly_name"),
                ("DeviceDesc", "device_desc"),
                ("Class", "pnp_class"),
                ("Service", "service"),
                ("ContainerID", "container_id"),
                ("Mfg", "mfg"),
            ):
                try:
                    val, _ = winreg.QueryValueEx(key, reg_val)
                    text = str(val or "").strip()
                    # Strip INF resource prefix like "@usb.inf,%usb\root_hub.devicedesc%;USB Root Hub"
                    if ";" in text and text.startswith("@"):
                        text = text.split(";", 1)[1].strip()
                    info[out_key] = text
                except FileNotFoundError:
                    pass
    except OSError:
        pass
    return info


def extract_vid_pid(instance_id: str) -> tuple[str, str]:
    upper = instance_id.upper()
    vid_m = re.search(r"VID_([0-9A-F]{4})", upper)
    pid_m = re.search(r"PID_([0-9A-F]{4})", upper)
    return (vid_m.group(1) if vid_m else "", pid_m.group(1) if pid_m else "")


def list_present_devices_by_enumerator(enumerator: str) -> list[str]:
    """Return all currently present PnP instance IDs under a given enumerator (e.g., 'USB', 'HID')."""
    flags = CM_GETIDLIST_FILTER_PRESENT | CM_GETIDLIST_FILTER_ENUMERATOR
    size = wintypes.ULONG(0)
    if _cfgmgr32.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), enumerator, flags) != CR_SUCCESS:
        return []
    if size.value <= 1:
        return []
    buf = ctypes.create_unicode_buffer(size.value)
    if _cfgmgr32.CM_Get_Device_ID_ListW(enumerator, buf, size.value, flags) != CR_SUCCESS:
        return []
    raw = ctypes.wstring_at(buf, size.value)
    return [item for item in raw.split("\0") if item]


def _classify_usb_node(instance_id: str, meta: dict[str, str]) -> str:
    upper = instance_id.upper()
    desc = (meta.get("friendly_name") or meta.get("device_desc") or "").upper()
    svc = meta.get("service", "").upper()

    if upper.startswith("PCI\\") and ("USB" in desc or "XHCI" in svc or "EHCI" in svc or "UHCI" in svc):
        return "controller"
    if "ROOT_HUB" in upper or "ROOT HUB" in desc or "КОРНЕВОЙ" in desc:
        return "root"
    if "USBHUB3" in svc or ("HUB" in desc and ("3.0" in desc or "SUPERSPEED" in desc or "3." in desc)):
        return "usb3"
    if "USBHUB" in svc or "HUB" in desc or "КОНЦЕНТРАТОР" in desc:
        return "usb2"
    if "USBCCGP" in svc or "COMPOSITE" in desc or "СОСТАВНОЕ" in desc:
        return "composite"
    return "leaf"


def enumerate_usb_topology() -> tuple[list[HardwareDevice], list[UsbHubNode], dict[str, str]]:
    """Build real USB Controller -> Root Hub -> External Hub -> Composite -> Leaf topology.

    Returns:
        (usb_hub_devices, usb_tree_nodes, device_to_parent_hub_map)
    """
    usb_ids = list_present_devices_by_enumerator("USB")
    hid_ids = list_present_devices_by_enumerator("HID")

    nodes: dict[str, UsbHubNode] = {}
    children_map: dict[str, list[str]] = {}
    meta_cache: dict[str, dict[str, str]] = {}

    def ensure_node(inst_id: str) -> UsbHubNode:
        norm = inst_id.upper()
        if norm in nodes:
            return nodes[norm]
        meta = read_pnp_registry_info(inst_id)
        meta_cache[norm] = meta
        name = meta["friendly_name"] or meta["device_desc"] or inst_id
        vid, pid = extract_vid_pid(inst_id)
        tier = _classify_usb_node(inst_id, meta)
        node = UsbHubNode(
            id=inst_id,
            name=name,
            pnp_instance_id=inst_id,
            parent_id="",
            depth=0,
            tier=tier,  # type: ignore[arg-type]
            vid=vid,
            pid=pid,
            device_class=meta["pnp_class"],
            children=[],
        )
        nodes[norm] = node
        return node

    # Populate all USB nodes and walk up to PCI Host Controller
    for inst in usb_ids:
        ensure_node(inst)
        parent = get_parent_instance_id(inst)
        if parent and not parent.upper().startswith("HTREE\\ROOT"):
            ensure_node(parent)
            nodes[inst.upper()].parent_id = parent
            children_map.setdefault(parent.upper(), []).append(inst)

    # Also attach HID devices to their USB ancestor chain
    for inst in hid_ids:
        chain = get_ancestor_chain(inst, max_depth=8)
        for anc in chain:
            if anc.upper() in nodes:
                ensure_node(inst)
                nodes[inst.upper()].parent_id = anc
                children_map.setdefault(anc.upper(), []).append(inst)
                break

    # Populate children lists
    for norm_id, child_ids in children_map.items():
        if norm_id in nodes:
            nodes[norm_id].children = sorted(set(child_ids))

    # Compute hub nesting depth (0 for root hub, 1..N for nested external hubs -> HydraDesk red notches)
    hub_tiers = {"root", "usb3", "usb2"}

    def compute_hub_depth(norm_id: str) -> int:
        depth = 0
        curr = nodes.get(norm_id)
        seen: set[str] = set()
        while curr and curr.parent_id:
            p_norm = curr.parent_id.upper()
            if p_norm in seen:
                break
            seen.add(p_norm)
            p_node = nodes.get(p_norm)
            if not p_node:
                break
            if p_node.tier in hub_tiers:
                depth += 1
            curr = p_node
        return depth

    for norm_id, node in nodes.items():
        if node.tier == "root":
            node.depth = 0
        elif node.tier in ("usb3", "usb2"):
            node.depth = compute_hub_depth(norm_id)
        elif node.tier == "controller":
            node.depth = 0
        else:
            node.depth = compute_hub_depth(norm_id)

    # Detect paired USB 3.0 + USB 2.0 companion hubs in the same physical enclosure
    # (same vendor VID + same ContainerID or same parent controller/root depth with different tier)
    hub_nodes = [n for n in nodes.values() if n.tier in ("usb3", "usb2")]
    by_container: dict[str, list[UsbHubNode]] = {}
    for h in hub_nodes:
        cid = meta_cache.get(h.id.upper(), {}).get("container_id", "")
        if cid and cid != "{00000000-0000-0000-FFFF-FFFFFFFFFFFF}":
            by_container.setdefault(cid.upper(), []).append(h)
    for group in by_container.values():
        if len(group) == 2 and {group[0].tier, group[1].tier} == {"usb3", "usb2"}:
            group[0].paired_hub_id = group[1].id
            group[1].paired_hub_id = group[0].id
        elif len(group) == 2 and group[0].vid and group[0].vid == group[1].vid:
            group[0].paired_hub_id = group[1].id
            group[1].paired_hub_id = group[0].id

    # Map every device -> nearest ancestor USB hub ID
    device_to_parent_hub: dict[str, str] = {}
    for norm_id, node in nodes.items():
        curr = node
        seen_walk: set[str] = {norm_id}
        while curr.parent_id:
            p_norm = curr.parent_id.upper()
            if p_norm in seen_walk:
                break
            seen_walk.add(p_norm)
            p_node = nodes.get(p_norm)
            if not p_node:
                break
            if p_node.tier in hub_tiers:
                device_to_parent_hub[norm_id] = p_node.id
                break
            curr = p_node

    # Convert hubs (root + external) into HardwareDevice entries for Workplaces UI
    usb_hub_devices: list[HardwareDevice] = []
    for node in sorted(nodes.values(), key=lambda x: (x.depth, x.tier, x.name)):
        if node.tier not in hub_tiers:
            continue
        meta = meta_cache.get(node.id.upper(), {})
        descendants = _collect_hub_descendants(node.id, nodes)
        tier_label = {"root": "Root Hub", "usb3": "USB 3.0 Hub", "usb2": "USB 2.0 Hub"}.get(
            node.tier, "USB Hub"
        )
        usb_hub_devices.append(
            HardwareDevice(
                id=node.id,
                device_class="usb_hub",
                name=node.name,
                friendly_name=f"{node.name} ({tier_label})" if tier_label not in node.name else node.name,
                shareable=True,
                connected=True,
                can_indicate=True,
                pnp_instance_id=node.pnp_instance_id,
                vid=node.vid,
                pid=node.pid,
                container_id=meta.get("container_id", ""),
                parent_hub_id=device_to_parent_hub.get(node.id.upper(), ""),
                usb_depth=node.depth,
                usb_tier=node.tier,
                paired_hub_id=node.paired_hub_id,
                child_device_ids=descendants,
                extra={
                    "red_notches": node.depth,
                    "direct_children": node.children,
                },
            )
        )

    return usb_hub_devices, list(nodes.values()), device_to_parent_hub


def _collect_hub_descendants(hub_id: str, nodes: dict[str, UsbHubNode]) -> list[str]:
    result: list[str] = []
    stack = list(nodes.get(hub_id.upper(), UsbHubNode(id=hub_id, name="", pnp_instance_id=hub_id)).children)
    seen: set[str] = {hub_id.upper()}
    while stack:
        cid = stack.pop(0)
        norm = cid.upper()
        if norm in seen:
            continue
        seen.add(norm)
        result.append(cid)
        cnode = nodes.get(norm)
        if cnode:
            stack.extend(cnode.children)
    return result


def resolve_usb_hub_cascade(
    devices: list[HardwareDevice],
    exclusive_assignments: dict[str, int],
    shared_assignments: dict[str, list[int]],
    usb_hub_auto_assign: bool = True,
) -> None:
    """Apply HydraDesk USB Hub cascade inheritance in-place on `devices`.

    Rules (SPEC.md §4.6.1):
    - When a USB hub is assigned exclusively to seat K, all assignable descendant devices
      (except smartcards!) inherit seat K and become `hub_locked = True`.
    - Explicit Cascade Exception: A child USB hub with its own explicit assignment overrides
      the parent hub for itself and its own descendants.
    """
    if not usb_hub_auto_assign:
        return

    hub_by_upper: dict[str, HardwareDevice] = {
        d.id.upper(): d for d in devices if d.device_class == "usb_hub"
    }

    # Compute effective seat of each hub (nearest assigned hub wins; explicit child hub overrides parent)
    def effective_hub_seat(hub_id: str) -> tuple[int, str]:
        curr_upper = hub_id.upper()
        seen: set[str] = set()
        while curr_upper and curr_upper not in seen:
            seen.add(curr_upper)
            hub = hub_by_upper.get(curr_upper)
            if not hub:
                break
            # Check explicit assignment on this hub
            explicit_seat = _lookup_ci(exclusive_assignments, hub.id, 0)
            explicit_shared = _lookup_ci(shared_assignments, hub.id, None)
            if explicit_seat > 0:
                return explicit_seat, hub.id
            if explicit_shared is not None:
                # Hub explicitly marked shared/common detaches from any parent seat
                return 0, ""
            curr_upper = hub.parent_hub_id.upper()
        return 0, ""

    for dev in devices:
        # SmartCard readers are NEVER auto-assigned via USB hub (HydraDesk v2.26 rule)
        if dev.device_class == "smartcard":
            continue
        if not dev.parent_hub_id:
            continue

        # Child USB hub: if it has its own explicit assignment, keep it; otherwise inherit from parent hub
        if dev.device_class == "usb_hub":
            own_seat = _lookup_ci(exclusive_assignments, dev.id, 0)
            own_shared = _lookup_ci(shared_assignments, dev.id, None)
            if own_seat > 0 or own_shared is not None:
                continue
            seat, src_hub = effective_hub_seat(dev.parent_hub_id)
            if seat > 0:
                dev.assigned_seat = seat
                dev.inherited_from_hub = src_hub
                dev.hub_locked = False  # Child hubs remain draggable per HydraDesk cascade exception!
            continue

        # Regular descendant devices (keyboards, mice, audio, cameras, HID)
        seat, src_hub = effective_hub_seat(dev.parent_hub_id)
        if seat > 0:
            dev.assigned_seat = seat
            dev.shared_seats = []
            dev.inherited_from_hub = src_hub
            dev.hub_locked = True


def _lookup_ci(mapping: dict[str, Any], key: str, default: Any) -> Any:
    if key in mapping:
        return mapping[key]
    key_u = key.upper()
    for k, v in mapping.items():
        if k.upper() == key_u:
            return v
    return default
