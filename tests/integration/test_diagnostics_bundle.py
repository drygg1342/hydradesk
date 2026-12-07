"""Integration Tests for 5-level Diagnostics ZIP Bundle & Zero Secret Leakage (FP-038)."""

from __future__ import annotations

from pathlib import Path
import unittest
import zipfile

from tests.helpers import LiveDaemonFixture


class TestDiagnosticsBundleLive(unittest.TestCase):
    """Generates a real Level-5 diagnostics ZIP via live daemon and asserts strict sanitization."""

    def test_diagnostics_zip_contents_and_zero_secret_leakage(self) -> None:
        secret_autologon_pw = "UltraSecret_AutoLogon_PW_991827!"
        fake_hex_token = "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c"

        with LiveDaemonFixture(enable_raw_input=False, enable_pnp=False) as daemon:
            assert daemon.data_dir is not None

            # Store a real DPAPI-protected auto-logon password on Workplace 2
            code, auto_res = daemon.http_request(
                "PUT",
                "/api/v1/workplaces/2/autologon",
                {
                    "mode": "autologon",
                    "account_type": "local",
                    "username": "Seat2User",
                    "password": secret_autologon_pw,
                },
            )
            self.assertEqual(code, 200)
            self.assertTrue(auto_res["ok"])
            code, _ = daemon.http_request("POST", "/api/v1/config/apply", {})
            self.assertEqual(code, 200)

            # Create a benign attachment + attempt to attach vault.dpapi and auth.token (must be blocked!)
            safe_note = daemon.data_dir / "user_note.txt"
            safe_note.write_text("Diagnostic note from verification suite.\n", encoding="utf-8")

            report_zip_path = daemon.data_dir / "verify_diag_L5.zip"
            code, rep = daemon.http_request(
                "POST",
                "/api/v1/diagnostics/report",
                {
                    "level": 5,
                    "request_type": "technical_problem",
                    "user_email": "verify@example.local",
                    "description": f"Testing redaction of Bearer {daemon.token} and raw {fake_hex_token}",
                    "clipboard_text": f"Clipboard secret check: Bearer {daemon.token}",
                    "attachments": [
                        {"name": "user_note.txt", "path": str(safe_note)},
                        {"name": "vault.dpapi", "path": str(daemon.data_dir / "vault.dpapi")},
                        {"name": "auth.token", "path": str(daemon.data_dir / "auth.token")},
                    ],
                    "out_path": str(report_zip_path),
                },
            )
            self.assertEqual(code, 200)
            self.assertTrue(rep["ok"])
            self.assertTrue(rep["data"]["sanitized"])

            produced = Path(rep["data"]["path"])
            self.assertTrue(produced.is_file())
            self.assertTrue(zipfile.is_zipfile(produced))

            with zipfile.ZipFile(produced, "r") as zf:
                names = set(zf.namelist())
                # All 5 HydraDesk cumulative levels must be present
                expected_members = {
                    "01_basic_hydra/support_request.json",
                    "01_basic_hydra/config_sanitized.json",
                    "01_basic_hydra/hardware_snapshot.json",
                    "01_basic_hydra/drivers_status.json",
                    "01_basic_hydra/recent_logs.json",
                    "02_license_info/license_status.json",
                    "03_basic_sysinfo/sysinfo_summary.json",
                    "04_detailed_sysinfo/processes.json",
                    "05_debug_minidumps/minidump_index.json",
                    "attachments/clipboard_note.txt",
                    "attachments/user_note.txt",
                }
                for req_member in expected_members:
                    self.assertIn(req_member, names, f"Missing expected diagnostics member: {req_member}")

                # Exfiltration guard: vault.dpapi & auth.token MUST NOT be included
                self.assertNotIn("attachments/vault.dpapi", names)
                self.assertNotIn("attachments/auth.token", names)

                # Scan EVERY file in the ZIP for secret leakage
                for member in names:
                    raw_bytes = zf.read(member)
                    text = raw_bytes.decode("utf-8", errors="ignore")
                    self.assertNotIn(
                        secret_autologon_pw,
                        text,
                        f"Plaintext autologon password leaked into {member}!",
                    )
                    self.assertNotIn(
                        daemon.token,
                        text,
                        f"Live Bearer auth token leaked into {member}!",
                    )
                    self.assertNotIn(
                        fake_hex_token,
                        text,
                        f"Long hex token leaked into {member}!",
                    )

                # Confirm config_sanitized.json actually redacted password_ref
                cfg_sanitized = zf.read("01_basic_hydra/config_sanitized.json").decode("utf-8")
                self.assertIn("***REDACTED***", cfg_sanitized)


if __name__ == "__main__":
    unittest.main()
