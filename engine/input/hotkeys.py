"""Global hotkey detection (Ctrl+F12 input switch, Ctrl+Alt+L lock, Ctrl+Alt+F12 emergency reset)."""

from __future__ import annotations

import threading
import time
from typing import Callable

from engine.constants import PROHIBITED_SWITCH_KEYS
from engine.models import HotkeySettings

# Standard Win32 VK codes and Set-1 make scancodes
VK_CONTROL = 0x11
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_MENU = 0x12  # Alt
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_SHIFT = 0x10
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1

KEY_NAME_TO_VK: dict[str, tuple[int, int]] = {
    "F1": (0x70, 0x3B),
    "F2": (0x71, 0x3C),
    "F3": (0x72, 0x3D),
    "F4": (0x73, 0x3E),
    "F5": (0x74, 0x3F),
    "F6": (0x75, 0x40),
    "F7": (0x76, 0x41),
    "F8": (0x77, 0x42),
    "F9": (0x78, 0x43),
    "F10": (0x79, 0x44),
    "F11": (0x7A, 0x57),
    "F12": (0x7B, 0x58),
    "HOME": (0x24, 0x47),
    "END": (0x23, 0x4F),
    "INSERT": (0x2D, 0x52),
    "PAGEUP": (0x21, 0x49),
    "PAGEDOWN": (0x22, 0x51),
    "SCROLL": (0x91, 0x46),
    "PAUSE": (0x13, 0x45),
    "NUMPAD0": (0x60, 0x52),
    "NUMPAD1": (0x61, 0x4F),
    "NUMPAD2": (0x62, 0x50),
    "NUMPAD3": (0x63, 0x51),
    "NUMPAD4": (0x64, 0x4B),
    "NUMPAD5": (0x65, 0x4C),
    "NUMPAD6": (0x66, 0x4D),
    "NUMPAD7": (0x67, 0x47),
    "NUMPAD8": (0x68, 0x48),
    "NUMPAD9": (0x69, 0x49),
    "SPACE": (0x20, 0x39),
    "TAB": (0x09, 0x0F),
    "ESC": (0x1B, 0x01),
    "ESCAPE": (0x1B, 0x01),
    "DEL": (0x2E, 0x53),
    "DELETE": (0x2E, 0x53),
}

# Add A-Z and 0-9
for _ch_code in range(ord("A"), ord("Z") + 1):
    KEY_NAME_TO_VK[chr(_ch_code)] = (_ch_code, 0)
for _d_code in range(ord("0"), ord("9") + 1):
    KEY_NAME_TO_VK[chr(_d_code)] = (_d_code, 0)


def normalize_key_name(key: str) -> str:
    return (key or "").strip().upper().replace(" ", "")


def is_key_prohibited(key: str) -> bool:
    """Return True if key is forbidden for HydraDesk Ctrl+<Key> input switcher."""
    norm = normalize_key_name(key)
    if not norm:
        return False
    return norm in PROHIBITED_SWITCH_KEYS


def validate_switch_key(key: str) -> tuple[bool, str]:
    norm = normalize_key_name(key)
    if not norm:
        return True, ""
    if norm in PROHIBITED_SWITCH_KEYS:
        return (
            False,
            f"Key 'Ctrl+{norm}' is prohibited by HydraDesk rules (conflicts with Windows shortcuts).",
        )
    if norm not in KEY_NAME_TO_VK:
        return False, f"Unsupported hotkey '{key}'."
    return True, ""


def key_name_to_vk_and_scancode(key: str) -> tuple[int, int]:
    norm = normalize_key_name(key)
    return KEY_NAME_TO_VK.get(norm, (0x7B, 0x58))


def parse_combo(combo: str) -> tuple[set[str], int]:
    """Parse 'Ctrl+Alt+L' into ({'CTRL', 'ALT'}, vk_code)."""
    parts = [p.strip().upper() for p in (combo or "").split("+") if p.strip()]
    mods: set[str] = set()
    vkey = 0
    for part in parts:
        if part in ("CTRL", "CONTROL"):
            mods.add("CTRL")
        elif part in ("ALT", "MENU"):
            mods.add("ALT")
        elif part == "SHIFT":
            mods.add("SHIFT")
        else:
            vkey, _ = key_name_to_vk_and_scancode(part)
    return mods, vkey


class HotkeyEngine:
    """Tracks modifier states per physical keyboard and triggers HydraDesk global hotkeys."""

    def __init__(
        self,
        settings: HotkeySettings | None = None,
        on_switch_input: Callable[[str], None] | None = None,
        on_lock_toggle: Callable[[str], None] | None = None,
        on_emergency_reset: Callable[[str], None] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._settings = settings or HotkeySettings()
        self._on_switch_input = on_switch_input
        self._on_lock_toggle = on_lock_toggle
        self._on_emergency_reset = on_emergency_reset
        # Per-device pressed modifier state
        self._pressed_mods: dict[str, set[str]] = {}
        self._last_trigger: dict[str, float] = {}

    def update_settings(self, settings: HotkeySettings) -> None:
        with self._lock:
            self._settings = settings.model_copy(deep=True)

    def handle_key_event(self, device_id: str, vkey: int, is_key_up: bool) -> str | None:
        """Process raw key event from a physical keyboard; returns triggered action name or None."""
        with self._lock:
            mods = self._pressed_mods.setdefault(device_id, set())

            if vkey in (VK_CONTROL, VK_LCONTROL, VK_RCONTROL):
                if is_key_up:
                    mods.discard("CTRL")
                else:
                    mods.add("CTRL")
                return None
            if vkey in (VK_MENU, VK_LMENU, VK_RMENU):
                if is_key_up:
                    mods.discard("ALT")
                else:
                    mods.add("ALT")
                return None
            if vkey in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
                if is_key_up:
                    mods.discard("SHIFT")
                else:
                    mods.add("SHIFT")
                return None

            if is_key_up:
                return None

            now = time.monotonic()

            # 1. Emergency Reset (always checked first! Default Ctrl+Alt+F12)
            em_mods, em_vk = parse_combo(self._settings.emergency_reset_combo or "Ctrl+Alt+F12")
            if em_vk and vkey == em_vk and em_mods.issubset(mods):
                if now - self._last_trigger.get("emergency_reset", 0.0) >= 0.4:
                    self._last_trigger["emergency_reset"] = now
                    cb = self._on_emergency_reset
                    if cb:
                        threading.Thread(target=cb, args=(device_id,), daemon=True).start()
                    return "emergency_reset"

            # 2. Seat Lock Toggle (Default Ctrl+Alt+L)
            lk_mods, lk_vk = parse_combo(self._settings.lock_input_combo or "Ctrl+Alt+L")
            if lk_vk and vkey == lk_vk and lk_mods.issubset(mods):
                if now - self._last_trigger.get("lock_toggle", 0.0) >= 0.4:
                    self._last_trigger["lock_toggle"] = now
                    cb = self._on_lock_toggle
                    if cb:
                        threading.Thread(target=cb, args=(device_id,), daemon=True).start()
                    return "lock_toggle"

            # 3. Input Switcher (Default Ctrl+F12)
            if self._settings.switch_input_enabled and self._settings.switch_input_key:
                sw_key = normalize_key_name(self._settings.switch_input_key)
                if sw_key and not is_key_prohibited(sw_key):
                    sw_vk, _ = key_name_to_vk_and_scancode(sw_key)
                    req_mods = {m.strip().upper() for m in self._settings.switch_input_modifiers}
                    if not req_mods:
                        req_mods = {"CTRL"}
                    # Ensure Ctrl+Alt+F12 doesn't also fire plain Ctrl+F12
                    if vkey == sw_vk and req_mods == mods:
                        if now - self._last_trigger.get("switch_input", 0.0) >= 0.35:
                            self._last_trigger["switch_input"] = now
                            cb = self._on_switch_input
                            if cb:
                                threading.Thread(target=cb, args=(device_id,), daemon=True).start()
                            return "switch_input"

            return None
