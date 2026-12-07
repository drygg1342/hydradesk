import React from 'react';
import type { TabId } from '../api/types';
import { useApp } from '../state/AppContext';
import { HydraCrestEmblem } from './HydraLogo';
import {
  IconGear,
  IconGlobe,
  IconInfo,
  IconMinimize,
  IconShield,
  IconSliders,
  IconWorkplaces,
} from './Icons';

export const Header: React.FC = () => {
  const {
    activeTab,
    setActiveTab,
    status,
    license,
    config,
    language,
    setLanguage,
    colorScheme,
    setColorScheme,
    wsConnected,
    addToast,
    t,
  } = useApp();

  const runningSeats = Object.values(status.workplace_states || {}).filter((s) => s.state === 'running').length;
  const seatCount = config.general.seat_count || status.seat_count || 2;

  const isDark =
    colorScheme === 'dark_slate' ||
    colorScheme === 'high_contrast' ||
    (colorScheme === 'system' &&
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-color-scheme: dark)').matches);

  const tabs: Array<{ id: TabId; label: string; icon: React.ReactNode; shortcut: string }> = [
    { id: 'workplaces', label: t('tab.workplaces'), icon: <IconWorkplaces size={16} />, shortcut: 'Ctrl+1' },
    { id: 'general', label: t('tab.general'), icon: <IconGear size={16} />, shortcut: 'Ctrl+2' },
    { id: 'extended', label: t('tab.extended'), icon: <IconSliders size={16} />, shortcut: 'Ctrl+3' },
    { id: 'network', label: t('tab.network'), icon: <IconGlobe size={16} />, shortcut: 'Ctrl+4' },
    { id: 'about', label: t('tab.about'), icon: <IconInfo size={16} />, shortcut: 'Ctrl+5' },
  ];

  const handleMinimize = () => {
    addToast('info', t('toast.minimized_tray'));
  };

  const stateClass = !status.hydra_enabled
    ? 'status-pill--red'
    : status.workplaces_running
      ? 'status-pill--green'
      : 'status-pill--amber';

  const stateDot = !status.hydra_enabled
    ? 'status-dot--red'
    : status.workplaces_running
      ? 'status-dot--green'
      : 'status-dot--amber';

  const stateText = !status.hydra_enabled
    ? t('status.disabled')
    : status.workplaces_running
      ? t('status.enabled_running', { running: Math.max(runningSeats, 1), total: seatCount })
      : t('status.enabled_stopped');

  return (
    <>
      <header className="top-header" data-testid="app-header">
        <div className="top-header-left">
          <HydraCrestEmblem size={22} />
          <div className="top-header-title-wrap">
            <strong style={{ fontSize: '14px', letterSpacing: '-0.2px' }}>
              {t('app.brand_title')}
            </strong>
            <span className="top-header-version" data-testid="version-license-badge">
              v{status.version || '1.0.0'} · {status.license_label || license.label || 'Pro-12'}
            </span>
          </div>

          <div className="top-header-pills">
            <span className={`status-pill ${stateClass}`} data-testid="HydraDesk-status-pill">
              <span className={`status-dot ${stateDot}`} />
              {stateText}
            </span>

            <span
              className={`status-pill ${status.runtime_mode === 'kernel' ? 'status-pill--kernel' : ''}`}
              data-testid="runtime-mode-pill"
            >
              {status.runtime_mode === 'kernel' ? t('status.mode_kernel') : t('status.mode_usermode')}
            </span>

            <span className="status-pill" data-testid="current-seat-pill">
              {t('status.current_seat', { seat: status.current_workplace || 1 })}
            </span>

            <span className="status-pill" title={status.is_admin ? t('status.admin') : t('status.standard_user')}>
              <IconShield size={13} />
              {status.is_admin ? t('status.admin') : t('status.standard_user')}
            </span>

            <span
              className="status-pill"
              style={{ opacity: 0.85 }}
              title={wsConnected ? t('status.ws_online') : t('status.ws_offline')}
            >
              <span className={`status-dot ${wsConnected ? 'status-dot--green' : 'status-dot--amber'}`} />
              WS
            </span>
          </div>
        </div>

        <div className="top-header-right">
          <div className="quick-toggle" role="group" aria-label="Language" data-testid="quick-lang-toggle">
            <button
              type="button"
              className={language === 'ru' ? 'active' : ''}
              onClick={() => setLanguage('ru')}
              data-testid="lang-btn-ru"
            >
              RU
            </button>
            <button
              type="button"
              className={language === 'en' ? 'active' : ''}
              onClick={() => setLanguage('en')}
              data-testid="lang-btn-en"
            >
              EN
            </button>
          </div>

          <div className="quick-toggle" role="group" aria-label="Theme" data-testid="quick-theme-toggle">
            <button
              type="button"
              className={!isDark ? 'active' : ''}
              onClick={() => setColorScheme('hydra_ocean')}
              title={t('gen.color_light')}
              data-testid="theme-btn-light"
            >
              ☀
            </button>
            <button
              type="button"
              className={isDark ? 'active' : ''}
              onClick={() => setColorScheme('dark_slate')}
              title={t('gen.color_dark')}
              data-testid="theme-btn-dark"
            >
              🌙
            </button>
          </div>

          <button
            type="button"
            className="btn btn--sm"
            onClick={handleMinimize}
            title={t('btn.minimize_taskbar')}
            data-testid="btn-minimize-taskbar"
          >
            <IconMinimize size={13} />
            <span>{t('btn.minimize_taskbar')}</span>
          </button>
        </div>
      </header>

      <nav className="tab-bar" role="tablist" aria-label="Primary tabs" data-testid="primary-tab-bar">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.id}
            className={`tab-btn ${activeTab === tab.id ? 'active' : ''}`}
            onClick={() => setActiveTab(tab.id)}
            data-testid={`tab-${tab.id}`}
          >
            {tab.icon}
            <span>{tab.label}</span>
            <span className="tab-shortcut">{tab.shortcut}</span>
          </button>
        ))}
      </nav>
    </>
  );
};
