"""Live Integration Tests for `hydractl` CLI across all 14 subcommands & HydraDesk legacy flags (FP-041)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from engine.licensing.license_mgr import generate_signed_key
from tests.helpers import LiveDaemonFixture, PROJECT_ROOT


class TestCliLive(unittest.TestCase):
    """Runs real `hydractl` commands against a live isolated daemon over Named Pipe & HTTP."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = LiveDaemonFixture(enable_raw_input=False, enable_pnp=False)
        cls.daemon = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._ctx.__exit__(None, None, None)

    def _run_cli(self, *args: str, check_zero: bool = True) -> subprocess.CompletedProcess[str]:
        assert self.daemon.data_dir is not None
        cmd = [sys.executable, "-m", "cli.hydractl", "--data-dir", str(self.daemon.data_dir), *args]
        proc = subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
        )
        if check_zero:
            self.assertEqual(
                proc.returncode,
                0,
                f"hydractl {' '.join(args)} failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
        return proc

    def test_01_status_and_transport_modes(self) -> None:
        # Auto (Named Pipe primary)
        p_auto = self._run_cli("status", "--json")
        data_auto = json.loads(p_auto.stdout)
        self.assertTrue(data_auto["ok"])
        self.assertEqual(data_auto["transport"], "pipe")

        # Explicit pipe
        p_pipe = self._run_cli("--transport", "pipe", "status", "--json")
        self.assertEqual(json.loads(p_pipe.stdout)["transport"], "pipe")

        # Explicit http
        p_http = self._run_cli("--transport", "http", "status", "--json")
        self.assertEqual(json.loads(p_http.stdout)["transport"], "http")

    def test_02_devices_workplaces_config_service_displays_input_audio(self) -> None:
        # devices list / refresh / assign
        p_dev = self._run_cli("devices", "list", "--type", "keyboard", "--json")
        dev_json = json.loads(p_dev.stdout)
        self.assertGreaterEqual(dev_json["count"], 2)
        kbd_id = dev_json["devices"][0]["id"]

        self._run_cli("devices", "refresh", "--json")
        self._run_cli("devices", "assign", kbd_id, "--seat", "2", "--json")

        # workplaces list / rename / set-ip / set-cpu / lock
        p_wp = self._run_cli("workplaces", "list", "--json")
        self.assertGreaterEqual(len(json.loads(p_wp.stdout)["workplaces"]), 2)
        self._run_cli("workplaces", "rename", "2", "CLI Seat 2", "--json")
        self._run_cli("workplaces", "set-ip", "2", "192.168.55.20", "--mode", "selected_only", "--json")
        self._run_cli("workplaces", "set-cpu", "2", "0-3", "--json")
        self._run_cli("workplaces", "lock", "2", "--on", "--json")
        self._run_cli("workplaces", "lock", "2", "--off", "--json")

        # config show / diff / set / apply / cancel
        p_diff = self._run_cli("config", "diff", "--json")
        diff_out = json.loads(p_diff.stdout)
        self.assertGreaterEqual(len(diff_out["items"]), 1, f"Expected >= 1 diff item after staged edits, got {diff_out}")
        self._run_cli("config", "set", "general.color_scheme", "dark_slate", "--json")
        self._run_cli("config", "apply", "--json")
        p_show = self._run_cli("config", "show", "--committed", "--json")
        self.assertEqual(json.loads(p_show.stdout)["config"]["general"]["color_scheme"], "dark_slate")
        self._run_cli("config", "set", "general.color_scheme", "high_contrast", "--json")
        self._run_cli("config", "cancel", "--json")

        # service enable
        self._run_cli("service", "enable", "--json")

        # displays identify (short duration) & split
        self._run_cli("displays", "identify", "--duration", "0.4", "--json")

        # input simulate & switch
        self._run_cli("input", "simulate", kbd_id, "--type", "keyboard", "--json")
        self._run_cli("input", "switch", "--json")

        # audio list
        p_aud = self._run_cli("audio", "list", "--json")
        aud_data = json.loads(p_aud.stdout)
        self.assertGreaterEqual(aud_data["count"], 2)

    def test_03_profiles_backup_license_drivers_diagnostics_logs(self) -> None:
        assert self.daemon.data_dir is not None

        # profiles
        self._run_cli("profiles", "save", "cli_profile_1", "--description", "CLI test", "--json")
        p_plist = self._run_cli("profiles", "list", "--json")
        self.assertTrue(any(p["name"] == "cli_profile_1" for p in json.loads(p_plist.stdout)["profiles"]))
        self._run_cli("profiles", "load", "cli_profile_1", "--json")
        self._run_cli("profiles", "delete", "cli_profile_1", "--json")

        # backup
        bak_path = self.daemon.data_dir / "cli_bak.hdbak"
        self._run_cli("backup", "export", str(bak_path), "--json")
        self.assertTrue(bak_path.is_file())
        self._run_cli("backup", "import", str(bak_path), "--json")

        # license
        p_lic = self._run_cli("license", "status", "--json")
        self.assertEqual(json.loads(p_lic.stdout)["data"]["tier"], "OPEN_PRO12")
        signed_key = generate_signed_key("PRO6")
        self._run_cli("license", "activate", signed_key, "--name", "CLI User", "--email", "cli@test.local", "--json")
        hist_txt = self.daemon.data_dir / "cli_hist.txt"
        self._run_cli("license", "history", "--out", str(hist_txt), "--json")
        self.assertTrue(hist_txt.is_file())
        self._run_cli("license", "deactivate", "--reason", "CLI verify", "--json")
        master_out = self.daemon.data_dir / "cli_master.json"
        self._run_cli("license", "make-master", "--seats", "6", "--out", str(master_out), "--json")
        self.assertTrue(master_out.is_file())
        self._run_cli("license", "clear", "--yes", "--json")

        # drivers
        p_drv = self._run_cli("drivers", "status", "--json")
        self.assertIn("drivers", json.loads(p_drv.stdout)["data"])
        p_pf = self._run_cli("drivers", "preflight", "--json")
        self.assertTrue(json.loads(p_pf.stdout)["ok"])

        # diagnostics
        diag_zip = self.daemon.data_dir / "cli_diag.zip"
        self._run_cli("diagnostics", "report", "--level", "2", "--out", str(diag_zip), "--json")
        self.assertTrue(diag_zip.is_file())
        self.assertTrue(zipfile.is_zipfile(diag_zip))

        # logs
        p_logs = self._run_cli("logs", "tail", "-n", "10", "--json")
        self.assertTrue(json.loads(p_logs.stdout)["ok"])

        # config reset
        self._run_cli("config", "reset", "--yes", "--json")

    def test_04_hydra_legacy_flags_wpn_exit_code_and_shims(self) -> None:
        assert self.daemon.data_dir is not None

        # -wpn via Python module: exit code must equal workplace number (1..12)
        p_py = self._run_cli("-wpn", check_zero=False)
        self.assertIn(p_py.returncode, range(1, 13), f"Expected -wpn exit code in 1..12, got {p_py.returncode}")
        self.assertEqual(p_py.stdout.strip(), str(p_py.returncode))

        # -wpn via CMD shim preserves exact exit code
        cmd_shim = PROJECT_ROOT / "cli" / "hydractl.cmd"
        p_cmd = subprocess.run(
            ["cmd.exe", "/c", str(cmd_shim), "--data-dir", str(self.daemon.data_dir), "-wpn"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(p_cmd.returncode, p_py.returncode, f"hydractl.cmd -wpn exit mismatch: {p_cmd.returncode} vs {p_py.returncode}")

        # -wpn via PowerShell 5.1 shim preserves exact exit code
        ps_shim = PROJECT_ROOT / "cli" / "hydractl.ps1"
        p_ps = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ps_shim),
                "--data-dir",
                str(self.daemon.data_dir),
                "-wpn",
            ],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(p_ps.returncode, p_py.returncode, f"hydractl.ps1 -wpn exit mismatch: {p_ps.returncode} vs {p_py.returncode}")

        # -autostart --dry-run discovers runonlogin* scripts
        with tempfile.TemporaryDirectory(prefix="hydra_autostart_") as sdir:
            script = Path(sdir) / f"runonlogin{p_py.returncode}.cmd"
            script.write_text("@echo off\necho hello %1\n", encoding="utf-8")
            p_as = self._run_cli("-autostart", "--dry-run", "--scripts-dir", sdir, "--json")
            as_data = json.loads(p_as.stdout)
            self.assertTrue(as_data["ok"])
            self.assertGreaterEqual(as_data["count"], 1)
            self.assertTrue(any(Path(item["path"]).name == script.name for item in as_data["items"]))

        # --make-master & --clean-license legacy flags
        mm_out = self.daemon.data_dir / "legacy_master.json"
        self._run_cli("--make-master", "--seats", "4", "--out", str(mm_out), "--json")
        self.assertTrue(mm_out.is_file())
        self._run_cli("--clean-license", "--json")


if __name__ == "__main__":
    unittest.main()
