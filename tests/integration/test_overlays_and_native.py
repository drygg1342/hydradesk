"""Integration Tests for Native Win32 Overlays & C# .NET 4.8 Native Binaries (FP-039, FP-040)."""

from __future__ import annotations

import subprocess
import time
import unittest

from engine.runtime.overlays import Win32OverlayManager
from tests.helpers import PROJECT_ROOT


class TestOverlaysAndNativeBinaries(unittest.TestCase):
    """Tests real Win32 Monitor Identify/OSD/Split overlays and `ui/native/build-native.ps1`."""

    def test_01_win32_monitor_identify_overlay_opens_and_tears_down_cleanly(self) -> None:
        mgr = Win32OverlayManager()
        try:
            res = mgr.show_monitor_identify(
                items=[
                    {
                        "surface_code": "1.1",
                        "model": "HydraDesk Verify Display",
                        "seat_label": "Место 1",
                        "bounds": {"x": 0, "y": 0, "width": 1280, "height": 720},
                    }
                ],
                duration_s=1.5,
                forced_red=False,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["windows_shown"], 1)
            self.assertIsNotNone(mgr._identify_group)
            self.assertTrue(mgr._identify_group.is_alive())

            # Show OSD toast & split borders briefly as well
            osd = mgr.show_osd_toast("Ctrl+F12 → Место 2", "Тест переключения", duration_s=1.0)
            self.assertTrue(osd["ok"])
            self.assertEqual(osd["windows_shown"], 1)

            borders = mgr.show_split_borders(
                [
                    {"x": 0, "y": 0, "width": 640, "height": 720, "seat_id": 1, "label": "Место 1"},
                    {"x": 640, "y": 0, "width": 640, "height": 720, "seat_id": 2, "label": "Место 2"},
                ]
            )
            self.assertTrue(borders["ok"])
            self.assertEqual(borders["windows_shown"], 2)

            time.sleep(0.25)
        finally:
            mgr.close_all()

        self.assertIsNone(mgr._identify_group)
        self.assertIsNone(mgr._osd_group)
        self.assertIsNone(mgr._split_group)

    def test_02_build_native_ps1_compiles_exes_and_selftest_passes(self) -> None:
        build_script = PROJECT_ROOT / "ui" / "native" / "build-native.ps1"
        self.assertTrue(build_script.is_file(), f"Missing {build_script}")

        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(build_script)],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"build-native.ps1 failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

        bin_dir = PROJECT_ROOT / "ui" / "native" / "bin"
        control_exe = bin_dir / "HydraDesk.exe"
        tray_exe = bin_dir / "HydraTray.exe"
        self.assertTrue(control_exe.is_file(), "HydraDesk.exe not produced")
        self.assertTrue(tray_exe.is_file(), "HydraTray.exe not produced")
        self.assertGreater(control_exe.stat().st_size, 4096)
        self.assertGreater(tray_exe.stat().st_size, 4096)

        # Verify both native binaries run --self-test cleanly
        for exe in (control_exe, tray_exe):
            st = subprocess.run(
                [str(exe), "--self-test"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(
                st.returncode,
                0,
                f"{exe.name} --self-test failed (rc={st.returncode}): {st.stdout} {st.stderr}",
            )


if __name__ == "__main__":
    unittest.main()
