"""Unit tests for Local Licensing, HMAC key signing, Deactivation transfers & Master License (FP-037)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from engine.constants import TRANSFERS_PER_YEAR_LIMIT
from engine.licensing.license_mgr import (
    LicenseManager,
    generate_signed_key,
    mask_license_key,
    verify_signed_key,
)


class TestLicensing(unittest.TestCase):
    """Non-mocked tests for HMAC key signing, activation/deactivation, transfers, history & master license."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="hydra_lic_unit_")
        self.data_dir = Path(self._tmp.name)
        self.mgr = LicenseManager(
            self.data_dir,
            installation_id="11111111-2222-3333-4444-555555555555",
            hwid="ABCDEF0123456789ABCDEF0123456789",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_hmac_key_generation_and_verification(self) -> None:
        for tier in ("PRO12", "PRO6", "PRO2", "HOME2", "ANNUAL", "TRIAL14", "USB12"):
            key = generate_signed_key(tier)
            ok, parsed_tier, err = verify_signed_key(key)
            self.assertTrue(ok, f"Valid key {key} failed verify: {err}")
            self.assertEqual(parsed_tier, tier)
            masked = mask_license_key(key)
            self.assertIn("****", masked)

            # Tamper signature -> must reject
            tampered = key[:-1] + ("0" if key[-1] != "0" else "1")
            ok_bad, _, _ = verify_signed_key(tampered)
            self.assertFalse(ok_bad, f"Tampered key {tampered} must be rejected")

        for junk in ("", "NOT-A-KEY", "HYDRA-FAKE-1234-5678-90AB"):
            ok_j, _, _ = verify_signed_key(junk)
            self.assertFalse(ok_j)

    def test_02_default_open_pro12_activation_duplicate_and_masking(self) -> None:
        st0 = self.mgr.get_status()
        self.assertEqual(st0["tier"], "OPEN_PRO12")
        self.assertEqual(st0["max_seats"], 12)

        key_pro6 = generate_signed_key("PRO6")
        act = self.mgr.activate(key=key_pro6, client_name="Ivan Petrov", client_email="ivan@example.com")
        self.assertTrue(act["ok"])
        self.assertEqual(act["tier"], "PRO6")
        self.assertEqual(act["max_seats"], 6)

        # Duplicate active key rejected
        dup = self.mgr.activate(key=key_pro6)
        self.assertFalse(dup["ok"])

        # Key masking check
        masked_status = self.mgr.get_status(reveal_full_keys=False)
        self.assertIn("****", masked_status["keys"][0]["key"])
        full_status = self.mgr.get_status(reveal_full_keys=True)
        self.assertEqual(full_status["keys"][0]["key"], key_pro6)

        # History text export contains HWID & masked key
        hist_txt = self.mgr.export_history_text()
        self.assertIn("ABCDEF0123456789ABCDEF0123456789", hist_txt)
        self.assertIn(mask_license_key(key_pro6), hist_txt)

    def test_03_deactivation_transfer_counter_and_annual_limit(self) -> None:
        key = generate_signed_key("PRO12")
        act = self.mgr.activate(key=key, client_email="ops@example.com")
        self.assertTrue(act["ok"])
        rec_id = act["record"]["id"]

        deact = self.mgr.deactivate(key_ids=[rec_id], reason="Hardware upgrade")
        self.assertTrue(deact["ok"])
        self.assertEqual(len(deact["deactivated"]), 1)
        self.assertEqual(deact["deactivated"][0]["status"], "deactivated")
        self.assertEqual(deact["deactivated"][0]["transfers_used"], 1)
        # Reverts to Open/Local Pro-12 when no active keys remain
        self.assertEqual(self.mgr.get_status()["tier"], "OPEN_PRO12")

        # Verify transfer limit constant (4/year per HydraDesk spec)
        self.assertEqual(TRANSFERS_PER_YEAR_LIMIT, 4)

    def test_04_master_license_and_clear_licenses(self) -> None:
        res = self.mgr.make_master_license(
            package_id="MHYDRA-PKG-001",
            password="SuperSecretMasterPassword!",
            seats=8,
        )
        self.assertTrue(res["ok"])
        master_file = Path(res["file_path"])
        self.assertTrue(master_file.is_file())
        raw_txt = master_file.read_text(encoding="utf-8")
        # Plaintext password must never be stored
        self.assertNotIn("SuperSecretMasterPassword!", raw_txt)
        parsed = json.loads(raw_txt)
        self.assertEqual(parsed["seats"], 8)
        self.assertTrue(parsed["has_password"])
        self.assertTrue(parsed["active"])

        # Clear licenses removes both license records and master_license.json
        clr = self.mgr.clear_licenses()
        self.assertTrue(clr["ok"])
        self.assertFalse(master_file.exists())
        self.assertEqual(self.mgr.get_status()["tier"], "OPEN_PRO12")

    def test_05_check_updates_bilingual(self) -> None:
        upd = self.mgr.check_updates()
        self.assertTrue(upd["ok"])
        self.assertIn("current_version", upd)
        self.assertTrue(upd["changelog_ru"])
        self.assertTrue(upd["changelog_en"])


if __name__ == "__main__":
    unittest.main()
