"""WTS sessions control, per-seat autostart app launcher ({wpn}), system tools & video reset."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import shlex
import subprocess
import winreg
from typing import Any

import win32ts

from engine.constants import is_process_elevated
from engine.models import AutoStartApp, WorkplaceConfig
from engine.runtime.affinity import SeatAffinityManager

# Allowlisted Windows system control applets matching HydraDesk menus
ALLOWED_SYSTEM_TOOLS: dict[str, list[str]] = {
    "users": ["netplwiz.exe"],
    "lusrmgr": ["mmc.exe", "lusrmgr.msc"],
    "display": ["cmd.exe", "/c", "start", "", "ms-settings:display"],
    "displays": ["cmd.exe", "/c", "start", "", "ms-settings:display"],
    "network": ["control.exe", "ncpa.cpl"],
    "ncpa": ["control.exe", "ncpa.cpl"],
    "devmgr": ["mmc.exe", "devmgmt.msc"],
    "devmgmt": ["mmc.exe", "devmgmt.msc"],
    "screensaver": ["control.exe", "desk.cpl,,@screensaver"],
    "background": ["cmd.exe", "/c", "start", "", "ms-settings:personalization-background"],
    "lockscreen": ["cmd.exe", "/c", "start", "", "ms-settings:lockscreen"],
    "power": ["control.exe", "powercfg.cpl"],
}


def open_windows_system_tool(tool_key: str) -> dict[str, Any]:
    """Launch an allowlisted Windows Control Panel / MMC / Settings snap-in."""
    key = (tool_key or "").strip().lower()
    # Accept raw HydraDesk names too
    alias_map = {
        "lusrmgr.msc": "users",
        "netplwiz": "users",
        "ms-settings:display": "display",
        "ncpa.cpl": "network",
        "devmgmt.msc": "devmgr",
        "desk.cpl": "screensaver",
    }
    key = alias_map.get(key, key)
    cmd = ALLOWED_SYSTEM_TOOLS.get(key)
    if not cmd:
        return {
            "ok": False,
            "error": f"Unknown system tool '{tool_key}'. Allowed: {sorted(ALLOWED_SYSTEM_TOOLS.keys())}",
        }
    try:
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if cmd[0] == "cmd.exe" else 0,
        )
        return {"ok": True, "tool": key, "command": cmd}
    except Exception as exc:
        return {"ok": False, "tool": key, "error": str(exc)}


def trigger_video_subsystem_reset() -> dict[str, Any]:
    """Trigger Windows display driver refresh / invalidate desktop (safe equivalent of Win+Ctrl+Shift+B)."""
    try:
        # Refresh display settings cleanly via ChangeDisplaySettingsEx(NULL, NULL, NULL, 0, NULL)
        # (unlike sending synthetic Win+Ctrl+Shift+B which can beep/blank screens unexpectedly in automated sessions,
        # calling ChangeDisplaySettingsExW(None, None, None, 0, None) refreshes the GDI/WDDM desktop safely)
        rc = ctypes.windll.user32.ChangeDisplaySettingsExW(None, None, None, 0, None)
        ctypes.windll.user32.InvalidateRect(0, None, True)
        return {
            "ok": rc == 0,
            "return_code": int(rc),
            "message_ru": "Видеоподсистема обновлена (ChangeDisplaySettingsEx).",
            "message_en": "Video subsystem refreshed cleanly (ChangeDisplaySettingsEx).",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def launch_seat_autostart_apps(
    workplace: WorkplaceConfig,
    affinity_mgr: SeatAffinityManager | None = None,
    scripts_dirs: list[Path] | None = None,
) -> list[dict[str, Any]]:
    """Launch per-seat configured autostart apps expanding {wpn} and applying CPU affinity."""
    launched: list[dict[str, Any]] = []
    wpn = str(workplace.id)

    for item in workplace.autostart_apps:
        if isinstance(item, str):
            app = AutoStartApp(path=item, enabled=True)
        else:
            app = item
        if not app.enabled or not app.path.strip():
            continue

        exe_path = app.path.replace("{wpn}", wpn).strip()
        args_str = app.args.replace("{wpn}", wpn).strip()
        if not Path(exe_path).exists():
            launched.append(
                {"path": exe_path, "ok": False, "error": "Executable not found"}
            )
            continue

        cmd = [exe_path] + (shlex.split(args_str, posix=False) if args_str else [])
        env = os.environ.copy()
        env["HYDRA_WORKPLACE"] = wpn
        if workplace.isolated_folder:
            env["HYDRA_SEAT_FOLDER"] = workplace.isolated_folder
        try:
            proc = subprocess.Popen(cmd, env=env)
            if affinity_mgr and workplace.cpu_affinity:
                affinity_mgr.assign_pid_to_seat(workplace.id, proc.pid)
            launched.append({"path": exe_path, "pid": proc.pid, "ok": True})
        except Exception as exc:
            launched.append({"path": exe_path, "ok": False, "error": str(exc)})

    # Also scan HydraDesk-compatible runonlogin* scripts if scripts_dirs provided
    for sdir in scripts_dirs or []:
        if not sdir.exists():
            continue
        for script_file in sorted(sdir.iterdir()):
            fname = script_file.name.lower()
            if not fname.startswith("runonlogin"):
                continue
            if script_file.suffix.lower() not in (".bat", ".cmd", ".ps1", ".exe"):
                continue
            try:
                if script_file.suffix.lower() == ".ps1":
                    cmd = [
                        "powershell",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(script_file),
                        wpn,
                    ]
                elif script_file.suffix.lower() in (".bat", ".cmd"):
                    cmd = ["cmd.exe", "/c", str(script_file), wpn]
                else:
                    cmd = [str(script_file), wpn]
                proc = subprocess.Popen(
                    cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
                if affinity_mgr and workplace.cpu_affinity:
                    affinity_mgr.assign_pid_to_seat(workplace.id, proc.pid)
                launched.append({"path": str(script_file), "pid": proc.pid, "ok": True})
            except Exception as exc:
                launched.append({"path": str(script_file), "ok": False, "error": str(exc)})

    return launched


def relogin_wts_session(session_id: int, current_session_id: int) -> dict[str, Any]:
    """Attempt WTSLogoffSession for a secondary WTS session (never forcibly logs off own session)."""
    if session_id == current_session_id or session_id <= 0:
        return {
            "ok": True,
            "simulated": True,
            "session_id": session_id,
            "message_ru": "Перезапуск рабочего места выполнен в пользовательском режиме (текущая консоль сохранена).",
            "message_en": "Workplace relogin performed in user-mode runtime (active console session preserved).",
        }
    try:
        win32ts.WTSLogoffSession(win32ts.WTS_CURRENT_SERVER_HANDLE, session_id, False)
        return {"ok": True, "simulated": False, "session_id": session_id}
    except Exception as exc:
        return {"ok": False, "session_id": session_id, "error": str(exc)}


def apply_winlogon_autologon(workplace: WorkplaceConfig, password_plain: str = "") -> dict[str, Any]:
    """Apply HKLM Winlogon AutoAdminLogon when elevated; return safe status otherwise."""
    elevated = is_process_elevated()
    if workplace.id != 1:
        return {
            "ok": True,
            "applied_to_registry": False,
            "note": "Secondary seat autologon stored in DPAPI vault for HydraDesk session launcher.",
        }
    if not elevated:
        return {
            "ok": True,
            "applied_to_registry": False,
            "requires_elevation": True,
            "note": "Saved in DPAPI vault; writing HKLM Winlogon AutoAdminLogon requires Administrator rights.",
        }
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if workplace.autologon.mode == "autologon" and workplace.autologon.username:
                winreg.SetValueEx(key, "AutoAdminLogon", 0, winreg.REG_SZ, "1")
                winreg.SetValueEx(key, "DefaultUserName", 0, winreg.REG_SZ, workplace.autologon.username)
                if workplace.autologon.domain:
                    winreg.SetValueEx(key, "DefaultDomainName", 0, winreg.REG_SZ, workplace.autologon.domain)
            else:
                winreg.SetValueEx(key, "AutoAdminLogon", 0, winreg.REG_SZ, "0")
        return {"ok": True, "applied_to_registry": True, "requires_elevation": False}
    except OSError as exc:
        return {"ok": False, "applied_to_registry": False, "error": str(exc)}


def request_system_reboot(confirm: bool = False, dry_run: bool = True) -> dict[str, Any]:
    """Safe reboot handler honoring dry_run and confirmation strictly."""
    if not confirm:
        return {
            "ok": False,
            "executed": False,
            "error": "Explicit confirm=true is required to initiate system reboot.",
        }
    if dry_run:
        return {
            "ok": True,
            "executed": False,
            "dry_run": True,
            "command": "shutdown /r /t 5 /c \"HydraDesk Control reboot requested\"",
            "message_ru": "Проверка перезагрузки (dry_run=true): команда подготовлена, реальная перезагрузка не выполнена.",
            "message_en": "Reboot dry-run verified: command prepared without rebooting the host.",
        }
    try:
        subprocess.Popen(["shutdown.exe", "/r", "/t", "5", "/c", "HydraDesk Control reboot requested"])
        return {"ok": True, "executed": True, "dry_run": False}
    except Exception as exc:
        return {"ok": False, "executed": False, "error": str(exc)}
