import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { useApp } from '../state/AppContext';

/* ==================== 1. Activation Dialog (gui_activationdialog) ==================== */
export const ActivationDialog: React.FC = () => {
  const { license, openModal, closeModal, refreshAll, addToast, triggerError, t } = useApp();
  const [subTab, setSubTab] = useState<'online' | 'local'>('online');
  const [keyInput, setKeyInput] = useState('');
  const [clientName, setClientName] = useState(license.client_name || '');
  const [clientEmail, setClientEmail] = useState(license.client_email || '');
  const [busy, setBusy] = useState(false);

  const runAction = async (payload: Parameters<typeof api.activateLicense>[0]) => {
    setBusy(true);
    try {
      const res = await api.activateLicense(payload);
      addToast('success', res.data.message || t('modal.act.title'));
      if (res.data.generated_key || res.data.key) {
        setKeyInput(res.data.generated_key || res.data.key || '');
      }
      await refreshAll();
    } catch (err) {
      triggerError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-activation">
        <div className="modal-header">
          <h3 className="modal-title">🔒 {t('modal.act.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div className="row-wrap" style={{ justifyContent: 'space-between' }}>
            <div className="row-wrap">
              <button
                type="button"
                className={`btn btn--sm ${subTab === 'online' ? 'btn--primary' : ''}`}
                onClick={() => setSubTab('online')}
              >
                {t('modal.act.tab_online')}
              </button>
              <button
                type="button"
                className={`btn btn--sm ${subTab === 'local' ? 'btn--primary' : ''}`}
                onClick={() => setSubTab('local')}
              >
                {t('modal.act.tab_local')}
              </button>
            </div>
            <button type="button" className="btn btn--sm" onClick={() => openModal({ type: 'proxy' })}>
              🌐 {t('gen.proxy')}
            </button>
          </div>

          {subTab === 'online' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="group-box" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.act.enter_key')}</label>
                <input
                  className="input"
                  placeholder="HYDRA-PRO12-XXXX-XXXX-XXXX"
                  value={keyInput}
                  onChange={(e) => setKeyInput(e.target.value)}
                  data-testid="activation-key-input"
                />
                <div className="grid-2">
                  <div>
                    <label style={{ fontSize: 11.5 }}>{t('modal.act.name')}</label>
                    <input className="input" style={{ width: '100%' }} value={clientName} onChange={(e) => setClientName(e.target.value)} />
                  </div>
                  <div>
                    <label style={{ fontSize: 11.5 }}>{t('modal.act.email')}</label>
                    <input className="input" style={{ width: '100%' }} value={clientEmail} onChange={(e) => setClientEmail(e.target.value)} />
                  </div>
                </div>
                <div className="row-wrap" style={{ justifyContent: 'flex-end' }}>
                  <button
                    type="button"
                    className="btn btn--primary"
                    disabled={busy || !keyInput.trim()}
                    onClick={() =>
                      void runAction({
                        action: 'activate_key',
                        key: keyInput.trim(),
                        client_name: clientName,
                        client_email: clientEmail,
                      })
                    }
                    data-testid="activation-btn-submit"
                  >
                    {t('modal.act.btn_activate')}
                  </button>
                </div>
              </div>

              <div className="row-wrap">
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => void runAction({ action: 'activate_trial' })}
                >
                  {t('modal.act.btn_trial')}
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => void runAction({ action: 'activate_extra_trial' })}
                >
                  {t('modal.act.btn_extra_trial')}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => openModal({ type: 'deactivation' })}
                  data-testid="activation-btn-deactivate"
                >
                  {t('modal.act.btn_deactivate')}
                </button>
              </div>
            </div>
          ) : (
            <div className="group-box" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ fontSize: 13 }}>
                <strong>{license.label}</strong> — {license.max_seats} {t('about.total_seats')}
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                HWID: <code>{license.hwid}</code>
              </div>
              <div className="row-wrap">
                <button
                  type="button"
                  className="btn btn--primary"
                  disabled={busy}
                  onClick={() =>
                    void runAction({
                      action: 'generate_demo',
                      tier: 'PRO12',
                      client_name: clientName,
                      client_email: clientEmail,
                    })
                  }
                  data-testid="activation-btn-gen-local"
                >
                  🔑 {t('modal.act.btn_gen_local')}
                </button>
              </div>
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button type="button" className="btn" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 2. Deactivation Dialog (gui_deactivationdialog) ==================== */
export const DeactivationDialog: React.FC = () => {
  const { license, closeModal, refreshAll, addToast, triggerError, t } = useApp();
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [email, setEmail] = useState(license.client_email || '');
  const [reason, setReason] = useState('upgrade');
  const [confirmedSaved, setConfirmedSaved] = useState(false);

  const activeKeys = license.keys.filter((k) => k.status === 'active');

  const handleTransfer = async () => {
    if (selectedIds.size === 0 || !confirmedSaved) return;
    try {
      await api.deactivateLicense({
        key_ids: Array.from(selectedIds),
        email,
        reason,
      });
      addToast('success', t('modal.deact.title'));
      await refreshAll();
      closeModal();
    } catch (err) {
      triggerError(err);
    }
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--wide" onClick={(e) => e.stopPropagation()} data-testid="modal-deactivation">
        <div className="modal-header">
          <h3 className="modal-title">🔄 {t('modal.deact.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div className="callout callout--warn">{t('modal.deact.notice')}</div>
          <table className="HydraDesk-table">
            <thead>
              <tr>
                <th></th>
                <th>{t('modal.deact.col_key')}</th>
                <th>{t('modal.deact.col_name')}</th>
                <th>{t('modal.deact.col_ext')}</th>
                <th>{t('modal.deact.col_seats')}</th>
                <th>{t('modal.deact.col_exp')}</th>
                <th>{t('modal.deact.col_used')}</th>
                <th>{t('modal.deact.col_left')}</th>
              </tr>
            </thead>
            <tbody>
              {activeKeys.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>—</td>
                </tr>
              ) : (
                activeKeys.map((k) => (
                  <tr key={k.id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={selectedIds.has(k.id)}
                        onChange={(e) =>
                          setSelectedIds((prev) => {
                            const next = new Set(prev);
                            if (e.target.checked) next.add(k.id);
                            else next.delete(k.id);
                            return next;
                          })
                        }
                      />
                    </td>
                    <td style={{ fontFamily: 'Consolas, monospace' }}>{k.masked_key || k.key}</td>
                    <td>{k.registered_name || k.client_name || license.client_name}</td>
                    <td>{k.license_type || k.tier}</td>
                    <td>{k.seats}</td>
                    <td>{k.expires_at || t('modal.deact.never')}</td>
                    <td>{k.transfers_used}</td>
                    <td>{Math.max(0, (k.transfers_limit || 4) - (k.transfers_used || 0))}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>

          <div className="grid-2">
            <div>
              <label style={{ fontSize: 12 }}>{t('modal.deact.email')}</label>
              <input className="input" style={{ width: '100%' }} value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div>
              <label style={{ fontSize: 12 }}>{t('modal.deact.reason')}</label>
              <select className="select" style={{ width: '100%' }} value={reason} onChange={(e) => setReason(e.target.value)}>
                <option value="upgrade">{t('modal.deact.r_upgrade')}</option>
                <option value="newpc">{t('modal.deact.r_newpc')}</option>
                <option value="reinstall">{t('modal.deact.r_reinstall')}</option>
              </select>
            </div>
          </div>

          <label className="checkbox-row">
            <input type="checkbox" checked={confirmedSaved} onChange={(e) => setConfirmedSaved(e.target.checked)} />
            <strong>{t('modal.deact.confirm_chk')}</strong>
          </label>
        </div>
        <div className="modal-footer">
          <button
            type="button"
            className="btn btn--danger"
            disabled={selectedIds.size === 0 || !confirmedSaved}
            onClick={() => void handleTransfer()}
          >
            {t('modal.deact.btn_transfer')}
          </button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 3. License History (gui_mykeys) ==================== */
export const LicenseHistoryDialog: React.FC = () => {
  const { license, status, closeModal, addToast, t } = useApp();

  const handleExportTxt = () => {
    const lines = [
      `HydraDesk Control License History`,
      `Installation ID: ${license.installation_id || status.installation_id}`,
      `HWID: ${license.hwid || status.hwid}`,
      `Mode: ${license.label}`,
      '',
      ...license.keys.map(
        (k) => `${k.masked_key || k.key} | ${k.license_type} | Seats=${k.seats} | Status=${k.status} | Exp=${k.expires_at || 'Never'}`
      ),
    ].join('\r\n');
    const blob = new Blob([lines], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'HydraDesk-activation-history.txt';
    a.click();
    URL.revokeObjectURL(url);
    addToast('success', 'HydraDesk-activation-history.txt');
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--wide" onClick={(e) => e.stopPropagation()} data-testid="modal-license-history">
        <div className="modal-header">
          <h3 className="modal-title">🔑 {t('modal.mykeys.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div style={{ fontSize: 12.5 }}>
            <strong>{t('btn.install_id')}:</strong> <code>{license.installation_id || status.installation_id}</code> ·{' '}
            <strong>HWID:</strong> <code>{license.hwid || status.hwid}</code>
          </div>
          <table className="HydraDesk-table">
            <thead>
              <tr>
                <th>{t('modal.deact.col_key')}</th>
                <th>{t('modal.deact.col_ext')}</th>
                <th>{t('modal.deact.col_seats')}</th>
                <th>{t('gen.col_status')}</th>
                <th>{t('modal.deact.col_exp')}</th>
              </tr>
            </thead>
            <tbody>
              {license.keys.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                    {license.label}
                  </td>
                </tr>
              ) : (
                license.keys.map((k) => (
                  <tr key={k.id}>
                    <td style={{ fontFamily: 'Consolas, monospace' }}>{status.is_admin ? k.key : k.masked_key}</td>
                    <td>{k.license_type || k.tier}</td>
                    <td>{k.seats}</td>
                    <td>{k.status}</td>
                    <td>{k.expires_at || t('modal.deact.never')}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn" onClick={handleExportTxt}>{t('modal.mykeys.export_txt')}</button>
          <button type="button" className="btn btn--primary" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 4. Master License (gui_masterform) ==================== */
export const MasterLicenseDialog: React.FC = () => {
  const { closeModal, refreshAll, addToast, triggerError, t } = useApp();
  const [pkgKey, setPkgKey] = useState('');
  const [pwd, setPwd] = useState('');

  const handleCreate = async () => {
    if (!pkgKey.trim()) return;
    try {
      await api.makeMasterLicense({ package_key: pkgKey.trim(), password: pwd || undefined });
      addToast('success', t('modal.master.title'));
      await refreshAll();
      closeModal();
    } catch (err) {
      triggerError(err);
    }
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-master-license">
        <div className="modal-header">
          <h3 className="modal-title">🔑 {t('modal.master.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.master.pkg')}</label>
          <input className="input" value={pkgKey} onChange={(e) => setPkgKey(e.target.value)} placeholder="HYDRA-MHYDRA-XXXX-XXXX" />
          <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.master.pass')}</label>
          <input type="password" className="input" value={pwd} onChange={(e) => setPwd(e.target.value)} />
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" disabled={!pkgKey.trim()} onClick={() => void handleCreate()}>
            {t('modal.master.create')}
          </button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.exit')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 5. Check Updates (gui_updateinfo) ==================== */
export const CheckUpdatesDialog: React.FC = () => {
  const { status, closeModal, t } = useApp();
  const [info, setInfo] = useState<{
    current_version: string;
    latest_version: string;
    update_available: boolean;
    changelog: string[];
  } | null>(null);

  useEffect(() => {
    void api
      .checkUpdates()
      .then((res) => setInfo(res.data))
      .catch(() =>
        setInfo({
          current_version: status.version || '1.0.0',
          latest_version: status.version || '1.0.0',
          update_available: false,
          changelog: ['v1.0.0 — Dark Theme, Forced Video Output Binding, Monitor Conflict Indication, Windows Update Guard'],
        })
      );
  }, [status.version]);

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-updates">
        <div className="modal-header">
          <h3 className="modal-title">↻ {t('modal.updates.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div>
            <strong>{t('modal.updates.yours')}</strong> v{info?.current_version || status.version}
          </div>
          <div>
            <strong>{t('modal.updates.latest')}</strong> v{info?.latest_version || status.version}
          </div>
          <label style={{ fontSize: 12, fontWeight: 600 }}>{t('modal.updates.changelog')}</label>
          <textarea
            className="textarea"
            rows={5}
            readOnly
            value={(info?.changelog || []).join('\n')}
          />
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};
