"""Unit tests for Transactional ConfigStore, Profiles, .hdbak, DPAPI Vault & Factory Reset (FP-044)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from engine.config.store import ConfigStore
from engine.config.vault import DpapiVault, dpapi_protect, dpapi_unprotect


class TestConfigStoreAndDpapiVault(unittest.TestCase):
    """Non-mocked tests for transactional Draft/Apply/Cancel, diff, profiles, backup, DPAPI, reset."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="hydra_cfg_unit_")
        self.data_dir = Path(self._tmp.name)
        self.store = ConfigStore(self.data_dir, hwid="TESTHWID0123456789ABCDEF01234567")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_draft_apply_cancel_no_uncommitted_leak_to_disk(self) -> None:
        cfg_file = self.data_dir / "config.json"
        self.assertTrue(cfg_file.is_file())
        self.assertFalse(self.store.is_dirty())

        initial_disk = json.loads(cfg_file.read_text(encoding="utf-8"))
        self.assertEqual(initial_disk["general"]["language"], "ru")
        self.assertEqual(initial_disk["general"]["seat_count"], 2)

        # Stage uncommitted draft changes
        self.store.patch_draft(
            {
                "general": {"language": "en", "seat_count": 4},
                "workplaces": [{"id": 2, "name": "Gaming Seat 2"}],
            }
        )
        self.assertTrue(self.store.is_dirty())
        diffs = self.store.get_diff()
        diff_paths = {d.path for d in diffs}
        self.assertIn("general.language", diff_paths)
        self.assertIn("general.seat_count", diff_paths)

        # CRITICAL (FP-044): zero uncommitted mutations may leak to config.json on disk!
        disk_while_dirty = json.loads(cfg_file.read_text(encoding="utf-8"))
        self.assertEqual(disk_while_dirty["general"]["language"], "ru")
        self.assertEqual(disk_while_dirty["general"]["seat_count"], 2)

        # Cancel must revert draft cleanly
        self.store.cancel()
        self.assertFalse(self.store.is_dirty())
        self.assertEqual(self.store.get_draft().general.language, "ru")
        self.assertEqual(self.store.get_draft().general.seat_count, 2)

        # Re-stage and Apply -> persists atomically to disk
        self.store.patch_draft({"general": {"language": "en", "seat_count": 3}})
        res = self.store.apply()
        self.assertFalse(res["dirty"])
        self.assertFalse(self.store.is_dirty())

        disk_after_apply = json.loads(cfg_file.read_text(encoding="utf-8"))
        self.assertEqual(disk_after_apply["general"]["language"], "en")
        self.assertEqual(disk_after_apply["general"]["seat_count"], 3)

        # Fresh ConfigStore instance reloads committed values
        reloaded = ConfigStore(self.data_dir)
        self.assertEqual(reloaded.get_committed().general.language, "en")
        self.assertEqual(reloaded.get_committed().general.seat_count, 3)

    def test_01b_commit_immediate_preserves_unrelated_staged_draft(self) -> None:
        cfg_file = self.data_dir / "config.json"
        # Stage an uncommitted edit in draft
        self.store.patch_draft({"general": {"color_scheme": "dark_slate"}})
        self.assertTrue(self.store.is_dirty())

        # Perform an immediate runtime toggle (e.g. input_locked on seat 2)
        def _toggle_lock(cfg) -> None:
            for wp in cfg.workplaces:
                if wp.id == 2:
                    wp.input_locked = True

        self.store.commit_immediate(_toggle_lock)

        # Unrelated staged draft edit MUST NOT leak to committed or config.json on disk!
        disk = json.loads(cfg_file.read_text(encoding="utf-8"))
        self.assertNotEqual(
            disk["general"]["color_scheme"],
            "dark_slate",
            "commit_immediate leaked unrelated staged draft change to disk (FP-044 violation)!",
        )
        self.assertTrue(self.store.is_dirty(), "Unrelated staged draft must remain dirty after commit_immediate")
        self.assertEqual(self.store.get_draft().general.color_scheme, "dark_slate")
        wp2_committed = next(w for w in self.store.get_committed().workplaces if w.id == 2)
        self.assertTrue(wp2_committed.input_locked)

    def test_02_prohibited_hotkeys_rejected_and_reboot_flag_detected(self) -> None:
        for bad_key in ("C", "V", "S", "F4", "Esc"):
            with self.assertRaises(ValueError, msg=f"Hotkey Ctrl+{bad_key} must be rejected"):
                self.store.patch_draft(
                    {"hotkeys": {"switch_input_enabled": True, "switch_input_key": bad_key}}
                )

        # Valid key accepted
        self.store.patch_draft({"hotkeys": {"switch_input_enabled": True, "switch_input_key": "F11"}})
        self.assertEqual(self.store.get_draft().hotkeys.switch_input_key, "F11")

        # Reboot-requiring setting flips requires_reboot
        self.store.patch_draft({"special_settings": {"special_graphics_modes": True}})
        self.assertTrue(self.store.requires_reboot())
        self.store.apply()
        self.assertTrue(self.store.requires_reboot())

    def test_03_hardware_profiles_lifecycle_and_diff(self) -> None:
        self.store.patch_draft({"general": {"seat_count": 4, "color_scheme": "dark_slate"}})
        meta = self.store.save_profile("Office 4-Seat", description="Four seats dark theme")
        self.assertEqual(meta["name"], "Office 4-Seat")

        profiles = self.store.list_profiles()
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0]["seat_count"], 4)

        # Cancel back to default (2 seats), then diff against profile
        self.store.cancel()
        diff_vs_prof = self.store.get_diff(against_profile="Office 4-Seat")
        self.assertTrue(any(d.path == "general.seat_count" for d in diff_vs_prof))

        # Load profile into draft (does not auto-commit)
        self.store.load_profile_to_draft("Office 4-Seat")
        self.assertTrue(self.store.is_dirty())
        self.assertEqual(self.store.get_draft().general.seat_count, 4)
        self.assertEqual(self.store.get_committed().general.seat_count, 2)

        self.assertTrue(self.store.delete_profile("Office 4-Seat"))
        self.assertEqual(self.store.list_profiles(), [])

    def test_04_hdbak_zip_backup_export_import_and_validation(self) -> None:
        # Prepare committed state + profile + custom icon
        self.store.patch_draft({"general": {"seat_count": 5, "language": "en"}})
        self.store.apply()
        self.store.save_profile("SavedProf")

        tiny_png = base64.b64encode(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR").decode("ascii")
        self.store.save_custom_icon("keyboard", "kbd_custom.png", tiny_png)
        self.store.apply()

        bak_path = self.data_dir / "export_test.hdbak"
        exported = self.store.export_backup(bak_path)
        self.assertTrue(exported.is_file())
        self.assertTrue(zipfile.is_zipfile(exported))

        with zipfile.ZipFile(exported, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("config.json", names)
            self.assertIn("manifest.json", names)
            self.assertIn("profiles/SavedProf.json", names)
            self.assertIn("userimages/kbd_custom.png", names)

        # Restore into a brand-new ConfigStore directory
        with tempfile.TemporaryDirectory(prefix="hydra_cfg_restore_") as dst_tmp:
            dst_store = ConfigStore(Path(dst_tmp), hwid="OTHERHWID")
            imp = dst_store.import_backup(exported, apply_immediately=True)
            self.assertTrue(imp["ok"])
            self.assertEqual(imp["restored_profiles"], 1)
            self.assertEqual(imp["restored_icons"], 1)
            self.assertEqual(dst_store.get_committed().general.seat_count, 5)
            self.assertEqual(dst_store.get_committed().general.language, "en")

        # Invalid ZIP missing config.json must fail validation
        bad_zip = self.data_dir / "corrupt.hdbak"
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("readme.txt", "not a backup")
        with self.assertRaises(ValueError):
            self.store.import_backup(bad_zip)

    def test_05_real_windows_dpapi_vault_roundtrip(self) -> None:
        raw_secret = "P@ssw0rd-Кириллица-2026!#$"
        cipher = dpapi_protect(raw_secret.encode("utf-8"))
        self.assertIsInstance(cipher, bytes)
        self.assertGreater(len(cipher), len(raw_secret))
        self.assertNotIn(raw_secret.encode("utf-8"), cipher)
        self.assertEqual(dpapi_unprotect(cipher).decode("utf-8"), raw_secret)

        vault = DpapiVault(self.data_dir)
        ref = vault.store_secret(raw_secret)
        self.assertTrue(ref.startswith("vault:"))
        self.assertTrue(vault.has_secret(ref))

        # On-disk vault.dpapi must NOT contain plaintext secret
        vault_disk = (self.data_dir / "vault.dpapi").read_text(encoding="utf-8")
        self.assertNotIn("P@ssw0rd", vault_disk)
        self.assertNotIn("Кириллица", vault_disk)

        # Fresh DpapiVault instance decrypts cleanly
        vault2 = DpapiVault(self.data_dir)
        self.assertEqual(vault2.retrieve_secret(ref), raw_secret)
        self.assertTrue(vault2.delete_secret(ref))
        self.assertIsNone(vault2.retrieve_secret(ref))

    def test_06_factory_reset_preserves_installation_id_and_hwid(self) -> None:
        orig_install_id = self.store.get_committed().installation_id
        orig_hwid = self.store.get_committed().hardware_fingerprint

        self.store.patch_draft(
            {
                "general": {"language": "en", "seat_count": 6, "color_scheme": "dark_slate"},
                "special_settings": {"special_graphics_modes": True},
            }
        )
        self.store.apply()
        self.assertEqual(self.store.get_committed().general.seat_count, 6)

        reset_cfg = self.store.reset_factory()
        self.assertEqual(reset_cfg.general.language, "ru")
        self.assertEqual(reset_cfg.general.seat_count, 2)
        self.assertFalse(reset_cfg.special_settings.special_graphics_modes)
        self.assertEqual(reset_cfg.installation_id, orig_install_id)
        self.assertEqual(reset_cfg.hardware_fingerprint, orig_hwid)
        self.assertFalse(self.store.is_dirty())
        self.assertFalse(self.store.requires_reboot())


if __name__ == "__main__":
    unittest.main()
