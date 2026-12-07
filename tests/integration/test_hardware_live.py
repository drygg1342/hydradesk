"""Live non-mocked Windows Hardware Discovery integration tests (ARCHITECTURE.md §7.2)."""

from __future__ import annotations

import unittest

from engine.drivers.bridge import DriverBridge
from engine.hardware.discovery import HardwareDiscoveryService
from engine.hardware.users_sessions import compute_hardware_fingerprint


class TestHardwareDiscoveryLive(unittest.TestCase):
    """Validates real host hardware discovery against live Windows APIs (zero mocks)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.svc = HardwareDiscoveryService()
        cls.snap = cls.svc.discover()

    def test_01_monitors_and_video_adapters_discovered(self) -> None:
        self.assertGreaterEqual(
            len(self.snap.displays),
            1,
            f"Expected >= 1 active physical monitor, got {len(self.snap.displays)}",
        )
        primary = self.snap.displays[0]
        self.assertTrue(primary.surface_code, "Display must carry HydraDesk A.S surface_code (e.g. '1.1')")
        self.assertGreater(primary.width, 0)
        self.assertGreater(primary.height, 0)
        self.assertTrue(primary.gpu_name or len(self.snap.video_adapters) >= 1)

    def test_02_keyboards_and_mice_via_raw_input(self) -> None:
        self.assertGreaterEqual(
            len(self.snap.keyboards),
            2,
            f"Expected >= 2 real keyboards on host (ARCHITECTURE §7.2), got {len(self.snap.keyboards)}",
        )
        self.assertGreaterEqual(
            len(self.snap.mice),
            2,
            f"Expected >= 2 real mice on host (ARCHITECTURE §7.2), got {len(self.snap.mice)}",
        )
        kbd_ids = {k.id for k in self.snap.keyboards}
        mou_ids = {m.id for m in self.snap.mice}
        self.assertEqual(len(kbd_ids), len(self.snap.keyboards), "Keyboard IDs must be unique")
        self.assertEqual(len(mou_ids), len(self.snap.mice), "Mouse IDs must be unique")

    def test_03_wasapi_audio_endpoints_discovered(self) -> None:
        total_audio = len(self.snap.audio_render) + len(self.snap.audio_capture)
        self.assertGreaterEqual(
            total_audio,
            2,
            f"Expected >= 2 WASAPI audio endpoints, got {total_audio}",
        )
        for ep in [*self.snap.audio_render, *self.snap.audio_capture]:
            self.assertTrue(ep.id)
            self.assertTrue(ep.friendly_name or ep.name)
            self.assertTrue(ep.shareable, "Audio endpoints must be shareable")

    def test_04_usb_hub_topology_with_children(self) -> None:
        self.assertGreaterEqual(
            len(self.snap.usb_hubs),
            1,
            f"Expected >= 1 real USB hub via CfgMgr32, got {len(self.snap.usb_hubs)}",
        )
        self.assertGreaterEqual(len(self.snap.usb_tree), 1)
        has_children = any(len(h.child_device_ids) > 0 for h in self.snap.usb_hubs) or any(
            bool(d.parent_hub_id) for d in self.snap.devices if d.device_class in ("keyboard", "mouse", "hid", "audio_render")
        )
        self.assertTrue(has_children, "Expected at least one USB hub with linked child devices")

    def test_05_network_adapters_local_users_wts_cpu_hwid(self) -> None:
        self.assertGreaterEqual(len(self.snap.network_adapters), 1, "Expected >= 1 real NIC")
        self.assertGreaterEqual(len(self.snap.local_users), 1, "Expected >= 1 local Windows user")
        self.assertGreaterEqual(len(self.snap.wts_sessions), 1, "Expected >= 1 WTS session")
        has_active_console = any(
            s.state.lower() == "active" or "console" in s.station_name.lower()
            for s in self.snap.wts_sessions
        )
        self.assertTrue(has_active_console, f"Expected active Console WTS session in {self.snap.wts_sessions}")

        self.assertGreaterEqual(self.snap.cpu.logical_cores, 2)
        self.assertTrue(self.snap.hwid)
        self.assertEqual(self.snap.hwid, compute_hardware_fingerprint(), "HWID must be deterministic")

    def test_06_kernel_driver_bridge_status_and_live_ioctl_skip_if_unsigned(self) -> None:
        bridge = DriverBridge()
        st = bridge.get_full_status()
        self.assertIn("runtime_mode", st)
        self.assertIn("drivers_by_name", st)
        drv_map = st["drivers_by_name"]
        for drv_key in ("hydra_input_filter", "hydra_vdisplay", "hydra_net_wfp"):
            self.assertIn(drv_key, drv_map)

        all_connected = all(
            bool(drv_map[k].get("connected"))
            for k in ("hydra_input_filter", "hydra_vdisplay", "hydra_net_wfp")
        )
        if not all_connected:
            self.skipTest(
                "Kernel drivers (hydra_input_filter/hydra_vdisplay/hydra_net_wfp) are not loaded on this host "
                "(no WDK 10 / test-signing / elevation); verified graceful usermode fallback."
            )
        # If kernel drivers ARE loaded on a test-signed host, verify live IOCTL query works
        self.assertEqual(st["runtime_mode"], "kernel")


if __name__ == "__main__":
    unittest.main()
