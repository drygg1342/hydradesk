"""Shared constants, paths, and runtime defaults for HydraDesk Control."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

APP_NAME = "HydraDesk Control"
APP_NAME_RU = "Пульт HydraDesk"
APP_VERSION = "1.0.0"
APP_BUILD = "1.0.0-x64"
CONFIG_SCHEMA_VERSION = 1

DEFAULT_HTTP_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 47821
DEFAULT_PIPE_NAME = "HydraDeskIPC"
SERVICE_NAME = "HydraDeskSvc"
SERVICE_DISPLAY_NAME = "HydraDesk Control Multiseat Service"
SERVICE_DESCRIPTION = (
    "Manages HydraDesk Control multiseat workplaces, hardware isolation, "
    "input routing, audio switching, CPU affinity, and local IPC."
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
UI_DIST_DIR = PROJECT_ROOT / "ui" / "dist"
DRIVERS_DIR = PROJECT_ROOT / "drivers"
DRIVERS_SCRIPTS_DIR = DRIVERS_DIR / "scripts"

MAX_SEATS = 12
MIN_SEATS = 2
TRANSFERS_PER_YEAR_LIMIT = 4

# HydraDesk prohibited input switcher keys (Ctrl+<key>)
PROHIBITED_SWITCH_KEYS: frozenset[str] = frozenset(
    {"C", "V", "X", "Z", "S", "A", "P", "F4", "TAB", "ESC", "ESCAPE", "DEL", "DELETE"}
)

# Fields that require OS reboot in Kernel mode (or always for graphics/driver flags)
REBOOT_REQUIRED_PATHS: frozenset[str] = frozenset(
    {
        "special_settings.special_graphics_modes",
        "special_settings.support_display_only_devices",
        "special_settings.oldboot",
        "special_settings.chkLevel100",
        "special_settings.disableFSF",
        "special_settings.enableFSF",
        "general.hydra_logon_background",
        "general.admin_only_settings",
    }
)

KERNEL_ONLY_REBOOT_PATHS: frozenset[str] = frozenset(
    {
        "general.hydra_enabled",
        "hotkeys.switch_input_key",
        "hotkeys.switch_input_enabled",
    }
)

# Known conflicting software / drivers documented in HydraDesk FAQ
CONFLICTING_SOFTWARE_SIGNATURES: dict[str, dict[str, str]] = {
    "avp.exe": {
        "name": "Kaspersky Security",
        "severity": "warn",
        "reason_ru": "Функция «Безопасный ввод данных» Kaspersky может дублировать нажатия клавиш между рабочими местами.",
        "reason_en": "Kaspersky Secure Data Input may duplicate keystrokes across workplaces.",
    },
    "betwin": {
        "name": "BeTwin Multiseat",
        "severity": "error",
        "reason_ru": "Конфликтующее программное обеспечение для нескольких рабочих мест (BeTwin).",
        "reason_en": "Competing multiseat software (BeTwin) conflicts with HydraDesk.",
    },
    "softxpand": {
        "name": "SoftXpand Multiseat",
        "severity": "error",
        "reason_ru": "Конфликтующее программное обеспечение для нескольких рабочих мест (SoftXpand).",
        "reason_en": "Competing multiseat software (SoftXpand) conflicts with HydraDesk.",
    },
    "msiafterburner.exe": {
        "name": "MSI Afterburner",
        "severity": "warn",
        "reason_ru": "Оверлеи MSI Afterburner / RivaTuner могут вызывать мерцание или сбои на разделённых GPU.",
        "reason_en": "MSI Afterburner / RivaTuner overlays may cause flickering or crashes on shared GPUs.",
    },
    "rtss.exe": {
        "name": "RivaTuner Statistics Server",
        "severity": "warn",
        "reason_ru": "RivaTuner Statistics Server может конфликтовать с переключением курсоров и полноэкранными режимами.",
        "reason_en": "RivaTuner Statistics Server may conflict with multi-seat cursors and fullscreen modes.",
    },
}


def is_process_elevated() -> bool:
    """Return True when current Windows process token has Administrator elevation."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def resolve_data_dir(override: str | Path | None = None) -> Path:
    """Resolve persistent data directory (%PROGRAMDATA% when elevated, %LOCALAPPDATA% otherwise)."""
    if override:
        base = Path(override).expanduser().resolve()
    elif os.environ.get("HYDRADESK_DATA_DIR"):
        base = Path(os.environ["HYDRADESK_DATA_DIR"]).expanduser().resolve()
    elif is_process_elevated():
        program_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
        base = Path(program_data) / "HydraDesk"
    else:
        local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        base = Path(local_app_data) / "HydraDesk"
    base.mkdir(parents=True, exist_ok=True)
    return base


def pipe_full_path(pipe_name: str = DEFAULT_PIPE_NAME) -> str:
    """Return full Win32 Named Pipe path."""
    cleaned = pipe_name.strip()
    if cleaned.lower().startswith("\\\\.\\pipe\\"):
        return cleaned
    return f"\\\\.\\pipe\\{cleaned}"
