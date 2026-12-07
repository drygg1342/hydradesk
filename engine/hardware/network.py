"""Real Windows Network Adapter & IPv4 discovery + netsh static IPv4 alias management."""

from __future__ import annotations

import ipaddress
import json
import socket
import subprocess
from typing import Any

import psutil

from engine.constants import is_process_elevated
from engine.models import NetworkAdapterInfo, NetworkIpAddress


def _mask_to_prefix(netmask: str) -> int:
    try:
        return ipaddress.IPv4Network(f"0.0.0.0/{netmask}", strict=False).prefixlen
    except Exception:
        return 24


def _query_ps_ip_origins() -> dict[str, dict[str, Any]]:
    """Query static vs DHCP prefix origins and gateways via Windows Get-NetIPAddress / Get-NetIPConfiguration."""
    result: dict[str, dict[str, Any]] = {}
    ps_script = (
        "$ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
        "Select-Object InterfaceAlias,InterfaceIndex,IPAddress,PrefixLength,PrefixOrigin;"
        "$cfgs = Get-NetIPConfiguration -ErrorAction SilentlyContinue | ForEach-Object { "
        "[PSCustomObject]@{ InterfaceAlias=$_.InterfaceAlias; InterfaceDescription=$_.InterfaceDescription; "
        "InterfaceIndex=$_.InterfaceIndex; Gateways=@($_.IPv4DefaultGateway | ForEach-Object { $_.NextHop }) } };"
        "[PSCustomObject]@{ ips=@($ips); cfgs=@($cfgs) } | ConvertTo-Json -Depth 4 -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return result
        data = json.loads(proc.stdout)
        cfgs = data.get("cfgs") or []
        if isinstance(cfgs, dict):
            cfgs = [cfgs]
        for c in cfgs:
            alias = str(c.get("InterfaceAlias") or "")
            if not alias:
                continue
            gws = c.get("Gateways") or []
            if isinstance(gws, str):
                gws = [gws]
            result[alias.lower()] = {
                "description": str(c.get("InterfaceDescription") or ""),
                "interface_index": int(c.get("InterfaceIndex") or 0),
                "gateways": [g for g in gws if g],
                "ip_origins": {},
            }
        ips = data.get("ips") or []
        if isinstance(ips, dict):
            ips = [ips]
        for row in ips:
            alias = str(row.get("InterfaceAlias") or "")
            ip_str = str(row.get("IPAddress") or "")
            origin = str(row.get("PrefixOrigin") or "")
            # PowerShell enum: Manual=1, Dhcp=3, WellKnown=4, RouterAdvertisement=2
            is_static = origin.lower() in ("manual", "1")
            is_dhcp = origin.lower() in ("dhcp", "3")
            entry = result.setdefault(
                alias.lower(),
                {
                    "description": "",
                    "interface_index": int(row.get("InterfaceIndex") or 0),
                    "gateways": [],
                    "ip_origins": {},
                },
            )
            entry["ip_origins"][ip_str] = {
                "is_static": is_static,
                "is_dhcp": is_dhcp,
                "prefix_length": int(row.get("PrefixLength") or 24),
            }
    except Exception:
        pass
    return result


def enumerate_network_adapters(include_ps_origins: bool = True) -> list[NetworkAdapterInfo]:
    """Enumerate real Windows NICs, link status, MAC, static/DHCP IPv4 addresses, and gateways."""
    ps_info = _query_ps_ip_origins() if include_ps_origins else {}
    addrs = psutil.net_if_addrs()
    stats = psutil.net_if_stats()

    adapters: list[NetworkAdapterInfo] = []
    for alias, addr_list in addrs.items():
        if alias.lower().startswith("loopback"):
            continue
        st = stats.get(alias)
        is_up = bool(st.isup) if st else False
        speed = int(st.speed) if st else 0

        mac = ""
        ipv4_list: list[NetworkIpAddress] = []
        ps_meta = ps_info.get(alias.lower(), {})
        ip_origins = ps_meta.get("ip_origins", {})

        for snic in addr_list:
            if snic.family == getattr(psutil, "AF_LINK", -1):
                mac = snic.address.replace("-", ":").upper()
            elif snic.family == socket.AF_INET:
                ip_str = snic.address
                if ip_str.startswith("127."):
                    continue
                netmask = snic.netmask or "255.255.255.0"
                origin = ip_origins.get(ip_str, {})
                prefix_len = origin.get("prefix_length") or _mask_to_prefix(netmask)
                is_apipa = ip_str.startswith("169.254.")
                is_static = bool(origin.get("is_static", False))
                is_dhcp = bool(origin.get("is_dhcp", not is_static and not is_apipa))
                ipv4_list.append(
                    NetworkIpAddress(
                        ipv4=ip_str,
                        netmask=netmask,
                        prefix_length=prefix_len,
                        is_static=is_static,
                        is_dhcp=is_dhcp,
                    )
                )

        if not ipv4_list and not is_up:
            continue

        adapters.append(
            NetworkAdapterInfo(
                alias=alias,
                description=ps_meta.get("description") or alias,
                mac=mac,
                status="Up" if is_up else "Disconnected",
                is_up=is_up,
                speed_mbps=speed,
                ipv4_addresses=ipv4_list,
                gateways=ps_meta.get("gateways", []),
                interface_index=int(ps_meta.get("interface_index") or 0),
            )
        )

    adapters.sort(key=lambda a: (not a.is_up, a.alias.lower()))
    return adapters


def manage_static_ip_alias(
    adapter_alias: str,
    ipv4: str,
    action: str = "add",
    netmask: str = "255.255.255.0",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Add or remove a static IPv4 alias via netsh when elevated; return structured elevation plan otherwise."""
    try:
        ipaddress.IPv4Address(ipv4)
        ipaddress.IPv4Address(netmask)
    except ValueError as exc:
        return {"ok": False, "error": f"Invalid IPv4 or netmask: {exc}"}

    if not adapter_alias.strip():
        return {"ok": False, "error": "adapter_alias is required"}

    action_norm = action.lower().strip()
    if action_norm not in ("add", "remove", "delete"):
        return {"ok": False, "error": f"Unsupported action: {action}"}

    if action_norm == "add":
        cmd = [
            "netsh",
            "interface",
            "ipv4",
            "add",
            "address",
            f"name={adapter_alias}",
            f"addr={ipv4}",
            f"mask={netmask}",
        ]
    else:
        cmd = [
            "netsh",
            "interface",
            "ipv4",
            "delete",
            "address",
            f"name={adapter_alias}",
            f"addr={ipv4}",
        ]

    elevated = is_process_elevated()
    cmd_str = subprocess.list2cmdline(cmd)

    if dry_run or not elevated:
        return {
            "ok": True,
            "executed": False,
            "requires_elevation": not elevated,
            "dry_run": dry_run,
            "command": cmd_str,
            "adapter_alias": adapter_alias,
            "ipv4": ipv4,
            "netmask": netmask,
            "action": action_norm,
            "message_ru": (
                "Для изменения IP-адресов адаптера требуются права администратора. "
                f"Команда для выполнения с повышением прав: {cmd_str}"
                if not elevated
                else f"Режим проверки (dry-run): {cmd_str}"
            ),
            "message_en": (
                "Administrator elevation is required to modify adapter IPv4 aliases. "
                f"Run elevated: {cmd_str}"
                if not elevated
                else f"Dry-run validated: {cmd_str}"
            ),
        }

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=10,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return {
        "ok": proc.returncode == 0,
        "executed": True,
        "requires_elevation": False,
        "returncode": proc.returncode,
        "command": cmd_str,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
        "adapter_alias": adapter_alias,
        "ipv4": ipv4,
        "action": action_norm,
    }


def match_ip_binding_rule(
    exe_path: str,
    binding_mode: str,
    rules: list[dict[str, Any]],
) -> bool:
    """Evaluate HydraDesk 3-mode IP binding rule for a process image path.

    Modes:
    - 'all_apps' (0): always redirect
    - 'selected_only' (1): redirect iff exe_path matches an enabled app or lies inside an enabled folder
    - 'all_except_selected' (2): redirect unless matched
    """
    mode = (binding_mode or "all_apps").lower()
    if mode == "all_apps":
        return True

    norm_exe = exe_path.replace("/", "\\").strip().lower()
    matched = False
    for r in rules:
        if not r.get("enabled", True):
            continue
        r_path = str(r.get("path") or "").replace("/", "\\").strip().lower()
        if not r_path:
            continue
        kind = str(r.get("kind") or "app").lower()
        if kind == "folder":
            prefix = r_path if r_path.endswith("\\") else r_path + "\\"
            if norm_exe.startswith(prefix) or norm_exe == r_path.rstrip("\\"):
                matched = True
                break
        else:
            if norm_exe == r_path or norm_exe.endswith("\\" + r_path):
                matched = True
                break

    if mode == "selected_only":
        return matched
    if mode == "all_except_selected":
        return not matched
    return True
