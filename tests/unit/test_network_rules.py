"""Unit tests for 3-mode IP App/Folder matching, VESA EDID 1.4 checksums & GPU conflict resolution."""

from __future__ import annotations

import unittest

from engine.drivers.ioctl_defs import build_vesa_edid_14
from engine.hardware.discovery import validate_and_resolve_gpu_conflicts
from engine.hardware.network import manage_static_ip_alias, match_ip_binding_rule
from engine.models import HardwareDevice


class TestNetworkRulesAndEdid(unittest.TestCase):
    """Tests for 3-mode IP rules (FP-034), VESA EDID 1.4 math/checksums, and GPU exclusivity (FP-014)."""

    def test_01_ip_binding_three_modes_app_and_folder_matching(self) -> None:
        rules = [
            {"path": r"C:\Program Files (x86)\Steam\steam.exe", "kind": "app", "enabled": True},
            {"path": r"C:\Games\Valorant", "kind": "folder", "enabled": True},
            {"path": r"C:\DisabledApp\skip.exe", "kind": "app", "enabled": False},
        ]

        # Mode 0: all_apps -> always redirects regardless of list
        self.assertTrue(match_ip_binding_rule(r"C:\Windows\notepad.exe", "all_apps", rules))
        self.assertTrue(match_ip_binding_rule(r"C:\Program Files (x86)\Steam\steam.exe", "all_apps", rules))

        # Mode 1: selected_only -> only enabled apps & enabled folder subpaths
        self.assertTrue(
            match_ip_binding_rule(r"c:/program files (x86)/steam/STEAM.EXE", "selected_only", rules)
        )
        self.assertTrue(
            match_ip_binding_rule(r"C:\Games\Valorant\Binaries\Win64\val.exe", "selected_only", rules)
        )
        # Folder boundary check: C:\Games\Valorant2 must NOT match folder C:\Games\Valorant
        self.assertFalse(
            match_ip_binding_rule(r"C:\Games\Valorant2\other.exe", "selected_only", rules)
        )
        # Disabled rule must NOT match
        self.assertFalse(
            match_ip_binding_rule(r"C:\DisabledApp\skip.exe", "selected_only", rules)
        )
        # Unlisted app must NOT match
        self.assertFalse(
            match_ip_binding_rule(r"C:\Windows\System32\calc.exe", "selected_only", rules)
        )

        # Mode 2: all_except_selected -> inverse of selected_only
        self.assertFalse(
            match_ip_binding_rule(r"C:\Program Files (x86)\Steam\steam.exe", "all_except_selected", rules)
        )
        self.assertFalse(
            match_ip_binding_rule(r"C:\Games\Valorant\live.exe", "all_except_selected", rules)
        )
        self.assertTrue(
            match_ip_binding_rule(r"C:\Games\Valorant2\other.exe", "all_except_selected", rules)
        )
        self.assertTrue(
            match_ip_binding_rule(r"C:\DisabledApp\skip.exe", "all_except_selected", rules)
        )
        self.assertTrue(
            match_ip_binding_rule(r"C:\Windows\System32\calc.exe", "all_except_selected", rules)
        )

    def test_02_static_ip_alias_validation_dry_run(self) -> None:
        ok_res = manage_static_ip_alias("Ethernet", "192.168.1.51", action="add", dry_run=True)
        self.assertTrue(ok_res["ok"])
        self.assertFalse(ok_res["executed"])
        self.assertIn("netsh interface ipv4 add address", ok_res["command"])
        self.assertIn("192.168.1.51", ok_res["command"])

        bad_res = manage_static_ip_alias("Ethernet", "999.168.1.1", action="add", dry_run=True)
        self.assertFalse(bad_res["ok"])

        bad_act = manage_static_ip_alias("Ethernet", "192.168.1.51", action="bogus", dry_run=True)
        self.assertFalse(bad_act["ok"])

    def test_03_vesa_edid_14_structure_and_modular_checksum(self) -> None:
        modes = [
            (1920, 1080, 60, "HydraDesk Virt 1"),
            (1600, 900, 60, "HydraDesk Virt 2"),
            (1280, 720, 75, "HydraDesk HD"),
            (960, 1080, 60, "HydraDesk SplitL"),
            (2560, 1440, 144, "HydraDesk QHD"),
        ]
        for idx, (w, h, hz, name) in enumerate(modes, start=1):
            edid = build_vesa_edid_14(width=w, height=h, refresh_hz=hz, monitor_name=name, serial_num=idx)
            self.assertEqual(len(edid), 128, f"EDID must be 128 bytes for {w}x{h}")
            # VESA fixed header
            self.assertEqual(edid[0:8], b"\x00\xff\xff\xff\xff\xff\xff\x00")
            # Manufacturer PnP ID "HYD" = 0x2324
            self.assertEqual((edid[8] << 8) | edid[9], 0x2324)
            # Version 1.4
            self.assertEqual((edid[18], edid[19]), (1, 4))
            # Detailed Timing Descriptor active H and V decode back to exact dimensions
            h_active = edid[56] | ((edid[58] & 0xF0) << 4)
            v_active = edid[59] | ((edid[61] & 0xF0) << 4)
            self.assertEqual(h_active, w)
            self.assertEqual(v_active, h)
            # Monitor Name descriptor tag 0xFC
            self.assertEqual(edid[72:77], b"\x00\x00\x00\xfc\x00")
            self.assertIn(name[:13].encode("ascii"), edid[77:90])
            # Exact modular checksum: sum(edid[0..127]) % 256 == 0
            self.assertEqual(sum(edid) % 256, 0, f"Invalid EDID checksum for {w}x{h}@{hz}")

    def test_04_gpu_multi_monitor_exclusivity_invariant(self) -> None:
        # Three physical monitors on the SAME GPU (adapter_index=1)
        d1 = HardwareDevice(id="DISP_1_1", device_class="display", name="Mon1", friendly_name="Mon1", adapter_index=1, gpu_name="GPU1")
        d2 = HardwareDevice(id="DISP_1_2", device_class="display", name="Mon2", friendly_name="Mon2", adapter_index=1, gpu_name="GPU1")
        d3 = HardwareDevice(id="DISP_1_3", device_class="display", name="Mon3", friendly_name="Mon3", adapter_index=1, gpu_name="GPU1")

        # Case A: Single seat owning 2 monitors on GPU 1 -> valid (no conflict)
        updated, notices = validate_and_resolve_gpu_conflicts(
            [d1, d2, d3], {"DISP_1_1": 1}, target_device_id="DISP_1_2", target_seat=1
        )
        self.assertEqual(notices, [])
        self.assertEqual(updated, {"DISP_1_1": 1, "DISP_1_2": 1})

        # Case B: Seat 1 owns DISP_1_1 & DISP_1_2 on GPU 1, then DISP_1_3 on GPU 1 is dragged to Seat 2 ->
        # GPU 1 is now shared, so Seat 1 cannot keep 2 monitors on GPU 1 -> 1 displaced back to System!
        updated2, notices2 = validate_and_resolve_gpu_conflicts(
            [d1, d2, d3], updated, target_device_id="DISP_1_3", target_seat=2
        )
        self.assertEqual(len(notices2), 1)
        self.assertEqual(notices2[0].from_seat, 1)
        self.assertEqual(updated2["DISP_1_3"], 2)
        seat1_remaining = [k for k, v in updated2.items() if v == 1]
        self.assertEqual(len(seat1_remaining), 1)


if __name__ == "__main__":
    unittest.main()
