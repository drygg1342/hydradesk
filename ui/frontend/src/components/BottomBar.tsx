import React from 'react';
import { useApp } from '../state/AppContext';
import {
  IconCheckCircle,
  IconClose,
  IconDiff,
  IconExit,
  IconHelpCircle,
  IconRefresh,
  IconSos,
  IconWizard,
} from './Icons';

export const BottomBar: React.FC = () => {
  const {
    dirty,
    pendingCount,
    requiresReboot,
    status,
    license,
    activeTab,
    whatsThisMode,
    setWhatsThisMode,
    applyChanges,
    cancelChanges,
    openModal,
    addToast,
    t,
  } = useApp();

  const installId = status.installation_id || license.installation_id || '00000000-0000-0000-0000-000000000000';

  const handleCopyInstallId = async () => {
    try {
      await navigator.clipboard.writeText(installId);
      addToast('info', `${t('btn.copied')}: ${installId}`);
    } catch {
      addToast('info', `${t('btn.install_id')}: ${installId}`);
    }
  };

  const handleExit = () => {
    if (dirty) {
      openModal({ type: 'confirm_exit' });
    } else {
      addToast('info', t('toast.minimized_tray'));
    }
  };

  return (
    <footer className="bottom-bar" data-testid="bottom-bar">
      <div className="bottom-bar-group">
        {requiresReboot && (
          <button
            type="button"
            className="btn btn--danger"
            onClick={() => openModal({ type: 'confirm_reboot' })}
            data-testid="btn-reboot-system"
            data-help-key="reboot-button"
          >
            <IconRefresh size={15} />
            <span>{t('btn.reboot')}</span>
          </button>
        )}

        <button
          type="button"
          className={`btn ${dirty ? 'btn--primary' : ''}`}
          disabled={!dirty}
          onClick={() => void applyChanges()}
          data-testid="btn-apply"
          data-help-key="apply-button"
        >
          <IconCheckCircle size={15} />
          <span>{t('btn.apply')}</span>
          {dirty && <span className="badge-count">{Math.max(1, pendingCount)}</span>}
        </button>

        <button
          type="button"
          className="btn"
          disabled={!dirty}
          onClick={() => void cancelChanges()}
          data-testid="btn-cancel"
        >
          <IconClose size={15} />
          <span>{t('btn.cancel')}</span>
        </button>

        <button
          type="button"
          className="btn"
          onClick={() => openModal({ type: 'help', topic: activeTab })}
          data-testid="btn-help"
        >
          <IconHelpCircle size={15} />
          <span>{t('btn.help')}</span>
        </button>

        <button
          type="button"
          className={`btn btn--sm ${whatsThisMode ? 'btn--warning' : ''}`}
          onClick={() => {
            const next = !whatsThisMode;
            setWhatsThisMode(next);
            if (next) addToast('info', t('toast.whatsthis_on'));
          }}
          title={t('btn.whatsthis')}
          data-testid="btn-whatsthis"
        >
          <span>?</span>
        </button>

        <button
          type="button"
          className="install-id-chip"
          onClick={() => void handleCopyInstallId()}
          title={`${t('btn.install_id')}: ${installId}`}
          data-testid="install-id-chip"
        >
          <span>{t('btn.install_id')}:</span>
          <code style={{ fontSize: '11px' }}>{installId.slice(0, 18)}…</code>
        </button>
      </div>

      <div className="bottom-bar-group">
        <button
          type="button"
          className="btn"
          onClick={() => openModal({ type: 'diff' })}
          data-testid="btn-diff"
        >
          <IconDiff size={15} />
          <span>{t('btn.diff')}</span>
        </button>

        <button
          type="button"
          className="btn"
          onClick={() => openModal({ type: 'support' })}
          data-testid="btn-support"
        >
          <IconSos size={16} />
          <span>{t('btn.support')}</span>
        </button>

        <button
          type="button"
          className="btn"
          onClick={() => openModal({ type: 'wizard' })}
          data-testid="btn-wizard"
        >
          <IconWizard size={15} />
          <span>{t('btn.wizard')}</span>
        </button>

        <button
          type="button"
          className="btn"
          onClick={handleExit}
          data-testid="btn-exit"
        >
          <IconExit size={15} />
          <span>{t('btn.exit')}</span>
        </button>
      </div>
    </footer>
  );
};
