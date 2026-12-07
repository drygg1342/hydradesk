<div align="center">

# HydraDesk

**One PC — Up to 12 Independent Heads**  
*Один ПК — до 12 независимых голов*

A complete Windows 10/11 (x64) multiseat suite for turning a single physical computer into **2 to 12 independent simultaneous workstations** — featuring a WDK 10 kernel-mode driver suite, a live Win32/COM/WASAPI multiseat engine & Windows service, a bilingual (`RU` / `EN`) React desktop control panel, native `.NET 4.8` system tray & launcher, and full CLI automation.

[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0284c7.svg)](#)
[![Python](https://img.shields.io/badge/python-3.11%2B-06b6d4.svg)](#)
[![Frontend](https://img.shields.io/badge/UI-React%2018%20%2B%20TypeScript-10b981.svg)](#)
[![License](https://img.shields.io/badge/license-MIT-8b5cf6.svg)](LICENSE)

</div>

---

## Overview / О проекте

**HydraDesk** позволяет разделить один системный блок Windows на **2–12 независимых рабочих мест** без тонких клиентов, гипервизоров и виртуальных машин. Каждое рабочее место получает собственный монитор (или виртуальную/разделённую зону экрана), клавиатуру, мышь, аудиоустройства вывода/записи, USB-концентраторы, выделенный IPv4-адрес, маску ядер процессора и профиль автологина Windows.

### Key Capabilities
- **Real Windows Hardware Discovery & Live PnP:** Enumerates physical monitors & GPU outputs (`EnumDisplayDevicesW` / CCD `QueryDisplayConfig` / WMI EDID), HID keyboards & mice (`GetRawInputDeviceList`), WASAPI audio endpoints (`IMMDeviceEnumerator` + live `PolicyConfigClient` switching), USB host-controller/hub trees (`CfgMgr32`), network adapters, local Windows users, and WTS sessions.
- **Live Input Identification (`WM_INPUT`):** Press any key or move any mouse to instantly highlight the exact physical hardware tile in the UI.
- **Dual-Mode Multiseat Runtime:**
  - **User-Mode Runtime (Zero-Reboot):** Works immediately without disabling Secure Boot or Test Signing — split-monitor zones (`2x1`, `1x2`, `2x2`), independent Raw Input multi-cursor overlays, click-through Win32 Monitor Identify (`1.1`, `1.2`) & `Ctrl+F12` HUD overlays, WASAPI default audio switching, and Win32 Job Object CPU core affinity.
  - **Kernel-Mode Driver Suite (`drivers/`, WDK 10):** Full source, INF, `.vcxproj`, `.sln`, CMake, and signing/install scripts for:
    - `hydra_input_filter.sys` — KMDF 1.15 upper filter for `kbdclass`/`mouclass` with Safe Mode bypass, hardware routing, seat locking, and `Ctrl+F12` / `Ctrl+Alt+F12` hotkeys.
    - `hydra_vdisplay.dll` — UMDF 2.0 + IddCx 1.4 Indirect Display Driver with 128-byte VESA EDID 1.4 generator (`HYD`) and split-display support.
    - `hydra_net_wfp.sys` — WFP ALE Bind/Connect Redirect v4 driver for per-seat static IPv4 binding with 3-mode app/folder rules.
- **5-Tab Bilingual Desktop UI (`RU` / `EN`):** Workplaces drag-and-drop canvas (with GPU multi-monitor exclusivity conflict protection), General Settings, Extended Settings (CPU affinity matrix, virtual/split displays, DPMS, USB FSF, hotkeys), Network & IPv4 rules, and About / Driver Preflight / Diagnostics ZIP builder.
- **Transactional Config & Security:** Draft/Apply/Cancel staging, Config Diff viewer, named hardware profiles, `.hdbak` ZIP backups, Windows DPAPI credential vault, and sanitized diagnostics bundles.
- **Native Windows Host, System Tray & CLI:** Compiled `.NET 4.8` `HydraDesk.exe` & `HydraTray.exe` plus `hydractl` over authenticated Named Pipe (`\\.\pipe\HydraDeskIPC`) and Localhost REST/WebSocket.

---

## Screenshots

| Workplaces (`RU` · Hydra Ocean) | General Settings (`RU`) | Workplaces (`EN` · Dark Slate) |
|---|---|---|
| ![Workplaces Light RU](docs/screenshots/workplaces-light-ru.png) | ![General RU](docs/screenshots/general-ru.png) | ![Workplaces Dark EN](docs/screenshots/workplaces-dark-en.png) |

---

## Architecture

```text
hydradesk/
├── drivers/                 # WDK 10 Kernel & Indirect Display Driver Suite (C11/C++17)
│   ├── common/hydra_ioctl.h # Shared packed binary ABI (15 IOCTLs, 17 structs)
│   ├── hydra_input_filter/  # KMDF upper filter for kbdclass & mouclass
│   ├── hydra_vdisplay/      # UMDF 2.0 + IddCx 1.4 virtual & split display driver
│   ├── hydra_net_wfp/       # WFP ALE Bind/Connect Redirect v4 callout driver
│   └── scripts/             # Preflight, test-cert, build, install & uninstall scripts
├── engine/                  # Core Python 3.12 Multiseat Engine & IPC Daemon
│   ├── hardware/            # Live Win32/COM/CCD/WASAPI/CfgMgr32/WTS discovery & PnP
│   ├── input/               # WM_INPUT live identification & Ctrl+F12 hotkeys
│   ├── drivers/             # ctypes IOCTL ABI mirror & DeviceIoControl bridge
│   ├── runtime/             # Dual-mode orchestrator, multi-cursor, overlays, affinity
│   ├── config/              # Transactional Draft/Apply/Cancel, DPAPI vault, SQLite audit
│   ├── licensing/           # Local HMAC-SHA256 licensing & master package manager
│   ├── diagnostics/         # Sanitized 5-level ZIP report & System Restore helper
│   └── ipc/                 # Bearer-auth aiohttp REST/WS + Named Pipe JSON-RPC 2.0
├── service/                 # Windows Service wrapper (HydraDeskSvc)
├── ui/
│   ├── frontend/            # React 18 + TypeScript + Vite SPA
│   └── native/              # C# .NET 4.8 HydraDesk.cs & HydraTray.cs
├── cli/                     # hydractl CLI (.py / .cmd / .ps1)
├── installer/               # HydraSetup.ps1, HydraDesk.iss, build-release.ps1, launcher
├── docs/                    # SPEC.md, ARCHITECTURE.md & showcase screenshots
└── tests/                   # Unit, live Win32 integration & Playwright E2E suite
```

---

## Quick Start (Windows 10 / 11 x64)

### 1. Prerequisites
- Python `3.11+` (`pip install -e .` or `aiohttp`, `comtypes`, `cryptography`, `pillow`, `psutil`, `pydantic`, `pywin32`, `websockets`)
- Node.js `20+` (for building `ui/frontend`)
- Built-in `.NET Framework 4.8` (`csc.exe` — included with Windows 10/11)

### 2. Build Frontend & Native Executables
```powershell
cd ui\frontend
npm install
npm run build

cd ..\..
powershell -ExecutionPolicy Bypass -File ui\native\build-native.ps1
```

### 3. Launch HydraDesk
```cmd
installer\start-hydradesk.cmd
```
This starts `python -m engine.daemon`, launches `HydraTray.exe` in the system tray, and opens the `HydraDesk.exe` desktop window.

### 4. CLI Usage (`hydractl`)
```powershell
python -m cli.hydractl status
python -m cli.hydractl devices list
python -m cli.hydractl displays identify --duration 4
python -m cli.hydractl workplaces start
python -m cli.hydractl config diff
python -m cli.hydractl config apply
python -m cli.hydractl drivers preflight --json
```

---

## Building & Installing Kernel Drivers (Optional, Requires WDK 10)
By default, HydraDesk runs immediately in **User-Mode Runtime** without rebooting or disabling Secure Boot. To build and test-sign the WDK 10 kernel drivers on a machine with Visual Studio + Windows Driver Kit 10:
```powershell
powershell -ExecutionPolicy Bypass -File drivers\scripts\driver-preflight.ps1
powershell -ExecutionPolicy Bypass -File drivers\scripts\create-test-cert.ps1
powershell -ExecutionPolicy Bypass -File drivers\scripts\build-drivers.ps1
powershell -ExecutionPolicy Bypass -File drivers\scripts\install-drivers.ps1
```
All kernel drivers include automatic Windows Safe Mode boot bypass (`*InitSafeBootMode > 0`) and registry backup/rollback in `install-drivers.ps1`.

---

## Running the Automated Test Suite
```powershell
python tests\run_all.py --all
```
Runs unit tests (IOCTL ABI parity, EDID checksum, transactional config, DPAPI vault, licensing, IP rules), live Windows integration tests (real monitors/HID/WASAPI/USB/IPC/CLI/overlays/native `.exe` build), and Playwright Chromium E2E UI tests.

---

## License
MIT License — see [LICENSE](LICENSE).
