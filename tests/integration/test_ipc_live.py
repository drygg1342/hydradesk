"""Live Integration Tests for Daemon HTTP REST, Auth, WebSocket Events & Named Pipe JSON-RPC."""

from __future__ import annotations

import asyncio
from pathlib import Path
import unittest

import aiohttp

from engine.ipc.named_pipe import call_named_pipe_rpc
from tests.helpers import LiveDaemonFixture


class TestIpcLive(unittest.TestCase):
    """Spawns a real isolated daemon and verifies REST, Bearer auth, WebSocket, and Named Pipe RPC."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = LiveDaemonFixture(enable_raw_input=False, enable_pnp=False)
        cls.daemon = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._ctx.__exit__(None, None, None)

    def test_01_http_auth_enforcement_401_without_token_200_with(self) -> None:
        # /api/v1/health is unauthenticated
        code, health = self.daemon.http_request("GET", "/api/v1/health", auth=False)
        self.assertEqual(code, 200)
        self.assertTrue(health["ok"])
        self.assertIn("pid", health["data"])
        self.assertIn("runtime_mode", health["data"])

        # Protected endpoints reject missing token with 401
        for path in ("/api/v1/status", "/api/v1/hardware", "/api/v1/config", "/api/v1/license"):
            c_unauth, err_body = self.daemon.http_request("GET", path, auth=False)
            self.assertEqual(c_unauth, 401, f"{path} without Bearer token must return 401")
            self.assertFalse(err_body.get("ok", True))

        # Protected endpoints accept valid Bearer token with 200
        code_st, st = self.daemon.http_request("GET", "/api/v1/status", auth=True)
        self.assertEqual(code_st, 200)
        self.assertTrue(st["ok"])
        self.assertIn("runtime_mode", st["data"])
        self.assertIn("hwid", st["data"])

    def test_02_rest_config_draft_apply_cancel_devices_profiles_backup_runtime(self) -> None:
        # Discover real hardware
        code, hw = self.daemon.http_request("GET", "/api/v1/hardware")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(hw["data"]["keyboards"]), 2)
        real_kbd = hw["data"]["keyboards"][0]["id"]

        # Clean initial config
        code, cfg = self.daemon.http_request("GET", "/api/v1/config")
        self.assertEqual(code, 200)
        self.assertFalse(cfg["data"]["dirty"])

        # Assign real keyboard to seat 2 -> stages draft
        code, assign_res = self.daemon.http_request(
            "POST",
            "/api/v1/devices/assign",
            {"device_id": real_kbd, "mode": "exclusive", "seat_id": 2},
        )
        self.assertEqual(code, 200)
        self.assertTrue(assign_res["meta"]["dirty"])

        # Diff lists the pending change
        code, diff_res = self.daemon.http_request("GET", "/api/v1/config/diff")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(diff_res["data"]["diffs"]), 1)

        # Cancel discards draft
        code, cancel_res = self.daemon.http_request("POST", "/api/v1/config/cancel", {})
        self.assertEqual(code, 200)
        self.assertFalse(cancel_res["meta"]["dirty"])

        # Re-stage & Apply
        code, _ = self.daemon.http_request(
            "POST",
            "/api/v1/devices/assign",
            {"device_id": real_kbd, "mode": "exclusive", "seat_id": 2},
        )
        self.assertEqual(code, 200)
        code, applied = self.daemon.http_request("POST", "/api/v1/config/apply", {})
        self.assertEqual(code, 200)
        self.assertFalse(applied["meta"]["dirty"])

        # Profiles CRUD
        code, _ = self.daemon.http_request("POST", "/api/v1/profiles", {"name": "ipc_test_prof"})
        self.assertEqual(code, 200)
        code, plist = self.daemon.http_request("GET", "/api/v1/profiles")
        self.assertEqual(code, 200)
        self.assertTrue(any(p["name"] == "ipc_test_prof" for p in plist["data"]["profiles"]))
        code, _ = self.daemon.http_request("DELETE", "/api/v1/profiles/ipc_test_prof")
        self.assertEqual(code, 200)

        # Backup export & import
        assert self.daemon.data_dir is not None
        bak_file = str(self.daemon.data_dir / "ipc_test.hdbak")
        code, exp = self.daemon.http_request("POST", "/api/v1/backup/export", {"path": bak_file})
        self.assertEqual(code, 200)
        self.assertTrue(Path(bak_file).is_file())
        code, imp = self.daemon.http_request("POST", "/api/v1/backup/import", {"path": bak_file})
        self.assertEqual(code, 200)
        self.assertTrue(imp["ok"])

        # Workplaces runtime start -> lock -> switch -> stop
        code, st_run = self.daemon.http_request("POST", "/api/v1/workplaces/start", {"show_overlays": False})
        self.assertEqual(code, 200)
        self.assertTrue(st_run["ok"])

        code, lck = self.daemon.http_request("POST", "/api/v1/workplaces/2/lock", {"locked": True})
        self.assertEqual(code, 200)
        self.assertTrue(lck["ok"])

        code, sw = self.daemon.http_request("POST", "/api/v1/input/switch", {})
        self.assertEqual(code, 200)
        self.assertTrue(sw["ok"])

        code, st_stop = self.daemon.http_request("POST", "/api/v1/workplaces/stop", {})
        self.assertEqual(code, 200)
        self.assertTrue(st_stop["ok"])

        # Safe dry-run reboot endpoint
        code, reb = self.daemon.http_request("POST", "/api/v1/system/reboot", {"confirm": True, "dry_run": True})
        self.assertEqual(code, 200)
        self.assertTrue(reb["ok"])

        # Reset config cleanly back to defaults
        code, _ = self.daemon.http_request("POST", "/api/v1/config/reset", {})
        self.assertEqual(code, 200)

    def test_03_websocket_events_device_activity_and_config_staged(self) -> None:
        async def _run_ws() -> None:
            async with aiohttp.ClientSession() as session:
                # Unauthorized WS must be rejected with 401
                async with session.get(self.daemon.ws_url) as unauth_resp:
                    self.assertEqual(unauth_resp.status, 401)

                # Authorized WS receives driver.status, device.activity, config.staged, config.applied
                ws_endpoint = f"{self.daemon.ws_url}?token={self.daemon.token}"
                headers = {"Authorization": f"Bearer {self.daemon.token}"}
                async with session.ws_connect(ws_endpoint) as ws:
                    first = await asyncio.wait_for(ws.receive_json(), timeout=5.0)
                    self.assertEqual(first["event"], "driver.status")

                    # Simulate device.activity
                    test_dev = "HID\\TEST_WS_ACTIVITY_DEVICE"
                    async with session.post(
                        f"{self.daemon.base_url}/api/v1/input/simulate-activity",
                        headers=headers,
                        json={"device_id": test_dev, "device_type": "keyboard", "detail": "KeyDown VK=0x41"},
                    ) as r:
                        self.assertEqual(r.status, 200)

                    # Patch draft -> triggers config.staged
                    async with session.patch(
                        f"{self.daemon.base_url}/api/v1/config/draft",
                        headers=headers,
                        json={"general": {"color_scheme": "dark_slate"}},
                    ) as r:
                        self.assertEqual(r.status, 200)

                    # Apply -> triggers config.applied
                    async with session.post(
                        f"{self.daemon.base_url}/api/v1/config/apply",
                        headers=headers,
                        json={},
                    ) as r:
                        self.assertEqual(r.status, 200)

                    received: dict[str, dict] = {}
                    for _ in range(12):
                        if {"device.activity", "config.staged", "config.applied"} <= set(received.keys()):
                            break
                        msg = await asyncio.wait_for(ws.receive_json(), timeout=5.0)
                        ev = msg.get("event")
                        if ev:
                            received[ev] = msg

                    self.assertIn("device.activity", received)
                    self.assertEqual(received["device.activity"]["payload"]["device_id"], test_dev)
                    self.assertIn("config.staged", received)
                    self.assertTrue(received["config.staged"]["payload"]["dirty"])
                    self.assertIn("config.applied", received)
                    self.assertFalse(received["config.applied"]["payload"]["dirty"])

        asyncio.run(_run_ws())

    def test_04_named_pipe_json_rpc_auth_and_roundtrip(self) -> None:
        # Unauthenticated status.get must fail with JSON-RPC error -32001
        unauth = call_named_pipe_rpc(
            "status.get",
            {},
            token="invalid-token",
            pipe_name=self.daemon.pipe_name,
        )
        self.assertIn("error", unauth)
        self.assertEqual(unauth["error"]["code"], -32001)

        # Unauthenticated health.get succeeds
        health = call_named_pipe_rpc(
            "health.get",
            {},
            token="",
            pipe_name=self.daemon.pipe_name,
        )
        self.assertIn("result", health)
        self.assertTrue(health["result"]["ok"])

        # Authenticated status.get and config.get succeed
        status = call_named_pipe_rpc(
            "status.get",
            {},
            token=self.daemon.token,
            pipe_name=self.daemon.pipe_name,
        )
        self.assertIn("result", status)
        self.assertTrue(status["result"]["ok"])
        self.assertIn("runtime_mode", status["result"]["data"])

        cfg = call_named_pipe_rpc(
            "config.get",
            {},
            token=self.daemon.token,
            pipe_name=self.daemon.pipe_name,
        )
        self.assertIn("result", cfg)
        self.assertIn("committed", cfg["result"]["data"])
        self.assertIn("draft", cfg["result"]["data"])


if __name__ == "__main__":
    unittest.main()
