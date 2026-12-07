import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { HardwareProfileMeta } from '../api/types';
import type { I18nKey } from '../i18n';
import { useApp } from '../state/AppContext';

/* ==================== 1. Proxy Setup (gui_proxysetup) ==================== */
export const ProxyDialog: React.FC = () => {
  const { config, patchDraft, closeModal, triggerError, t } = useApp();
  const [type, setType] = useState<'NONE' | 'HTTP' | 'SOCKS5'>(config.proxy.enabled ? config.proxy.type : 'NONE');
  const [host, setHost] = useState(config.proxy.host || '');
  const [port, setPort] = useState(config.proxy.port || 8080);
  const [username, setUsername] = useState(config.proxy.username || '');
  const [password, setPassword] = useState('');
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; msg: string } | null>(null);

  const disabled = type === 'NONE';

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await api.testProxy({ type, host, port, username, password });
      setTestResult({
        ok: Boolean(res.data.reachable),
        msg: res.data.detail || res.data.message || (res.data.reachable ? `OK (${res.data.latency_ms ?? 0}ms)` : 'Unreachable'),
      });
    } catch (err) {
      setTestResult({ ok: false, msg: err instanceof Error ? err.message : 'Test failed' });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async () => {
    try {
      await patchDraft({
        proxy: {
          enabled: type !== 'NONE',
          type,
          host: host.trim(),
          port: Number(port) || 8080,
          username: username.trim(),
          password_ref: config.proxy.password_ref || '',
        },
      });
      closeModal();
    } catch (err) {
      triggerError(err);
    }
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-proxy">
        <div className="modal-header">
          <h3 className="modal-title">🌐 {t('modal.proxy.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div className="row-wrap">
            <label style={{ width: 110, fontSize: 12.5 }}>{t('modal.proxy.type')}</label>
            <select
              className="select"
              style={{ flex: 1 }}
              value={type}
              onChange={(e) => setType(e.target.value as 'NONE' | 'HTTP' | 'SOCKS5')}
              data-testid="proxy-type-select"
            >
              <option value="NONE">{t('modal.proxy.none')}</option>
              <option value="HTTP">HTTP</option>
              <option value="SOCKS5">SOCKS5</option>
            </select>
          </div>
          <div className="row-wrap">
            <label style={{ width: 110, fontSize: 12.5 }}>{t('modal.proxy.host')}</label>
            <input className="input" style={{ flex: 1 }} disabled={disabled} value={host} onChange={(e) => setHost(e.target.value)} placeholder="127.0.0.1" />
          </div>
          <div className="row-wrap">
            <label style={{ width: 110, fontSize: 12.5 }}>{t('modal.proxy.port')}</label>
            <input className="input" type="number" style={{ width: 110 }} disabled={disabled} value={port} onChange={(e) => setPort(Number(e.target.value))} />
          </div>
          <div className="row-wrap">
            <label style={{ width: 110, fontSize: 12.5 }}>{t('modal.proxy.user')}</label>
            <input className="input" style={{ flex: 1 }} disabled={disabled} value={username} onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div className="row-wrap">
            <label style={{ width: 110, fontSize: 12.5 }}>{t('modal.proxy.pass')}</label>
            <input className="input" type="password" style={{ flex: 1 }} disabled={disabled} value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>

          {testResult && (
            <div className={`callout ${testResult.ok ? '' : 'callout--danger'}`}>{testResult.msg}</div>
          )}
        </div>
        <div className="modal-footer">
          <button type="button" className="btn" disabled={disabled || testing || !host.trim()} onClick={() => void handleTest()}>
            {testing ? t('modal.proxy.testing') : t('modal.proxy.test')}
          </button>
          <button type="button" className="btn btn--primary" onClick={() => void handleSave()}>{t('btn.save')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 2. Experimental Settings (gui_unsupportedsettings) ==================== */
export const ExperimentalDialog: React.FC = () => {
  const { config, patchDraft, closeModal, t } = useApp();
  const [gfx, setGfx] = useState(Boolean(config.special_settings.special_graphics_modes));
  const [dod, setDod] = useState(Boolean(config.special_settings.support_display_only_devices));

  const handleClose = async () => {
    await patchDraft({
      special_settings: {
        special_graphics_modes: gfx,
        support_display_only_devices: dod,
      },
    });
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={() => void handleClose()}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-experimental">
        <div className="modal-header">
          <h3 className="modal-title">⚠ {t('modal.exp.title')}</h3>
          <button type="button" className="modal-close" onClick={() => void handleClose()}>×</button>
        </div>
        <div className="modal-body">
          <div className="callout callout--warn" style={{ fontWeight: 600, fontStyle: 'italic' }}>
            {t('modal.exp.warn')}
          </div>
          <label className="checkbox-row">
            <input type="checkbox" checked={gfx} onChange={(e) => setGfx(e.target.checked)} />
            <span>🛡 {t('modal.exp.gfx')}</span>
          </label>
          <label className="checkbox-row">
            <input type="checkbox" checked={dod} onChange={(e) => setDod(e.target.checked)} />
            <span>🔴 {t('modal.exp.dod')}</span>
          </label>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={() => void handleClose()}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 3. Special Settings (specialset) ==================== */
const SPECIAL_KEYS: Array<{
  key: keyof typeof SPECIAL_DEFAULTS;
  descKey: I18nKey;
}> = [
  { key: 'sameuser0', descKey: 'spec.sameuser0' },
  { key: 'disableFSF', descKey: 'spec.disableFSF' },
  { key: 'enableFSF', descKey: 'spec.enableFSF' },
  { key: 'AAPThreshold', descKey: 'spec.AAPThreshold' },
  { key: 'chkLevel100', descKey: 'spec.chkLevel100' },
  { key: 'oldboot', descKey: 'spec.oldboot' },
  { key: 'SharedPCMode', descKey: 'spec.SharedPCMode' },
  { key: 'steamMulti', descKey: 'spec.steamMulti' },
  { key: 'noGpuIso', descKey: 'spec.noGpuIso' },
  { key: 'forceBindOutputs', descKey: 'spec.forceBindOutputs' },
];

const SPECIAL_DEFAULTS = {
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
};

export const SpecialSettingsDialog: React.FC = () => {
  const { config, patchDraft, closeModal, t } = useApp();
  const [selectedKey, setSelectedKey] = useState<string>('');
  const [flags, setFlags] = useState<Record<string, boolean>>(() => {
    const out: Record<string, boolean> = {};
    for (const item of SPECIAL_KEYS) {
      out[item.key] = Boolean(config.special_settings[item.key] ?? SPECIAL_DEFAULTS[item.key]);
    }
    return out;
  });

  const handleApply = async () => {
    await patchDraft({ special_settings: flags });
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-special-settings">
        <div className="modal-header">
          <h3 className="modal-title">⚠ {t('modal.special.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div className="callout callout--danger" style={{ fontWeight: 600 }}>
            {t('modal.special.warn')}
          </div>

          <div className="row-wrap">
            <select
              className="select"
              style={{ flex: 1 }}
              value={selectedKey}
              onChange={(e) => setSelectedKey(e.target.value)}
            >
              <option value="">{t('modal.special.select')}</option>
              {SPECIAL_KEYS.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.key} — {t(item.descKey)}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn--sm btn--warning"
              disabled={!selectedKey}
              onClick={() => {
                if (!selectedKey) return;
                setFlags((prev) => ({ ...prev, [selectedKey]: !prev[selectedKey] }));
              }}
            >
              Toggle
            </button>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 260, overflowY: 'auto' }}>
            {SPECIAL_KEYS.map((item) => (
              <label key={item.key} className="checkbox-row">
                <input
                  type="checkbox"
                  checked={Boolean(flags[item.key])}
                  onChange={(e) => setFlags((prev) => ({ ...prev, [item.key]: e.target.checked }))}
                />
                <span>
                  <code>{item.key}</code> — {t(item.descKey)}
                </span>
              </label>
            ))}
          </div>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--warning" onClick={() => void handleApply()}>
            ⚠ {t('btn.apply')}
          </button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 4. Log Verbosity Setup (log_verbosity) ==================== */
export const LogFilterDialog: React.FC = () => {
  const { config, patchDraft, closeModal, t } = useApp();
  const [trace, setTrace] = useState(Boolean(config.special_settings.log_trace || config.special_settings.log_verbosity === 'TRACE'));
  const [debug, setDebug] = useState(Boolean(config.special_settings.log_debug || config.special_settings.log_verbosity === 'DEBUG'));
  const [info, setInfo] = useState(config.special_settings.log_info !== false);

  const handleOk = async () => {
    const verbosity = trace ? 'TRACE' : debug ? 'DEBUG' : info ? 'INFO' : 'WARN';
    await patchDraft({
      special_settings: {
        log_verbosity: verbosity,
        log_trace: trace,
        log_debug: debug,
        log_info: info,
      },
    });
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-log-filter">
        <div className="modal-header">
          <h3 className="modal-title">📋 {t('modal.log.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div style={{ fontSize: 12.5 }}>{t('modal.log.header')}</div>
          <label className="checkbox-row">
            <input type="checkbox" checked={trace} onChange={(e) => setTrace(e.target.checked)} />
            <span>{t('modal.log.trace')}</span>
          </label>
          <label className="checkbox-row">
            <input type="checkbox" checked={debug} onChange={(e) => setDebug(e.target.checked)} />
            <span>{t('modal.log.debug')}</span>
          </label>
          <label className="checkbox-row">
            <input type="checkbox" checked={info} onChange={(e) => setInfo(e.target.checked)} />
            <span>{t('modal.log.info')}</span>
          </label>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={() => void handleOk()}>{t('btn.ok')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 5. Hardware Profiles Dialog ==================== */
export const ProfilesDialog: React.FC = () => {
  const { closeModal, refreshAll, addToast, triggerError, t } = useApp();
  const [profiles, setProfiles] = useState<HardwareProfileMeta[]>([]);
  const [newName, setNewName] = useState('');

  const loadList = () => {
    void api
      .listProfiles()
      .then((res) => setProfiles(Array.isArray(res.data.profiles) ? res.data.profiles : []))
      .catch(triggerError);
  };

  useEffect(() => {
    loadList();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSave = async () => {
    if (!newName.trim()) return;
    try {
      await api.saveProfile(newName.trim());
      setNewName('');
      addToast('success', `${t('modal.profiles.title')}: ${newName.trim()}`);
      loadList();
    } catch (err) {
      triggerError(err);
    }
  };

  const handleLoad = async (name: string) => {
    try {
      await api.loadProfile(name);
      addToast('success', `${t('modal.profiles.load')}: ${name}`);
      await refreshAll();
      closeModal();
    } catch (err) {
      triggerError(err);
    }
  };

  const handleDelete = async (name: string) => {
    try {
      await api.deleteProfile(name);
      loadList();
    } catch (err) {
      triggerError(err);
    }
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-profiles">
        <div className="modal-header">
          <h3 className="modal-title">📁 {t('modal.profiles.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div className="row-wrap">
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder={t('modal.profiles.new_name')}
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && void handleSave()}
              data-testid="profile-name-input"
            />
            <button
              type="button"
              className="btn btn--primary"
              disabled={!newName.trim()}
              onClick={() => void handleSave()}
              data-testid="profile-save-btn"
            >
              {t('modal.profiles.save_current')}
            </button>
          </div>

          <table className="HydraDesk-table">
            <tbody>
              {profiles.length === 0 ? (
                <tr>
                  <td style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 14 }}>
                    {t('modal.profiles.empty')}
                  </td>
                </tr>
              ) : (
                profiles.map((p) => (
                  <tr key={p.name}>
                    <td>
                      <strong>{p.name}</strong>
                      {p.created_at && <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{p.created_at}</div>}
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <div className="row-wrap" style={{ justifyContent: 'flex-end' }}>
                        <button type="button" className="btn btn--sm btn--primary" onClick={() => void handleLoad(p.name)}>
                          {t('modal.profiles.load')}
                        </button>
                        <button type="button" className="btn btn--sm" onClick={() => void handleDelete(p.name)}>
                          {t('btn.delete')}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};
