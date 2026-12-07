"""Real Windows local users (NetUserEnum), WTS sessions, CPU topology, and deterministic HWID."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, Structure, byref, wintypes
import hashlib
import os
import platform
import socket
import winreg
from typing import Any

import psutil
import win32ts

from engine.models import CpuTopologyInfo, LocalUserInfo, WtsSessionInfo

# NetUserEnum constants
FILTER_NORMAL_ACCOUNT = 0x0002
UF_ACCOUNTDISABLE = 0x0002
USER_PRIV_ADMIN = 2
MAX_PREFERRED_LENGTH = 0xFFFFFFFF
NERR_Success = 0


class USER_INFO_2(Structure):
    _fields_ = [
        ("usri2_name", wintypes.LPWSTR),
        ("usri2_password", wintypes.LPWSTR),
        ("usri2_password_age", wintypes.DWORD),
        ("usri2_priv", wintypes.DWORD),
        ("usri2_home_dir", wintypes.LPWSTR),
        ("usri2_comment", wintypes.LPWSTR),
        ("usri2_flags", wintypes.DWORD),
        ("usri2_script_path", wintypes.LPWSTR),
        ("usri2_auth_flags", wintypes.DWORD),
        ("usri2_full_name", wintypes.LPWSTR),
        ("usri2_usr_comment", wintypes.LPWSTR),
        ("usri2_parms", wintypes.LPWSTR),
        ("usri2_workstations", wintypes.LPWSTR),
        ("usri2_last_logon", wintypes.DWORD),
        ("usri2_last_logoff", wintypes.DWORD),
        ("usri2_acct_expires", wintypes.DWORD),
        ("usri2_max_storage", wintypes.DWORD),
        ("usri2_units_per_week", wintypes.DWORD),
        ("usri2_logon_hours", ctypes.c_void_p),
        ("usri2_bad_pw_count", wintypes.DWORD),
        ("usri2_num_logons", wintypes.DWORD),
        ("usri2_logon_server", wintypes.LPWSTR),
        ("usri2_country_code", wintypes.DWORD),
        ("usri2_code_page", wintypes.DWORD),
    ]


_netapi32 = ctypes.windll.netapi32
_netapi32.NetUserEnum.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    POINTER(ctypes.c_void_p),
    wintypes.DWORD,
    POINTER(wintypes.DWORD),
    POINTER(wintypes.DWORD),
    POINTER(wintypes.DWORD),
]
_netapi32.NetUserEnum.restype = wintypes.DWORD
_netapi32.NetApiBufferFree.argtypes = [ctypes.c_void_p]
_netapi32.NetApiBufferFree.restype = wintypes.DWORD


WTS_STATE_MAP: dict[int, str] = {
    0: "Active",
    1: "Connected",
    2: "ConnectQuery",
    3: "Shadow",
    4: "Disconnected",
    5: "Idle",
    6: "Listen",
    7: "Reset",
    8: "Down",
    9: "Init",
}


def enumerate_local_users() -> list[LocalUserInfo]:
    """Enumerate local Windows user accounts via NetUserEnum (netapi32.dll)."""
    users: list[LocalUserInfo] = []
    buf = ctypes.c_void_p()
    entries_read = wintypes.DWORD(0)
    total_entries = wintypes.DWORD(0)
    resume_handle = wintypes.DWORD(0)

    rc = _netapi32.NetUserEnum(
        None,
        2,
        FILTER_NORMAL_ACCOUNT,
        byref(buf),
        MAX_PREFERRED_LENGTH,
        byref(entries_read),
        byref(total_entries),
        byref(resume_handle),
    )
    if rc == NERR_Success and buf.value:
        try:
            arr = ctypes.cast(buf, POINTER(USER_INFO_2))
            for i in range(entries_read.value):
                u = arr[i]
                name = u.usri2_name or ""
                if not name:
                    continue
                flags = int(u.usri2_flags)
                users.append(
                    LocalUserInfo(
                        username=name,
                        full_name=u.usri2_full_name or "",
                        comment=u.usri2_comment or "",
                        enabled=not bool(flags & UF_ACCOUNTDISABLE),
                        is_admin=(int(u.usri2_priv) == USER_PRIV_ADMIN),
                    )
                )
        finally:
            _netapi32.NetApiBufferFree(buf)

    users.sort(key=lambda u: (not u.enabled, u.username.lower()))
    return users


def enumerate_wts_sessions() -> list[WtsSessionInfo]:
    """Enumerate active Windows Terminal Services sessions via WTSEnumerateSessionsW."""
    sessions: list[WtsSessionInfo] = []
    try:
        raw_sessions = win32ts.WTSEnumerateSessions(win32ts.WTS_CURRENT_SERVER_HANDLE, 1, 0)
        for s in raw_sessions:
            sid = int(s["SessionId"])
            station = str(s.get("WinStationName") or "")
            state_code = int(s.get("State", 0))
            state_str = WTS_STATE_MAP.get(state_code, str(state_code))

            username = ""
            domain = ""
            client_name = ""
            try:
                username = str(
                    win32ts.WTSQuerySessionInformation(
                        win32ts.WTS_CURRENT_SERVER_HANDLE, sid, win32ts.WTSUserName
                    )
                    or ""
                )
            except Exception:
                pass
            try:
                domain = str(
                    win32ts.WTSQuerySessionInformation(
                        win32ts.WTS_CURRENT_SERVER_HANDLE, sid, win32ts.WTSDomainName
                    )
                    or ""
                )
            except Exception:
                pass
            try:
                client_name = str(
                    win32ts.WTSQuerySessionInformation(
                        win32ts.WTS_CURRENT_SERVER_HANDLE, sid, win32ts.WTSClientName
                    )
                    or ""
                )
            except Exception:
                pass

            sessions.append(
                WtsSessionInfo(
                    session_id=sid,
                    station_name=station,
                    state=state_str,
                    username=username,
                    domain=domain,
                    client_name=client_name,
                )
            )
    except Exception:
        pass
    return sessions


def get_current_session_id() -> int:
    try:
        sid = wintypes.DWORD(0)
        ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), byref(sid))
        return int(sid.value)
    except Exception:
        return 1


def get_cpu_topology() -> CpuTopologyInfo:
    """Return real CPU model name, physical core count, and logical processor count."""
    logical = os.cpu_count() or 1
    physical = psutil.cpu_count(logical=False) or logical
    model_name = platform.processor() or ""
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            0,
            winreg.KEY_READ,
        ) as key:
            val, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            if val:
                model_name = str(val).strip()
    except OSError:
        pass

    return CpuTopologyInfo(
        model_name=model_name,
        physical_cores=int(physical),
        logical_processors=int(logical),
        core_ids=list(range(int(logical))),
    )


def _read_reg_str(root: Any, path: str, name: str) -> str:
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, name)
            return str(val or "").strip()
    except OSError:
        return ""


def compute_hardware_fingerprint() -> str:
    """Compute deterministic SHA-256 HWID from BIOS/Motherboard/CPU/MachineGuid (HydraDesk CPU+Board+OS)."""
    parts = [
        _read_reg_str(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS", "BaseBoardManufacturer"),
        _read_reg_str(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS", "BaseBoardProduct"),
        _read_reg_str(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS", "BIOSVendor"),
        _read_reg_str(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS", "BIOSVersion"),
        _read_reg_str(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString"),
        _read_reg_str(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "Identifier"),
        _read_reg_str(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", "MachineGuid"),
        str(os.cpu_count() or 1),
    ]
    seed = "|".join(p for p in parts if p)
    if not seed:
        seed = socket.gethostname()
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest().upper()
    return f"{digest[0:4]}-{digest[4:8]}-{digest[8:12]}-{digest[12:16]}"


def get_os_version_string() -> str:
    product = _read_reg_str(
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        "ProductName",
    )
    display_ver = _read_reg_str(
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        "DisplayVersion",
    )
    build = _read_reg_str(
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        "CurrentBuild",
    )
    ubr = _read_reg_str(
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        "UBR",
    )
    if product and build:
        return f"{product} {display_ver} (Build {build}.{ubr})" if ubr else f"{product} {display_ver} (Build {build})"
    return platform.platform()
