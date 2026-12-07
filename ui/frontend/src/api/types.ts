export type LanguageCode = 'ru' | 'en';
export type InterfaceStyle = 'classic' | 'modern' | 'compact';
export type ColorScheme = 'system' | 'hydra_ocean' | 'dark_slate' | 'high_contrast';
export type StartupMode = 'manual' | 'system_boot' | 'first_seat_login';
export type IpBindingMode = 'all_apps' | 'selected_only' | 'all_except_selected';
export type TabId = 'workplaces' | 'general' | 'extended' | 'network' | 'about';

export type DeviceClass =
  | 'display'
  | 'keyboard'
  | 'mouse'
  | 'hid'
  | 'audio_render'
  | 'audio_capture'
  | 'camera'
  | 'usb_hub'
  | 'smartcard'
  | 'video_adapter';

export interface HardwareDevice {
  id: string;
  device_class: DeviceClass;
  name: string;
  friendly_name?: string;
  manufacturer?: string;
  connected: boolean;
  shareable: boolean;
  // Display-specific
  surface_code?: string; // e.g. "1.1", "1.2", "2.1"
  adapter_index?: number;
  surface_index?: number;
  gpu_name?: string;
  gpu_pnp_id?: string;
  output_type?: string; // HDMI / DP / DVI / VGA / INTERNAL / VIRTUAL / DOD
  output_id?: string;
  resolution?: string;
  width?: number;
  height?: number;
  refresh_hz?: number;
  is_primary?: boolean;
  is_virtual?: boolean;
  is_split_zone?: boolean;
  edid_serial?: string;
  // Input / USB / HID
  vid_pid?: string;
  pnp_id?: string;
  raw_path?: string;
  container_id?: string;
  parent_hub_id?: string;
  paired_hub_id?: string;
  usb_depth?: number; // 0 = root, 1..N = red notches
  usb_tier?: 'root' | 'usb3' | 'usb2' | string;
  child_device_ids?: string[];
  sibling_device_ids?: string[];
  // Audio
  is_default?: boolean;
  endpoint_role?: string;
  // General metadata
  extra?: Record<string, unknown>;
}

export interface NetworkAdapterInfo {
  name: string;
  alias?: string;
  description?: string;
  mac?: string;
  status: 'up' | 'down' | string;
  speed_mbps?: number;
  ipv4_addresses: Array<{
    address: string;
    prefix_length?: number;
    is_static: boolean;
    origin?: string;
  }>;
  gateway?: string;
}

export interface LocalUserInfo {
  username: string;
  full_name?: string;
  enabled: boolean;
  is_admin?: boolean;
  domain?: string;
}

export interface WtsSessionInfo {
  session_id: number;
  username: string;
  station_name: string;
  state: string;
  workplace_id?: number;
}

export interface CpuTopologyInfo {
  model: string;
  physical_cores: number;
  logical_cores: number;
}

export interface HardwareSnapshot {
  devices: HardwareDevice[];
  network_adapters: NetworkAdapterInfo[];
  local_users: LocalUserInfo[];
  sessions: WtsSessionInfo[];
  cpu: CpuTopologyInfo;
  hwid: string;
  timestamp?: string;
}

export interface SharedIpRule {
  id: string;
  name?: string;
  path: string;
  kind: 'app' | 'folder';
  enabled: boolean;
}

export interface VideoOutputMapping {
  output_id: string;
  allow_clone: boolean;
  cloned_outputs: string[];
  hardware_cursor?: boolean;
}

export interface MonitorSplitZone {
  zone_id: string;
  seat_id: number;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface MonitorSplitConfig {
  id: string;
  source_display: string;
  layout: '2x1' | '1x2' | '2x2';
  enabled: boolean;
  show_borders?: boolean;
  zones: MonitorSplitZone[];
}

export interface VirtualDisplayConfig {
  id: string;
  width: number;
  height: number;
  refresh_hz: number;
  enabled: boolean;
  assigned_seat?: number;
}

export interface AutostartAppEntry {
  id?: string;
  path: string;
  args?: string;
  enabled?: boolean;
}

export interface WorkplaceConfig {
  id: number;
  name: string;
  enabled: boolean;
  autologon: {
    mode: 'prompt' | 'auto' | 'autologon';
    account_type: 'local' | 'domain';
    domain: string;
    username: string;
    password_ref: string;
  };
  network: {
    ipv4: string;
    adapter_alias: string;
    binding_mode: IpBindingMode;
  };
  audio: {
    default_render_id: string;
    default_capture_id: string;
  };
  cpu_affinity: number[];
  power_permissions: {
    allow_shutdown: boolean;
    allow_reboot: boolean;
    allow_sleep: boolean;
    allow_logoff: boolean;
  };
  shared_pc_mode?: boolean;
  autostart_apps: Array<string | AutostartAppEntry>;
  isolated_folder: string;
  session_timeout_min: number;
  input_locked: boolean;
  hw_cursor_per_monitor?: Record<string, boolean>;
}

export interface HydraConfig {
  schema_version: number;
  installation_id?: string;
  general: {
    hydra_enabled: boolean;
    workplaces_running: boolean;
    startup_mode: StartupMode;
    language: LanguageCode;
    interface_style: InterfaceStyle;
    color_scheme: ColorScheme;
    admin_only_settings: boolean;
    hydra_screensaver: boolean;
    hydra_logon_background: boolean;
    hide_tray_icon?: boolean;
    minimize_to_taskbar?: boolean;
    ask_start_dialog: boolean;
    seat_count: number;
    runtime_preference: 'auto' | 'kernel' | 'usermode';
    windows_update_guard?: boolean;
    block_windows_updates?: boolean;
  };
  view_settings: {
    show_displays_without_monitors: boolean;
    show_shared_devices_in_seats: boolean;
    auto_scale_icons: boolean;
    align_workplaces: boolean;
    whole_details_mode?: boolean;
    insert_indication_duration: number;
    confirm_drag_drop: boolean;
  };
  hotkeys: {
    switch_input_enabled: boolean;
    switch_input_modifiers: string[];
    switch_input_key: string;
    lock_input_combo: string;
    emergency_reset_combo: string;
  };
  proxy: {
    enabled: boolean;
    type: 'NONE' | 'HTTP' | 'SOCKS5';
    host: string;
    port: number;
    username: string;
    password_ref: string;
  };
  special_settings: {
    special_graphics_modes: boolean;
    support_display_only_devices: boolean;
    usb_hub_auto_assign: boolean;
    usb_fsf_isolation?: boolean;
    hardware_cursor_compat: boolean;
    dpms_per_seat: boolean;
    dpms_idle_minutes?: number;
    dpms_action?: 'dpms' | 'blank';
    force_bind_video_outputs?: boolean;
    gpu_isolation?: boolean;
    sandbox_gaming_compat: boolean;
    hide_lockscreen_power?: boolean;
    log_verbosity: string;
    log_trace?: boolean;
    log_debug?: boolean;
    log_info?: boolean;
    // Authentic HydraDesk Special keys
    sameuser0?: boolean;
    disableFSF?: boolean;
    enableFSF?: boolean;
    AAPThreshold?: boolean;
    chkLevel100?: boolean;
    oldboot?: boolean;
    SharedPCMode?: boolean;
    steamMulti?: boolean;
    noGpuIso?: boolean;
    forceBindOutputs?: boolean;
  };
  ip_binding: {
    shared_rules: SharedIpRule[];
  };
  device_assignments: {
    exclusive: Record<string, number>;
    shared: Record<string, number[]>;
    video_outputs: Record<string, VideoOutputMapping>;
    custom_icons?: Record<string, string>;
  };
  monitor_splits: MonitorSplitConfig[];
  virtual_displays?: VirtualDisplayConfig[];
  workplaces: WorkplaceConfig[];
}

export interface WorkplaceLiveState {
  id: number;
  state: 'running' | 'ready' | 'stopped' | 'unconfigured' | 'disabled' | 'conflict' | 'locked';
  has_monitor: boolean;
  input_locked: boolean;
  active_user?: string;
  session_id?: number;
  cursor?: { x: number; y: number };
}

export interface RuntimeStatus {
  version: string;
  build: string;
  hydra_enabled: boolean;
  workplaces_running: boolean;
  runtime_mode: 'kernel' | 'usermode';
  current_workplace: number;
  is_admin: boolean;
  dirty: boolean;
  pending_count: number;
  requires_reboot: boolean;
  installation_id: string;
  hwid: string;
  seat_count: number;
  license_label: string;
  workplace_states: Record<number, WorkplaceLiveState>;
  gpu_conflicts?: Array<{
    gpu: string;
    device_ids: string[];
    message: string;
  }>;
}

export interface DriverEntryStatus {
  name: string;
  binary: string;
  state: 'loaded' | 'installed' | 'not_installed' | 'error' | string;
  service_status?: string;
  stats?: Record<string, number | string>;
}

export interface DriversStatus {
  runtime_mode: 'kernel' | 'usermode';
  drivers: DriverEntryStatus[];
  preflight: {
    is_admin: boolean;
    secure_boot?: string | boolean | null;
    test_signing?: string | boolean | null;
    hvci?: string | boolean | null;
    wdk_installed?: boolean;
    fast_boot?: string | boolean | null;
    power_plan?: string;
    conflicting_software?: Array<{
      name: string;
      severity: string;
      reason?: string;
      reason_ru?: string;
      reason_en?: string;
    }>;
  };
}

export interface LicenseKeyRecord {
  id: string;
  key: string;
  masked_key: string;
  license_type?: string;
  tier?: string;
  extension?: string;
  seats: number;
  registered_name?: string;
  client_name?: string;
  registered_email?: string;
  client_email?: string;
  expires_at?: string | null; // null => Never Expires
  transfers_used: number;
  transfers_limit: number;
  status: 'active' | 'expired' | 'deactivated' | 'trial';
  activated_at?: string;
}

export interface LicenseInfo {
  mode: string;
  label: string;
  max_seats: number;
  permanent_seats: number;
  trial_days_left?: number | null;
  client_name: string;
  client_email: string;
  installation_id: string;
  hwid: string;
  master_license_active?: boolean;
  keys: LicenseKeyRecord[];
  expiring_soon?: LicenseKeyRecord[];
}

export interface ConfigDiffItem {
  path: string;
  label?: string;
  category?: string;
  committed?: unknown;
  saved_value?: unknown;
  current?: unknown;
  current_value?: unknown;
  status: 'changed' | 'added' | 'removed' | 'disconnected';
}

export interface HardwareProfileMeta {
  name: string;
  created_at?: string;
  description?: string;
  seat_count?: number;
}

export interface FilesystemEntry {
  name: string;
  path: string;
  kind: 'drive' | 'folder' | 'file' | 'app';
  is_dir?: boolean;
  is_exe?: boolean;
}

export interface LogRecord {
  id?: number;
  ts: string;
  level: string;
  category?: string;
  message: string;
}

export interface WsEventMessage {
  event: string;
  ts: string;
  payload: Record<string, unknown>;
}

export interface ToastItem {
  id: string;
  level: 'info' | 'success' | 'warn' | 'error';
  title: string;
  body?: string;
}
