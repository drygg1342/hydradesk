"""Local HydraDesk-parity Licensing, HMAC-SHA256 key activation, deactivation, history & Master License."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import threading
from typing import Any

from engine.constants import APP_BUILD, APP_VERSION, TRANSFERS_PER_YEAR_LIMIT, is_process_elevated
from engine.models import LicenseKeyRecord, LicenseState, MasterLicenseRecord, utc_now_iso

_HMAC_SECRET = b"HydraDesk-LocalLicense-HMAC-Key-v1.0"

TIER_SPECS: dict[str, dict[str, Any]] = {
    "OPEN_PRO12": {"label": "Open/Local Pro-12", "seats": 12, "days": None},
    "PRO12": {"label": "HydraDesk Pro-12", "seats": 12, "days": None},
    "PRO6": {"label": "HydraDesk Pro-6", "seats": 6, "days": None},
    "PRO2": {"label": "HydraDesk Pro-2", "seats": 2, "days": None},
    "HOME2": {"label": "HydraDesk Home-2", "seats": 2, "days": 365},
    "ANNUAL": {"label": "HydraDesk Annual-6", "seats": 6, "days": 365},
    "TRIAL14": {"label": "HydraDesk Trial-14", "seats": 12, "days": 14},
    "USB12": {"label": "HydraDesk USB-12", "seats": 12, "days": None},
}


def _sign_payload(tier: str, body: str) -> str:
    mac = hmac.new(_HMAC_SECRET, f"{tier}:{body}".encode("utf-8"), hashlib.sha256).hexdigest().upper()
    return mac[:4]


def generate_signed_key(tier: str = "PRO12") -> str:
    """Generate a real HMAC-SHA256 signed local key: HYDRA-<TIER>-XXXX-XXXX-<SIG4>."""
    t = tier.upper().strip()
    if t not in TIER_SPECS or t == "OPEN_PRO12":
        t = "PRO12"
    g1 = secrets.token_hex(2).upper()
    g2 = secrets.token_hex(2).upper()
    sig = _sign_payload(t, f"{g1}-{g2}")
    return f"HYDRA-{t}-{g1}-{g2}-{sig}"


def verify_signed_key(key: str) -> tuple[bool, str, str]:
    """Validate format and HMAC signature of HYDRA-<TIER>-XXXX-XXXX-XXXX key."""
    norm = (key or "").strip().upper()
    m = re.match(r"^HYDRA-(PRO12|PRO6|PRO2|HOME2|ANNUAL|TRIAL14|USB12)-([0-9A-F]{4})-([0-9A-F]{4})-([0-9A-F]{4})$", norm)
    if not m:
        return False, "", "Invalid key format. Expected HYDRA-PRO12-XXXX-XXXX-XXXX (or PRO6/PRO2/HOME2/TRIAL14)."
    tier, g1, g2, sig = m.groups()
    expected = _sign_payload(tier, f"{g1}-{g2}")
    if not hmac.compare_digest(sig, expected):
        return False, "", "Key signature verification failed."
    return True, tier, ""


def mask_license_key(key: str) -> str:
    parts = key.split("-")
    if len(parts) == 5:
        return f"{parts[0]}-{parts[1]}-{parts[2]}-****-{parts[4]}"
    if len(key) > 8:
        return key[:4] + "****" + key[-4:]
    return "****"


class LicenseManager:
    """Manages local Open/Local Pro-12 license state, HMAC key activations, deactivations & master packages."""

    def __init__(self, data_dir: Path, installation_id: str, hwid: str) -> None:
        self._path = data_dir / "license.json"
        self._master_path = data_dir / "master_license.json"
        self._lock = threading.RLock()
        self._installation_id = installation_id
        self._hwid = hwid
        self._state = self._load_or_init()

    def _load_or_init(self) -> LicenseState:
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                st = LicenseState.model_validate(raw)
                st.installation_id = self._installation_id
                st.hwid = self._hwid
                self._recompute_summary(st)
                return st
            except Exception:
                pass
        st = LicenseState(
            installation_id=self._installation_id,
            hwid=self._hwid,
            tier="OPEN_PRO12",
            label="Open/Local Pro-12",
            max_seats=12,
            permanent_seats=12,
        )
        self._save(st)
        return st

    def _save(self, st: LicenseState) -> None:
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(st.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(self._path)

    def _recompute_summary(self, st: LicenseState) -> None:
        now = datetime.now(timezone.utc)
        active_keys: list[LicenseKeyRecord] = []
        for k in st.keys:
            if k.status == "active" and k.expires_at:
                try:
                    exp = datetime.fromisoformat(k.expires_at)
                    if exp < now:
                        k.status = "expired"
                except Exception:
                    pass
            if k.status == "active":
                active_keys.append(k)

        if not active_keys:
            # Default out-of-the-box Open/Local Pro-12 unlimited mode (never locks out users!)
            st.tier = "OPEN_PRO12"
            st.mode = "open_local"
            st.label = "Open/Local Pro-12"
            st.max_seats = 12
            st.permanent_seats = 12
            st.expires_at = None
            st.days_remaining = None
            st.trial_days_left = None
            st.master_license_active = bool(st.master_license and st.master_license.active)
            return

        total_seats = 0
        perm_seats = 0
        soonest_exp: datetime | None = None
        top_tier = active_keys[-1].tier

        for k in active_keys:
            total_seats += k.seats
            if not k.expires_at:
                perm_seats += k.seats
            else:
                try:
                    dt = datetime.fromisoformat(k.expires_at)
                    if soonest_exp is None or dt < soonest_exp:
                        soonest_exp = dt
                except Exception:
                    pass

        st.tier = top_tier
        st.mode = "trial" if top_tier == "TRIAL14" else ("annual" if top_tier in ("ANNUAL", "HOME2") else "pro")
        st.label = TIER_SPECS.get(top_tier, {}).get("label", top_tier)
        st.max_seats = min(12, max(2, total_seats))
        st.permanent_seats = min(12, perm_seats)
        st.master_license_active = bool(st.master_license and st.master_license.active)
        if soonest_exp and perm_seats == 0:
            st.expires_at = soonest_exp.isoformat(timespec="seconds")
            st.days_remaining = max(0, (soonest_exp - now).days)
            st.trial_days_left = st.days_remaining
        else:
            st.expires_at = None
            st.days_remaining = None
            st.trial_days_left = None

    def get_status(self, reveal_full_keys: bool | None = None) -> dict[str, Any]:
        with self._lock:
            self._recompute_summary(self._state)
            data = self._state.model_dump(mode="json")
            can_reveal = is_process_elevated() if reveal_full_keys is None else reveal_full_keys
            if not can_reveal:
                for k in data.get("keys", []):
                    k["key"] = k["masked_key"]
            return data

    def activate(
        self,
        key: str = "",
        tier: str | None = None,
        client_name: str = "",
        client_email: str = "",
        generate_local: bool = False,
    ) -> dict[str, Any]:
        """Activate a supplied HMAC key, start a Trial-14, or generate a fresh local signed key."""
        with self._lock:
            if generate_local or (not key and tier):
                use_tier = (tier or "PRO12").upper()
                key = generate_signed_key(use_tier)

            ok, parsed_tier, err = verify_signed_key(key)
            if not ok:
                return {"ok": False, "error": err}

            norm_key = key.strip().upper()
            for existing in self._state.keys:
                if existing.key == norm_key and existing.status == "active":
                    return {"ok": False, "error": "This license key is already active on this PC."}

            spec = TIER_SPECS[parsed_tier]
            expires_at: str | None = None
            if spec["days"] is not None:
                expires_at = (datetime.now(timezone.utc) + timedelta(days=int(spec["days"]))).isoformat(
                    timespec="seconds"
                )

            c_name = client_name.strip() or self._state.client_name
            c_email = client_email.strip() or self._state.client_email
            self._state.client_name = c_name
            self._state.client_email = c_email

            rec = LicenseKeyRecord(
                key=norm_key,
                masked_key=mask_license_key(norm_key),
                tier=parsed_tier,  # type: ignore[arg-type]
                seats=int(spec["seats"]),
                client_name=c_name,
                client_email=c_email,
                expires_at=expires_at,
                transfers_used=0,
                transfers_limit=TRANSFERS_PER_YEAR_LIMIT,
                status="active",
            )
            self._state.keys.append(rec)
            self._recompute_summary(self._state)
            self._save(self._state)
            lic_dict = self.get_status()
            return {
                **lic_dict,
                "ok": True,
                "generated_key": norm_key,
                "record": rec.model_dump(mode="json"),
                "license": lic_dict,
            }

    def deactivate(
        self,
        key_ids: list[str] | None = None,
        email: str = "",
        reason: str = "",
    ) -> dict[str, Any]:
        """Deactivate selected active keys and increment their transfer counter (4/year limit)."""
        with self._lock:
            targets = set(key_ids or [])
            deactivated: list[dict[str, Any]] = []
            errors: list[str] = []

            for k in self._state.keys:
                if k.status != "active":
                    continue
                if targets and k.id not in targets and k.key not in targets and k.masked_key not in targets:
                    continue
                if k.transfers_used >= k.transfers_limit:
                    errors.append(
                        f"Key {k.masked_key} reached its annual transfer limit ({k.transfers_limit}/year)."
                    )
                    continue
                k.status = "deactivated"
                k.transfers_used += 1
                k.deactivated_at = utc_now_iso()
                k.deactivation_reason = reason or "License transfer"
                deactivated.append(k.model_dump(mode="json"))

            if email.strip():
                self._state.client_email = email.strip()

            self._recompute_summary(self._state)
            self._save(self._state)
            lic_dict = self.get_status()
            return {
                **lic_dict,
                "ok": len(deactivated) > 0 or not errors,
                "deactivated": deactivated,
                "errors": errors,
                "license": lic_dict,
            }

    def clear_licenses(self) -> dict[str, Any]:
        """Clear all stored license records and master license (reverts cleanly to Open/Local Pro-12)."""
        with self._lock:
            cleared_count = len(self._state.keys)
            self._state.keys.clear()
            self._state.master_license = None
            if self._master_path.exists():
                try:
                    self._master_path.unlink()
                except OSError:
                    pass
            self._recompute_summary(self._state)
            self._save(self._state)
            lic_dict = self.get_status()
            return {
                **lic_dict,
                "ok": True,
                "cleared_keys": cleared_count,
                "license": lic_dict,
            }

    def make_master_license(
        self,
        package_id: str = "",
        password: str = "",
        seats: int = 12,
    ) -> dict[str, Any]:
        """Create Master License package record (`hydractl --make-master` / `gui_masterform`)."""
        with self._lock:
            pkg = (package_id or "").strip().upper() or generate_signed_key("PRO12")
            pwd_hash = (
                hashlib.sha256(f"HYDRA-MHydraDesk:{password}".encode("utf-8")).hexdigest()
                if password
                else ""
            )
            rec = MasterLicenseRecord(
                package_id=pkg,
                password_hash=pwd_hash,
                has_password=bool(password),
                hwid_bound=self._hwid,
                seats=max(2, min(12, int(seats))),
                active=True,
            )
            self._state.master_license = rec
            self._save(self._state)
            self._master_path.write_text(
                json.dumps(rec.model_dump(mode="json"), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            return {
                "ok": True,
                "master_license": rec.model_dump(mode="json"),
                "file_path": str(self._master_path),
            }

    def export_history_text(self) -> str:
        """Format HydraDesk `gui_mykeys` human-readable `.txt` export."""
        with self._lock:
            lines = [
                f"HydraDesk Control — Activation History Export ({utc_now_iso()})",
                f"Installation ID: {self._state.installation_id}",
                f"Hardware Fingerprint (HWID): {self._state.hwid}",
                f"Active Tier: {self._state.label} ({self._state.max_seats} workplaces)",
                f"Client: {self._state.client_name} <{self._state.client_email}>",
                "-" * 72,
            ]
            if not self._state.keys:
                lines.append("Mode: Open/Local Pro-12 (built-in unlimited local license, up to 12 seats)")
            for k in self._state.keys:
                lines.append(
                    f"[{k.status.upper()}] {k.masked_key} | Tier={k.tier} | Seats={k.seats} "
                    f"| Activated={k.activated_at} | Expires={k.expires_at or 'Never'} "
                    f"| Transfers={k.transfers_used}/{k.transfers_limit}"
                )
            return "\n".join(lines) + "\n"

    def check_updates(self) -> dict[str, Any]:
        """Return version & changelog details matching HydraDesk `gui_updateinfo` (no external network required)."""
        changelog_lines = [
            f"HydraDesk Control v{APP_VERSION} ({APP_BUILD})",
            "Full Windows 10/11 x64 support (User-Mode Runtime + WDK 10 Kernel Suite)",
            "Dark Slate theme, HydraDesk Classic Fusion, instant RU/EN localization",
            "GPU multi-monitor conflict auto-resolution & forced video output binding",
            "Independent Multi-Cursor engine, Split-Monitor (2x1/1x2/2x2), WASAPI PolicyConfig",
            "Windows Update stability guard & enhanced System Tray actions",
        ]
        return {
            "ok": True,
            "current_version": APP_VERSION,
            "current_build": APP_BUILD,
            "latest_version": APP_VERSION,
            "up_to_date": True,
            "update_available": False,
            "release_date": "2026-12-06",
            "website": "https://github.com/drygg1342/hydradeskru",
            "changelog": changelog_lines,
            "changelog_ru": (
                f"HydraDesk Control v{APP_VERSION} ({APP_BUILD}):\n"
                "• Полная поддержка Windows 10/11 x64 (User-Mode Runtime + WDK 10 Kernel Suite)\n"
                "• Тёмная тема (Dark Slate), классический HydraDesk Fusion, быстрый переключатель RU/EN\n"
                "• Обнаружение конфликтов разделённого GPU и привязка дисплеев к видеовыходам\n"
                "• Независимый Multi-Cursor движок, Split-Monitor (2x1/1x2/2x2), WASAPI PolicyConfig\n"
                "• Защита обновлений Windows и расширенные действия системного трея"
            ),
            "changelog_en": "\n".join(f"• {line}" for line in changelog_lines),
        }
