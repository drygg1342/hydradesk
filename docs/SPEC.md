# Product Specification — HydraDesk

> **Tagline (EN):** *One PC — Up to 12 Independent Heads*  
> **Tagline (RU):** *Один ПК — до 12 независимых голов*  
> **Version:** `1.0.0` (`1.0.0-x64`)  
> **Platform:** Microsoft Windows 10 / 11 (x64)  
> **Default Language:** Russian (`ru-RU`) with instant zero-reload switching to English (`en-US`).

---

## 1. Product Overview

**HydraDesk** is a Windows-native multiseat software suite that turns a single physical Windows PC into **2 to 12 independent simultaneous user workstations ("workplaces" / "рабочие места")** without thin clients, virtual machines, or hypervisors.

Each workplace receives its own:
- Physical or virtual monitor(s) / display surface(s) (`1.1`, `1.2`, `2.1`, ...) or tiled split-monitor zones (`2x1`, `1x2`, `2x2`)
- Dedicated keyboard(s), mouse(s), touchscreen(s), and HID controller(s)
- Exclusive or shared WASAPI audio playback and capture endpoints
- Webcams, smart-card readers, and cascaded USB hubs (with optional FSF storage/optical isolation)
- Optional dedicated static IPv4 address (with per-application and per-folder binding rules)
- Optional logical CPU core affinity mask (enforced via Win32 Job Objects)
- Independent Windows user session / desktop with DPAPI-encrypted auto-logon credentials

---

## 2. Visual Design System & Themes

- **Brand Emblem:** Geometric multi-head Hydra crest (3 branching diamond nodes in Cyan `#06B6D4`, Emerald `#10B981`, and Violet `#8B5CF6` over an Ocean Blue `#0284C7` hub).
- **Interface Styles (`Стили интерфейса`):** `HydraDesk Classic` (`classic`), `Modern` (`modern`), `Compact` (`compact`) — switched live without reload.
- **Color Schemes (`Цветовая схема`):** `System` (`system`), `Hydra Ocean` (`hydra_ocean`), `Dark Slate` (`dark_slate`), `High Contrast` (`high_contrast`) — switched live without reload.
- **Device Tile Visual States:**
  1. **Normal Assigned:** `2px` ocean-blue border, crisp icon and label.
  2. **Active Input:** Warm orange `#F59E0B` glow border triggered in real time by `WM_INPUT` keypress or mouse movement.
  3. **Newly Connected (Hotplug):** Blinking red/purple outer frame + dot for `2..20s` (`insert_indication_duration`).
  4. **Shared Device:** Top-left shared-nodes badge (audio/USB hub shared across workplaces).
  5. **Disconnected / No Monitor:** Dashed translucent border with unplugged icon.
  6. **GPU Conflict:** Red warning triangle `!` when multi-monitor GPU exclusivity is violated.
  7. **Arrested (Unlicensed Seat):** Gray hatched overlay when seat index exceeds active license `seat_count`.
  8. **Grouped (Whole-Details Mode):** `*N` count pill for collapsed device classes.

---

## 3. Main Window Shell & 5 Primary Tabs

- **Top Status Strip:** HydraDesk crest + title, version & license badge (`v1.0.0 · Open/Local Pro-12`), live engine state LED pill, runtime mode (`User-Mode Runtime` / `Kernel Mode`), active workplace badge, admin privilege badge, WebSocket status, quick `[RU | EN]` and `[☀ | 🌙]` toggles, and Minimize to Taskbar.
- **Navigation Tabs (`Ctrl+1..5`):**
  1. **`Рабочие места` / `Workplaces`** — Left `Система` pool + collapsible `Общие устройства` shared pool + System `☰` menu; toolbar (`Определить мониторы`, `Разделить монитор`, `Обновить оборудование`, `Профили`, `Тест подсветки`, `Инвентарь`); scrollable grid of `Место 1..N` (`2..12`) cards with interactive LEDs, inline rename, drag-and-drop, and Workplace/Device context menus.
  2. **`Общие настройки` / `General Settings`** — Windows tools (`Proxy`, `Device Manager`, `Network Connections`, `Screensaver`, `Background`), HydraDesk core controls (`Enable/Disable`, `Start/Stop Workplaces`, 3-option startup mode, language/style/theme, admin-only lock), Profiles/Backup/Restore Point bar, Workplace quick-status & auto-logon table, and Activation/Seat-Count (`2..12`) section.
  3. **`Расширенные настройки` / `Extended Settings`** — Interactive CPU Core Affinity grid, Display/Hardware Cursor/Force-Bind/GPU-Isolation/DPMS/Video-Reset controls, Virtual Display & Split-Monitor (`2x1`/`1x2`/`2x2`) manager, USB Hub FSF + Audio defaults, Per-Seat Power Permissions / `SharedPCMode` / Auto-Start Apps (`{wpn}`) / Isolated Folders, Hotkeys (`Ctrl+F12`, `Ctrl+Alt+L`, `Ctrl+Alt+F12`), Special & Experimental Settings, and Log Verbosity viewer.
  4. **`Настройки сети` / `Network & IP`** — Live host NICs & IPv4 table, Static IPv4 Alias helper, per-workplace IPv4 assignment dropdowns, and 3-mode (`all_apps` / `selected_only` / `all_except_selected`) shared Applications & Folders binding table with filesystem picker.
  5. **`О программе` / `About`** — Installation ID, hardware fingerprint (`HWID`), local license status, live Kernel Driver & Security Preflight panel (`hydra_input_filter`, `hydra_vdisplay`, `hydra_net_wfp`, TestSigning/SecureBoot/HVCI/WDK, conflict scanner), check updates, and Diagnostics/Support bundle entry.
- **Persistent Bottom Bar:** Conditional `Перезагрузка системы` (when `requires_reboot == true`), `Применить` (with pending count badge), `Отмена`, `Помощь (F1)` + `Shift+F1` click-to-explain inspector, click-to-copy `ID инсталляции`, `Сравнить (Diff)`, `Запрос в службу поддержки`, `Помощник конфигурации` (4-step Wizard), and `Выход`.

---

## 4. CLI (`hydractl`), Native Tray & Overlays

- **Native Desktop Host (`HydraDesk.exe`) & Tray (`HydraTray.exe`):** Compiled `.NET 4.8` executables; `HydraDesk.exe` ensures `engine.daemon` is running and opens the chromeless app window; `HydraTray.exe` provides a real Windows `NotifyIcon` with bilingual context menu, status LED icon, and per-workplace controls.
- **Click-Through Win32 Overlays:** `Monitor Identify` (`1.1`, `1.2`), forced red `A.S` display flash, Split-Monitor zone borders, `Ctrl+F12` switcher HUD toast, and User-Mode independent secondary mouse cursors.
- **CLI (`hydractl`):** Named Pipe (`\\.\pipe\HydraDeskIPC`) JSON-RPC 2.0 + HTTP REST fallback across 14 subcommands (`status`, `devices`, `workplaces`, `config`, `service`, `displays`, `input`, `audio`, `profiles`, `backup`, `license`, `drivers`, `diagnostics`, `logs`) plus `-wpn` (exits with workplace #), `-autostart`, `--make-master`, and `--clean-license`.
