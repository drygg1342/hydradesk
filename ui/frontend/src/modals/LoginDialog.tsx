import React, { useState } from 'react';
import { api } from '../api/client';
import { useApp } from '../state/AppContext';

export const LoginDialog: React.FC<{ workplaceId: number }> = ({ workplaceId }) => {
  const { config, hardware, patchDraft, closeModal, addToast, triggerError, t } = useApp();
  const wp = config.workplaces.find((w) => w.id === workplaceId);
  const init = wp?.autologon;

  const [accountType, setAccountType] = useState<'local' | 'domain'>(init?.account_type || 'local');
  const [selectedLocal, setSelectedLocal] = useState<string>(
    (init?.mode === 'autologon' || init?.mode === 'auto') && init.account_type === 'local' ? init.username : '__prompt__'
  );
  const [domain, setDomain] = useState(init?.domain || '');
  const [domainUser, setDomainUser] = useState(init?.account_type === 'domain' ? init.username : '');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [saving, setSaving] = useState(false);

  const isPromptMode = accountType === 'local' && selectedLocal === '__prompt__';
  const passwordMismatch = !isPromptMode && password !== confirmPassword;

  const handleSave = async () => {
    if (passwordMismatch) return;
    setSaving(true);
    const username = accountType === 'local' ? (isPromptMode ? '' : selectedLocal) : domainUser.trim();
    const mode: 'prompt' | 'autologon' = isPromptMode || !username ? 'prompt' : 'autologon';

    try {
      await api.saveWorkplaceAutologon(workplaceId, {
        mode,
        account_type: accountType,
        domain: accountType === 'domain' ? domain.trim() : '',
        username,
        password: password || undefined,
      });
      const updated = config.workplaces.map((w) =>
        w.id === workplaceId
          ? {
              ...w,
              autologon: {
                ...w.autologon,
                mode,
                account_type: accountType,
                domain: accountType === 'domain' ? domain.trim() : '',
                username,
              },
            }
          : w
      );
      await patchDraft({ workplaces: updated }, (prev) => ({ ...prev, workplaces: updated }));
      addToast('success', `${t('modal.login.title', { id: workplaceId })}`);
      closeModal();
    } catch (err) {
      triggerError(err);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-login">
        <div className="modal-header">
          <h3 className="modal-title">👤 {t('modal.login.title', { id: workplaceId })}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>
            ×
          </button>
        </div>

        <div className="modal-body">
          <div className="row-wrap" style={{ gap: 20 }}>
            <label className="checkbox-row">
              <input
                type="radio"
                name="login-account-type"
                checked={accountType === 'local'}
                onChange={() => setAccountType('local')}
                data-testid="login-radio-local"
              />
              <span>{t('modal.login.local')}</span>
            </label>
            <label className="checkbox-row">
              <input
                type="radio"
                name="login-account-type"
                checked={accountType === 'domain'}
                onChange={() => setAccountType('domain')}
                data-testid="login-radio-domain"
              />
              <span>{t('modal.login.domain')}</span>
            </label>
          </div>

          {accountType === 'local' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.login.local_account')}</label>
              <div className="row-wrap">
                <select
                  className="select"
                  style={{ flex: 1 }}
                  value={selectedLocal}
                  onChange={(e) => setSelectedLocal(e.target.value)}
                  data-testid="login-local-select"
                >
                  <option value="__prompt__">{t('modal.login.show_dialog')}</option>
                  {hardware.local_users.map((u) => (
                    <option key={u.username} value={u.username}>
                      {u.username}
                      {u.full_name ? ` (${u.full_name})` : ''}
                      {!u.enabled ? ' [disabled]' : ''}
                    </option>
                  ))}
                  {selectedLocal !== '__prompt__' &&
                    !hardware.local_users.some((u) => u.username === selectedLocal) && (
                      <option value={selectedLocal}>{selectedLocal}</option>
                    )}
                </select>
                <button
                  type="button"
                  className="btn btn--sm"
                  onClick={() => void api.openSystemTool('netplwiz').catch(triggerError)}
                >
                  {t('modal.login.open_users')}
                </button>
              </div>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.login.domain_name')}</label>
                <input
                  className="input"
                  value={domain}
                  onChange={(e) => setDomain(e.target.value)}
                  placeholder="CORP"
                  data-testid="login-domain-input"
                />
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.login.domain_account')}</label>
                <input
                  className="input"
                  value={domainUser}
                  onChange={(e) => setDomainUser(e.target.value)}
                  placeholder="username"
                  data-testid="login-domain-user-input"
                />
              </div>
            </div>
          )}

          {!isPromptMode && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, paddingTop: 4 }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.login.password')}</label>
                <input
                  type="password"
                  className="input"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  data-testid="login-password"
                />
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.login.confirm_password')}</label>
                <input
                  type="password"
                  className="input"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  data-testid="login-confirm-password"
                />
              </div>
              {passwordMismatch && (
                <div style={{ color: 'var(--status-red)', fontSize: 12, fontWeight: 600 }}>
                  {t('modal.login.mismatch')}
                </div>
              )}
              <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>🔒 {t('modal.login.dpapi_note')}</div>
            </div>
          )}
        </div>

        <div className="modal-footer">
          <button
            type="button"
            className="btn btn--primary"
            disabled={saving || passwordMismatch}
            onClick={() => void handleSave()}
            data-testid="login-btn-ok"
          >
            {t('btn.ok')}
          </button>
          <button type="button" className="btn" onClick={closeModal}>
            {t('btn.cancel')}
          </button>
        </div>
      </div>
    </div>
  );
};
