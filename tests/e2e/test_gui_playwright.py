"""Playwright Chromium E2E Verification Suite for HydraDesk Control Desktop GUI (ARCHITECTURE §7.3).

Runs against a real isolated `python -m engine.daemon` serving the built `ui/dist/` bundle:
- Verifies all 5 tabs in Russian (default) and English (instant zero-reload switch) + Dark theme
- Drags a real detected host device from `Система` to `Место 2`, verifies `Применить` enables & commits
- Triggers real WebSocket `device.activity` event and verifies `.device-tile--active` highlight appears
- Opens and verifies key modals: Login, IP Assign, CPU Affinity, Hotkey (prohibited combo check),
  Activation, and Support/Diagnostics
- Captures PNG verification screenshots into `tests/artifacts/screenshots/`
- Asserts ZERO browser console errors and ZERO uncaught page exceptions
"""

from __future__ import annotations

import time
import unittest

from playwright.sync_api import Page, sync_playwright

from tests.helpers import LiveDaemonFixture, PROJECT_ROOT, SCREENSHOTS_DIR


def _css_escape_attr(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"')


def _close_top_modal(page: Page) -> None:
    close_btn = page.locator(".modal-window .modal-close").first
    if close_btn.is_visible():
        close_btn.click()
        page.wait_for_timeout(150)


class TestGuiPlaywrightE2E(unittest.TestCase):
    """Full Playwright Chromium E2E verification against live daemon + ui/dist/."""

    @classmethod
    def setUpClass(cls) -> None:
        dist_index = PROJECT_ROOT / "ui" / "dist" / "index.html"
        if not dist_index.is_file():
            raise RuntimeError(f"Built frontend bundle missing: {dist_index}")

        SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        cls._daemon_ctx = LiveDaemonFixture(enable_raw_input=False, enable_pnp=False)
        cls.daemon = cls._daemon_ctx.__enter__()

        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(headless=True)
        cls.context = cls.browser.new_context(viewport={"width": 1366, "height": 860})
        cls.page = cls.context.new_page()

        cls.console_errors: list[str] = []
        cls.page_errors: list[str] = []

        def _on_console(msg) -> None:
            if msg.type == "error":
                cls.console_errors.append(msg.text)

        def _on_page_error(exc) -> None:
            cls.page_errors.append(str(exc))

        cls.page.on("console", _on_console)
        cls.page.on("pageerror", _on_page_error)

        app_url = f"{cls.daemon.base_url}/?token={cls.daemon.token}"
        cls.page.goto(app_url, wait_until="networkidle", timeout=20000)
        # Wait for real hardware tiles to render
        cls.page.locator('[data-testid="tab-panel-workplaces"]').wait_for(state="visible", timeout=15000)
        cls.page.locator(".device-tile").first.wait_for(state="visible", timeout=15000)
        # Allow WebSocket connection to settle
        cls.page.wait_for_timeout(500)

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls.context.close()
        except Exception:
            pass
        try:
            cls.browser.close()
        except Exception:
            pass
        try:
            cls._pw.stop()
        except Exception:
            pass
        cls._daemon_ctx.__exit__(None, None, None)

    def test_01_all_five_tabs_russian_default_and_english_switch(self) -> None:
        page = self.page

        # Verify default language must be Russian (FP-002)
        self.assertIn("Рабочие места", page.locator('[data-testid="tab-workplaces"]').inner_text())
        self.assertIn("Общие настройки", page.locator('[data-testid="tab-general"]').inner_text())
        self.assertIn("Расширенные настройки", page.locator('[data-testid="tab-extended"]').inner_text())
        self.assertIn("Настройки сети", page.locator('[data-testid="tab-network"]').inner_text())
        self.assertIn("О программе", page.locator('[data-testid="tab-about"]').inner_text())

        # Layout regression guard: unassigned tiles in Система must not overlap Common Devices accordion
        last_tile_box = page.locator('[data-testid="dropzone-system"] .device-tile').last.bounding_box()
        common_btn_box = page.locator('[data-testid="btn-common-accordion"]').bounding_box()
        if last_tile_box and common_btn_box:
            self.assertLessEqual(
                last_tile_box["y"] + last_tile_box["height"],
                common_btn_box["y"] + 2,
                f"Device tiles in Система overlap Common Devices accordion: last_tile={last_tile_box}, common_btn={common_btn_box}",
            )

        # Capture all 5 tabs in Russian
        ru_tabs = [
            ("workplaces", "01_tab_workplaces_ru.png"),
            ("general", "02_tab_general_ru.png"),
            ("extended", "03_tab_extended_ru.png"),
            ("network", "04_tab_network_ru.png"),
            ("about", "05_tab_about_ru.png"),
        ]
        for tab_id, shot_name in ru_tabs:
            page.locator(f'[data-testid="tab-{tab_id}"]').click()
            page.locator(f'[data-testid="tab-panel-{tab_id}"]').wait_for(state="visible", timeout=8000)
            page.wait_for_timeout(200)
            page.screenshot(path=str(SCREENSHOTS_DIR / shot_name), full_page=False)

        # Switch language instantly to English (zero reload)
        page.locator('[data-testid="lang-btn-en"]').click()
        page.wait_for_timeout(200)
        self.assertIn("Workplaces", page.locator('[data-testid="tab-workplaces"]').inner_text())
        self.assertIn("General Settings", page.locator('[data-testid="tab-general"]').inner_text())
        self.assertIn("Extended Settings", page.locator('[data-testid="tab-extended"]').inner_text())
        self.assertIn("Network", page.locator('[data-testid="tab-network"]').inner_text())
        self.assertIn("About", page.locator('[data-testid="tab-about"]').inner_text())

        # Navigate all 5 tabs in English as well
        for tab_id in ("general", "extended", "network", "about", "workplaces"):
            page.locator(f'[data-testid="tab-{tab_id}"]').click()
            page.locator(f'[data-testid="tab-panel-{tab_id}"]').wait_for(state="visible", timeout=8000)
        page.wait_for_timeout(150)
        page.screenshot(path=str(SCREENSHOTS_DIR / "06_tab_workplaces_en.png"), full_page=False)

        # Test live Dark Theme switch (FP-003)
        page.locator('[data-testid="theme-btn-dark"]').click()
        page.wait_for_timeout(200)
        page.screenshot(path=str(SCREENSHOTS_DIR / "07_dark_theme_en.png"), full_page=False)

        # Restore Light theme and Russian default for remaining tests
        page.locator('[data-testid="theme-btn-light"]').click()
        page.locator('[data-testid="lang-btn-ru"]').click()
        page.wait_for_timeout(200)
        # Cancel any staged theme/language draft so bottom Apply starts clean
        cancel_btn = page.locator('[data-testid="btn-cancel"]')
        if cancel_btn.is_enabled():
            cancel_btn.click()
            page.wait_for_timeout(250)

    def test_02_drag_real_device_from_system_to_seat2_apply_commits(self) -> None:
        page = self.page
        page.locator('[data-testid="tab-workplaces"]').click()
        page.locator('[data-testid="tab-panel-workplaces"]').wait_for(state="visible", timeout=8000)

        apply_btn = page.locator('[data-testid="btn-apply"]')
        self.assertTrue(apply_btn.is_disabled(), "Apply button must be disabled before staging changes")

        # Locate a real draggable keyboard/mouse/audio device currently in Система
        sys_tiles = page.locator('[data-testid="dropzone-system"] .device-tile[draggable="true"]')
        count = sys_tiles.count()
        self.assertGreaterEqual(count, 1, "Expected at least 1 real draggable device in Система")

        # Prefer keyboard or mouse tile for clean exclusive drag
        chosen = sys_tiles.first
        for idx in range(count):
            t = sys_tiles.nth(idx)
            tid = t.get_attribute("data-testid") or ""
            if tid in ("device-tile-keyboard", "device-tile-mouse"):
                chosen = t
                break

        dev_id = chosen.get_attribute("data-device-id")
        self.assertTrue(dev_id, "Dragged tile must have data-device-id")

        target_seat2 = page.locator('[data-testid="workplace-card-2"]')
        chosen.drag_to(target_seat2)
        page.wait_for_timeout(350)

        # If composite/paired USB confirmation modal opened, confirm it
        confirm_modal = page.locator('[data-testid="modal-drag-confirm"]')
        if confirm_modal.is_visible():
            confirm_modal.locator(".btn--primary").click()
            page.wait_for_timeout(350)

        # Apply button MUST now be enabled (dirty=true)
        self.assertTrue(apply_btn.is_enabled(), "Apply button must enable after dragging device to Место 2")
        page.screenshot(path=str(SCREENSHOTS_DIR / "08_after_drag_dirty.png"), full_page=False)

        # Commit via Apply button
        apply_btn.click()
        # Wait for Apply button to become disabled again
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and not apply_btn.is_disabled():
            page.wait_for_timeout(150)
        self.assertTrue(apply_btn.is_disabled(), "Apply button must return to disabled after committing")

        # Verify device now renders inside Место 2 and is committed on backend
        escaped_id = _css_escape_attr(dev_id)
        seat2_tile = page.locator(f'[data-testid="workplace-devices-2"] [data-device-id="{escaped_id}"]')
        self.assertEqual(seat2_tile.count(), 1, f"Dragged device {dev_id} not found inside Место 2")

        code, cfg = self.daemon.http_request("GET", "/api/v1/config")
        self.assertEqual(code, 200)
        self.assertFalse(cfg["data"]["dirty"])
        excl = cfg["data"]["committed"]["device_assignments"]["exclusive"]
        self.assertEqual(excl.get(dev_id), 2, f"Expected {dev_id} committed to seat 2, got {excl}")

    def test_03_simulated_device_activity_adds_highlight_class_via_websocket(self) -> None:
        page = self.page
        page.locator('[data-testid="tab-workplaces"]').click()

        # Pick a visible keyboard or mouse tile on screen
        tile = page.locator('[data-testid="device-tile-keyboard"], [data-testid="device-tile-mouse"]').first
        tile.wait_for(state="visible", timeout=8000)
        dev_id = tile.get_attribute("data-device-id")
        dev_cls = (tile.get_attribute("data-testid") or "").replace("device-tile-", "") or "keyboard"
        self.assertTrue(dev_id)

        # Trigger live backend WebSocket event
        code, res = self.daemon.http_request(
            "POST",
            "/api/v1/input/simulate-activity",
            {"device_id": dev_id, "device_type": dev_cls, "detail": "Playwright KeyDown VK=0x41"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])

        # Assert highlight class `.device-tile--active` appears on exact matching tile
        escaped_id = _css_escape_attr(dev_id)
        active_selector = f'[data-device-id="{escaped_id}"].device-tile--active'
        page.locator(active_selector).first.wait_for(state="visible", timeout=6000)
        self.assertEqual(
            page.locator(active_selector).first.get_attribute("data-active"),
            "true",
        )
        page.screenshot(path=str(SCREENSHOTS_DIR / "09_device_activity_highlight.png"), full_page=False)

    def test_04_key_modals_open_and_function_cleanly(self) -> None:
        page = self.page
        page.locator('[data-testid="tab-workplaces"]').click()
        page.wait_for_timeout(150)

        # 1. Login Modal (Workplace 2 -> Назначить пользователя)
        page.locator('[data-testid="workplace-menu-btn-2"]').click()
        page.locator('[data-testid="menu-item-user"]').click()
        page.locator('[data-testid="modal-login"]').wait_for(state="visible", timeout=6000)
        page.screenshot(path=str(SCREENSHOTS_DIR / "10_modal_login.png"), full_page=False)
        _close_top_modal(page)

        # 2. IP Assignment Modal (Workplace 2 -> Назначить IP адрес)
        page.locator('[data-testid="workplace-menu-btn-2"]').click()
        page.locator('[data-testid="menu-item-ip"]').click()
        page.locator('[data-testid="modal-ip-assign"]').wait_for(state="visible", timeout=6000)
        page.screenshot(path=str(SCREENSHOTS_DIR / "11_modal_ip_assign.png"), full_page=False)
        _close_top_modal(page)

        # 3. CPU Affinity Modal (System Menu -> Назначение ядер процессора)
        page.locator('[data-testid="btn-system-menu"]').click()
        page.locator('[data-testid="menu-item-cpu"]').click()
        page.locator('[data-testid="modal-cpu-affinity"]').wait_for(state="visible", timeout=6000)
        page.screenshot(path=str(SCREENSHOTS_DIR / "12_modal_cpu_affinity.png"), full_page=False)
        _close_top_modal(page)

        # 4. Hotkey Switcher Modal (System Menu -> Горячая клавиша) + prohibited key validation
        page.locator('[data-testid="btn-system-menu"]').click()
        page.locator('[data-testid="menu-item-hotkey"]').click()
        page.locator('[data-testid="modal-hotkey"]').wait_for(state="visible", timeout=6000)
        hk_input = page.locator('[data-testid="hotkey-capture-input"]')
        hk_input.focus()
        page.keyboard.press("c")
        page.locator('[data-testid="hotkey-error"]').wait_for(state="visible", timeout=4000)
        page.screenshot(path=str(SCREENSHOTS_DIR / "13_modal_hotkey.png"), full_page=False)
        _close_top_modal(page)

        # 5. Activation Modal (General Tab -> Регистрация)
        page.locator('[data-testid="tab-general"]').click()
        page.locator('[data-testid="btn-registration"]').click()
        page.locator('[data-testid="modal-activation"]').wait_for(state="visible", timeout=6000)
        page.screenshot(path=str(SCREENSHOTS_DIR / "14_modal_activation.png"), full_page=False)
        _close_top_modal(page)

        # 6. Support & Diagnostics Modal (Bottom Bar -> Запрос в службу поддержки)
        page.locator('[data-testid="btn-support"]').click()
        page.locator('[data-testid="modal-support"]').wait_for(state="visible", timeout=6000)
        page.screenshot(path=str(SCREENSHOTS_DIR / "15_modal_support.png"), full_page=False)
        _close_top_modal(page)

    def test_05_zero_console_errors_and_zero_page_exceptions(self) -> None:
        self.assertEqual(
            self.console_errors,
            [],
            f"Browser console errors detected during E2E run: {self.console_errors}",
        )
        self.assertEqual(
            self.page_errors,
            [],
            f"Uncaught page exceptions detected during E2E run: {self.page_errors}",
        )


if __name__ == "__main__":
    unittest.main()
