import type {
  HydraConfig,
  ConfigDiffItem,
  DeviceClass,
  DriversStatus,
  FilesystemEntry,
  HardwareDevice,
  HardwareProfileMeta,
  HardwareSnapshot,
  LicenseInfo,
  LogRecord,
  RuntimeStatus,
  WsEventMessage,
} from './types';

const TOKEN_STORAGE_KEY = 'hydradesk_token';

export function resolveAuthToken(): string {
  try {
    const params = new URLSearchParams(window.location.search);
    const urlToken = params.get('token');
    if (urlToken && urlToken.trim().length > 0) {
      sessionStorage.setItem(TOKEN_STORAGE_KEY, urlToken.trim());
      try {
        localStorage.setItem(TOKEN_STORAGE_KEY, urlToken.trim());
      } catch {
        // ignore storage quota errors
      }
      return urlToken.trim();
    }
    const sess = sessionStorage.getItem(TOKEN_STORAGE_KEY);
    if (sess) return sess;
    const local = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (local) return local;
  } catch {
    // ignore
  }
  return '';
}

export function setAuthToken(token: string): void {
  try {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } catch {
    // ignore
  }
}

export interface ApiEnvelope<T = unknown> {
  ok: boolean;
  data?: T;
  meta?: {
    dirty?: boolean;
    requires_reboot?: boolean;
    pending_count?: number;
    timestamp?: string;
  };
  error?: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}

export class ApiError extends Error {
  code: string;
  status: number;
  details?: Record<string, unknown>;
  constructor(message: string, code = 'API_ERROR', status = 500, details?: Record<string, unknown>) {
    super(message);
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

// Defensive normalizer so HardwareSnapshot works whether backend sends flat devices[] or grouped lists
export function normalizeHardwareSnapshot(raw: Record<string, unknown>): HardwareSnapshot {
  const devices: HardwareDevice[] = [];
  const seen = new Set<string>();

  const pushDevice = (d: Record<string, unknown>, fallbackClass?: DeviceClass) => {
    const id = String(d.id ?? d.device_id ?? d.pnp_id ?? d.raw_path ?? Math.random().toString(36).slice(2));
    if (seen.has(id)) return;
    seen.add(id);

    const rawClass = String(d.device_class ?? d.class ?? d.kind ?? d.type ?? fallbackClass ?? 'hid').toLowerCase();
    const classMap: Record<string, DeviceClass> = {
      display: 'display',
      monitor: 'display',
      video_surface: 'display',
      keyboard: 'keyboard',
      kbd: 'keyboard',
      mouse: 'mouse',
      pointer: 'mouse',
      hid: 'hid',
      touchscreen: 'hid',
      gamepad: 'hid',
      audio_render: 'audio_render',
      audio: 'audio_render',
      playback: 'audio_render',
      speaker: 'audio_render',
      audio_capture: 'audio_capture',
      microphone: 'audio_capture',
      capture: 'audio_capture',
      mic: 'audio_capture',
      camera: 'camera',
      webcam: 'camera',
      usb_hub: 'usb_hub',
      hub: 'usb_hub',
      smartcard: 'smartcard',
      smart_card: 'smartcard',
      video_adapter: 'video_adapter',
      gpu: 'video_adapter',
    };
    const device_class: DeviceClass = classMap[rawClass] ?? fallbackClass ?? 'hid';
    const shareableDefault =
      device_class === 'audio_render' ||
      device_class === 'audio_capture' ||
      device_class === 'usb_hub' ||
      device_class === 'camera';

    const width = typeof d.width === 'number' ? d.width : undefined;
    const height = typeof d.height === 'number' ? d.height : undefined;
    const resolution =
      typeof d.resolution === 'string' && d.resolution
        ? d.resolution
        : width && height
          ? `${width}x${height}`
          : undefined;

    const vid = d.vid ? String(d.vid) : '';
    const pid = d.pid ? String(d.pid) : '';
    const vidPid = d.vid_pid ? String(d.vid_pid) : vid && pid ? `VID_${vid}&PID_${pid}` : undefined;

    devices.push({
      id,
      device_class,
      name: String(d.name ?? d.friendly_name ?? d.model ?? d.description ?? id),
      friendly_name: d.friendly_name ? String(d.friendly_name) : undefined,
      manufacturer: d.manufacturer ? String(d.manufacturer) : undefined,
      connected: d.connected !== undefined ? Boolean(d.connected) : d.is_connected !== undefined ? Boolean(d.is_connected) : true,
      shareable: d.shareable !== undefined ? Boolean(d.shareable) : shareableDefault,
      surface_code: d.surface_code ? String(d.surface_code) : undefined,
      adapter_index: typeof d.adapter_index === 'number' ? d.adapter_index : undefined,
      surface_index: typeof d.surface_index === 'number' ? d.surface_index : undefined,
      gpu_name: d.gpu_name ? String(d.gpu_name) : d.adapter_name ? String(d.adapter_name) : undefined,
      gpu_pnp_id: d.gpu_pnp_id ? String(d.gpu_pnp_id) : undefined,
      output_type: d.output_type ? String(d.output_type) : d.connector_type ? String(d.connector_type) : d.connector ? String(d.connector) : undefined,
      output_id: d.output_id ? String(d.output_id) : d.output_name ? String(d.output_name) : d.device_name ? String(d.device_name) : undefined,
      resolution,
      width,
      height,
      refresh_hz: typeof d.refresh_hz === 'number' ? d.refresh_hz : typeof d.refresh_rate === 'number' ? d.refresh_rate : undefined,
      is_primary: Boolean(d.is_primary),
      is_virtual: Boolean(d.is_virtual),
      is_split_zone: Boolean(d.is_split_zone),
      edid_serial: d.edid_serial ? String(d.edid_serial) : undefined,
      vid_pid: vidPid,
      pnp_id: d.pnp_id ? String(d.pnp_id) : d.pnp_instance_id ? String(d.pnp_instance_id) : d.instance_id ? String(d.instance_id) : undefined,
      raw_path: d.raw_path ? String(d.raw_path) : d.raw_device_path ? String(d.raw_device_path) : undefined,
      container_id: d.container_id ? String(d.container_id) : undefined,
      parent_hub_id: d.parent_hub_id ? String(d.parent_hub_id) : undefined,
      paired_hub_id: d.paired_hub_id ? String(d.paired_hub_id) : undefined,
      usb_depth: typeof d.usb_depth === 'number' ? d.usb_depth : typeof d.depth === 'number' ? d.depth : 0,
      usb_tier: d.usb_tier ? String(d.usb_tier) : undefined,
      child_device_ids: Array.isArray(d.child_device_ids) ? d.child_device_ids.map(String) : undefined,
      sibling_device_ids: Array.isArray(d.sibling_device_ids) ? d.sibling_device_ids.map(String) : undefined,
      is_default: Boolean(d.is_default),
      endpoint_role: d.endpoint_role ? String(d.endpoint_role) : undefined,
      extra: typeof d.extra === 'object' && d.extra !== null ? (d.extra as Record<string, unknown>) : undefined,
    });
  };

  if (Array.isArray(raw.devices)) {
    for (const item of raw.devices) {
      if (item && typeof item === 'object') pushDevice(item as Record<string, unknown>);
    }
  }
  const bucketMap: Array<[string, DeviceClass]> = [
    ['displays', 'display'],
    ['displays_without_monitors', 'display'],
    ['monitors', 'display'],
    ['keyboards', 'keyboard'],
    ['mice', 'mouse'],
    ['hid_devices', 'hid'],
    ['hid', 'hid'],
    ['audio_render', 'audio_render'],
    ['audio_capture', 'audio_capture'],
    ['audio_devices', 'audio_render'],
    ['cameras', 'camera'],
    ['usb_hubs', 'usb_hub'],
    ['smartcards', 'smartcard'],
    ['video_adapters', 'video_adapter'],
  ];
  for (const [key, cls] of bucketMap) {
    const arr = raw[key];
    if (Array.isArray(arr)) {
      for (const item of arr) {
        if (item && typeof item === 'object') pushDevice(item as Record<string, unknown>, cls);
      }
    }
  }

  // Assign surface_codes to displays if backend didn't supply them
  let dispIdx = 1;
  for (const d of devices) {
    if (d.device_class === 'display' && !d.surface_code) {
      const a = d.adapter_index ?? 1;
      const s = d.surface_index ?? dispIdx++;
      d.surface_code = `${a}.${s}`;
    }
  }

  const rawAdapters = (raw.network_adapters ?? raw.adapters ?? []) as Array<Record<string, unknown>>;
  const network_adapters = rawAdapters.map((a) => {
    return {
      name: String(a.name ?? a.alias ?? 'Adapter'),
      alias: a.alias ? String(a.alias) : String(a.name ?? ''),
      description: a.description ? String(a.description) : undefined,
      mac: a.mac ? String(a.mac) : undefined,
      status: String(a.status ?? (a.is_up ? 'up' : 'down')).toLowerCase(),
      speed_mbps: typeof a.speed_mbps === 'number' ? a.speed_mbps : typeof a.speed === 'number' ? a.speed : undefined,
      ipv4_addresses: Array.isArray(a.ipv4_addresses)
        ? a.ipv4_addresses
            .map((ip: unknown) => {
              if (typeof ip === 'string') return { address: ip, is_static: true };
              const obj = ip as Record<string, unknown>;
              return {
                address: String(obj.ipv4 ?? obj.address ?? obj.ip ?? ''),
                prefix_length: typeof obj.prefix_length === 'number' ? obj.prefix_length : undefined,
                is_static: obj.is_static !== undefined ? Boolean(obj.is_static) : obj.origin !== 'Dhcp',
                origin: obj.origin ? String(obj.origin) : undefined,
              };
            })
            .filter((x) => x.address)
        : [],
      gateway: a.gateway ? String(a.gateway) : Array.isArray(a.gateways) && a.gateways[0] ? String(a.gateways[0]) : undefined,
    };
  });

  const rawUsers = (raw.local_users ?? raw.users ?? []) as Array<Record<string, unknown> | string>;
  const local_users = rawUsers.map((u) =>
    typeof u === 'string'
      ? { username: u, enabled: true }
      : {
          username: String(u.username ?? u.name ?? ''),
          full_name: u.full_name ? String(u.full_name) : undefined,
          enabled: u.enabled !== undefined ? Boolean(u.enabled) : true,
          is_admin: Boolean(u.is_admin),
          domain: u.domain ? String(u.domain) : undefined,
        }
  );

  const rawSessions = (raw.sessions ?? raw.wts_sessions ?? []) as Array<Record<string, unknown>>;
  const sessions = rawSessions.map((s) => ({
    session_id: Number(s.session_id ?? s.id ?? 0),
    username: String(s.username ?? s.user ?? ''),
    station_name: String(s.station_name ?? s.station ?? 'Console'),
    state: String(s.state ?? 'Active'),
    workplace_id: typeof s.workplace_id === 'number' ? s.workplace_id : undefined,
  }));

  const rawCpu = (raw.cpu ?? raw.cpu_topology ?? {}) as Record<string, unknown>;
  const cpu = {
    model: String(rawCpu.model_name ?? rawCpu.model ?? rawCpu.name ?? 'x64 Processor'),
    physical_cores: Number(rawCpu.physical_cores ?? rawCpu.cores ?? 4),
    logical_cores: Number(
      rawCpu.logical_processors ?? rawCpu.logical_cores ?? rawCpu.threads ?? rawCpu.count ?? (navigator.hardwareConcurrency || 8)
    ),
  };

  return {
    devices,
    network_adapters,
    local_users,
    sessions,
    cpu,
    hwid: String(raw.hwid ?? raw.hardware_fingerprint ?? ''),
    timestamp: raw.timestamp ? String(raw.timestamp) : undefined,
  };
}

class HydraApiClient {
  private baseUrl = '';
  private ws: WebSocket | null = null;
  private wsListeners = new Set<(ev: WsEventMessage) => void>();
  private wsStatusListeners = new Set<(connected: boolean) => void>();
  private reconnectTimer: number | null = null;
  private reconnectAttempt = 0;

  private headers(extra?: Record<string, string>): Record<string, string> {
    const token = resolveAuthToken();
    const h: Record<string, string> = {
      'Content-Type': 'application/json',
      ...extra,
    };
    if (token) {
      h['Authorization'] = `Bearer ${token}`;
    }
    return h;
  }

  async request<T = Record<string, unknown>>(
    method: string,
    path: string,
    body?: unknown
  ): Promise<{ data: T; meta?: ApiEnvelope['meta'] }> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      method,
      headers: this.headers(),
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });

    let parsed: ApiEnvelope<T> | null = null;
    const text = await res.text();
    try {
      parsed = text ? (JSON.parse(text) as ApiEnvelope<T>) : null;
    } catch {
      if (!res.ok) {
        throw new ApiError(text || `HTTP ${res.status}`, 'HTTP_ERROR', res.status);
      }
      return { data: text as unknown as T };
    }

    if (!res.ok || (parsed && parsed.ok === false)) {
      const msg = parsed?.error?.message || `HTTP ${res.status}`;
      const code = parsed?.error?.code || (res.status === 401 ? 'UNAUTHORIZED' : 'HTTP_ERROR');
      throw new ApiError(msg, code, res.status, parsed?.error?.details);
    }

    if (parsed && 'data' in parsed && parsed.data !== undefined) {
      return { data: parsed.data, meta: parsed.meta };
    }
    return { data: parsed as unknown as T, meta: parsed?.meta };
  }

  // ---- Health & Status ----
  getHealth() {
    return this.request<Record<string, unknown>>('GET', '/api/v1/health');
  }

  async getStatus(): Promise<{
    data: RuntimeStatus & {
      conflicting_software?: Array<{ name: string; severity: string; reason_ru?: string; reason_en?: string; reason?: string }>;
    };
    meta?: ApiEnvelope['meta'];
  }> {
    const res = await this.request<Record<string, unknown>>('GET', '/api/v1/status');
    const raw = res.data || {};
    const wpStates: RuntimeStatus['workplace_states'] = {};
    if (Array.isArray(raw.workplaces)) {
      for (const item of raw.workplaces as Array<Record<string, unknown>>) {
        const id = Number(item.id);
        if (!id) continue;
        const rawSt = String(item.state ?? 'ready');
        wpStates[id] = {
          id,
          state: (rawSt === 'not_configured' ? 'unconfigured' : rawSt) as RuntimeStatus['workplace_states'][number]['state'],
          has_monitor: Array.isArray(item.assigned_displays) ? item.assigned_displays.length > 0 : Boolean(item.has_monitor),
          input_locked: Boolean(item.input_locked),
          active_user: item.active_user ? String(item.active_user) : undefined,
          session_id: typeof item.session_id === 'number' ? item.session_id : undefined,
        };
      }
    } else if (raw.workplace_states && typeof raw.workplace_states === 'object') {
      Object.assign(wpStates, raw.workplace_states);
    }
    return {
      data: {
        version: String(raw.version ?? '1.0.0'),
        build: String(raw.build ?? '1.0.0-x64'),
        hydra_enabled: Boolean(raw.hydra_enabled),
        workplaces_running: Boolean(raw.workplaces_running),
        runtime_mode: raw.runtime_mode === 'kernel' ? 'kernel' : 'usermode',
        current_workplace: Number(raw.current_workplace ?? 1),
        is_admin: Boolean(raw.is_admin ?? raw.elevated),
        dirty: Boolean(raw.dirty),
        pending_count: Number(raw.pending_count ?? 0),
        requires_reboot: Boolean(raw.requires_reboot),
        installation_id: String(raw.installation_id ?? ''),
        hwid: String(raw.hwid ?? ''),
        seat_count: Number(raw.seat_count ?? 2),
        license_label: String(raw.license_label ?? 'Pro-12'),
        workplace_states: wpStates,
        conflicting_software: Array.isArray(raw.conflicting_software)
          ? (raw.conflicting_software as Array<{ name: string; severity: string; reason_ru?: string; reason_en?: string; reason?: string }>)
          : undefined,
      },
      meta: res.meta,
    };
  }

  // ---- Hardware ----
  async getHardware(): Promise<HardwareSnapshot> {
    const { data } = await this.request<Record<string, unknown>>('GET', '/api/v1/hardware');
    return normalizeHardwareSnapshot(data);
  }

  async refreshHardware(): Promise<HardwareSnapshot> {
    const { data } = await this.request<Record<string, unknown>>('POST', '/api/v1/hardware/refresh', {});
    return normalizeHardwareSnapshot(data);
  }

  // ---- Config Lifecycle ----
  getConfig() {
    return this.request<{
      committed: HydraConfig;
      draft: HydraConfig;
      dirty: boolean;
      requires_reboot: boolean;
      pending_changes?: ConfigDiffItem[];
      pending_count?: number;
    }>('GET', '/api/v1/config');
  }

  patchConfigDraft(patch: Record<string, unknown>) {
    return this.request<{
      draft: HydraConfig;
      dirty: boolean;
      requires_reboot: boolean;
      pending_count?: number;
    }>('PATCH', '/api/v1/config/draft', patch);
  }

  applyConfig() {
    return this.request<{
      committed: HydraConfig;
      dirty: boolean;
      requires_reboot: boolean;
      warnings?: string[];
    }>('POST', '/api/v1/config/apply', {});
  }

  cancelConfig() {
    return this.request<{
      draft: HydraConfig;
      committed: HydraConfig;
      dirty: boolean;
      requires_reboot: boolean;
    }>('POST', '/api/v1/config/cancel', {});
  }

  resetConfig() {
    return this.request<{
      committed: HydraConfig;
      draft: HydraConfig;
      dirty: boolean;
      requires_reboot: boolean;
    }>('POST', '/api/v1/config/reset', {});
  }

  getConfigDiff(profile?: string) {
    const q = profile ? `?profile=${encodeURIComponent(profile)}` : '';
    return this.request<{ diffs: ConfigDiffItem[]; against?: string }>('GET', `/api/v1/config/diff${q}`);
  }

  // ---- Devices & Displays ----
  async assignDevice(payload: {
    device_id?: string;
    device_ids?: string[];
    mode: 'exclusive' | 'shared';
    seat_id?: number;
    seat_ids?: number[] | 'all';
    include_siblings?: boolean;
  }) {
    const ids =
      Array.isArray(payload.device_ids) && payload.device_ids.length > 0
        ? payload.device_ids
        : payload.device_id
          ? [payload.device_id]
          : [];
    let lastRes: {
      data: {
        draft?: HydraConfig;
        displaced_displays?: Array<{ device_id: string; name?: string; from_seat: number; reason?: string }>;
        conflicts_resolved?: Array<{
          displaced_device_id: string;
          displaced_device_name: string;
          from_seat: number;
          reason_ru?: string;
          reason_en?: string;
        }>;
        warnings?: string[];
        dirty?: boolean;
      };
      meta?: ApiEnvelope['meta'];
    } = { data: {} };

    for (const devId of ids) {
      const wireBody: Record<string, unknown> = {
        device_id: devId,
        include_siblings: Boolean(payload.include_siblings),
      };
      if (payload.mode === 'shared') {
        wireBody.shared = payload.seat_ids ?? 'all';
      } else {
        wireBody.seat = payload.seat_id ?? 0;
      }
      lastRes = await this.request('POST', '/api/v1/devices/assign', wireBody);
    }
    return lastRes;
  }

  indicateDevice(payload: { device_id: string; device_type?: string; duration_s?: number }) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/devices/indicate', payload);
  }

  setDeviceVideoOutputs(payload: {
    surface_id: string;
    output_id: string;
    allow_clone: boolean;
    cloned_outputs: string[];
    hardware_cursor?: boolean;
  }) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/devices/video-outputs', payload);
  }

  setDeviceCustomIcon(payload: { device_id: string; icon_name: string; data_url?: string }) {
    const b64 = (payload.data_url || '').includes(',')
      ? (payload.data_url || '').split(',')[1]
      : payload.data_url || '';
    return this.request<Record<string, unknown>>('POST', '/api/v1/devices/custom-icon', {
      device_id: payload.device_id,
      target: payload.device_id,
      filename: payload.icon_name || 'custom.png',
      data_base64: b64,
    });
  }

  getDeviceCustomIcons() {
    return this.request<{ icons: Record<string, string>; available?: string[] }>('GET', '/api/v1/devices/custom-icons');
  }

  configureDisplaySplit(payload: Record<string, unknown>) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/displays/split', payload);
  }

  identifyMonitors(duration_s = 4, display_id?: string) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/displays/identify', {
      duration_s,
      ...(display_id ? { display_id } : {}),
    });
  }

  resetVideoSubsystem() {
    return this.request<Record<string, unknown>>('POST', '/api/v1/displays/reset-video', {});
  }

  // ---- Input & Audio ----
  simulateInputActivity(device_id: string, device_type = 'keyboard') {
    return this.request<Record<string, unknown>>('POST', '/api/v1/input/simulate-activity', {
      device_id,
      device_type,
    });
  }

  switchInput() {
    return this.request<Record<string, unknown>>('POST', '/api/v1/input/switch', {});
  }

  setDefaultAudio(device_id: string, workplace_id?: number) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/audio/set-default', {
      device_id,
      ...(workplace_id ? { workplace_id } : {}),
    });
  }

  // ---- Service & Workplaces ----
  setHydraEnabled(enabled: boolean) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/service/enable', { enabled });
  }

  startAllWorkplaces() {
    return this.request<Record<string, unknown>>('POST', '/api/v1/workplaces/start', {});
  }

  stopAllWorkplaces() {
    return this.request<Record<string, unknown>>('POST', '/api/v1/workplaces/stop', {});
  }

  startWorkplace(id: number) {
    return this.request<Record<string, unknown>>('POST', `/api/v1/workplaces/${id}/start`, {});
  }

  stopWorkplace(id: number) {
    return this.request<Record<string, unknown>>('POST', `/api/v1/workplaces/${id}/stop`, {});
  }

  reloginWorkplace(id: number) {
    return this.request<Record<string, unknown>>('POST', `/api/v1/workplaces/${id}/relogin`, {});
  }

  lockWorkplace(id: number, locked: boolean) {
    return this.request<Record<string, unknown>>('POST', `/api/v1/workplaces/${id}/lock`, { locked });
  }

  saveWorkplaceAutologon(
    id: number,
    payload: {
      mode: 'prompt' | 'auto' | 'autologon';
      account_type: 'local' | 'domain';
      domain: string;
      username: string;
      password?: string;
    }
  ) {
    return this.request<Record<string, unknown>>('PUT', `/api/v1/workplaces/${id}/autologon`, {
      ...payload,
      mode: payload.mode === 'auto' ? 'autologon' : payload.mode,
    });
  }

  // ---- Network & Proxy & Filesystem ----
  manageIpAlias(payload: {
    action: 'add' | 'remove';
    adapter: string;
    ipv4: string;
    subnet_mask?: string;
    prefix_length?: number;
  }) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/network/ip-alias', {
      action: payload.action,
      adapter_alias: payload.adapter,
      adapter: payload.adapter,
      ipv4: payload.ipv4,
      netmask: payload.subnet_mask || '255.255.255.0',
    });
  }

  testProxy(payload: { type: string; host: string; port: number; username?: string; password?: string }) {
    return this.request<{ reachable: boolean; latency_ms?: number; message?: string; detail?: string }>('POST', '/api/v1/proxy/test', payload);
  }

  async browseFilesystem(path?: string) {
    const q = path ? `?path=${encodeURIComponent(path)}` : '';
    const res = await this.request<{
      path?: string;
      current_path?: string;
      parent?: string;
      parent_path?: string;
      entries: FilesystemEntry[];
    }>('GET', `/api/v1/filesystem/browse${q}`);
    return {
      data: {
        path: res.data.current_path ?? res.data.path ?? '',
        parent: res.data.parent_path ?? res.data.parent ?? '',
        entries: Array.isArray(res.data.entries) ? res.data.entries : [],
      },
      meta: res.meta,
    };
  }

  // ---- Profiles, Backup & System Tools ----
  listProfiles() {
    return this.request<{ profiles: HardwareProfileMeta[] }>('GET', '/api/v1/profiles');
  }

  saveProfile(name: string, description = '') {
    return this.request<Record<string, unknown>>('POST', '/api/v1/profiles', { name, description });
  }

  loadProfile(name: string) {
    return this.request<Record<string, unknown>>('POST', `/api/v1/profiles/${encodeURIComponent(name)}/load`, {});
  }

  deleteProfile(name: string) {
    return this.request<Record<string, unknown>>('DELETE', `/api/v1/profiles/${encodeURIComponent(name)}`);
  }

  exportBackup() {
    return this.request<{ path: string; filename?: string; size_bytes?: number }>('POST', '/api/v1/backup/export', {});
  }

  importBackup(path: string) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/backup/import', { path });
  }

  createRestorePoint(description = 'HydraDesk Control Configuration Checkpoint') {
    return this.request<Record<string, unknown>>('POST', '/api/v1/system/restore-point', { description });
  }

  openSystemTool(tool: string) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/system/open-tool', { tool });
  }

  rebootSystem(confirm: boolean, dry_run = false) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/system/reboot', { confirm, dry_run });
  }

  // ---- Drivers, Licensing, Diagnostics, Logs ----
  async getDriversStatus(): Promise<{ data: DriversStatus; meta?: ApiEnvelope['meta'] }> {
    const res = await this.request<Record<string, unknown>>('GET', '/api/v1/drivers/status');
    const raw = res.data || {};
    const binaries: Record<string, string> = {
      hydra_input_filter: 'hydra_input_filter.sys',
      hydra_vdisplay: 'hydra_vdisplay.dll',
      hydra_net_wfp: 'hydra_net_wfp.sys',
    };
    const driversList: DriversStatus['drivers'] = [];
    if (Array.isArray(raw.drivers)) {
      for (const d of raw.drivers as Array<Record<string, unknown>>) {
        const name = String(d.name ?? '');
        driversList.push({
          name,
          binary: String(d.binary ?? binaries[name] ?? name),
          state: String(d.state ?? d.status ?? (d.loaded ? 'loaded' : 'not_installed')),
          stats: d.stats as Record<string, number | string> | undefined,
        });
      }
    } else if (raw.drivers && typeof raw.drivers === 'object') {
      for (const [k, v] of Object.entries(raw.drivers as Record<string, Record<string, unknown>>)) {
        const st = String(v.status ?? v.state ?? (v.loaded ? 'loaded' : 'not_installed'));
        driversList.push({
          name: k,
          binary: binaries[k] || k,
          state: st === 'installed_not_loaded' ? 'installed' : st,
          stats: v.stats as Record<string, number | string> | undefined,
        });
      }
    }
    const pf = (raw.preflight ?? {}) as Record<string, unknown>;
    return {
      data: {
        runtime_mode: raw.runtime_mode === 'kernel' ? 'kernel' : 'usermode',
        drivers: driversList,
        preflight: {
          is_admin: Boolean(pf.is_admin ?? pf.elevated),
          secure_boot: pf.secure_boot as boolean | string | null | undefined,
          test_signing: pf.test_signing as boolean | string | null | undefined,
          hvci: (pf.hvci ?? pf.hvci_enabled) as boolean | string | null | undefined,
          wdk_installed: Boolean(pf.wdk_installed),
          fast_boot: (pf.fast_boot ?? pf.fast_startup) as boolean | string | null | undefined,
          conflicting_software: Array.isArray(pf.conflicting_software)
            ? (pf.conflicting_software as DriversStatus['preflight']['conflicting_software'])
            : undefined,
        },
      },
      meta: res.meta,
    };
  }

  getLicense() {
    return this.request<LicenseInfo>('GET', '/api/v1/license');
  }

  activateLicense(payload: {
    action?: 'activate_key' | 'activate_trial' | 'activate_extra_trial' | 'generate_demo';
    key?: string;
    tier?: string;
    client_name?: string;
    client_email?: string;
  }) {
    const generate_local =
      payload.action === 'generate_demo' ||
      payload.action === 'activate_trial' ||
      payload.action === 'activate_extra_trial';
    const tier =
      payload.tier ||
      (payload.action === 'activate_trial' || payload.action === 'activate_extra_trial'
        ? 'TRIAL14'
        : payload.action === 'generate_demo'
          ? 'PRO12'
          : undefined);
    return this.request<LicenseInfo & { generated_key?: string; key?: string; message?: string }>('POST', '/api/v1/license/activate', {
      key: payload.key || '',
      tier,
      client_name: payload.client_name || '',
      client_email: payload.client_email || '',
      generate_local,
    });
  }

  deactivateLicense(payload: { key_ids: string[]; email?: string; reason?: string; description?: string }) {
    return this.request<LicenseInfo & { message?: string }>('POST', '/api/v1/license/deactivate', payload);
  }

  clearLicense() {
    return this.request<LicenseInfo>('POST', '/api/v1/license/clear', {});
  }

  makeMasterLicense(payload: { package_key: string; password?: string }) {
    return this.request<Record<string, unknown>>('POST', '/api/v1/license/make-master', {
      package_id: payload.package_key,
      package_key: payload.package_key,
      password: payload.password || '',
      seats: 12,
    });
  }

  checkUpdates() {
    return this.request<{
      current_version: string;
      latest_version: string;
      update_available: boolean;
      release_date?: string;
      changelog: string[];
      website?: string;
    }>('GET', '/api/v1/license/check-updates');
  }

  buildDiagnosticsReport(payload: {
    request_type: string;
    email: string;
    description: string;
    level: number; // 1..5
    include_basic_hydra: boolean;
    include_license_info: boolean;
    include_basic_sysinfo: boolean;
    include_detailed_sysinfo: boolean;
    include_debug_minidumps: boolean;
    attachments: Array<{ name: string; content?: string; content_base64?: string; path?: string; mime?: string }>;
    send_online?: boolean;
  }) {
    const encodedAtts = payload.attachments.map((a) => ({
      name: a.name,
      content_base64:
        a.content_base64 ||
        (a.content
          ? a.content.startsWith('data:')
            ? a.content
            : btoa(unescape(encodeURIComponent(a.content)))
          : ''),
      path: a.path,
    }));
    return this.request<{ path?: string; report_path?: string; filename?: string; size_bytes?: number; included_files?: string[] }>(
      'POST',
      '/api/v1/diagnostics/report',
      {
        ...payload,
        user_email: payload.email,
        attachments: encodedAtts,
      }
    );
  }

  getLogs(level?: string, limit = 150) {
    const params = new URLSearchParams({ limit: String(limit) });
    if (level) params.set('level', level);
    return this.request<{ logs: LogRecord[] }>('GET', `/api/v1/logs?${params.toString()}`);
  }

  getRecentEvents() {
    return this.request<{ events: WsEventMessage[] }>('GET', '/api/v1/events/recent');
  }

  // ---- WebSocket Auto-Reconnecting Stream ----
  connectWebSocket() {
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const token = resolveAuthToken();
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const host = window.location.host;
    const url = `${proto}//${host}/ws/v1/events${token ? `?token=${encodeURIComponent(token)}` : ''}`;

    try {
      const ws = new WebSocket(url);
      this.ws = ws;

      ws.onopen = () => {
        this.reconnectAttempt = 0;
        this.wsStatusListeners.forEach((cb) => cb(true));
      };

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data) as WsEventMessage;
          if (msg && msg.event) {
            this.wsListeners.forEach((cb) => cb(msg));
          }
        } catch {
          // ignore malformed event
        }
      };

      ws.onclose = () => {
        this.wsStatusListeners.forEach((cb) => cb(false));
        this.ws = null;
        this.scheduleReconnect();
      };

      ws.onerror = () => {
        // onclose will trigger reconnect
      };
    } catch {
      this.scheduleReconnect();
    }
  }

  private scheduleReconnect() {
    if (this.reconnectTimer !== null) return;
    const delay = Math.min(8000, 800 * Math.pow(1.5, this.reconnectAttempt));
    this.reconnectAttempt += 1;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.connectWebSocket();
    }, delay);
  }

  disconnectWebSocket() {
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  onEvent(listener: (ev: WsEventMessage) => void): () => void {
    this.wsListeners.add(listener);
    return () => this.wsListeners.delete(listener);
  }

  onWsStatus(listener: (connected: boolean) => void): () => void {
    this.wsStatusListeners.add(listener);
    return () => this.wsStatusListeners.delete(listener);
  }
}

export const api = new HydraApiClient();
