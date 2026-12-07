import React, { useMemo, useState } from 'react';
import type { IpBindingMode, SharedIpRule } from '../api/types';
import { useApp } from '../state/AppContext';
import { FileBrowserDialog } from './FileBrowserDialog';

export const IpAssignDialog: React.FC<{ workplaceId: number }> = ({ workplaceId }) => {
  const { config, hardware, patchDraft, closeModal, t } = useApp();
  const wp = config.workplaces.find((w) => w.id === workplaceId);

  const [ipv4, setIpv4] = useState(wp?.network.ipv4 || '');
  const [bindingMode, setBindingMode] = useState<IpBindingMode>(wp?.network.binding_mode || 'all_apps');
  const [rules, setRules] = useState<SharedIpRule[]>(() => [...(config.ip_binding.shared_rules || [])]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [showBrowser, setShowBrowser] = useState(false);

  const availableIps = useMemo(() => {
    const out: Array<{ ip: string; adapter: string; isStatic: boolean }> = [];
    for (const ad of hardware.network_adapters) {
      for (const ip of ad.ipv4_addresses) {
        if (ip.address && !ip.address.startsWith('127.')) {
          out.push({ ip: ip.address, adapter: ad.alias || ad.name, isStatic: ip.is_static });
        }
      }
    }
    return out;
  }, [hardware.network_adapters]);

  const handleOk = async () => {
    const found = availableIps.find((a) => a.ip === ipv4);
    const updatedWps = config.workplaces.map((w) =>
      w.id === workplaceId
        ? {
            ...w,
            network: {
              ipv4,
              adapter_alias: found?.adapter || '',
              binding_mode: bindingMode,
            },
          }
        : w
    );
    await patchDraft(
      {
        workplaces: updatedWps,
        ip_binding: { shared_rules: rules },
      },
      (prev) => ({
        ...prev,
        workplaces: updatedWps,
        ip_binding: { shared_rules: rules },
      })
    );
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-ip-assign">
        <div className="modal-header">
          <h3 className="modal-title">🌐 {t('modal.ip.title', { id: workplaceId })}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>
            ×
          </button>
        </div>

        <div className="modal-body">
          <p style={{ margin: 0, fontSize: 12.5, lineHeight: 1.5, color: 'var(--text-secondary)' }}>
            {t('modal.ip.intro', { id: workplaceId })}
          </p>

          <div style={{ display: 'flex', justifyContent: 'center' }}>
            <select
              className="select"
              style={{ minWidth: 280 }}
              value={ipv4}
              onChange={(e) => setIpv4(e.target.value)}
              data-testid="ip-dialog-select"
            >
              <option value="">{t('net.not_assigned')}</option>
              {availableIps.map((a) => (
                <option key={`${a.adapter}-${a.ip}`} value={a.ip}>
                  {a.ip} ({a.adapter})
                </option>
              ))}
              {ipv4 && !availableIps.some((a) => a.ip === ipv4) && <option value={ipv4}>{ipv4}</option>}
            </select>
          </div>

          <div className="group-box">
            <div style={{ fontWeight: 600, fontSize: 12.5, marginBottom: 8 }}>{t('net.selective_title')}</div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 5, marginBottom: 10 }}>
              {(['all_apps', 'selected_only', 'all_except_selected'] as IpBindingMode[]).map((mode) => (
                <label key={mode} className="checkbox-row">
                  <input
                    type="radio"
                    name="ip-dialog-mode"
                    checked={bindingMode === mode}
                    onChange={() => setBindingMode(mode)}
                  />
                  <span>
                    {mode === 'all_apps'
                      ? t('net.rule_all')
                      : mode === 'selected_only'
                        ? t('net.rule_only')
                        : t('net.rule_except')}
                  </span>
                </label>
              ))}
            </div>

            <div style={{ maxHeight: 190, overflowY: 'auto' }}>
              <table className="HydraDesk-table">
                <thead>
                  <tr>
                    <th style={{ width: 34 }}>{t('net.col_enabled')}</th>
                    <th>{t('net.col_obj_name')}</th>
                    <th>{t('net.col_obj_path')}</th>
                  </tr>
                </thead>
                <tbody>
                  {rules.map((r) => (
                    <tr
                      key={r.id}
                      onClick={() => {
                        setSelectedIds((prev) => {
                          const next = new Set(prev);
                          if (next.has(r.id)) next.delete(r.id);
                          else next.add(r.id);
                          return next;
                        });
                      }}
                      style={selectedIds.has(r.id) ? { background: 'var(--bg-menu-hover)' } : undefined}
                    >
                      <td onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          checked={r.enabled}
                          onChange={(e) =>
                            setRules((prev) => prev.map((item) => (item.id === r.id ? { ...item, enabled: e.target.checked } : item)))
                          }
                        />
                      </td>
                      <td>
                        {r.kind === 'folder' ? '📁 ' : '🌐 '}
                        {r.name || r.path.split(/[\\/]/).pop()}
                      </td>
                      <td style={{ fontFamily: 'Consolas, monospace', fontSize: 11.5 }}>{r.path}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="row-wrap" style={{ justifyContent: 'flex-end', marginTop: 8 }}>
              <button
                type="button"
                className="btn btn--sm"
                disabled={selectedIds.size === 0}
                onClick={() => {
                  setRules((prev) => prev.filter((r) => !selectedIds.has(r.id)));
                  setSelectedIds(new Set());
                }}
              >
                {t('net.btn_remove')}
              </button>
              <button type="button" className="btn btn--sm" onClick={() => setShowBrowser(true)}>
                {t('net.btn_add')}
              </button>
            </div>
          </div>
        </div>

        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={() => void handleOk()} data-testid="ip-dialog-ok">
            {t('btn.ok')}
          </button>
          <button type="button" className="btn" onClick={closeModal}>
            {t('btn.cancel')}
          </button>
        </div>
      </div>

      {showBrowser && (
        <FileBrowserDialog
          onSelect={(path, kind) => {
            const name = path.split(/[\\/]/).filter(Boolean).pop() || path;
            setRules((prev) => [...prev, { id: `rule-${Date.now()}`, name, path, kind, enabled: true }]);
          }}
          onClose={() => setShowBrowser(false)}
        />
      )}
    </div>
  );
};
