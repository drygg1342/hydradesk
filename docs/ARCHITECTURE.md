# System Architecture — HydraDesk

> **Product Name:** **HydraDesk** (Windows 10/11 x64 Multiseat Suite)  
> **Tagline:** *One PC — Up to 12 Independent Heads*  
> **Version:** `1.0.0` (`1.0.0-x64`)

---

## 1. High-Level Architecture

```mermaid
flowchart TB
    subgraph L3["Layer 3: Presentation & Desktop UX (ui/)"]
        GUI["HydraDesk Desktop UI<br/>(React 18 + TypeScript + Vite -> ui/dist/)"]
        HOST["Native Desktop Host & Tray<br/>(HydraDesk.exe / HydraTray.exe<br/>C# .NET 4.8)"]
        OSD["Native Win32 Overlays<br/>(Monitor Identify 1..12, Split Borders,<br/>Ctrl+F12 OSD, Multi-Cursor Pointers)"]
    end

    subgraph L4["Layer 4: CLI & Installer (cli/, installer/)"]
        CLI["hydractl CLI<br/>(Status, Seats, Devices, IP, Profiles,<br/>Backup, Diagnostics, Master License)"]
        INST["Installer & Packager<br/>(HydraSetup.ps1, HydraDesk.iss, Packager)"]
    end

    subgraph IPC["Authenticated Local IPC Bus"]
        HTTP["Localhost HTTP REST + WebSocket<br/>127.0.0.1:47821 (Bearer Token)"]
        PIPE["Windows Named Pipe<br/>\\\\.\\pipe\\HydraDeskIPC (JSON-RPC 2.0)"]
    end

    subgraph L2["Layer 2: Core Multiseat Engine & Windows Service (engine/, service/)"]
        SVC["HydraDeskSvc (pywin32 ServiceFramework)<br/>+ User-Mode Daemon (python -m engine.daemon)"]
        HW["Real Hardware Discovery & Live PnP<br/>(CCD/DXGI, RawInput, WASAPI COM,<br/>CfgMgr32 USB Tree, Network, WTS)"]
        RAW["Live Input Identification Engine<br/>(WM_INPUT RIDEV_INPUTSINK -> Blink Events)"]
        ORCH["Dual-Mode Multiseat Orchestrator<br/>(Kernel IOCTL Mode + User-Mode Split/Multi-Cursor,<br/>Audio PolicyConfig, CPU Affinity, Auto-Logon, Hotkeys)"]
        CFG["Transactional Config, Profiles, Vault & Diagnostics<br/>(Draft/Apply/Cancel, DPAPI, SQLite Audit, ZIP Bundle)"]
        DRVBR["Driver IOCTL Bridge<br/>(DeviceIoControl + Packed ctypes ABI)"]
    end

    subgraph L1["Layer 1: Windows Kernel-Mode Driver Suite (drivers/)"]
        K1["hydra_input_filter.sys<br/>(KMDF Upper Filter: kbdclass & mouclass)"]
        K2["hydra_vdisplay.dll<br/>(UMDF 2.0 + IddCx Virtual & Split Displays)"]
        K3["hydra_net_wfp.sys<br/>(WFP ALE Bind/Connect Redirect v4)"]
        KH["drivers/common/hydra_ioctl.h<br/>(Single Source of Truth IOCTL ABI)"]
    end

    GUI <--> HTTP
    HOST --> GUI
    HOST <--> PIPE
    CLI <--> PIPE
    CLI <--> HTTP
    SVC --> HTTP
    SVC --> PIPE
    SVC --> HW
    SVC --> RAW
    SVC --> ORCH
    SVC --> CFG
    ORCH --> OSD
    ORCH --> DRVBR
    DRVBR -. "DeviceIoControl (when signed/installed)" .-> K1
    DRVBR -. "DeviceIoControl (when signed/installed)" .-> K2
    DRVBR -. "DeviceIoControl (when signed/installed)" .-> K3
    KH --- K1
    KH --- K2
    KH --- K3
    KH -. "ABI Parity Verified" .-> DRVBR
```

---

## 2. Layer Summary

### 2.1 Layer 1 — Windows Kernel-Mode Driver Suite (`drivers/`)
- **`drivers/common/hydra_ioctl.h`**: Single source of truth (`FILE_DEVICE_HYDRA = 0x8000`, `HYDRA_IOCTL_ABI_VERSION = 0x00010000UL`, 15 `IOCTL_HYDRA_*` codes, 17 `#pragma pack(push, 1)` structs).
- **`drivers/hydra_input_filter/`**: KMDF 1.15 upper filter for `kbdclass` & `mouclass` with Safe Mode bypass (`*InitSafeBootMode > 0`), FNV-1a 64-bit HWID routing, `DISPATCH_LEVEL` spinlock-protected seat lock, 256-entry telemetry ring buffer, `Ctrl+F12` switcher, and `Ctrl+Alt+F12` emergency recovery.
- **`drivers/hydra_vdisplay/`**: UMDF 2.0 + IddCx 1.4 Indirect Display Driver with 128-byte VESA EDID 1.4 generator (`HYD` PNP ID `0x2324`), `2x1`/`1x2`/`2x2` split-monitor layout manager, and D3D11/DXGI `SwapChainProcessor`.
- **`drivers/hydra_net_wfp/`**: WFP ALE Bind/Connect Redirect v4 callout driver mapping process session IDs to static seat IPv4s with 3-mode application/folder matching (`all_apps`, `selected_only`, `all_except_selected`).
- **`drivers/scripts/`**: `driver-preflight.ps1`, `create-test-cert.ps1`, `build-drivers.ps1`, `install-drivers.ps1`, `uninstall-drivers.ps1`.

### 2.2 Layer 2 — Core Engine & Windows Service (`engine/`, `service/`)
- **Hardware Discovery (`engine/hardware/`)**: `EnumDisplayDevicesW` / `QueryDisplayConfig` / WMI EDID (`displays.py`), `GetRawInputDeviceList` (`input_devices.py`), COM `IMMDeviceEnumerator` + `IPolicyConfig` (`audio.py`), `CfgMgr32` USB tree (`usb_topology.py`), `psutil` + `Get-NetIPConfiguration` (`network.py`), `NetUserEnum` + `WTSEnumerateSessionsW` (`users_sessions.py`), `WM_DEVICECHANGE` live PnP (`pnp_monitor.py`).
- **Live Input & Hotkeys (`engine/input/`)**: `HWND_MESSAGE` `WM_INPUT` (`RIDEV_INPUTSINK`) live keyboard/mouse blink events + `Ctrl+F12` / `Ctrl+Alt+L` / `Ctrl+Alt+F12`.
- **Dual-Mode Runtime (`engine/runtime/`)**: Kernel IOCTL bridge + immediate User-Mode Runtime (split-screen zones, independent layered Win32 cursors, click-through Monitor Identify / OSD overlays, Win32 Job Object CPU core affinity, DPAPI auto-logon vault).
- **Config, Licensing & Diagnostics (`engine/config/`, `engine/licensing/`, `engine/diagnostics/`)**: Transactional Draft/Apply/Cancel `ConfigStore`, Config Diff, hardware profiles, `.hdbak` ZIP backups, HMAC-SHA256 local licensing (`HYDRA-<TIER>-XXXX-XXXX-XXXX`), and sanitized 5-level Diagnostics ZIP builder.
- **IPC & Service (`engine/ipc/`, `service/hydra_service.py`)**: Bearer-authenticated `aiohttp` REST + WebSocket (`127.0.0.1:47821`), 4-byte LE framed Named Pipe JSON-RPC 2.0 (`\\.\pipe\HydraDeskIPC`), and `HydraDeskSvc` Windows Service.

### 2.3 Layer 3 & 4 — GUI, Native Host/Tray, CLI & Installer (`ui/`, `cli/`, `installer/`)
- **Frontend (`ui/frontend/`)**: React 18 + TypeScript + Vite SPA (RU default + EN, 3 interface styles, 4 color schemes, 5 tabs, 20 modals, HTML5 drag-and-drop).
- **Native Shell (`ui/native/`)**: `.NET 4.8` `HydraDesk.exe` launcher + `HydraTray.exe` Windows system tray applet.
- **CLI & Installer (`cli/`, `installer/`)**: `hydractl.py` / `.cmd` / `.ps1`, `HydraSetup.ps1`, `HydraDesk.iss`, `build-release.ps1`, `start-hydradesk.cmd`.
