import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { ConfigDiffItem, HardwareProfileMeta, StartupMode } from '../api/types';
import { useApp } from '../state/AppContext';

/* ==================== 1. 4-Step Configuration Wizard (with Live WM_INPUT detection!) ==================== */
export const WizardDialog: React.FC = () => {
  const {
    config,
    hardware,
    lastActivityEvent,
    patchDraft,
    assignDeviceAction,
    applyChanges,
    closeModal,
    addToast,
    triggerError,
    t,
  } = useApp();

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [seatCount, setSeatCount] = useState(Math.max(2, config.general.seat_count || 2));
  const [activeInputSeat, setActiveInputSeat] = useState(1);
  const [capturedBySeat, setCapturedBySeat] = useState<Record<number, string[]>>({});
  const [startupMode, setStartupMode] = useState<StartupMode>(config.general.startup_mode || 'manual');

  const displays = hardware.devices.filter((d) => d.device_class === 'display');
  const keyboardsMice = hardware.devices.filter((d) => d.device_class === 'keyboard' || d.device_class === 'mouse');

  // Step 3 live WM_INPUT auto-binding!
  useEffect(() => {
    if (step !== 3 || !lastActivityEvent) return;
    const dev = hardware.devices.find((d) => d.id === lastActivityEvent.deviceId);
    if (!dev || (dev.device_class !== 'keyboard' && dev.device_class !== 'mouse')) return;

    void assignDeviceAction({ device_id: dev.id, mode: 'exclusive', seat_id: activeInputSeat });
    setCapturedBySeat((prev) => {
      const curr = prev[activeInputSeat] || [];
      if (curr.includes(dev.id)) return prev;
      return { ...prev, [activeInputSeat]: [...curr, dev.id] };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastActivityEvent?.ts]);

  const handleFinish = async () => {
    await patchDraft({ general: { seat_count: seatCount, startup_mode: startupMode } });
    await applyChanges();
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--wide" onClick={(e) => e.stopPropagation()} data-testid="modal-wizard">
        <div className="modal-header">
          <h3 className="modal-title">✦ {t('modal.wizard.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>

        <div className="modal-body">
          <div className="wizard-steps">
            {[
              { n: 1, label: t('modal.wizard.s1') },
              { n: 2, label: t('modal.wizard.s2') },
              { n: 3, label: t('modal.wizard.s3') },
              { n: 4, label: t('modal.wizard.s4') },
            ].map((s) => (
              <div
                key={s.n}
                className={`wizard-step ${step === s.n ? 'active' : step > s.n ? 'done' : ''}`}
              >
                {s.label}
              </div>
            ))}
          </div>

          {step === 1 && (
            <div className="group-box" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div>
                <strong>{t('gen.seat_count_label')}</strong>{' '}
                <select
                  className="select"
                  value={seatCount}
                  onChange={(e) => {
                    const n = Number(e.target.value);
                    setSeatCount(n);
                    void patchDraft({ general: { seat_count: n } });
                  }}
                >
                  {Array.from({ length: 11 }, (_, i) => i + 2).map((n) => (
                    <option key={n} value={n}>{n}</option>
                  ))}
                </select>
              </div>
              <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
                🖥 {displays.length} · ⌨🖱 {keyboardsMice.length} · ⚙ {hardware.cpu.logical_cores} CPU threads
              </div>
              {displays.length <= 1 && (
                <div className="callout callout--warn">
                  <span>
                    1 physical display detected — you can use <strong>Split-Monitor (2x1)</strong> or Virtual Display immediately!
                  </span>
                </div>
              )}
            </div>
          )}

          {step === 2 && (
            <div className="group-box" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="row-wrap" style={{ justifyContent: 'space-between' }}>
                <strong>{t('modal.wizard.s2')}</strong>
                <button
                  type="button"
                  className="btn btn--sm"
                  onClick={() => void api.identifyMonitors(4).then(() => addToast('info', t('toast.identify_sent'))).catch(triggerError)}
                >
                  🖥 {t('wp.identify_monitors')}
                </button>
              </div>
              <table className="HydraDesk-table">
                <tbody>
                  {displays.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <strong>{d.surface_code || '1.1'}</strong> — {d.friendly_name || d.name} ({d.resolution || ''})
                      </td>
                      <td>
                        <select
                          className="select"
                          value={config.device_assignments.exclusive[d.id] || 0}
                          onChange={(e) =>
                            void assignDeviceAction({ device_id: d.id, mode: 'exclusive', seat_id: Number(e.target.value) })
                          }
                        >
                          <option value={0}>{t('modal.devassign.to_none')}</option>
                          {Array.from({ length: seatCount }, (_, i) => i + 1).map((s) => (
                            <option key={s} value={s}>
                              {t('wp.seat_prefix')} {s}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {step === 3 && (
            <div className="group-box" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="row-wrap">
                {Array.from({ length: seatCount }, (_, i) => i + 1).map((s) => (
                  <button
                    key={s}
                    type="button"
                    className={`btn btn--sm ${activeInputSeat === s ? 'btn--primary' : ''}`}
                    onClick={() => setActiveInputSeat(s)}
                  >
                    {t('wp.seat_prefix')} {s} ({(capturedBySeat[s] || []).length})
                  </button>
                ))}
              </div>
              <div className="live-activity-banner">
                <span className="live-activity-dot" />
                <span>{t('modal.wizard.live_prompt', { seat: activeInputSeat })}</span>
              </div>
              <table className="HydraDesk-table">
                <tbody>
                  {keyboardsMice.map((d) => (
                    <tr key={d.id}>
                      <td>{d.device_class === 'keyboard' ? '⌨' : '🖱'} {d.friendly_name || d.name}</td>
                      <td>
                        <select
                          className="select"
                          value={config.device_assignments.exclusive[d.id] || 0}
                          onChange={(e) =>
                            void assignDeviceAction({ device_id: d.id, mode: 'exclusive', seat_id: Number(e.target.value) })
                          }
                        >
                          <option value={0}>{t('modal.devassign.to_none')}</option>
                          {Array.from({ length: seatCount }, (_, i) => i + 1).map((s) => (
                            <option key={s} value={s}>
                              {t('wp.seat_prefix')} {s}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {step === 4 && (
            <div className="group-box" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <label style={{ fontSize: 12.5, fontWeight: 600 }}>{t('gen.startup_label')}</label>
              <select
                className="select"
                value={startupMode}
                onChange={(e) => setStartupMode(e.target.value as StartupMode)}
              >
                <option value="manual">{t('gen.startup_manual')}</option>
                <option value="system_boot">{t('gen.startup_boot')}</option>
                <option value="first_seat_login">{t('gen.startup_first_login')}</option>
              </select>
            </div>
          )}
        </div>

        <div className="modal-footer" style={{ justifyContent: 'space-between' }}>
          <button
            type="button"
            className="btn"
            disabled={step === 1}
            onClick={() => setStep((s) => Math.max(1, s - 1) as 1 | 2 | 3 | 4)}
          >
            {t('modal.wizard.prev')}
          </button>
          <div className="row-wrap">
            {step < 4 ? (
              <button
                type="button"
                className="btn btn--primary"
                onClick={() => setStep((s) => Math.min(4, s + 1) as 1 | 2 | 3 | 4)}
                data-testid="wizard-next-btn"
              >
                {t('modal.wizard.next')}
              </button>
            ) : (
              <button type="button" className="btn btn--success" onClick={() => void handleFinish()} data-testid="wizard-finish-btn">
                ✓ {t('modal.wizard.finish')}
              </button>
            )}
            <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ==================== 2. Config Diff Viewer (v2.60.5 Parity) ==================== */
export const ConfigDiffDialog: React.FC<{ initialProfile?: string }> = ({ initialProfile }) => {
  const { dirty, applyChanges, closeModal, triggerError, t } = useApp();
  const [profile, setProfile] = useState(initialProfile || '');
  const [profiles, setProfiles] = useState<HardwareProfileMeta[]>([]);
  const [diffs, setDiffs] = useState<ConfigDiffItem[]>([]);

  useEffect(() => {
    void api.listProfiles().then((r) => setProfiles(r.data.profiles || [])).catch(() => {});
  }, []);

  useEffect(() => {
    void api
      .getConfigDiff(profile || undefined)
      .then((r) => setDiffs(Array.isArray(r.data.diffs) ? r.data.diffs : []))
      .catch(triggerError);
  }, [profile, triggerError]);

  const fmt = (v: unknown) => {
    if (v === undefined || v === null) return '—';
    if (typeof v === 'object') return JSON.stringify(v);
    return String(v);
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--wide" onClick={(e) => e.stopPropagation()} data-testid="modal-diff">
        <div className="modal-header">
          <h3 className="modal-title">⚖ {t('modal.diff.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div className="row-wrap">
            <label style={{ fontSize: 12.5, fontWeight: 600 }}>{t('modal.diff.against')}</label>
            <select className="select" value={profile} onChange={(e) => setProfile(e.target.value)}>
              <option value="">{t('modal.diff.committed')}</option>
              {profiles.map((p) => (
                <option key={p.name} value={p.name}>{p.name}</option>
              ))}
            </select>
          </div>

          <table className="HydraDesk-table">
            <thead>
              <tr>
                <th>{t('modal.diff.col_param')}</th>
                <th>{t('modal.diff.col_saved')}</th>
                <th>{t('modal.diff.col_curr')}</th>
                <th>{t('modal.diff.col_status')}</th>
              </tr>
            </thead>
            <tbody>
              {diffs.length === 0 ? (
                <tr>
                  <td colSpan={4} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 16 }}>
                    {t('modal.diff.no_changes')}
                  </td>
                </tr>
              ) : (
                diffs.map((d, i) => (
                  <tr key={`${d.path}-${i}`}>
                    <td><code>{d.label || d.path}</code></td>
                    <td style={{ fontSize: 11.5 }}>{fmt(d.saved_value ?? d.committed)}</td>
                    <td style={{ fontSize: 11.5, fontWeight: 600 }}>{fmt(d.current_value ?? d.current)}</td>
                    <td>
                      <span className="meta-chip">{d.status}</span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <div className="modal-footer">
          {dirty && (
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => void applyChanges().then(() => closeModal())}
            >
              {t('modal.diff.apply_all')}
            </button>
          )}
          <button type="button" className="btn" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 3. Help, What's This, & Confirmation Dialogs ==================== */
export const HelpDialog: React.FC<{ topic?: string }> = ({ topic }) => {
  const { language, closeModal, t } = useApp();
  const isRu = language === 'ru';

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-help">
        <div className="modal-header">
          <h3 className="modal-title">❓ {t('modal.help.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body" style={{ fontSize: 13, lineHeight: 1.6 }}>
          <div>
            <strong>{isRu ? 'Текущий раздел:' : 'Active section:'}</strong> <code>{topic || 'workplaces'}</code>
          </div>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            <li>
              <strong>Ctrl+1 .. Ctrl+5</strong> — {isRu ? 'Быстрое переключение вкладок' : 'Quick switch across all 5 tabs'}
            </li>
            <li>
              <strong>F1 / Shift+F1</strong> — {isRu ? 'Контекстная справка / режим «Что это такое?»' : "Contextual Help / What's This? cursor inspector"}
            </li>
            <li>
              <strong>Ctrl+F12</strong> — {isRu ? 'Переключение клавиатуры и мыши между местами' : 'Switch keyboard & mouse control between workplaces'}
            </li>
            <li>
              <strong>Ctrl+Alt+F12</strong> — {isRu ? 'Аварийный возврат всего ввода на Место 1' : 'Emergency recovery returning all inputs to Workplace 1'}
            </li>
            <li>
              <strong>Drag & Drop</strong> — {isRu ? 'Перетаскивайте дисплеи, клавиатуры, мыши, аудио и USB-хабы между «Система», «Общие устройства» и «Место 1..12»' : 'Drag displays, keyboards, mice, audio endpoints, and USB hubs across System, Common Devices, and Workplaces 1..12'}
            </li>
          </ul>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};

export const WhatsThisDialog: React.FC<{ title: string; text: string }> = ({ title, text }) => {
  const { closeModal, t } = useApp();
  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-whatsthis">
        <div className="modal-header">
          <h3 className="modal-title">❓ {title}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <p style={{ margin: 0, lineHeight: 1.55 }}>{text}</p>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={closeModal}>{t('btn.ok')}</button>
        </div>
      </div>
    </div>
  );
};

export const ConfirmStartDialog: React.FC<{ onConfirm: () => void }> = ({ onConfirm }) => {
  const { config, patchDraft, closeModal, t } = useApp();
  const [dontAsk, setDontAsk] = useState(false);

  const handleGo = () => {
    if (dontAsk) {
      void patchDraft({ general: { ask_start_dialog: false } });
    }
    closeModal();
    onConfirm();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-confirm-start">
        <div className="modal-header">
          <h3 className="modal-title">▶ {t('modal.confirm_start.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div>
            {t('gen.seat_count_label')} <strong>{config.general.seat_count}</strong>
          </div>
          <label className="checkbox-row">
            <input type="checkbox" checked={dontAsk} onChange={(e) => setDontAsk(e.target.checked)} />
            <span>{t('modal.confirm_start.dont_ask')}</span>
          </label>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--success" onClick={handleGo}>{t('btn.start_workplaces')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

export const ConfirmRebootDialog: React.FC = () => {
  const { closeModal, addToast, triggerError, t } = useApp();

  const handleReboot = () => {
    void api
      .rebootSystem(true, false)
      .then((res) => {
        addToast('warn', String(res.data.message || t('btn.reboot')));
        closeModal();
      })
      .catch(triggerError);
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-confirm-reboot">
        <div className="modal-header">
          <h3 className="modal-title">⟳ {t('modal.confirm_reboot.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <p style={{ margin: 0 }}>{t('modal.confirm_reboot.text')}</p>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--danger" onClick={handleReboot}>{t('btn.reboot')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

export const ConfirmExitDialog: React.FC = () => {
  const { applyChanges, cancelChanges, closeModal, addToast, t } = useApp();

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-confirm-exit">
        <div className="modal-header">
          <h3 className="modal-title">{t('modal.confirm_exit.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <p style={{ margin: 0 }}>{t('modal.confirm_exit.text')}</p>
        </div>
        <div className="modal-footer">
          <button
            type="button"
            className="btn btn--primary"
            onClick={() =>
              void applyChanges().then(() => {
                closeModal();
                addToast('info', t('toast.minimized_tray'));
              })
            }
          >
            {t('modal.confirm_exit.save_exit')}
          </button>
          <button
            type="button"
            className="btn"
            onClick={() =>
              void cancelChanges().then(() => {
                closeModal();
                addToast('info', t('toast.minimized_tray'));
              })
            }
          >
            {t('modal.confirm_exit.discard_exit')}
          </button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};
