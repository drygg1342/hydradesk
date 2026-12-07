import React from 'react';
import { HydraWordmark } from '../components/HydraLogo';
import { IconKey, IconShield, IconSos } from '../components/Icons';
import { useApp } from '../state/AppContext';

export const AboutTab: React.FC = () => {
  const { config, status, drivers, license, hardware, language, patchDraft, openModal, addToast, t } = useApp();

  const seatCount = Math.max(2, Math.min(12, config.general.seat_count || 2));
  const installId = status.installation_id || license.installation_id || '00000000-0000-0000-0000-000000000000';
  const hwid = status.hwid || license.hwid || hardware.hwid || '—';

  const formatFlag = (v: unknown) => {
    if (v === true || v === 'enabled' || v === 'on') return 'ON';
    if (v === false || v === 'disabled' || v === 'off') return 'OFF';
    return v ? String(v) : '—';
  };

  const driverStateBadge = (state: string) => {
    if (state === 'loaded') {
      return <span style={{ color: 'var(--status-green)', fontWeight: 700 }}>● {t('about.drv_loaded')}</span>;
    }
    if (state === 'installed') {
      return <span style={{ color: 'var(--status-amber)', fontWeight: 700 }}>● {t('about.drv_installed')}</span>;
    }
    return <span style={{ color: 'var(--text-secondary)' }}>○ {t('about.drv_not_installed')}</span>;
  };

  return (
    <div className="tab-page" data-testid="tab-panel-about">
      <div className="grid-2" style={{ alignItems: 'start' }}>
        {/* Left Column: Authentic HydraDesk Wordmark + Version/HWID + Live Kernel Driver & Preflight Card */}
        <div className="group-box" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', padding: '8px 0 4px' }}>
            <HydraWordmark width={240} />
          </div>

          <div style={{ fontSize: 13, lineHeight: 1.65, padding: '0 8px' }}>
            <div>
              <strong>{t('about.edition', { license: license.label || status.license_label })}</strong>
            </div>
            <div>{t('about.version', { version: status.version || '1.0.0' })}</div>
            <div>{t('about.build', { build: status.build || '1.0.0-x64' })}</div>
            <div>
              {t('btn.install_id')}:{' '}
              <code
                className="selectable"
                style={{ cursor: 'pointer', fontSize: 12 }}
                onClick={() => {
                  void navigator.clipboard?.writeText(installId);
                  addToast('info', `${t('btn.copied')}: ${installId}`);
                }}
              >
                {installId}
              </code>
            </div>
            <div>
              {t('about.hwid')} <code className="selectable" style={{ fontSize: 12 }}>{hwid}</code>
            </div>
            <div style={{ color: 'var(--text-secondary)', fontSize: 12, marginTop: 4 }}>{t('about.copyright')}</div>
          </div>

          {/* Live Kernel Driver Status & Security Preflight Card */}
          <div
            style={{
              border: '1px solid var(--border-default)',
              borderRadius: 'var(--radius-sm)',
              background: 'var(--bg-surface)',
              padding: 10,
            }}
            data-testid="about-drivers-preflight"
          >
            <div style={{ fontWeight: 600, marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
              <IconShield size={15} />
              <span>{t('about.drivers_title')}</span>
            </div>

            <table className="HydraDesk-table" style={{ marginBottom: 10 }}>
              <tbody>
                {drivers.drivers.map((drv) => (
                  <tr key={drv.name}>
                    <td>
                      <code>{drv.binary || drv.name}</code>
                    </td>
                    <td>{driverStateBadge(drv.state)}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="row-wrap" style={{ gap: 6, marginBottom: 8 }}>
              <span className="meta-chip">
                {t('about.preflight_admin')}: <strong>{formatFlag(drivers.preflight.is_admin ?? status.is_admin)}</strong>
              </span>
              <span className="meta-chip">
                {t('about.preflight_secureboot')}: <strong>{formatFlag(drivers.preflight.secure_boot)}</strong>
              </span>
              <span className="meta-chip">
                {t('about.preflight_testsign')}: <strong>{formatFlag(drivers.preflight.test_signing)}</strong>
              </span>
              <span className="meta-chip">
                {t('about.preflight_hvci')}: <strong>{formatFlag(drivers.preflight.hvci)}</strong>
              </span>
              <span className="meta-chip">
                {t('about.preflight_wdk')}: <strong>{formatFlag(drivers.preflight.wdk_installed)}</strong>
              </span>
            </div>

            <div style={{ fontSize: 12 }}>
              <strong>{t('about.conflicts_title')}: </strong>
              {(drivers.preflight.conflicting_software || []).length === 0 ? (
                <span style={{ color: 'var(--status-green)' }}>{t('about.conflicts_none')}</span>
              ) : (
                <ul style={{ margin: '4px 0 0 18px', padding: 0 }}>
                  {(drivers.preflight.conflicting_software || []).map((c) => (
                    <li key={c.name} style={{ color: 'var(--status-amber)' }}>
                      <strong>{c.name}</strong> — {language === 'ru' ? c.reason_ru || c.reason : c.reason_en || c.reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>

        {/* Right Column: Authentic HydraDesk Status & License Table + Blue Links */}
        <div
          className="group-box"
          style={{
            background: 'var(--bg-surface)',
            display: 'flex',
            flexDirection: 'column',
            gap: 18,
            padding: '22px 24px',
          }}
        >
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <tbody>
              <tr>
                <td style={{ textAlign: 'right', padding: '5px 12px', color: 'var(--text-secondary)', width: '52%' }}>
                  {t('about.state_label')}
                </td>
                <td style={{ fontWeight: 600 }}>
                  {status.hydra_enabled ? t('status.enabled') : t('status.disabled')}
                </td>
              </tr>
              <tr>
                <td style={{ textAlign: 'right', padding: '5px 12px', color: 'var(--text-secondary)' }}>
                  {t('about.running_on_label')}
                </td>
                <td>{status.current_workplace || 1}</td>
              </tr>
              <tr>
                <td style={{ textAlign: 'right', padding: '5px 12px', color: 'var(--text-secondary)' }}>
                  {t('about.mode_label')}
                </td>
                <td>{status.runtime_mode === 'kernel' ? t('status.mode_kernel') : t('status.mode_usermode')}</td>
              </tr>
              <tr>
                <td colSpan={2} style={{ height: 10 }} />
              </tr>
              <tr>
                <td style={{ textAlign: 'right', padding: '5px 12px', color: 'var(--text-secondary)' }}>
                  {t('about.client_name')}
                </td>
                <td>{license.client_name}</td>
              </tr>
              <tr>
                <td style={{ textAlign: 'right', padding: '5px 12px', color: 'var(--text-secondary)' }}>
                  {t('about.client_email')}
                </td>
                <td>{license.client_email}</td>
              </tr>
              <tr>
                <td style={{ textAlign: 'right', padding: '5px 12px', color: 'var(--text-secondary)' }}>
                  {t('about.total_seats')}
                </td>
                <td>
                  {license.max_seats} ({seatCount})
                </td>
              </tr>
              <tr>
                <td style={{ textAlign: 'right', padding: '5px 12px', color: 'var(--text-secondary)' }}>
                  {t('about.perm_seats')}
                </td>
                <td>{license.permanent_seats}</td>
              </tr>
              <tr>
                <td style={{ textAlign: 'right', padding: '5px 12px', color: 'var(--text-secondary)' }}>
                  {t('gen.seat_count_label')}
                </td>
                <td>
                  <select
                    className="select"
                    value={seatCount}
                    onChange={(e) =>
                      void patchDraft({ general: { seat_count: Number(e.target.value) } }, (prev) => ({
                        ...prev,
                        general: { ...prev.general, seat_count: Number(e.target.value) },
                      }))
                    }
                  >
                    {Array.from({ length: 11 }, (_, i) => i + 2).map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </td>
              </tr>
            </tbody>
          </table>

          {/* Official HydraDesk centered links */}
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10, paddingTop: 6 }}>
            <button type="button" className="link-btn" onClick={() => openModal({ type: 'license_history' })}>
              {t('about.link_act_status')}
            </button>
            <button type="button" className="link-btn" onClick={() => openModal({ type: 'check_updates' })} data-testid="btn-check-updates">
              {t('about.link_updates')}
            </button>
            <a href="https://github.com/drygg1342/hydradeskru" target="_blank" rel="noreferrer" className="link-btn">
              {t('about.link_website')}
            </a>
            <button type="button" className="link-btn" onClick={() => openModal({ type: 'help', topic: 'about' })}>
              {t('about.link_manual')}
            </button>
          </div>

          <div className="row-wrap" style={{ justifyContent: 'center', paddingTop: 6 }}>
            <button type="button" className="btn btn--primary" onClick={() => openModal({ type: 'activation' })}>
              <IconKey size={15} />
              <span>{t('about.btn_licensing')}</span>
            </button>
            <button type="button" className="btn" onClick={() => openModal({ type: 'support' })}>
              <IconSos size={15} />
              <span>{t('about.btn_tech_report')}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
