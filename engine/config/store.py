"""Transactional Config Store: Draft/Apply/Cancel, Diff, Profiles, .hdbak Backup, Custom Icons."""

from __future__ import annotations

import base64
import copy
import json
from pathlib import Path
import re
import threading
from typing import Any
import zipfile

from engine.constants import KERNEL_ONLY_REBOOT_PATHS, REBOOT_REQUIRED_PATHS
from engine.input.hotkeys import validate_switch_key
from engine.models import HydraConfig, ConfigDiffItem, utc_now_iso


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge `patch` into a copy of `base` (lists and non-dicts replace cleanly)."""
    result = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = copy.deepcopy(v)
    return result


def _flatten_dict(data: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(data, dict):
        for k, v in data.items():
            p = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and v:
                out.update(_flatten_dict(v, p))
            else:
                out[p] = v
    else:
        out[prefix] = data
    return out


def _compute_diffs(saved: dict[str, Any], current: dict[str, Any], runtime_mode: str = "usermode") -> list[ConfigDiffItem]:
    flat_saved = _flatten_dict(saved)
    flat_cur = _flatten_dict(current)
    all_keys = sorted(set(flat_saved.keys()) | set(flat_cur.keys()))
    diffs: list[ConfigDiffItem] = []

    for path in all_keys:
        if path in ("installation_id", "hardware_fingerprint", "schema_version"):
            continue
        in_s = path in flat_saved
        in_c = path in flat_cur
        val_s = flat_saved.get(path)
        val_c = flat_cur.get(path)
        if in_s and in_c and val_s == val_c:
            continue
        status = "changed" if (in_s and in_c) else ("added" if in_c else "removed")
        category = path.split(".", 1)[0]
        req_reboot = path in REBOOT_REQUIRED_PATHS or (
            runtime_mode == "kernel" and path in KERNEL_ONLY_REBOOT_PATHS
        )
        diffs.append(
            ConfigDiffItem(
                path=path,
                category=category,
                saved_value=val_s,
                current_value=val_c,
                status=status,  # type: ignore[arg-type]
                requires_reboot=req_reboot,
            )
        )
    return diffs


def _sanitize_profile_name(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ _\-]", "", (name or "").strip())
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        raise ValueError("Profile name cannot be empty.")
    return clean[:64]


class ConfigStore:
    """Manages transactional Draft / Apply / Cancel config staging, profiles, backups, and userimages."""

    def __init__(self, data_dir: Path, hwid: str = "") -> None:
        self._data_dir = data_dir
        self._config_path = data_dir / "config.json"
        self._profiles_dir = data_dir / "profiles"
        self._userimages_dir = data_dir / "userimages"
        self._backups_dir = data_dir / "backups"
        self._profiles_dir.mkdir(parents=True, exist_ok=True)
        self._userimages_dir.mkdir(parents=True, exist_ok=True)
        self._backups_dir.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._hwid = hwid
        self._committed: HydraConfig = self._load_or_create()
        self._draft: HydraConfig = self._committed.model_copy(deep=True)
        self._requires_reboot_committed = False

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    @property
    def userimages_dir(self) -> Path:
        return self._userimages_dir

    def _load_or_create(self) -> HydraConfig:
        if self._config_path.exists():
            try:
                raw = json.loads(self._config_path.read_text(encoding="utf-8"))
                cfg = HydraConfig.model_validate(raw)
                if self._hwid and not cfg.hardware_fingerprint:
                    cfg.hardware_fingerprint = self._hwid
                return cfg
            except Exception:
                pass
        cfg = HydraConfig(hardware_fingerprint=self._hwid)
        self._write_atomic(cfg)
        return cfg

    def _write_atomic(self, cfg: HydraConfig) -> None:
        tmp = self._config_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(cfg.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(self._config_path)

    def get_committed(self) -> HydraConfig:
        with self._lock:
            return self._committed.model_copy(deep=True)

    def get_draft(self) -> HydraConfig:
        with self._lock:
            return self._draft.model_copy(deep=True)

    def get_diff(
        self,
        against_profile: str | None = None,
        runtime_mode: str = "usermode",
    ) -> list[ConfigDiffItem]:
        with self._lock:
            if against_profile:
                prof_cfg = self.read_profile(against_profile)
                base_dict = prof_cfg.model_dump(mode="json")
            else:
                base_dict = self._committed.model_dump(mode="json")
            cur_dict = self._draft.model_dump(mode="json")
        return _compute_diffs(base_dict, cur_dict, runtime_mode=runtime_mode)

    def is_dirty(self) -> bool:
        with self._lock:
            return self._draft.model_dump(mode="json") != self._committed.model_dump(mode="json")

    def requires_reboot(self, runtime_mode: str = "usermode") -> bool:
        with self._lock:
            if self._requires_reboot_committed:
                return True
            diffs = self.get_diff(runtime_mode=runtime_mode)
            return any(d.requires_reboot for d in diffs)

    def get_state_payload(self, runtime_mode: str = "usermode") -> dict[str, Any]:
        with self._lock:
            diffs = self.get_diff(runtime_mode=runtime_mode)
            dirty = len(diffs) > 0
            req_reboot = self._requires_reboot_committed or any(d.requires_reboot for d in diffs)
            return {
                "committed": self._committed.model_dump(mode="json"),
                "draft": self._draft.model_dump(mode="json"),
                "dirty": dirty,
                "pending_count": len(diffs),
                "pending_changes": [d.model_dump(mode="json") for d in diffs],
                "requires_reboot": req_reboot,
            }

    def patch_draft(self, patch: dict[str, Any]) -> HydraConfig:
        """Deep-merge partial updates into staged draft (validates HydraDesk hotkey & schema rules)."""
        with self._lock:
            current_dict = self._draft.model_dump(mode="json")
            # Special handling for workplaces list patch (allow patching by workplace id)
            patch_copy = copy.deepcopy(patch)
            if "workplaces" in patch_copy and isinstance(patch_copy["workplaces"], list):
                existing_wps = {wp["id"]: wp for wp in current_dict.get("workplaces", [])}
                for wp_patch in patch_copy["workplaces"]:
                    if isinstance(wp_patch, dict) and "id" in wp_patch:
                        wid = int(wp_patch["id"])
                        if wid in existing_wps:
                            existing_wps[wid] = _deep_merge(existing_wps[wid], wp_patch)
                        else:
                            existing_wps[wid] = wp_patch
                patch_copy["workplaces"] = [existing_wps[k] for k in sorted(existing_wps.keys())]

            merged = _deep_merge(current_dict, patch_copy)

            # Validate HydraDesk hotkey restriction if modified
            hk = merged.get("hotkeys", {})
            if hk.get("switch_input_enabled") and hk.get("switch_input_key"):
                ok, err = validate_switch_key(str(hk["switch_input_key"]))
                if not ok:
                    raise ValueError(err)

            validated = HydraConfig.model_validate(merged)
            # Preserve immutable installation_id & hwid
            validated.installation_id = self._committed.installation_id
            validated.hardware_fingerprint = self._committed.hardware_fingerprint or self._hwid
            self._draft = validated
            return self._draft.model_copy(deep=True)

    def mutate_draft(self, mutator: Any) -> HydraConfig:
        """Apply an in-place Python callable mutator to a copy of the draft, validating cleanly."""
        with self._lock:
            draft_copy = self._draft.model_copy(deep=True)
            mutator(draft_copy)
            validated = HydraConfig.model_validate(draft_copy.model_dump(mode="json"))
            validated.installation_id = self._committed.installation_id
            validated.hardware_fingerprint = self._committed.hardware_fingerprint or self._hwid
            self._draft = validated
            return self._draft.model_copy(deep=True)

    def apply(self, runtime_mode: str = "usermode") -> dict[str, Any]:
        """Validate & commit staged draft atomically to config.json."""
        with self._lock:
            diffs = self.get_diff(runtime_mode=runtime_mode)
            if any(d.requires_reboot for d in diffs):
                self._requires_reboot_committed = True
            self._committed = self._draft.model_copy(deep=True)
            self._write_atomic(self._committed)
            return {
                "committed": self._committed.model_dump(mode="json"),
                "applied_changes": [d.model_dump(mode="json") for d in diffs],
                "dirty": False,
                "requires_reboot": self._requires_reboot_committed,
            }

    def commit_immediate(self, mutator: Any) -> HydraConfig:
        """Apply a runtime toggle directly to committed & draft independently without leaking unrelated staged edits."""
        with self._lock:
            committed_copy = self._committed.model_copy(deep=True)
            mutator(committed_copy)
            validated_committed = HydraConfig.model_validate(committed_copy.model_dump(mode="json"))
            validated_committed.installation_id = self._committed.installation_id
            validated_committed.hardware_fingerprint = self._committed.hardware_fingerprint or self._hwid

            draft_copy = self._draft.model_copy(deep=True)
            mutator(draft_copy)
            validated_draft = HydraConfig.model_validate(draft_copy.model_dump(mode="json"))
            validated_draft.installation_id = self._committed.installation_id
            validated_draft.hardware_fingerprint = self._committed.hardware_fingerprint or self._hwid

            self._committed = validated_committed
            self._draft = validated_draft
            self._write_atomic(self._committed)
            return self._committed.model_copy(deep=True)

    def cancel(self) -> HydraConfig:
        """Discard uncommitted draft changes and restore last committed config."""
        with self._lock:
            self._draft = self._committed.model_copy(deep=True)
            return self._draft.model_copy(deep=True)

    def reset_factory(self) -> HydraConfig:
        """Reset configuration to clean factory defaults (preserving installation_id and HWID)."""
        with self._lock:
            fresh = HydraConfig(
                installation_id=self._committed.installation_id,
                hardware_fingerprint=self._committed.hardware_fingerprint or self._hwid,
            )
            self._committed = fresh
            self._draft = fresh.model_copy(deep=True)
            self._requires_reboot_committed = False
            self._write_atomic(self._committed)
            return self._committed.model_copy(deep=True)

    # --- Hardware Profiles (profiles/*.json) ---

    def list_profiles(self) -> list[dict[str, Any]]:
        profiles: list[dict[str, Any]] = []
        for p in sorted(self._profiles_dir.glob("*.json")):
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                meta = raw.get("_profile_meta", {})
                cfg_data = raw.get("config", raw)
                profiles.append(
                    {
                        "name": meta.get("name") or p.stem,
                        "filename": p.name,
                        "created_at": meta.get("created_at", ""),
                        "description": meta.get("description", ""),
                        "seat_count": cfg_data.get("general", {}).get("seat_count", 2),
                    }
                )
            except Exception:
                continue
        return profiles

    def save_profile(self, name: str, description: str = "") -> dict[str, Any]:
        safe = _sanitize_profile_name(name)
        target = self._profiles_dir / f"{safe}.json"
        with self._lock:
            payload = {
                "_profile_meta": {
                    "name": safe,
                    "description": description,
                    "created_at": utc_now_iso(),
                    "schema_version": self._draft.schema_version,
                },
                "config": self._draft.model_dump(mode="json"),
            }
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload["_profile_meta"]

    def read_profile(self, name: str) -> HydraConfig:
        safe = _sanitize_profile_name(name)
        target = self._profiles_dir / f"{safe}.json"
        if not target.exists():
            raise FileNotFoundError(f"Profile '{safe}' not found.")
        raw = json.loads(target.read_text(encoding="utf-8"))
        cfg_data = raw.get("config", raw)
        return HydraConfig.model_validate(cfg_data)

    def load_profile_to_draft(self, name: str) -> HydraConfig:
        loaded = self.read_profile(name)
        with self._lock:
            loaded.installation_id = self._committed.installation_id
            loaded.hardware_fingerprint = self._committed.hardware_fingerprint or self._hwid
            self._draft = loaded
            return self._draft.model_copy(deep=True)

    def delete_profile(self, name: str) -> bool:
        safe = _sanitize_profile_name(name)
        target = self._profiles_dir / f"{safe}.json"
        if target.exists():
            target.unlink()
            return True
        return False

    # --- .hdbak ZIP Backup Export / Validated Import ---

    def export_backup(self, out_path: str | Path | None = None) -> Path:
        if out_path:
            target = Path(out_path).expanduser().resolve()
        else:
            stamp = utc_now_iso().replace(":", "-").replace("+", "_")
            target = self._backups_dir / f"HydraDesk-backup-{stamp}.hdbak"
        target.parent.mkdir(parents=True, exist_ok=True)

        with self._lock:
            cfg_json = json.dumps(self._committed.model_dump(mode="json"), indent=2, ensure_ascii=False)

        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("config.json", cfg_json)
            manifest = {
                "format": "hdbak-v1",
                "exported_at": utc_now_iso(),
                "installation_id": self._committed.installation_id,
                "profiles": [p.name for p in self._profiles_dir.glob("*.json")],
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            for prof in self._profiles_dir.glob("*.json"):
                zf.write(prof, arcname=f"profiles/{prof.name}")
            for img in self._userimages_dir.glob("*"):
                if img.is_file():
                    zf.write(img, arcname=f"userimages/{img.name}")
        return target

    def import_backup(self, backup_path: str | Path, apply_immediately: bool = False) -> dict[str, Any]:
        src = Path(backup_path).expanduser().resolve()
        if not src.exists():
            raise FileNotFoundError(f"Backup archive not found: {src}")

        restored_profiles = 0
        restored_icons = 0

        if zipfile.is_zipfile(src):
            with zipfile.ZipFile(src, "r") as zf:
                names = zf.namelist()
                if "config.json" not in names:
                    raise ValueError("Invalid .hdbak archive: missing config.json")
                cfg_raw = json.loads(zf.read("config.json").decode("utf-8"))
                cfg = HydraConfig.model_validate(cfg_raw)

                for member in names:
                    if member.startswith("profiles/") and member.endswith(".json"):
                        fname = Path(member).name
                        (self._profiles_dir / fname).write_bytes(zf.read(member))
                        restored_profiles += 1
                    elif member.startswith("userimages/") and not member.endswith("/"):
                        fname = Path(member).name
                        (self._userimages_dir / fname).write_bytes(zf.read(member))
                        restored_icons += 1
        else:
            # Also accept raw JSON config exports
            cfg_raw = json.loads(src.read_text(encoding="utf-8"))
            cfg = HydraConfig.model_validate(cfg_raw.get("config", cfg_raw))

        with self._lock:
            cfg.installation_id = self._committed.installation_id
            cfg.hardware_fingerprint = self._committed.hardware_fingerprint or self._hwid
            self._draft = cfg
            if apply_immediately:
                self._committed = cfg.model_copy(deep=True)
                self._write_atomic(self._committed)

        return {
            "ok": True,
            "applied": apply_immediately,
            "restored_profiles": restored_profiles,
            "restored_icons": restored_icons,
            "seat_count": cfg.general.seat_count,
        }

    # --- Custom Device Icons (userimages/) ---

    def save_custom_icon(
        self,
        device_id_or_class: str,
        filename: str,
        data_base64: str = "",
    ) -> dict[str, Any]:
        final_name = filename.strip()
        size_bytes = 0
        if data_base64.strip():
            raw_b64 = data_base64.split(",", 1)[-1]
            ext = Path(filename).suffix.lower() or ".png"
            if ext not in (".png", ".svg", ".jpg", ".jpeg", ".webp", ".ico"):
                raise ValueError("Unsupported icon format. Allowed: png, svg, jpg, webp, ico.")
            raw_bytes = base64.b64decode(raw_b64)
            if len(raw_bytes) > 2 * 1024 * 1024:
                raise ValueError("Custom icon exceeds 2 MB limit.")

            safe_stem = re.sub(r"[^a-zA-Z0-9_\-]", "_", Path(filename).stem)[:48] or "icon"
            final_name = f"{safe_stem}{ext}"
            dest = self._userimages_dir / final_name
            dest.write_bytes(raw_bytes)
            size_bytes = len(raw_bytes)

        def _upd(cfg: HydraConfig) -> None:
            if final_name:
                cfg.device_assignments.custom_icons[device_id_or_class] = final_name
            else:
                cfg.device_assignments.custom_icons.pop(device_id_or_class, None)

        self.mutate_draft(_upd)
        return {
            "ok": True,
            "target": device_id_or_class,
            "filename": final_name,
            "size_bytes": size_bytes,
        }

    def list_custom_icons(self) -> dict[str, Any]:
        files = [
            {"filename": f.name, "size_bytes": f.stat().st_size}
            for f in sorted(self._userimages_dir.glob("*"))
            if f.is_file()
        ]
        with self._lock:
            mapping = dict(self._draft.device_assignments.custom_icons)
        return {
            "icons": mapping,
            "available": [f["filename"] for f in files],
            "files": files,
            "assignments": mapping,
        }
