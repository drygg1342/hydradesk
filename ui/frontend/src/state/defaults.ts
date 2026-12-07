import type {
  HydraConfig,
  DriversStatus,
  HardwareDevice,
  HardwareSnapshot,
  LicenseInfo,
  RuntimeStatus,
  WorkplaceConfig,
} from '../api/types';

export function makeDefaultWorkplace(id: number): WorkplaceConfig {
  return {
    id,
    name: `Место ${id}`,
    enabled: true,
    autologon: {
      mode: 'prompt',
      account_type: 'local',
      domain: '',
      username: '',
      password_ref: '',
    },
    network: {
      ipv4: '',
      adapter_alias: '',
      binding_mode: 'all_apps',
    },
    audio: {
      default_render_id: '',
      default_capture_id: '',
    },
    cpu_affinity: [],
    power_permissions: {
      allow_shutdown: id === 1,
      allow_reboot: id === 1,
      allow_sleep: id === 1,
      allow_logoff: true,
    },
    shared_pc_mode: false,
    autostart_apps: [],
    isolated_folder: '',
    session_timeout_min: 0,
    input_locked: false,
    hw_cursor_per_monitor: {},
  };
}

export function createDefaultConfig(): HydraConfig {
  return {
    schema_version: 1,
    installation_id: '00000000-0000-0000-0000-000000000000',
    general: {
      hydra_enabled: true,
      workplaces_running: false,
      startup_mode: 'manual',
      language: 'ru',
      interface_style: 'classic',
      color_scheme: 'hydra_ocean',
      admin_only_settings: false,
      hydra_screensaver: false,
      hydra_logon_background: true,
      hide_tray_icon: false,
      minimize_to_taskbar: true,
      ask_start_dialog: true,
      seat_count: 2,
      runtime_preference: 'auto',
      windows_update_guard: false,
    },
    view_settings: {
      show_displays_without_monitors: false,
      show_shared_devices_in_seats: true,
      auto_scale_icons: true,
      align_workplaces: true,
      whole_details_mode: false,
      insert_indication_duration: 8,
      confirm_drag_drop: true,
    },
    hotkeys: {
      switch_input_enabled: true,
      switch_input_modifiers: ['Ctrl'],
      switch_input_key: 'F12',
      lock_input_combo: 'Ctrl+Alt+L',
      emergency_reset_combo: 'Ctrl+Alt+F12',
    },
    proxy: {
      enabled: false,
      type: 'NONE',
      host: '',
      port: 8080,
      username: '',
      password_ref: '',
    },
    special_settings: {
      special_graphics_modes: false,
      support_display_only_devices: false,
      usb_hub_auto_assign: true,
      usb_fsf_isolation: true,
      hardware_cursor_compat: true,
      dpms_per_seat: true,
      dpms_idle_minutes: 15,
      dpms_action: 'dpms',
      force_bind_video_outputs: false,
      gpu_isolation: true,
      sandbox_gaming_compat: false,
      hide_lockscreen_power: false,
      log_verbosity: 'INFO',
      log_trace: false,
      log_debug: false,
      log_info: true,
      sameuser0: false,
      disableFSF: false,
      enableFSF: true,
      AAPThreshold: false,
      chkLevel100: false,
      oldboot: false,
      SharedPCMode: false,
      steamMulti: true,
      noGpuIso: false,
      forceBindOutputs: false,
    },
    ip_binding: {
      shared_rules: [],
    },
    device_assignments: {
      exclusive: {},
      shared: {},
      video_outputs: {},
      custom_icons: {},
    },
    monitor_splits: [],
    virtual_displays: [],
    workplaces: Array.from({ length: 12 }, (_, idx) => makeDefaultWorkplace(idx + 1)),
  };
}

export function createDefaultStatus(): RuntimeStatus {
  return {
    version: '1.0.0',
    build: '1.0.0-x64',
    hydra_enabled: true,
    workplaces_running: false,
    runtime_mode: 'usermode',
    current_workplace: 1,
    is_admin: false,
    dirty: false,
    pending_count: 0,
    requires_reboot: false,
    installation_id: '00000000-0000-0000-0000-000000000000',
    hwid: 'PENDING',
    seat_count: 2,
    license_label: 'Pro-12',
    workplace_states: {},
    gpu_conflicts: [],
  };
}

export function createDefaultHardware(): HardwareSnapshot {
  return {
    devices: [],
    network_adapters: [],
    local_users: [],
    sessions: [],
    cpu: {
      model: 'Detecting CPU...',
      physical_cores: 4,
      logical_cores: navigator.hardwareConcurrency || 8,
    },
    hwid: '',
  };
}

export function createDefaultDrivers(): DriversStatus {
  return {
    runtime_mode: 'usermode',
    drivers: [
      { name: 'hydra_input_filter', binary: 'hydra_input_filter.sys', state: 'not_installed' },
      { name: 'hydra_vdisplay', binary: 'hydra_vdisplay.dll', state: 'not_installed' },
      { name: 'hydra_net_wfp', binary: 'hydra_net_wfp.sys', state: 'not_installed' },
    ],
    preflight: {
      is_admin: false,
      conflicting_software: [],
    },
  };
}

export function createDefaultLicense(): LicenseInfo {
  return {
    mode: 'open_local',
    label: 'Pro-12 (Open / Local)',
    max_seats: 12,
    permanent_seats: 12,
    trial_days_left: null,
    client_name: 'Local Workstation',
    client_email: 'local@localhost',
    installation_id: '00000000-0000-0000-0000-000000000000',
    hwid: '',
    master_license_active: false,
    keys: [],
    expiring_soon: [],
  };
}

/** Normalize partial backend config safely onto our full HydraConfig shape */
export function mergeConfigDefaults(incoming?: Partial<HydraConfig> | null): HydraConfig {
  const def = createDefaultConfig();
  if (!incoming) return def;

  const incomingWps = Array.isArray(incoming.workplaces) ? incoming.workplaces : [];
  const byId = new Map<number, WorkplaceConfig>();
  for (const wp of incomingWps) {
    if (wp && typeof wp.id === 'number') {
      const base = makeDefaultWorkplace(wp.id);
      byId.set(wp.id, {
        ...base,
        ...wp,
        autologon: { ...base.autologon, ...(wp.autologon ?? {}) },
        network: { ...base.network, ...(wp.network ?? {}) },
        audio: { ...base.audio, ...(wp.audio ?? {}) },
        power_permissions: { ...base.power_permissions, ...(wp.power_permissions ?? {}) },
        cpu_affinity: Array.isArray(wp.cpu_affinity) ? wp.cpu_affinity : base.cpu_affinity,
        autostart_apps: Array.isArray(wp.autostart_apps) ? wp.autostart_apps : base.autostart_apps,
      });
    }
  }
  const workplaces: WorkplaceConfig[] = [];
  for (let i = 1; i <= 12; i++) {
    workplaces.push(byId.get(i) ?? makeDefaultWorkplace(i));
  }

  return {
    ...def,
    ...incoming,
    general: { ...def.general, ...(incoming.general ?? {}) },
    view_settings: { ...def.view_settings, ...(incoming.view_settings ?? {}) },
    hotkeys: { ...def.hotkeys, ...(incoming.hotkeys ?? {}) },
    proxy: { ...def.proxy, ...(incoming.proxy ?? {}) },
    special_settings: { ...def.special_settings, ...(incoming.special_settings ?? {}) },
    ip_binding: {
      shared_rules: Array.isArray(incoming.ip_binding?.shared_rules)
        ? incoming.ip_binding!.shared_rules
        : def.ip_binding.shared_rules,
    },
    device_assignments: {
      exclusive: { ...(incoming.device_assignments?.exclusive ?? {}) },
      shared: { ...(incoming.device_assignments?.shared ?? {}) },
      video_outputs: { ...(incoming.device_assignments?.video_outputs ?? {}) },
      custom_icons: { ...(incoming.device_assignments?.custom_icons ?? {}) },
    },
    monitor_splits: Array.isArray(incoming.monitor_splits) ? incoming.monitor_splits : [],
    virtual_displays: Array.isArray(incoming.virtual_displays) ? incoming.virtual_displays : [],
    workplaces,
  };
}

/**
 * Computes set of display device IDs currently in GPU multi-monitor conflict.
 * HydraDesk Rule: If a GPU is shared across >=2 workplaces, NO workplace on that GPU may own >=2 displays on that GPU.
 */
export function computeGpuConflictDeviceIds(
  devices: HardwareDevice[],
  exclusiveMap: Record<string, number>
): Set<string> {
  const conflicts = new Set<string>();
  const byGpu = new Map<string, Array<{ dev: HardwareDevice; seat: number }>>();
  for (const dev of devices) {
    if (dev.device_class !== 'display' || dev.is_split_zone || dev.is_virtual) continue;
    const seat = exclusiveMap[dev.id];
    if (!seat || seat <= 0) continue;
    const gpuKey = dev.gpu_pnp_id || dev.gpu_name || `adapter-${dev.adapter_index ?? 1}`;
    const list = byGpu.get(gpuKey) ?? [];
    list.push({ dev, seat });
    byGpu.set(gpuKey, list);
  }
  for (const [, entries] of byGpu) {
    const seats = new Set(entries.map((e) => e.seat));
    if (seats.size <= 1) continue;
    const countBySeat = new Map<number, HardwareDevice[]>();
    for (const e of entries) {
      const arr = countBySeat.get(e.seat) ?? [];
      arr.push(e.dev);
      countBySeat.set(e.seat, arr);
    }
    for (const [, devs] of countBySeat) {
      if (devs.length >= 2) {
        devs.forEach((d) => conflicts.add(d.id));
      }
    }
  }
  return conflicts;
}

/**
 * Checks if a device is locked via an exclusively assigned parent USB hub (excluding smartcards & child hubs).
 */
export function getHubLockedParentSeat(
  dev: HardwareDevice,
  allDevices: HardwareDevice[],
  exclusiveMap: Record<string, number>
): number | null {
  if (dev.device_class === 'smartcard' || dev.device_class === 'usb_hub') return null;
  if (!dev.parent_hub_id) return null;
  const byId = new Map(allDevices.map((d) => [d.id, d]));
  let curr: string | undefined = dev.parent_hub_id;
  const visited = new Set<string>();
  while (curr && !visited.has(curr)) {
    visited.add(curr);
    const hubSeat = exclusiveMap[curr];
    if (hubSeat && hubSeat > 0) return hubSeat;
    curr = byId.get(curr)?.parent_hub_id;
  }
  return null;
}
