import React, { useState } from 'react';
import { api } from '../api/client';
import type { ColorScheme, InterfaceStyle, LanguageCode, StartupMode } from '../api/types';
import {
  IconFolder,
  IconGear,
  IconGlobe,
  IconKey,
  IconLock,
  IconPlay,
  IconRefresh,
  IconShield,
  IconStop,
  IconWorkplaces,
} from '../components/Icons';
import { useApp } from '../state/AppContext';

export const GeneralTab: React.FC = () => {
  const {
    config,
    status,
    hardware,
    language,
    setLanguage,
    interfaceStyle,
    setInterfaceStyle,
    colorScheme,
    setColorScheme,
    patchDraft,
    toggleHydraEnabled,
    startAllWorkplaces,
    stopAllWorkplaces,
    openModal,
    addToast,
    triggerError,
    refreshAll,
    t,
  } = useApp();

  const [backupImportPath, setBackupImportPath] = useState('');
  const [showImportRow, setShowImportRow] = useState(false);

  const seatCount = Math.max(2, Math.min(12, config.general.seat_count || 2));

  const runTool = (tool: string) => {
    void api
      .openSystemTool(tool)
      .then(() => addToast('info', `${tool}`))
      .catch(triggerError);
  };

  const updateGeneral = (partial: Partial<typeof config.general>) => {
    void patchDraft({ general: partial }, (prev) => ({
      ...prev,
      general: { ...prev.general, ...partial },
    }));
  };

  const handleStartStopWorkplaces = () => {
    if (status.workplaces_running) {
      void stopAllWorkplaces();
    } else if (config.general.ask_start_dialog) {
      openModal({
        type: 'confirm_start',
        onConfirm: () => void startAllWorkplaces(),
      });
    } else {
      void startAllWorkplaces();
    }
  };

  const handleExportBackup = () => {
    void api
      .exportBackup()
      .then((res) => {
        addToast('success', `${t('gen.btn_backup_export')}: ${res.data.path || res.data.filename || 'OK'}`);
      })
      .catch(triggerError);
  };

  const handleImportBackup = () => {
    if (!backupImportPath.trim()) return;
    void api
      .importBackup(backupImportPath.trim())
      .then(() => {
        addToast('success', t('gen.btn_backup_import'));
        setShowImportRow(false);
        setBackupImportPath('');
        void refreshAll();
      })
      .catch(triggerError);
  };

  const handleRestorePoint = () => {
    void api
      .createRestorePoint()
      .then((res) => {
        const msg = String(res.data.message || t('gen.btn_restore_point'));
        addToast(res.data.created === false ? 'warn' : 'success', msg);
      })
      .catch(triggerError);
  };

  return (
    <div className="tab-page" data-testid="tab-panel-general">
      {/* Group 1: Настройки Windows (Exact match to controlform_tabcontrol_tabcommon_v3.png) */}
      <section className="group-box" data-testid="group-windows-settings">
        <h3 className="group-box-title">{t('gen.group_windows')}</h3>
        <p className="group-box-subtitle">{t('gen.group_windows_sub')}</p>

        <div className="row-wrap" style={{ marginBottom: 12 }}>
          <button type="button" className="btn" onClick={() => openModal({ type: 'proxy' })} data-testid="btn-proxy-settings">
            <IconGlobe size={15} />
            <span>{t('gen.proxy')}</span>
          </button>
          <button type="button" className="btn" onClick={() => runTool('devmgmt.msc')} data-testid="btn-devmgr">
            <IconGear size={15} />
            <span>{t('gen.devmgr')}</span>
          </button>
          <button type="button" className="btn" onClick={() => runTool('ncpa.cpl')} data-testid="btn-netconn">
            <IconGlobe size={15} />
            <span>{t('gen.netconn')}</span>
          </button>
          <button type="button" className="btn" onClick={() => runTool('screensaver')} data-testid="btn-screensaver">
            <IconWorkplaces size={15} />
            <span>{t('gen.screensaver')}</span>
          </button>
          <button type="button" className="btn" onClick={() => runTool('ms-settings:lockscreen')} data-testid="btn-background">
            <span>🖼</span>
            <span>{t('gen.background')}</span>
          </button>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(config.general.hydra_screensaver)}
              onChange={(e) => updateGeneral({ hydra_screensaver: e.target.checked })}
              data-testid="chk-HydraDesk-screensaver"
            />
            <span>{t('gen.chk_screensaver')}</span>
          </label>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(config.general.hydra_logon_background)}
              onChange={(e) => updateGeneral({ hydra_logon_background: e.target.checked })}
              data-testid="chk-HydraDesk-wallpaper"
            />
            <span className="reboot-mini-badge" title={t('btn.reboot')}>
              ⟳
            </span>
            <span>{t('gen.chk_wallpaper')}</span>
          </label>
        </div>
      </section>

      {/* Group 2: Настройки HydraDesk */}
      <section className="group-box" data-testid="group-HydraDesk-settings">
        <h3 className="group-box-title">{t('gen.group_hydra')}</h3>
        <p className="group-box-subtitle">{t('gen.group_hydra_sub')}</p>

        <div className="grid-4" style={{ marginBottom: 12 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <label style={{ fontSize: 12, fontWeight: 600 }}>{t('gen.startup_label')}</label>
            <select
              className="select"
              value={config.general.startup_mode}
              onChange={(e) => updateGeneral({ startup_mode: e.target.value as StartupMode })}
              data-testid="select-startup-mode"
            >
              <option value="manual">{t('gen.startup_manual')}</option>
              <option value="system_boot">{t('gen.startup_boot')}</option>
              <option value="first_seat_login">{t('gen.startup_first_login')}</option>
            </select>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <label style={{ fontSize: 12, fontWeight: 600 }}>{t('gen.lang_label')}</label>
            <select
              className="select"
              value={language}
              onChange={(e) => setLanguage(e.target.value as LanguageCode)}
              data-testid="select-language"
            >
              <option value="ru">Русский (Russian)</option>
              <option value="en">English (US)</option>
            </select>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <label style={{ fontSize: 12, fontWeight: 600 }}>{t('gen.style_label')}</label>
            <select
              className="select"
              value={interfaceStyle}
              onChange={(e) => setInterfaceStyle(e.target.value as InterfaceStyle)}
              data-testid="select-interface-style"
            >
              <option value="classic">{t('gen.style_classic')}</option>
              <option value="modern">{t('gen.style_modern')}</option>
              <option value="compact">{t('gen.style_compact')}</option>
            </select>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <label style={{ fontSize: 12, fontWeight: 600 }}>{t('gen.color_label')}</label>
            <select
              className="select"
              value={colorScheme}
              onChange={(e) => setColorScheme(e.target.value as ColorScheme)}
              data-testid="select-color-scheme"
            >
              <option value="system">{t('gen.color_system')}</option>
              <option value="hydra_ocean">{t('gen.color_light')}</option>
              <option value="dark_slate">{t('gen.color_dark')}</option>
              <option value="high_contrast">{t('gen.color_hc')}</option>
            </select>
          </div>
        </div>

        {/* Two prominent HydraDesk action buttons */}
        <div className="grid-2" style={{ marginBottom: 12 }}>
          <button
            type="button"
            className={`btn ${status.workplaces_running ? 'btn--warning' : 'btn--success'}`}
            disabled={!status.hydra_enabled}
            onClick={handleStartStopWorkplaces}
            data-testid="btn-start-stop-workplaces"
          >
            {status.workplaces_running ? <IconStop size={16} /> : <IconPlay size={16} />}
            <span>{status.workplaces_running ? t('btn.stop_workplaces') : t('btn.start_workplaces')}</span>
          </button>

          <button
            type="button"
            className={`btn ${status.hydra_enabled ? '' : 'btn--primary'}`}
            onClick={() => void toggleHydraEnabled(!status.hydra_enabled)}
            data-testid="btn-enable-disable-HydraDesk"
          >
            <IconRefresh size={16} />
            <span>{status.hydra_enabled ? t('btn.disable_hydra') : t('btn.enable_hydra')}</span>
          </button>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 7, marginBottom: 12 }}>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(config.general.admin_only_settings)}
              onChange={(e) => updateGeneral({ admin_only_settings: e.target.checked })}
              data-testid="chk-admin-only"
            />
            <span className="reboot-mini-badge" title={t('status.admin')}>
              !
            </span>
            <span>{t('gen.chk_admin_only')}</span>
          </label>

          <div className="row-wrap" style={{ justifyContent: 'space-between' }}>
            <div className="row-wrap" style={{ gap: 16 }}>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={Boolean(config.general.hide_tray_icon)}
                  onChange={(e) => updateGeneral({ hide_tray_icon: e.target.checked })}
                  data-testid="chk-hide-tray"
                />
                <span>{t('gen.chk_hide_tray')}</span>
              </label>

              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={Boolean(config.general.ask_start_dialog)}
                  onChange={(e) => updateGeneral({ ask_start_dialog: e.target.checked })}
                  data-testid="chk-ask-start"
                />
                <span>{t('gen.chk_ask_start')}</span>
              </label>
            </div>
          </div>
        </div>

        {/* Hardware Profiles, Backup & System Restore Quick Bar */}
        <div
          style={{
            borderTop: '1px solid var(--border-subtle)',
            paddingTop: 10,
            display: 'flex',
            flexDirection: 'column',
            gap: 8,
          }}
        >
          <div className="row-wrap" style={{ justifyContent: 'space-between' }}>
            <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-secondary)' }}>
              {t('gen.profiles_bar')}
            </span>
            <div className="row-wrap">
              <button
                type="button"
                className="btn btn--sm"
                onClick={() => openModal({ type: 'profiles' })}
                data-testid="btn-general-profiles"
              >
                <IconFolder size={13} />
                <span>{t('gen.btn_profiles')}</span>
              </button>
              <button
                type="button"
                className="btn btn--sm"
                onClick={handleExportBackup}
                data-testid="btn-backup-export"
              >
                <span>💾</span>
                <span>{t('gen.btn_backup_export')}</span>
              </button>
              <button
                type="button"
                className="btn btn--sm"
                onClick={() => setShowImportRow((v) => !v)}
                data-testid="btn-backup-import"
              >
                <span>↺</span>
                <span>{t('gen.btn_backup_import')}</span>
              </button>
              <button
                type="button"
                className="btn btn--sm"
                onClick={handleRestorePoint}
                data-testid="btn-restore-point"
              >
                <IconShield size={13} />
                <span>{t('gen.btn_restore_point')}</span>
              </button>
            </div>
          </div>

          {showImportRow && (
            <div className="row-wrap">
              <input
                className="input"
                style={{ flex: 1 }}
                placeholder="C:\Users\...\HydraDesk-backup.hdbak"
                value={backupImportPath}
                onChange={(e) => setBackupImportPath(e.target.value)}
              />
              <button type="button" className="btn btn--sm btn--primary" onClick={handleImportBackup}>
                {t('btn.ok')}
              </button>
            </div>
          )}
        </div>
      </section>

      {/* Classic Quick Workplace Status & Auto-Logon Table */}
      <section className="group-box" data-testid="group-workplace-quick-table">
        <h3 className="group-box-title">{t('gen.quick_table_title')}</h3>
        <table className="HydraDesk-table" style={{ marginTop: 8 }}>
          <thead>
            <tr>
              <th>{t('gen.col_seat')}</th>
              <th>{t('gen.col_status')}</th>
              <th>{t('gen.col_account')}</th>
              <th>{t('gen.col_launch')}</th>
              <th>{t('gen.col_action')}</th>
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: seatCount }, (_, idx) => idx + 1).map((seatId) => {
              const wp = config.workplaces.find((w) => w.id === seatId);
              const live = status.workplace_states[seatId];
              const hasMon =
                hardware.devices.some(
                  (d) => d.device_class === 'display' && config.device_assignments.exclusive[d.id] === seatId
                ) || Boolean(live?.has_monitor);
              const isRunning = live?.state === 'running' || (status.workplaces_running && hasMon && wp?.enabled);
              const accountText =
                (wp?.autologon.mode === 'autologon' || wp?.autologon.mode === 'auto') && wp.autologon.username
                  ? `${wp.autologon.account_type === 'domain' && wp.autologon.domain ? `${wp.autologon.domain}\\` : ''}${wp.autologon.username}`
                  : t('modal.login.show_dialog');

              return (
                <tr key={seatId}>
                  <td>
                    <span className="row-wrap" style={{ gap: 6 }}>
                      <span
                        className={`status-dot ${
                          !wp?.enabled
                            ? 'status-dot--gray'
                            : isRunning
                              ? 'status-dot--green'
                              : hasMon
                                ? 'status-dot--amber'
                                : 'status-dot--red'
                        }`}
                      />
                      <strong>{wp?.name || `${t('wp.seat_prefix')} ${seatId}`}</strong>
                    </span>
                  </td>
                  <td>
                    {!wp?.enabled
                      ? t('status.wp_disabled')
                      : isRunning
                        ? t('status.wp_running')
                        : hasMon
                          ? t('status.wp_ready')
                          : t('status.wp_unconfigured')}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() => openModal({ type: 'login', workplaceId: seatId })}
                      data-testid={`quick-autologon-${seatId}`}
                    >
                      {accountText}
                    </button>
                  </td>
                  <td>
                    <select
                      className="select"
                      style={{ padding: '2px 6px', fontSize: 12 }}
                      disabled={seatId === 1}
                      value={wp?.enabled === false ? 'disabled' : 'enabled'}
                      onChange={(e) => {
                        const enabled = e.target.value === 'enabled';
                        const updated = config.workplaces.map((w) =>
                          w.id === seatId ? { ...w, enabled } : w
                        );
                        void patchDraft({ workplaces: updated }, (prev) => ({
                          ...prev,
                          workplaces: updated,
                        }));
                      }}
                    >
                      <option value="enabled">{t('gen.state_enabled')}</option>
                      <option value="disabled">{t('gen.state_disabled')}</option>
                    </select>
                  </td>
                  <td>
                    {isRunning ? (
                      <button
                        type="button"
                        className="btn btn--sm"
                        disabled={seatId === status.current_workplace}
                        onClick={() =>
                          void api
                            .reloginWorkplace(seatId)
                            .then(() => addToast('info', `${t('wpmenu.relogin')} #${seatId}`))
                            .catch(triggerError)
                        }
                      >
                        {t('wpmenu.relogin')}
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn btn--sm"
                        disabled={!status.hydra_enabled || !wp?.enabled}
                        onClick={() =>
                          void api
                            .startWorkplace(seatId)
                            .then(() => addToast('success', `${t('wp.seat_prefix')} ${seatId}: ${t('status.wp_running')}`))
                            .catch(triggerError)
                        }
                      >
                        {t('wpmenu.start')}
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      {/* Group 3: Настройки Активации HydraDesk */}
      <section className="group-box" data-testid="group-activation-settings">
        <h3 className="group-box-title">{t('gen.group_activation')}</h3>
        <div className="row-wrap" style={{ marginTop: 8, justifyContent: 'space-between' }}>
          <div className="row-wrap" style={{ flex: 1 }}>
            <button
              type="button"
              className="btn"
              onClick={() => openModal({ type: 'activation' })}
              data-testid="btn-registration"
            >
              <IconLock size={15} />
              <span>{t('gen.btn_register')}</span>
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => openModal({ type: 'license_history' })}
              data-testid="btn-activation-history"
            >
              <IconKey size={15} />
              <span>{t('gen.btn_history')}</span>
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => openModal({ type: 'master_license' })}
              data-testid="btn-master-license"
            >
              <span>🔑</span>
              <span>{t('gen.btn_master')}</span>
            </button>
          </div>

          <div className="row-wrap">
            <label style={{ fontSize: 12, fontWeight: 600 }}>{t('gen.seat_count_label')}</label>
            <select
              className="select"
              value={seatCount}
              onChange={(e) => updateGeneral({ seat_count: Number(e.target.value) })}
              data-testid="select-seat-count"
            >
              {Array.from({ length: 11 }, (_, idx) => idx + 2).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>
        </div>
      </section>
    </div>
  );
};
