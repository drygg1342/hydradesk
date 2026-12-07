"""5-level HydraDesk Support Technical Report ZIP builder (strictly sanitized), conflict scanner & restore point."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import platform
import re
import subprocess
from typing import Any
import zipfile

import psutil

from engine.constants import (
    APP_BUILD,
    APP_VERSION,
    CONFLICTING_SOFTWARE_SIGNATURES,
    is_process_elevated,
)
from engine.models import utc_now_iso

SENSITIVE_KEY_PATTERNS = (
    "password",
    "password_ref",
    "token",
    "bearer",
    "secret",
    "dpapi",
    "authorization",
    "password_hash",
)

BEARER_REGEX = re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.=]{8,}", re.IGNORECASE)
TOKEN_HEX_REGEX = re.compile(r"\b[0-9a-fA-F]{48,}\b")
INLINE_SECRET_REGEX = re.compile(
    r"((?:password|passwd|pwd|secret|token)\s*[:=]\s*)([^\s,;\"']+)",
    re.IGNORECASE,
)


def sanitize_value(obj: Any, extra_secrets: list[str] | None = None) -> Any:
    """Recursively scrub passwords, DPAPI blobs, Bearer tokens, and known vault secrets."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(pat in kl for pat in SENSITIVE_KEY_PATTERNS):
                cleaned[k] = "***REDACTED***"
            else:
                cleaned[k] = sanitize_value(v, extra_secrets=extra_secrets)
        return cleaned
    if isinstance(obj, list):
        return [sanitize_value(item, extra_secrets=extra_secrets) for item in obj]
    if isinstance(obj, str):
        s = BEARER_REGEX.sub(r"\1***REDACTED***", obj)
        s = INLINE_SECRET_REGEX.sub(r"\1***REDACTED***", s)
        s = TOKEN_HEX_REGEX.sub("***REDACTED_TOKEN***", s)
        for sec in extra_secrets or []:
            if sec and len(sec) >= 4 and sec in s:
                s = s.replace(sec, "***REDACTED***")
        return s
    return obj


def scan_conflicting_software(hvci_enabled: bool = False) -> list[dict[str, Any]]:
    """Scan live Windows processes and standard program dirs for known HydraDesk conflicting software."""
    findings: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    if hvci_enabled:
        findings.append(
            {
                "name": "Windows HVCI (Memory Integrity)",
                "severity": "warn",
                "source": "code_integrity",
                "reason_ru": "Включена «Целостность памяти» (HVCI). Установка неподписанных/тестовых драйверов ядра будет заблокирована.",
                "reason_en": "Windows Memory Integrity (HVCI) is enabled. Unsigned or test-signed kernel drivers cannot load.",
            }
        )

    try:
        for proc in psutil.process_iter(["name", "exe"]):
            pname = str(proc.info.get("name") or "").lower()
            pexe = str(proc.info.get("exe") or "").lower()
            for sig, info in CONFLICTING_SOFTWARE_SIGNATURES.items():
                if sig in pname or sig in pexe:
                    if info["name"] not in seen_names:
                        seen_names.add(info["name"])
                        findings.append(
                            {
                                "name": info["name"],
                                "severity": info["severity"],
                                "source": f"process:{pname}",
                                "reason_ru": info["reason_ru"],
                                "reason_en": info["reason_en"],
                            }
                        )
    except Exception:
        pass

    # Check common install paths for BeTwin / SoftXpand
    for root_env in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(root_env)
        if not root:
            continue
        for folder, key in (("BeTwin", "betwin"), ("SoftXpand", "softxpand")):
            if (Path(root) / folder).exists():
                info = CONFLICTING_SOFTWARE_SIGNATURES[key]
                if info["name"] not in seen_names:
                    seen_names.add(info["name"])
                    findings.append(
                        {
                            "name": info["name"],
                            "severity": info["severity"],
                            "source": f"path:{Path(root) / folder}",
                            "reason_ru": info["reason_ru"],
                            "reason_en": info["reason_en"],
                        }
                    )

    return findings


def build_diagnostics_bundle(
    data_dir: Path,
    config_dict: dict[str, Any],
    hardware_dict: dict[str, Any],
    driver_status: dict[str, Any],
    license_status: dict[str, Any],
    logs: list[dict[str, Any]],
    level: int = 3,
    request_type: str = "general",
    user_email: str = "",
    description: str = "",
    attachments: list[dict[str, Any]] | None = None,
    clipboard_text: str = "",
    clipboard_image_b64: str = "",
    out_path: str | Path | None = None,
    extra_secrets: list[str] | None = None,
) -> dict[str, Any]:
    """Build 5-level HydraDesk Technical Report ZIP (1=basic_hydra .. 5=debug_minidumps), strictly sanitized."""
    level = max(1, min(5, int(level)))
    reports_dir = data_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    if out_path:
        zip_path = Path(out_path).expanduser().resolve()
    else:
        stamp = utc_now_iso().replace(":", "-").replace("+", "_")
        zip_path = reports_dir / f"HYDRA-Report-L{level}-{stamp}.zip"
    zip_path.parent.mkdir(parents=True, exist_ok=True)

    included_files: list[str] = []

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # Level 1+: Basic HydraDesk info (request metadata, sanitized config, hardware snapshot, logs, drivers)
        summary = {
            "report_generated_at": utc_now_iso(),
            "app_version": APP_VERSION,
            "app_build": APP_BUILD,
            "level": level,
            "request_type": request_type,
            "user_email": user_email,
            "description": sanitize_value(description, extra_secrets=extra_secrets),
            "elevated": is_process_elevated(),
            "conflicting_software": scan_conflicting_software(
                hvci_enabled=bool(driver_status.get("preflight", {}).get("hvci_enabled"))
            ),
        }
        zf.writestr("01_basic_hydra/support_request.json", json.dumps(summary, indent=2, ensure_ascii=False))
        zf.writestr(
            "01_basic_hydra/config_sanitized.json",
            json.dumps(sanitize_value(config_dict, extra_secrets=extra_secrets), indent=2, ensure_ascii=False),
        )
        zf.writestr(
            "01_basic_hydra/hardware_snapshot.json",
            json.dumps(sanitize_value(hardware_dict, extra_secrets=extra_secrets), indent=2, ensure_ascii=False),
        )
        zf.writestr(
            "01_basic_hydra/drivers_status.json",
            json.dumps(sanitize_value(driver_status, extra_secrets=extra_secrets), indent=2, ensure_ascii=False),
        )
        zf.writestr(
            "01_basic_hydra/recent_logs.json",
            json.dumps(sanitize_value(logs, extra_secrets=extra_secrets), indent=2, ensure_ascii=False),
        )
        included_files.extend(
            [
                "01_basic_hydra/support_request.json",
                "01_basic_hydra/config_sanitized.json",
                "01_basic_hydra/hardware_snapshot.json",
                "01_basic_hydra/drivers_status.json",
                "01_basic_hydra/recent_logs.json",
            ]
        )

        # Level 2+: License info (always masked keys & sanitized)
        if level >= 2:
            zf.writestr(
                "02_license_info/license_status.json",
                json.dumps(sanitize_value(license_status), indent=2, ensure_ascii=False),
            )
            included_files.append("02_license_info/license_status.json")

        # Level 3+: Basic System Information (OS, CPU, RAM, disks, uptime, systeminfo summary)
        if level >= 3:
            vm = psutil.virtual_memory()
            basic_sys = {
                "hostname": platform.node(),
                "os": platform.platform(),
                "machine": platform.machine(),
                "python": platform.python_version(),
                "cpu_count_logical": os.cpu_count(),
                "cpu_count_physical": psutil.cpu_count(logical=False),
                "memory_total_mb": round(vm.total / (1024 * 1024), 1),
                "memory_available_mb": round(vm.available / (1024 * 1024), 1),
                "boot_time": datetime.fromtimestamp(psutil.boot_time(), tz=timezone.utc).isoformat(),
            }
            zf.writestr(
                "03_basic_sysinfo/sysinfo_summary.json",
                json.dumps(basic_sys, indent=2, ensure_ascii=False),
            )
            included_files.append("03_basic_sysinfo/sysinfo_summary.json")

        # Level 4+: Detailed System Information (processes, services, driver list)
        if level >= 4:
            procs = []
            for p in psutil.process_iter(["pid", "name", "username"]):
                try:
                    procs.append(p.info)
                except Exception:
                    pass
            zf.writestr(
                "04_detailed_sysinfo/processes.json",
                json.dumps(sanitize_value(procs[:300]), indent=2, ensure_ascii=False),
            )
            included_files.append("04_detailed_sysinfo/processes.json")

        # Level 5: Debug Minidumps metadata / recent <=7 days crash dumps (safe read-only)
        if level >= 5:
            minidump_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump"
            cutoff = datetime.now(timezone.utc) - timedelta(days=7)
            dump_records: list[dict[str, Any]] = []
            if minidump_dir.exists():
                try:
                    dmps = sorted(
                        minidump_dir.glob("*.dmp"),
                        key=lambda x: x.stat().st_mtime,
                        reverse=True,
                    )
                    for dmp in dmps[:3]:
                        mtime = datetime.fromtimestamp(dmp.stat().st_mtime, tz=timezone.utc)
                        if mtime < cutoff:
                            continue
                        dump_records.append(
                            {
                                "filename": dmp.name,
                                "size_bytes": dmp.stat().st_size,
                                "modified_at": mtime.isoformat(),
                            }
                        )
                        if dmp.stat().st_size <= 8 * 1024 * 1024:
                            try:
                                zf.write(dmp, arcname=f"05_debug_minidumps/{dmp.name}")
                                included_files.append(f"05_debug_minidumps/{dmp.name}")
                            except PermissionError:
                                dump_records[-1]["access_note"] = "Requires Administrator privileges to read"
                except Exception:
                    pass
            zf.writestr(
                "05_debug_minidumps/minidump_index.json",
                json.dumps(
                    {
                        "minidump_dir": str(minidump_dir),
                        "elevated": is_process_elevated(),
                        "dumps_found": dump_records,
                    },
                    indent=2,
                ),
            )
            included_files.append("05_debug_minidumps/minidump_index.json")

        # Optional user clipboard text / image & file attachments
        if clipboard_text.strip():
            zf.writestr("attachments/clipboard_note.txt", sanitize_value(clipboard_text, extra_secrets=extra_secrets))
            included_files.append("attachments/clipboard_note.txt")

        if clipboard_image_b64.strip():
            try:
                raw_b64 = clipboard_image_b64.split(",", 1)[-1]
                zf.writestr("attachments/clipboard_image.png", base64.b64decode(raw_b64))
                included_files.append("attachments/clipboard_image.png")
            except Exception:
                pass

        for idx, att in enumerate(attachments or [], start=1):
            att_name = Path(str(att.get("name") or f"attachment_{idx}.bin")).name
            if att.get("content_base64"):
                try:
                    raw = base64.b64decode(str(att["content_base64"]).split(",", 1)[-1])
                    zf.writestr(f"attachments/{att_name}", raw)
                    included_files.append(f"attachments/{att_name}")
                except Exception:
                    pass
            elif att.get("content") is not None:
                c_str = str(att["content"])
                if c_str.startswith("data:") and ";base64," in c_str:
                    try:
                        raw = base64.b64decode(c_str.split(";base64,", 1)[1])
                        zf.writestr(f"attachments/{att_name}", raw)
                        included_files.append(f"attachments/{att_name}")
                    except Exception:
                        pass
                else:
                    zf.writestr(f"attachments/{att_name}", sanitize_value(c_str))
                    included_files.append(f"attachments/{att_name}")
            elif att.get("path"):
                p = Path(str(att["path"]))
                if p.exists() and p.is_file() and p.stat().st_size <= 10 * 1024 * 1024:
                    # Never allow exfiltrating vault.dpapi or auth.token
                    if p.name.lower() in ("vault.dpapi", "auth.token"):
                        continue
                    zf.write(p, arcname=f"attachments/{att_name}")
                    included_files.append(f"attachments/{att_name}")

    return {
        "ok": True,
        "path": str(zip_path),
        "report_path": str(zip_path),
        "filename": zip_path.name,
        "size_bytes": zip_path.stat().st_size,
        "level": level,
        "included_files": included_files,
        "sanitized": True,
    }


def create_system_restore_point(description: str = "HydraDesk Control Configuration Checkpoint") -> dict[str, Any]:
    """Create a Windows System Restore Point via Checkpoint-Computer when elevated."""
    elevated = is_process_elevated()
    safe_desc = re.sub(r"[\"'`$]", "", description)[:80] or "HydraDesk Control Checkpoint"
    ps_cmd = f"Checkpoint-Computer -Description '{safe_desc}' -RestorePointType 'MODIFY_SETTINGS'"

    if not elevated:
        return {
            "ok": True,
            "executed": False,
            "requires_elevation": True,
            "command": f"powershell -Command \"{ps_cmd}\"",
            "message_ru": (
                "Создание точки восстановления Windows требует запуска с правами администратора."
            ),
            "message_en": (
                "Creating a Windows System Restore Point requires Administrator privileges."
            ),
        }

    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return {
            "ok": proc.returncode == 0,
            "executed": True,
            "requires_elevation": False,
            "returncode": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }
    except Exception as exc:
        return {"ok": False, "executed": False, "error": str(exc)}
