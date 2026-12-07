"""Pydantic v2 data models for configuration, hardware snapshots, licensing, and IPC."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Configuration Models (ARCHITECTURE.md §6.2 + HydraDesk v2.60/v1.0 SPEC parity)
# ---------------------------------------------------------------------------


class GeneralSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    hydra_enabled: bool = True
    workplaces_running: bool = False
    startup_mode: Literal["manual", "system_boot", "first_seat_login"] = "manual"
    language: Literal["ru", "en"] = "ru"
    interface_style: Literal["classic", "modern", "compact"] = "classic"
    color_scheme: Literal["system", "hydra_ocean", "dark_slate", "high_contrast"] = "hydra_ocean"
    admin_only_settings: bool = False
    hydra_screensaver: bool = False
    hydra_logon_background: bool = True
    ask_start_dialog: bool = True
    seat_count: int = Field(default=2, ge=2, le=12)
    runtime_preference: Literal["auto", "kernel", "usermode"] = "auto"
    # HydraDesk v2.60/v1.0 parity fields
    hide_tray_icon: bool = False
    minimize_to_taskbar: bool = True
    windows_update_guard: bool = False


class ViewSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    show_displays_without_monitors: bool = False
    show_shared_devices_in_seats: bool = True
    auto_scale_icons: bool = True
    align_workplaces: bool = True
    insert_indication_duration: int = Field(default=8, ge=2, le=20)
    confirm_drag_drop: bool = True
    # HydraDesk classic parity field
    whole_details_mode: bool = False


class HotkeySettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    switch_input_enabled: bool = True
    switch_input_modifiers: list[str] = Field(default_factory=lambda: ["Ctrl"])
    switch_input_key: str = "F12"
    lock_input_combo: str = "Ctrl+Alt+L"
    emergency_reset_combo: str = "Ctrl+Alt+F12"


class ProxySettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    type: Literal["NONE", "HTTP", "SOCKS5"] = "HTTP"
    host: str = ""
    port: int = Field(default=8080, ge=1, le=65535)
    username: str = ""
    password_ref: str = ""


class SpecialSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    special_graphics_modes: bool = False
    support_display_only_devices: bool = False
    usb_hub_auto_assign: bool = True
    hardware_cursor_compat: bool = True
    dpms_per_seat: bool = True
    dpms_idle_minutes: int = Field(default=15, ge=0, le=240)
    sandbox_gaming_compat: bool = False
    log_verbosity: Literal["TRACE", "DEBUG", "INFO", "WARN", "ERROR"] = "INFO"
    log_trace: bool = False
    log_debug: bool = False
    log_info: bool = True
    hide_lockscreen_power: bool = False
    # Exact HydraDesk Special Settings registry keys (SPEC.md §6.6)
    sameuser0: bool = False
    disableFSF: bool = False
    enableFSF: bool = True
    AAPThreshold: bool = False
    chkLevel100: bool = False
    oldboot: bool = False
    SharedPCMode: bool = False
    steamMulti: bool = True
    noGpuIso: bool = False
    forceBindOutputs: bool = False


class IpBindingRule(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: f"rule-{uuid.uuid4().hex[:8]}")
    name: str = ""
    path: str
    kind: Literal["app", "folder"] = "app"
    enabled: bool = True


class IpBindingConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    shared_rules: list[IpBindingRule] = Field(default_factory=list)


class VideoOutputMapping(BaseModel):
    model_config = ConfigDict(extra="ignore")

    output_id: str
    allow_clone: bool = False
    cloned_outputs: list[str] = Field(default_factory=list)
    hardware_cursor: bool = True
    forced_gpu_pnp_id: str = ""
    forced_edid_serial: str = ""


class DeviceAssignments(BaseModel):
    model_config = ConfigDict(extra="ignore")

    exclusive: dict[str, int] = Field(default_factory=dict)
    shared: dict[str, list[int]] = Field(default_factory=dict)
    video_outputs: dict[str, VideoOutputMapping] = Field(default_factory=dict)
    custom_icons: dict[str, str] = Field(default_factory=dict)


class SplitZone(BaseModel):
    model_config = ConfigDict(extra="ignore")

    zone_id: str
    seat_id: int = Field(ge=1, le=12)
    x: int
    y: int
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class MonitorSplitConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    source_display: str
    layout: Literal["2x1", "1x2", "2x2"] = "2x1"
    enabled: bool = False
    show_borders: bool = True
    zones: list[SplitZone] = Field(default_factory=list)


class VirtualDisplayConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: f"vdisp-{uuid.uuid4().hex[:6]}")
    connector_index: int = Field(default=0, ge=0, le=11)
    width: int = Field(default=1920, ge=640, le=7680)
    height: int = Field(default=1080, ge=480, le=4320)
    refresh_hz: int = Field(default=60, ge=24, le=240)
    enabled: bool = True
    assigned_seat: int = Field(default=0, ge=0, le=12)
    name: str = "HydraDesk Virtual Display"


class AutoLogonConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mode: Literal["prompt", "auto", "autologon"] = "prompt"
    account_type: Literal["local", "domain"] = "local"
    domain: str = ""
    username: str = ""
    password_ref: str = ""


class WorkplaceNetworkConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ipv4: str = ""
    adapter_alias: str = ""
    binding_mode: Literal["all_apps", "selected_only", "all_except_selected"] = "all_apps"


class WorkplaceAudioConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    default_render_id: str = ""
    default_capture_id: str = ""


class PowerPermissions(BaseModel):
    model_config = ConfigDict(extra="ignore")

    allow_shutdown: bool = True
    allow_reboot: bool = True
    allow_sleep: bool = True
    allow_logoff: bool = True


class AutoStartApp(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: f"app-{uuid.uuid4().hex[:8]}")
    name: str = ""
    path: str
    args: str = ""
    enabled: bool = True


class WorkplaceConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(ge=1, le=12)
    name: str = ""
    enabled: bool = True
    autologon: AutoLogonConfig = Field(default_factory=AutoLogonConfig)
    network: WorkplaceNetworkConfig = Field(default_factory=WorkplaceNetworkConfig)
    audio: WorkplaceAudioConfig = Field(default_factory=WorkplaceAudioConfig)
    cpu_affinity: list[int] = Field(default_factory=list)
    power_permissions: PowerPermissions = Field(default_factory=PowerPermissions)
    autostart_apps: list[AutoStartApp | str] = Field(default_factory=list)
    isolated_folder: str = ""
    session_timeout_min: int = Field(default=0, ge=0, le=1440)
    input_locked: bool = False
    shared_pc_mode: bool = False
    hw_cursor_per_monitor: dict[str, bool] = Field(default_factory=dict)
    custom_icons: dict[str, str] = Field(default_factory=dict)


def default_workplaces(count: int = 12) -> list[WorkplaceConfig]:
    logical_cpus = list(range(os.cpu_count() or 4))
    workplaces: list[WorkplaceConfig] = []
    for idx in range(1, count + 1):
        workplaces.append(
            WorkplaceConfig(
                id=idx,
                name=f"Место {idx}",
                enabled=idx <= 2,
                cpu_affinity=list(logical_cpus),
            )
        )
    return workplaces


class HydraConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    schema_version: int = 1
    installation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    hardware_fingerprint: str = ""
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    view_settings: ViewSettings = Field(default_factory=ViewSettings)
    hotkeys: HotkeySettings = Field(default_factory=HotkeySettings)
    proxy: ProxySettings = Field(default_factory=ProxySettings)
    special_settings: SpecialSettings = Field(default_factory=SpecialSettings)
    ip_binding: IpBindingConfig = Field(default_factory=IpBindingConfig)
    device_assignments: DeviceAssignments = Field(default_factory=DeviceAssignments)
    monitor_splits: list[MonitorSplitConfig] = Field(default_factory=list)
    virtual_displays: list[VirtualDisplayConfig] = Field(default_factory=list)
    workplaces: list[WorkplaceConfig] = Field(default_factory=lambda: default_workplaces(12))

    @field_validator("workplaces")
    @classmethod
    def _ensure_workplaces_sorted(cls, v: list[WorkplaceConfig]) -> list[WorkplaceConfig]:
        by_id = {wp.id: wp for wp in v}
        logical_cpus = list(range(os.cpu_count() or 4))
        for idx in range(1, 13):
            if idx not in by_id:
                by_id[idx] = WorkplaceConfig(
                    id=idx,
                    name=f"Место {idx}",
                    enabled=idx == 1,
                    cpu_affinity=list(logical_cpus),
                )
        # Seat 1 is always enabled per HydraDesk rule
        by_id[1].enabled = True
        return [by_id[i] for i in range(1, 13)]


# ---------------------------------------------------------------------------
# Hardware Discovery Models
# ---------------------------------------------------------------------------


DeviceClass = Literal[
    "display",
    "keyboard",
    "mouse",
    "hid",
    "audio_render",
    "audio_capture",
    "camera",
    "usb_hub",
    "smartcard",
    "video_adapter",
]


class HardwareDevice(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    device_class: DeviceClass
    name: str
    friendly_name: str
    shareable: bool = False
    connected: bool = True
    is_default: bool = False
    can_indicate: bool = False
    # Optional metadata depending on class
    surface_code: str = ""  # e.g. "1.1", "1.2", "2.1"
    adapter_index: int = 0
    surface_index: int = 0
    adapter_name: str = ""
    gpu_name: str = ""
    gpu_pnp_id: str = ""
    output_name: str = ""  # e.g. "\\.\DISPLAY1"
    output_id: str = ""
    connector_type: str = ""  # HDMI / DP / DVI / VGA / INTERNAL / VIRTUAL
    output_type: str = ""
    edid_manufacturer: str = ""
    edid_model: str = ""
    edid_serial: str = ""
    width: int = 0
    height: int = 0
    refresh_hz: int = 0
    bounds: dict[str, int] = Field(default_factory=dict)  # x, y, width, height
    is_primary: bool = False
    is_virtual: bool = False
    is_split_zone: bool = False
    hardware_cursor: bool = True
    # Input / USB / HID metadata
    pnp_instance_id: str = ""
    pnp_id: str = ""
    raw_device_path: str = ""
    raw_path: str = ""
    vid: str = ""
    pid: str = ""
    vid_pid: str = ""
    container_id: str = ""
    composite_group_id: str = ""
    parent_hub_id: str = ""
    usb_depth: int = 0  # 0=root, 1..N external hub nesting (red notches)
    usb_tier: str = ""  # root / usb3 / usb2 / companion
    paired_hub_id: str = ""
    child_device_ids: list[str] = Field(default_factory=list)
    sibling_device_ids: list[str] = Field(default_factory=list)
    # Audio metadata
    audio_flow: str = ""  # render / capture
    audio_state: str = ""  # active / unplugged / disabled
    # Assignment state computed by discovery/config overlay
    assigned_seat: int = 0  # 0 = unassigned (System)
    shared_seats: list[int] = Field(default_factory=list)
    inherited_from_hub: str = ""
    hub_locked: bool = False
    conflict: bool = False
    conflict_reason: str = ""
    custom_icon: str = ""
    extra: dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if not self.output_id and self.output_name:
            self.output_id = self.output_name
        if not self.output_type and self.connector_type:
            self.output_type = self.connector_type
        if not self.pnp_id and self.pnp_instance_id:
            self.pnp_id = self.pnp_instance_id
        if not self.raw_path and self.raw_device_path:
            self.raw_path = self.raw_device_path
        if not self.vid_pid and self.vid and self.pid:
            self.vid_pid = f"VID_{self.vid}&PID_{self.pid}"


class VideoAdapterInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    adapter_index: int
    name: str
    device_name: str
    pnp_id: str = ""
    driver_version: str = ""
    outputs: list[str] = Field(default_factory=list)
    active_monitors: int = 0


class UsbHubNode(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    pnp_instance_id: str
    parent_id: str = ""
    depth: int = 0
    tier: Literal["controller", "root", "usb3", "usb2", "composite", "leaf"] = "leaf"
    paired_hub_id: str = ""
    vid: str = ""
    pid: str = ""
    device_class: str = ""
    children: list[str] = Field(default_factory=list)


class NetworkIpAddress(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ipv4: str
    address: str = ""
    netmask: str = "255.255.255.0"
    prefix_length: int = 24
    is_static: bool = False
    is_dhcp: bool = True
    origin: str = ""

    def model_post_init(self, __context: Any) -> None:
        if not self.address:
            self.address = self.ipv4
        if not self.origin:
            self.origin = "Manual" if self.is_static else ("Dhcp" if self.is_dhcp else "WellKnown")


class NetworkAdapterInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    alias: str
    name: str = ""
    description: str
    mac: str = ""
    status: str = "Unknown"
    is_up: bool = False
    speed_mbps: int = 0
    ipv4_addresses: list[NetworkIpAddress] = Field(default_factory=list)
    gateways: list[str] = Field(default_factory=list)
    gateway: str = ""
    interface_index: int = 0

    def model_post_init(self, __context: Any) -> None:
        if not self.name:
            self.name = self.alias
        if not self.gateway and self.gateways:
            self.gateway = self.gateways[0]


class LocalUserInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    username: str
    full_name: str = ""
    comment: str = ""
    enabled: bool = True
    is_admin: bool = False


class WtsSessionInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    session_id: int
    station_name: str
    state: str
    username: str = ""
    domain: str = ""
    client_name: str = ""


class CpuTopologyInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model_name: str = ""
    model: str = ""
    physical_cores: int = 1
    logical_processors: int = 1
    logical_cores: int = 1
    core_ids: list[int] = Field(default_factory=list)

    def model_post_init(self, __context: Any) -> None:
        if not self.model and self.model_name:
            self.model = self.model_name
        if self.logical_processors > 1 and self.logical_cores == 1:
            self.logical_cores = self.logical_processors


class HardwareSnapshot(BaseModel):
    model_config = ConfigDict(extra="ignore")

    timestamp: str = Field(default_factory=utc_now_iso)
    devices: list[HardwareDevice] = Field(default_factory=list)
    displays: list[HardwareDevice] = Field(default_factory=list)
    displays_without_monitors: list[HardwareDevice] = Field(default_factory=list)
    video_adapters: list[VideoAdapterInfo] = Field(default_factory=list)
    keyboards: list[HardwareDevice] = Field(default_factory=list)
    mice: list[HardwareDevice] = Field(default_factory=list)
    hid_devices: list[HardwareDevice] = Field(default_factory=list)
    audio_render: list[HardwareDevice] = Field(default_factory=list)
    audio_capture: list[HardwareDevice] = Field(default_factory=list)
    cameras: list[HardwareDevice] = Field(default_factory=list)
    smartcards: list[HardwareDevice] = Field(default_factory=list)
    usb_hubs: list[HardwareDevice] = Field(default_factory=list)
    usb_tree: list[UsbHubNode] = Field(default_factory=list)
    network_adapters: list[NetworkAdapterInfo] = Field(default_factory=list)
    local_users: list[LocalUserInfo] = Field(default_factory=list)
    wts_sessions: list[WtsSessionInfo] = Field(default_factory=list)
    cpu: CpuTopologyInfo = Field(default_factory=CpuTopologyInfo)
    hwid: str = ""
    hostname: str = ""
    os_version: str = ""


# ---------------------------------------------------------------------------
# Licensing, Diff, Diagnostics & Runtime Status Models
# ---------------------------------------------------------------------------


class LicenseKeyRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    key: str  # full key (masked when returned to non-admin clients)
    masked_key: str
    tier: Literal["OPEN_PRO12", "PRO12", "PRO6", "PRO2", "HOME2", "ANNUAL", "TRIAL14", "USB12"]
    license_type: str = ""
    seats: int = Field(ge=1, le=12)
    client_name: str = "Локальный пользователь"
    client_email: str = "local@localhost"
    registered_name: str = ""
    registered_email: str = ""
    activated_at: str = Field(default_factory=utc_now_iso)
    expires_at: str | None = None  # None = Never Expires
    transfers_used: int = 0
    transfers_limit: int = 4
    status: Literal["active", "deactivated", "expired"] = "active"
    deactivated_at: str | None = None
    deactivation_reason: str = ""

    def model_post_init(self, __context: Any) -> None:
        if not self.license_type:
            self.license_type = self.tier
        if not self.registered_name:
            self.registered_name = self.client_name
        if not self.registered_email:
            self.registered_email = self.client_email


class MasterLicenseRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    package_id: str
    created_at: str = Field(default_factory=utc_now_iso)
    password_hash: str = ""
    has_password: bool = False
    hwid_bound: str = ""
    seats: int = 12
    active: bool = True


class LicenseState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    installation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    hwid: str = ""
    tier: str = "OPEN_PRO12"
    mode: str = "open_local"
    label: str = "Open/Local Pro-12"
    max_seats: int = 12
    permanent_seats: int = 12
    client_name: str = "Локальный пользователь"
    client_email: str = "local@localhost"
    expires_at: str | None = None
    days_remaining: int | None = None
    trial_days_left: int | None = None
    master_license_active: bool = False
    keys: list[LicenseKeyRecord] = Field(default_factory=list)
    master_license: MasterLicenseRecord | None = None
    next_expiration_reminder: str | None = None


class ConfigDiffItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    path: str
    category: str
    saved_value: Any = None
    current_value: Any = None
    committed: Any = None
    current: Any = None
    status: Literal["changed", "added", "removed"] = "changed"
    requires_reboot: bool = False

    def model_post_init(self, __context: Any) -> None:
        if self.committed is None and self.saved_value is not None:
            self.committed = self.saved_value
        if self.current is None and self.current_value is not None:
            self.current = self.current_value


class WorkplaceRuntimeState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int
    name: str
    enabled: bool
    state: Literal["running", "ready", "stopped", "not_configured", "conflict", "locked", "disabled"]
    assigned_displays: list[str] = Field(default_factory=list)
    assigned_keyboards: list[str] = Field(default_factory=list)
    assigned_mice: list[str] = Field(default_factory=list)
    assigned_audio_render: list[str] = Field(default_factory=list)
    assigned_audio_capture: list[str] = Field(default_factory=list)
    input_locked: bool = False
    cursor_pos: dict[str, int] | None = None
    bounds: dict[str, int] | None = None
    session_id: int | None = None
    active_user: str = ""
    ipv4: str = ""
    cpu_affinity: list[int] = Field(default_factory=list)
    conflict_reason: str = ""


class ConflictNotice(BaseModel):
    model_config = ConfigDict(extra="ignore")

    displaced_device_id: str
    displaced_device_name: str
    from_seat: int
    gpu_name: str
    reason_ru: str
    reason_en: str
