import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api, ApiError } from '../api/client';
import type {
  HydraConfig,
  ColorScheme,
  DriversStatus,
  HardwareDevice,
  HardwareSnapshot,
  InterfaceStyle,
  LanguageCode,
  LicenseInfo,
  RuntimeStatus,
  TabId,
  ToastItem,
  WsEventMessage,
} from '../api/types';
import { translate, WHATS_THIS_HELP, type I18nKey } from '../i18n';
import {
  createDefaultConfig,
  createDefaultDrivers,
  createDefaultHardware,
  createDefaultLicense,
  createDefaultStatus,
  mergeConfigDefaults,
} from './defaults';

export type ModalDescriptor =
  | { type: 'login'; workplaceId: number }
  | { type: 'ip_assign'; workplaceId: number }
  | { type: 'video_outputs'; device: HardwareDevice }
  | { type: 'cpu_affinity'; workplaceId?: number }
  | { type: 'hotkey' }
  | { type: 'term_view' }
  | { type: 'device_assign'; device: HardwareDevice }
  | {
      type: 'drag_confirm';
      devices: HardwareDevice[];
      targetType: 'seat' | 'system' | 'common';
      targetSeatId?: number;
      onConfirm: (selectedIds: string[]) => void;
    }
  | { type: 'device_info'; device: HardwareDevice }
  | { type: 'custom_icon'; device: HardwareDevice }
  | { type: 'activation' }
  | { type: 'deactivation' }
  | { type: 'license_history' }
  | { type: 'master_license' }
  | { type: 'expiration' }
  | { type: 'check_updates' }
  | { type: 'support' }
  | { type: 'proxy' }
  | { type: 'experimental' }
  | { type: 'special' }
  | { type: 'log_filter' }
  | { type: 'profiles' }
  | { type: 'wizard' }
  | { type: 'diff'; profile?: string }
  | { type: 'help'; topic?: string }
  | { type: 'whatsthis'; title: string; text: string }
  | { type: 'confirm_start'; onConfirm: () => void }
  | { type: 'confirm_reboot' }
  | { type: 'confirm_exit' };

interface AppContextValue {
  // Core Data
  config: HydraConfig;
  committedConfig: HydraConfig;
  hardware: HardwareSnapshot;
  status: RuntimeStatus;
  drivers: DriversStatus;
  license: LicenseInfo;
  dirty: boolean;
  pendingCount: number;
  requiresReboot: boolean;
  loading: boolean;
  wsConnected: boolean;

  // UI Navigation & Preferences
  activeTab: TabId;
  setActiveTab: (tab: TabId) => void;
  language: LanguageCode;
  setLanguage: (lang: LanguageCode) => void;
  interfaceStyle: InterfaceStyle;
  setInterfaceStyle: (style: InterfaceStyle) => void;
  colorScheme: ColorScheme;
  setColorScheme: (scheme: ColorScheme) => void;
  t: (key: I18nKey, params?: Record<string, string | number>) => string;

  // Live Hardware Highlights
  activeDeviceIds: Set<string>;
  hotplugDeviceIds: Set<string>;
  lastActivityEvent: { deviceId: string; deviceType: string; ts: number } | null;

  // Modals, Toasts, What's This
  modal: ModalDescriptor | null;
  openModal: (modal: ModalDescriptor) => void;
  closeModal: () => void;
  toasts: ToastItem[];
  addToast: (level: ToastItem['level'], title: string, body?: string) => void;
  dismissToast: (id: string) => void;
  whatsThisMode: boolean;
  setWhatsThisMode: (on: boolean) => void;

  // Actions
  refreshAll: () => Promise<void>;
  refreshHardware: () => Promise<void>;
  patchDraft: (patch: Record<string, unknown>, optimistic?: (prev: HydraConfig) => HydraConfig) => Promise<void>;
  applyChanges: () => Promise<boolean>;
  cancelChanges: () => Promise<void>;
  resetAllSettings: () => Promise<void>;
  assignDeviceAction: (payload: {
    device_id?: string;
    device_ids?: string[];
    mode: 'exclusive' | 'shared';
    seat_id?: number;
    seat_ids?: number[] | 'all';
    include_siblings?: boolean;
  }) => Promise<void>;
  toggleHydraEnabled: (enabled: boolean) => Promise<void>;
  startAllWorkplaces: () => Promise<void>;
  stopAllWorkplaces: () => Promise<void>;
  triggerError: (err: unknown, fallback?: string) => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [config, setConfig] = useState<HydraConfig>(createDefaultConfig);
  const [committedConfig, setCommittedConfig] = useState<HydraConfig>(createDefaultConfig);
  const [hardware, setHardware] = useState<HardwareSnapshot>(createDefaultHardware);
  const [status, setStatus] = useState<RuntimeStatus>(createDefaultStatus);
  const [drivers, setDrivers] = useState<DriversStatus>(createDefaultDrivers);
  const [license, setLicense] = useState<LicenseInfo>(createDefaultLicense);

  const [dirty, setDirty] = useState(false);
  const [pendingCount, setPendingCount] = useState(0);
  const [requiresReboot, setRequiresReboot] = useState(false);
  const [loading, setLoading] = useState(true);
  const [wsConnected, setWsConnected] = useState(false);

  const [activeTab, setActiveTab] = useState<TabId>('workplaces');
  const [language, setLanguageState] = useState<LanguageCode>('ru');
  const [interfaceStyle, setInterfaceStyleState] = useState<InterfaceStyle>('classic');
  const [colorScheme, setColorSchemeState] = useState<ColorScheme>('hydra_ocean');

  const [activeDeviceIds, setActiveDeviceIds] = useState<Set<string>>(() => new Set());
  const [hotplugDeviceIds, setHotplugDeviceIds] = useState<Set<string>>(() => new Set());
  const [lastActivityEvent, setLastActivityEvent] = useState<{
    deviceId: string;
    deviceType: string;
    ts: number;
  } | null>(null);

  const [modal, setModal] = useState<ModalDescriptor | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [whatsThisMode, setWhatsThisMode] = useState(false);

  const activeTimers = useRef<Map<string, number>>(new Map());
  const hotplugTimers = useRef<Map<string, number>>(new Map());
  const insertDurationRef = useRef<number>(8);
  insertDurationRef.current = config.view_settings.insert_indication_duration || 8;

  const t = useCallback(
    (key: I18nKey, params?: Record<string, string | number>) => translate(language, key, params),
    [language]
  );

  const addToast = useCallback((level: ToastItem['level'], title: string, body?: string) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-4), { id, level, title, body }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 4500);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const triggerError = useCallback(
    (err: unknown, fallback = 'Operation failed') => {
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : fallback;
      addToast('error', msg);
    },
    [addToast]
  );

  const openModal = useCallback((m: ModalDescriptor) => setModal(m), []);
  const closeModal = useCallback(() => setModal(null), []);

  // Apply theme, interface style, and lang attribute live on <html>
  useEffect(() => {
    const root = document.documentElement;
    root.lang = language;
    root.setAttribute('data-style', interfaceStyle);

    const resolveTheme = (scheme: ColorScheme): string => {
      if (scheme === 'system') {
        return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
          ? 'dark_slate'
          : 'hydra_ocean';
      }
      return scheme;
    };
    root.setAttribute('data-theme', resolveTheme(colorScheme));

    if (colorScheme === 'system' && window.matchMedia) {
      const mq = window.matchMedia('(prefers-color-scheme: dark)');
      const onChange = () => root.setAttribute('data-theme', resolveTheme('system'));
      mq.addEventListener('change', onChange);
      return () => mq.removeEventListener('change', onChange);
    }
  }, [language, interfaceStyle, colorScheme]);

  // Dynamic HydraDesk window title
  useEffect(() => {
    const stateLabel = status.hydra_enabled
      ? translate(language, 'status.enabled')
      : translate(language, 'status.disabled');
    document.title = translate(language, 'app.title_template', {
      version: status.version || '1.0.0',
      seat: status.current_workplace || 1,
      license: status.license_label || license.label || 'Pro-12',
      state: stateLabel,
    });
  }, [language, status.version, status.current_workplace, status.license_label, status.hydra_enabled, license.label]);

  // Sync body class for "What's This?" mode
  useEffect(() => {
    document.body.classList.toggle('whatsthis-mode', whatsThisMode);
    if (!whatsThisMode) return;

    const onCaptureClick = (ev: MouseEvent) => {
      ev.preventDefault();
      ev.stopPropagation();
      const target = ev.target as HTMLElement | null;
      const helpEl = target?.closest('[data-help-key], [data-help-ru]') as HTMLElement | null;
      let text =
        language === 'ru'
          ? 'Элемент интерфейса HydraDesk Control. Нажмите F1 для открытия полного руководства пользователя.'
          : 'HydraDesk Control UI element. Press F1 to open the full User Manual.';
      let title = translate(language, 'modal.whatsthis.title');
      if (helpEl) {
        const key = helpEl.getAttribute('data-help-key');
        if (key && WHATS_THIS_HELP[key]) {
          text = WHATS_THIS_HELP[key][language];
        } else {
          const inline = helpEl.getAttribute(language === 'ru' ? 'data-help-ru' : 'data-help-en');
          if (inline) text = inline;
        }
        const label = helpEl.getAttribute('data-help-title');
        if (label) title = label;
      }
      setWhatsThisMode(false);
      setModal({ type: 'whatsthis', title, text });
    };

    window.addEventListener('click', onCaptureClick, true);
    return () => window.removeEventListener('click', onCaptureClick, true);
  }, [whatsThisMode, language]);

  // Global keyboard shortcuts: Ctrl+1..5, F1, Shift+F1, Esc
  useEffect(() => {
    const tabs: TabId[] = ['workplaces', 'general', 'extended', 'network', 'about'];
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        if (whatsThisMode) {
          ev.preventDefault();
          setWhatsThisMode(false);
          return;
        }
        if (modal) {
          ev.preventDefault();
          setModal(null);
          return;
        }
      }
      if (ev.key === 'F1') {
        ev.preventDefault();
        if (ev.shiftKey) {
          setWhatsThisMode((prev) => {
            const next = !prev;
            if (next) addToast('info', translate(language, 'toast.whatsthis_on'));
            return next;
          });
        } else {
          setModal({ type: 'help', topic: activeTab });
        }
        return;
      }
      if (ev.ctrlKey && !ev.altKey && !ev.shiftKey) {
        const digit = Number(ev.key);
        if (digit >= 1 && digit <= 5) {
          ev.preventDefault();
          setActiveTab(tabs[digit - 1]);
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [activeTab, language, modal, whatsThisMode, addToast]);

  const markDeviceActive = useCallback((deviceId: string, deviceType = 'keyboard') => {
    if (!deviceId) return;
    setLastActivityEvent({ deviceId, deviceType, ts: Date.now() });
    setActiveDeviceIds((prev) => {
      const next = new Set(prev);
      next.add(deviceId);
      return next;
    });
    const prevTimer = activeTimers.current.get(deviceId);
    if (prevTimer) window.clearTimeout(prevTimer);
    const tmr = window.setTimeout(() => {
      activeTimers.current.delete(deviceId);
      setActiveDeviceIds((prev) => {
        if (!prev.has(deviceId)) return prev;
        const next = new Set(prev);
        next.delete(deviceId);
        return next;
      });
    }, 1500);
    activeTimers.current.set(deviceId, tmr);
  }, []);

  const markDeviceHotplug = useCallback((deviceId: string, durationSec?: number) => {
    if (!deviceId) return;
    const dur = Math.max(2, Math.min(20, durationSec ?? insertDurationRef.current)) * 1000;
    setHotplugDeviceIds((prev) => {
      const next = new Set(prev);
      next.add(deviceId);
      return next;
    });
    const prevTimer = hotplugTimers.current.get(deviceId);
    if (prevTimer) window.clearTimeout(prevTimer);
    const tmr = window.setTimeout(() => {
      hotplugTimers.current.delete(deviceId);
      setHotplugDeviceIds((prev) => {
        if (!prev.has(deviceId)) return prev;
        const next = new Set(prev);
        next.delete(deviceId);
        return next;
      });
    }, dur);
    hotplugTimers.current.set(deviceId, tmr);
  }, []);

  const refreshHardware = useCallback(async () => {
    const snap = await api.refreshHardware();
    setHardware(snap);
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      const [cfgRes, statusRes, hwSnap, drvRes, licRes] = await Promise.allSettled([
        api.getConfig(),
        api.getStatus(),
        api.getHardware(),
        api.getDriversStatus(),
        api.getLicense(),
      ]);

      if (cfgRes.status === 'fulfilled') {
        const d = cfgRes.value.data;
        const draftCfg = mergeConfigDefaults(d.draft ?? (d as unknown as HydraConfig));
        const commCfg = mergeConfigDefaults(d.committed ?? d.draft ?? (d as unknown as HydraConfig));
        setConfig(draftCfg);
        setCommittedConfig(commCfg);
        setDirty(Boolean(d.dirty ?? cfgRes.value.meta?.dirty));
        setRequiresReboot(Boolean(d.requires_reboot ?? cfgRes.value.meta?.requires_reboot));
        setPendingCount(
          typeof d.pending_count === 'number'
            ? d.pending_count
            : Array.isArray(d.pending_changes)
              ? d.pending_changes.length
              : d.dirty
                ? 1
                : 0
        );
        if (draftCfg.general.language === 'ru' || draftCfg.general.language === 'en') {
          setLanguageState(draftCfg.general.language);
        }
        if (draftCfg.general.interface_style) {
          setInterfaceStyleState(draftCfg.general.interface_style);
        }
        if (draftCfg.general.color_scheme) {
          setColorSchemeState(draftCfg.general.color_scheme);
        }
      }
      if (statusRes.status === 'fulfilled') {
        const s = statusRes.value.data;
        setStatus((prev) => ({ ...prev, ...s }));
        if (typeof s.dirty === 'boolean') setDirty(s.dirty);
        if (typeof s.requires_reboot === 'boolean') setRequiresReboot(s.requires_reboot);
        if (typeof s.pending_count === 'number') setPendingCount(s.pending_count);
        if (Array.isArray(s.conflicting_software)) {
          setDrivers((prev) => ({
            ...prev,
            preflight: { ...prev.preflight, conflicting_software: s.conflicting_software },
          }));
        }
      }
      if (hwSnap.status === 'fulfilled') {
        setHardware(hwSnap.value);
      }
      if (drvRes.status === 'fulfilled') {
        setDrivers((prev) => ({
          ...prev,
          ...drvRes.value.data,
          drivers: Array.isArray(drvRes.value.data.drivers) ? drvRes.value.data.drivers : prev.drivers,
          preflight: { ...prev.preflight, ...(drvRes.value.data.preflight ?? {}) },
        }));
      }
      if (licRes.status === 'fulfilled') {
        setLicense((prev) => ({
          ...prev,
          ...licRes.value.data,
          keys: Array.isArray(licRes.value.data.keys) ? licRes.value.data.keys : prev.keys,
        }));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  // Initial fetch + WebSocket subscription
  useEffect(() => {
    void refreshAll();
    api.connectWebSocket();
    const unsubStatus = api.onWsStatus((connected) => setWsConnected(connected));
    const unsubEvents = api.onEvent((ev: WsEventMessage) => {
      const p = ev.payload || {};
      switch (ev.event) {
        case 'device.activity': {
          const devId = String(p.device_id ?? '');
          const devType = String(p.device_type ?? 'keyboard');
          markDeviceActive(devId, devType);
          break;
        }
        case 'hardware.changed': {
          const addedIds: string[] = [];
          if (Array.isArray(p.added_ids)) {
            p.added_ids.forEach((x) => addedIds.push(String(x)));
          }
          if (p.action === 'added' && p.device && typeof p.device === 'object') {
            const devObj = p.device as Record<string, unknown>;
            if (devObj.id) addedIds.push(String(devObj.id));
          }
          const dur = typeof p.duration_s === 'number' ? p.duration_s : undefined;
          addedIds.forEach((id) => markDeviceHotplug(id, dur));
          void api.getHardware().then(setHardware).catch(() => {});
          break;
        }
        case 'config.staged': {
          if (typeof p.dirty === 'boolean') setDirty(p.dirty);
          if (typeof p.requires_reboot === 'boolean') setRequiresReboot(p.requires_reboot);
          if (typeof p.pending_count === 'number') setPendingCount(p.pending_count);
          break;
        }
        case 'config.applied': {
          setDirty(false);
          setPendingCount(0);
          if (typeof p.requires_reboot === 'boolean') setRequiresReboot(p.requires_reboot);
          void refreshAll();
          break;
        }
        case 'workplace.state': {
          const wpId = Number(p.workplace_id);
          if (wpId > 0) {
            setStatus((prev) => ({
              ...prev,
              workplace_states: {
                ...prev.workplace_states,
                [wpId]: {
                  ...(prev.workplace_states[wpId] ?? { id: wpId, has_monitor: true, input_locked: false }),
                  state: String(p.state ?? 'ready') as RuntimeStatus['workplace_states'][number]['state'],
                  input_locked: p.state === 'locked' ? true : Boolean(p.input_locked),
                },
              },
            }));
          }
          break;
        }
        case 'hotkey.triggered': {
          const hk = String(p.hotkey ?? 'Ctrl+F12');
          const toSeat = p.to_seat ? ` -> #${p.to_seat}` : '';
          addToast('info', `${hk}${toSeat}`);
          break;
        }
        case 'driver.status': {
          void api.getDriversStatus().then((r) => setDrivers(r.data)).catch(() => {});
          break;
        }
        case 'toast.notify': {
          const level = (p.level as ToastItem['level']) || 'info';
          const title = String(language === 'ru' ? p.title_ru ?? p.title ?? '' : p.title_en ?? p.title ?? '');
          const body = String(language === 'ru' ? p.body_ru ?? p.body ?? '' : p.body_en ?? p.body ?? '');
          if (title) addToast(level, title, body || undefined);
          break;
        }
      }
    });
    return () => {
      unsubStatus();
      unsubEvents();
    };
  }, [refreshAll, markDeviceActive, markDeviceHotplug, addToast, language]);

  const patchDraft = useCallback(
    async (patch: Record<string, unknown>, optimistic?: (prev: HydraConfig) => HydraConfig) => {
      if (optimistic) {
        setConfig((prev) => optimistic(prev));
      }
      try {
        const res = await api.patchConfigDraft(patch);
        if (res.data.draft) {
          setConfig(mergeConfigDefaults(res.data.draft));
        }
        setDirty(res.data.dirty ?? res.meta?.dirty ?? true);
        if (typeof (res.data.requires_reboot ?? res.meta?.requires_reboot) === 'boolean') {
          setRequiresReboot(Boolean(res.data.requires_reboot ?? res.meta?.requires_reboot));
        }
        setPendingCount((prev) =>
          typeof res.data.pending_count === 'number'
            ? res.data.pending_count
            : typeof res.meta?.pending_count === 'number'
              ? res.meta.pending_count
              : Math.max(1, prev)
        );
      } catch (err) {
        triggerError(err);
      }
    },
    [triggerError]
  );

  // Instant UI preference setters (live zero-reload + persist smoothly into draft)
  const setLanguage = useCallback(
    (lang: LanguageCode) => {
      setLanguageState(lang);
      setConfig((prev) => ({ ...prev, general: { ...prev.general, language: lang } }));
      void api.patchConfigDraft({ general: { language: lang } }).then((res) => {
        if (typeof res.data.dirty === 'boolean') setDirty(res.data.dirty);
      }).catch(() => {});
    },
    []
  );

  const setInterfaceStyle = useCallback((style: InterfaceStyle) => {
    setInterfaceStyleState(style);
    setConfig((prev) => ({ ...prev, general: { ...prev.general, interface_style: style } }));
    void api.patchConfigDraft({ general: { interface_style: style } }).then((res) => {
      if (typeof res.data.dirty === 'boolean') setDirty(res.data.dirty);
    }).catch(() => {});
  }, []);

  const setColorScheme = useCallback((scheme: ColorScheme) => {
    setColorSchemeState(scheme);
    setConfig((prev) => ({ ...prev, general: { ...prev.general, color_scheme: scheme } }));
    void api.patchConfigDraft({ general: { color_scheme: scheme } }).then((res) => {
      if (typeof res.data.dirty === 'boolean') setDirty(res.data.dirty);
    }).catch(() => {});
  }, []);

  const applyChanges = useCallback(async () => {
    try {
      const res = await api.applyConfig();
      if (res.data.committed) {
        const merged = mergeConfigDefaults(res.data.committed);
        setCommittedConfig(merged);
        setConfig(merged);
      }
      setDirty(false);
      setPendingCount(0);
      if (typeof (res.data.requires_reboot ?? res.meta?.requires_reboot) === 'boolean') {
        setRequiresReboot(Boolean(res.data.requires_reboot ?? res.meta?.requires_reboot));
      }
      addToast('success', translate(language, 'toast.applied'));
      if (Array.isArray(res.data.warnings)) {
        res.data.warnings.forEach((w) => addToast('warn', w));
      }
      void refreshAll();
      return true;
    } catch (err) {
      triggerError(err);
      return false;
    }
  }, [addToast, language, refreshAll, triggerError]);

  const cancelChanges = useCallback(async () => {
    try {
      const res = await api.cancelConfig();
      const reverted = mergeConfigDefaults(res.data.draft ?? res.data.committed ?? committedConfig);
      setConfig(reverted);
      setCommittedConfig(reverted);
      setDirty(false);
      setPendingCount(0);
      setLanguageState(reverted.general.language);
      setInterfaceStyleState(reverted.general.interface_style);
      setColorSchemeState(reverted.general.color_scheme);
      addToast('info', translate(language, 'toast.cancelled'));
    } catch (err) {
      triggerError(err);
    }
  }, [addToast, committedConfig, language, triggerError]);

  const resetAllSettings = useCallback(async () => {
    try {
      const res = await api.resetConfig();
      const fresh = mergeConfigDefaults(res.data.draft ?? res.data.committed);
      setConfig(fresh);
      setCommittedConfig(fresh);
      setDirty(false);
      setPendingCount(0);
      addToast('success', translate(language, 'toast.reset'));
      void refreshAll();
    } catch (err) {
      triggerError(err);
    }
  }, [addToast, language, refreshAll, triggerError]);

  const assignDeviceAction = useCallback(
    async (payload: {
      device_id?: string;
      device_ids?: string[];
      mode: 'exclusive' | 'shared';
      seat_id?: number;
      seat_ids?: number[] | 'all';
      include_siblings?: boolean;
    }) => {
      try {
        const res = await api.assignDevice(payload);
        if (res.data.draft) {
          setConfig(mergeConfigDefaults(res.data.draft));
        } else {
          // Reload draft from server to guarantee exact sync
          const cfg = await api.getConfig();
          setConfig(mergeConfigDefaults(cfg.data.draft));
        }
        setDirty(res.data.dirty ?? res.meta?.dirty ?? true);
        setPendingCount((prev) => Math.max(1, res.meta?.pending_count ?? prev + 1));

        if (Array.isArray(res.data.displaced_displays) && res.data.displaced_displays.length > 0) {
          for (const disp of res.data.displaced_displays) {
            addToast(
              'warn',
              translate(language, 'wp.gpu_conflict_toast', {
                name: disp.name || disp.device_id,
              })
            );
          }
        }
        if (Array.isArray(res.data.conflicts_resolved) && res.data.conflicts_resolved.length > 0) {
          for (const c of res.data.conflicts_resolved) {
            addToast(
              'warn',
              language === 'ru'
                ? c.reason_ru || translate(language, 'wp.gpu_conflict_toast', { name: c.displaced_device_name })
                : c.reason_en || translate(language, 'wp.gpu_conflict_toast', { name: c.displaced_device_name })
            );
          }
        }
        if (Array.isArray(res.data.warnings)) {
          res.data.warnings.forEach((w) => addToast('warn', w));
        }
      } catch (err) {
        triggerError(err);
      }
    },
    [addToast, language, triggerError]
  );

  const toggleHydraEnabled = useCallback(
    async (enabled: boolean) => {
      try {
        const res = await api.setHydraEnabled(enabled);
        setStatus((prev) => ({ ...prev, hydra_enabled: enabled }));
        setConfig((prev) => ({ ...prev, general: { ...prev.general, hydra_enabled: enabled } }));
        if (res.meta?.requires_reboot || res.data?.requires_reboot) {
          setRequiresReboot(true);
        }
        addToast(
          'success',
          enabled ? translate(language, 'status.enabled') : translate(language, 'status.disabled')
        );
        void refreshAll();
      } catch (err) {
        triggerError(err);
      }
    },
    [addToast, language, refreshAll, triggerError]
  );

  const startAllWorkplaces = useCallback(async () => {
    try {
      await api.startAllWorkplaces();
      setStatus((prev) => ({ ...prev, workplaces_running: true }));
      addToast('success', translate(language, 'status.wp_running'));
      void refreshAll();
    } catch (err) {
      triggerError(err);
    }
  }, [addToast, language, refreshAll, triggerError]);

  const stopAllWorkplaces = useCallback(async () => {
    try {
      await api.stopAllWorkplaces();
      setStatus((prev) => ({ ...prev, workplaces_running: false }));
      addToast('info', translate(language, 'status.wp_stopped'));
      void refreshAll();
    } catch (err) {
      triggerError(err);
    }
  }, [addToast, language, refreshAll, triggerError]);

  const value = useMemo<AppContextValue>(
    () => ({
      config,
      committedConfig,
      hardware,
      status,
      drivers,
      license,
      dirty,
      pendingCount,
      requiresReboot,
      loading,
      wsConnected,
      activeTab,
      setActiveTab,
      language,
      setLanguage,
      interfaceStyle,
      setInterfaceStyle,
      colorScheme,
      setColorScheme,
      t,
      activeDeviceIds,
      hotplugDeviceIds,
      lastActivityEvent,
      modal,
      openModal,
      closeModal,
      toasts,
      addToast,
      dismissToast,
      whatsThisMode,
      setWhatsThisMode,
      refreshAll,
      refreshHardware,
      patchDraft,
      applyChanges,
      cancelChanges,
      resetAllSettings,
      assignDeviceAction,
      toggleHydraEnabled,
      startAllWorkplaces,
      stopAllWorkplaces,
      triggerError,
    }),
    [
      config,
      committedConfig,
      hardware,
      status,
      drivers,
      license,
      dirty,
      pendingCount,
      requiresReboot,
      loading,
      wsConnected,
      activeTab,
      language,
      setLanguage,
      interfaceStyle,
      setInterfaceStyle,
      colorScheme,
      setColorScheme,
      t,
      activeDeviceIds,
      hotplugDeviceIds,
      lastActivityEvent,
      modal,
      openModal,
      closeModal,
      toasts,
      addToast,
      dismissToast,
      whatsThisMode,
      refreshAll,
      refreshHardware,
      patchDraft,
      applyChanges,
      cancelChanges,
      resetAllSettings,
      assignDeviceAction,
      toggleHydraEnabled,
      startAllWorkplaces,
      stopAllWorkplaces,
      triggerError,
    ]
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
};

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}
