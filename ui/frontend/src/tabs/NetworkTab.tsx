import React, { useMemo, useState } from 'react';
import { api } from '../api/client';
import type { IpBindingMode, SharedIpRule } from '../api/types';
import { IconGear, IconGlobe, IconWarning } from '../components/Icons';
import { FileBrowserDialog } from '../modals/FileBrowserDialog';
import { useApp } from '../state/AppContext';

export const NetworkTab: React.FC = () => {
  const { config, hardware, patchDraft, openModal, addToast, triggerError, refreshHardware, t } = useApp();

  const seatCount = Math.max(2, Math.min(12, config.general.seat_count || 2));
  const [selectedRuleSeat, setSelectedRuleSeat] = useState(1);
  const [selectedRuleIds, setSelectedRuleIds] = useState<Set<string>>(() => new Set());
  const [showFileBrowser, setShowFileBrowser] = useState(false);

  // Add Static IPv4 Alias helper state
  const [aliasAdapter, setAliasAdapter] = useState<string | null>(null);
  const [aliasIp, setAliasIp] = useState('192.168.100.10');
  const [aliasMask, setAliasMask] = useState('255.255.255.0');

  const availableIps = useMemo(() => {
    const list: Array<{ ip: string; adapter: string; isStatic: boolean }> = [];
    for (const ad of hardware.network_adapters) {
      for (const ip of ad.ipv4_addresses) {
        if (ip.address && !ip.address.startsWith('127.')) {
          list.push({ ip: ip.address, adapter: ad.alias || ad.name, isStatic: ip.is_static });
        }
      }
    }
    return list;
  }, [hardware.network_adapters]);

  const sharedRules = config.ip_binding.shared_rules || [];
  const activeSeatWp = config.workplaces.find((w) => w.id === selectedRuleSeat) || config.workplaces[0];

  const updateSeatNetwork = (
    seatId: number,
    partial: Partial<typeof activeSeatWp.network>
  ) => {
    const updated = config.workplaces.map((w) =>
      w.id === seatId ? { ...w, network: { ...w.network, ...partial } } : w
    );
    void patchDraft({ workplaces: updated }, (prev) => ({ ...prev, workplaces: updated }));
  };

  const updateSharedRules = (nextRules: SharedIpRule[]) => {
    void patchDraft({ ip_binding: { shared_rules: nextRules } }, (prev) => ({
      ...prev,
      ip_binding: { shared_rules: nextRules },
    }));
  };

  const handleToggleRuleEnabled = (id: string, enabled: boolean) => {
    updateSharedRules(sharedRules.map((r) => (r.id === id ? { ...r, enabled } : r)));
  };

  const handleRemoveSelected = () => {
    if (selectedRuleIds.size === 0) return;
    updateSharedRules(sharedRules.filter((r) => !selectedRuleIds.has(r.id)));
    setSelectedRuleIds(new Set());
  };

  const handleAddRuleFromBrowser = (path: string, kind: 'app' | 'folder') => {
    const baseName = path.split(/[\\/]/).filter(Boolean).pop() || path;
    const rule: SharedIpRule = {
      id: `rule-${Date.now()}-${Math.random().toString(36).slice(2, 5)}`,
      name: baseName,
      path,
      kind,
      enabled: true,
    };
    updateSharedRules([...sharedRules, rule]);
  };

  const handleAddAlias = () => {
    if (!aliasAdapter || !aliasIp.trim()) return;
    void api
      .manageIpAlias({
        action: 'add',
        adapter: aliasAdapter,
        ipv4: aliasIp.trim(),
        subnet_mask: aliasMask.trim(),
      })
      .then((res) => {
        const msg = String(res.data.message || `${aliasIp} -> ${aliasAdapter}`);
        addToast(res.data.applied === false ? 'warn' : 'success', msg);
        setAliasAdapter(null);
        void refreshHardware();
      })
      .catch(triggerError);
  };

  const ruleLabel = (mode: IpBindingMode) => {
    if (mode === 'selected_only') return `${t('net.rule_only')} (${sharedRules.filter((r) => r.enabled).length})`;
    if (mode === 'all_except_selected') return `${t('net.rule_except')} (${sharedRules.filter((r) => r.enabled).length})`;
    return t('net.rule_all');
  };

  return (
    <div className="tab-page" data-testid="tab-panel-network" data-help-key="ip-binding">
      {/* 1. Per-Workplace IP Assignment Table */}
      <section className="group-box" data-testid="net-workplace-table">
        <h3 className="group-box-title">{t('net.assign_title')}</h3>
        <table className="HydraDesk-table" style={{ marginTop: 8 }}>
          <thead>
            <tr>
              <th>{t('net.col_seat')}</th>
              <th>{t('net.col_ip')}</th>
              <th>{t('net.col_rule')}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: seatCount }, (_, idx) => idx + 1).map((seatId) => {
              const wp = config.workplaces.find((w) => w.id === seatId);
              const currIp = wp?.network.ipv4 || '';
              return (
                <tr key={seatId}>
                  <td>
                    <strong>{wp?.name || `${t('wp.seat_prefix')} ${seatId}`}</strong>
                  </td>
                  <td>
                    <select
                      className="select"
                      style={{ minWidth: 230 }}
                      value={currIp}
                      onChange={(e) => {
                        const chosen = e.target.value;
                        const found = availableIps.find((a) => a.ip === chosen);
                        updateSeatNetwork(seatId, {
                          ipv4: chosen,
                          adapter_alias: found?.adapter || '',
                        });
                      }}
                      data-testid={`net-seat-ip-${seatId}`}
                    >
                      <option value="">{t('net.not_assigned')}</option>
                      {availableIps.map((a) => (
                        <option key={`${a.adapter}-${a.ip}`} value={a.ip}>
                          {a.ip} ({a.adapter}) {!a.isStatic ? `[${t('net.dhcp_warn')}]` : ''}
                        </option>
                      ))}
                      {currIp && !availableIps.some((a) => a.ip === currIp) && (
                        <option value={currIp}>{currIp}</option>
                      )}
                    </select>
                  </td>
                  <td style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                    {ruleLabel(wp?.network.binding_mode || 'all_apps')}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() => openModal({ type: 'ip_assign', workplaceId: seatId })}
                      data-testid={`net-seat-cfg-${seatId}`}
                    >
                      {t('net.configure_btn')}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      {/* 2. Selective IP Binding (Shared across ALL workplaces, synced 1:1 with IpAssignDialog) */}
      <section className="group-box" data-testid="net-selective-binding">
        <div className="group-box-title">
          <span>{t('net.selective_title')}</span>
          <div className="row-wrap">
            <label style={{ fontSize: 12 }}>{t('net.rule_for_seat')}</label>
            <select
              className="select"
              value={selectedRuleSeat}
              onChange={(e) => setSelectedRuleSeat(Number(e.target.value))}
            >
              {Array.from({ length: seatCount }, (_, idx) => idx + 1).map((n) => (
                <option key={n} value={n}>
                  {config.workplaces.find((w) => w.id === n)?.name || `${t('wp.seat_prefix')} ${n}`}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, margin: '8px 0 10px' }}>
          {(['all_apps', 'selected_only', 'all_except_selected'] as IpBindingMode[]).map((mode) => (
            <label key={mode} className="checkbox-row">
              <input
                type="radio"
                name="net-tab-binding-mode"
                checked={(activeSeatWp?.network.binding_mode || 'all_apps') === mode}
                onChange={() => updateSeatNetwork(selectedRuleSeat, { binding_mode: mode })}
                data-testid={`net-radio-${mode}`}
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

        <table className="HydraDesk-table" data-testid="net-shared-rules-table">
          <thead>
            <tr>
              <th style={{ width: 42 }}>{t('net.col_enabled')}</th>
              <th>{t('net.col_obj_name')}</th>
              <th>{t('net.col_obj_path')}</th>
            </tr>
          </thead>
          <tbody>
            {sharedRules.length === 0 ? (
              <tr>
                <td colSpan={3} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 14 }}>
                  —
                </td>
              </tr>
            ) : (
              sharedRules.map((rule) => {
                const isSel = selectedRuleIds.has(rule.id);
                return (
                  <tr
                    key={rule.id}
                    onClick={() => {
                      setSelectedRuleIds((prev) => {
                        const next = new Set(prev);
                        if (next.has(rule.id)) next.delete(rule.id);
                        else next.add(rule.id);
                        return next;
                      });
                    }}
                    style={isSel ? { background: 'var(--bg-menu-hover)' } : undefined}
                  >
                    <td onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={rule.enabled}
                        onChange={(e) => handleToggleRuleEnabled(rule.id, e.target.checked)}
                      />
                    </td>
                    <td>
                      <span>{rule.kind === 'folder' ? '📁' : '🌐'} </span>
                      <strong>{rule.name || rule.path.split(/[\\/]/).pop()}</strong>
                    </td>
                    <td style={{ fontFamily: 'Consolas, monospace', fontSize: 12 }}>{rule.path}</td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>

        <div className="row-wrap" style={{ justifyContent: 'flex-end', marginTop: 8 }}>
          <button
            type="button"
            className="btn btn--sm"
            disabled={selectedRuleIds.size === 0}
            onClick={handleRemoveSelected}
            data-testid="btn-remove-ip-rule"
          >
            🗑 {t('net.btn_remove')}
          </button>
          <button
            type="button"
            className="btn btn--sm btn--primary"
            onClick={() => setShowFileBrowser(true)}
            data-testid="btn-add-ip-rule"
          >
            ➕ {t('net.btn_add')}
          </button>
        </div>
      </section>

      {/* 3. Real Host Network Adapters & Static IPv4 Alias Manager */}
      <section className="group-box" data-testid="net-adapters-section">
        <h3 className="group-box-title">{t('net.adapters_title')}</h3>
        <table className="HydraDesk-table" style={{ marginTop: 8 }}>
          <thead>
            <tr>
              <th>{t('net.col_adapter')}</th>
              <th>{t('net.col_link')}</th>
              <th>{t('net.col_mac')}</th>
              <th>{t('net.col_ipv4')}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {hardware.network_adapters.map((ad) => (
              <tr key={ad.name}>
                <td>
                  <strong>{ad.alias || ad.name}</strong>
                  {ad.description && <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{ad.description}</div>}
                </td>
                <td>
                  <span className={`status-dot ${ad.status === 'up' ? 'status-dot--green' : 'status-dot--gray'}`} />{' '}
                  {ad.status.toUpperCase()}
                </td>
                <td style={{ fontFamily: 'Consolas, monospace', fontSize: 11 }}>{ad.mac || '—'}</td>
                <td>
                  {ad.ipv4_addresses.length === 0
                    ? '—'
                    : ad.ipv4_addresses.map((ip) => (
                        <span key={ip.address} className="meta-chip" style={{ marginRight: 4 }}>
                          {ip.address}{' '}
                          <em style={{ color: ip.is_static ? 'var(--status-green)' : 'var(--status-amber)' }}>
                            ({ip.is_static ? t('net.static_tag') : 'DHCP'})
                          </em>
                        </span>
                      ))}
                </td>
                <td>
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => setAliasAdapter(ad.alias || ad.name)}
                  >
                    {t('net.add_alias')}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        {aliasAdapter && (
          <div className="callout" style={{ marginTop: 10, justifyContent: 'space-between', alignItems: 'center' }}>
            <div className="row-wrap">
              <strong>{t('net.alias_modal_title')} ({aliasAdapter}):</strong>
              <input className="input" style={{ width: 140 }} value={aliasIp} onChange={(e) => setAliasIp(e.target.value)} placeholder={t('net.alias_ip')} />
              <input className="input" style={{ width: 140 }} value={aliasMask} onChange={(e) => setAliasMask(e.target.value)} placeholder={t('net.alias_mask')} />
            </div>
            <div className="row-wrap">
              <button type="button" className="btn btn--sm btn--primary" onClick={handleAddAlias}>
                {t('btn.add')}
              </button>
              <button type="button" className="btn btn--sm" onClick={() => setAliasAdapter(null)}>
                {t('btn.cancel')}
              </button>
            </div>
          </div>
        )}

        <div className="row-wrap" style={{ marginTop: 10 }}>
          <button type="button" className="btn btn--sm" onClick={() => openModal({ type: 'proxy' })}>
            <IconGlobe size={13} />
            <span>{t('gen.proxy')}</span>
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => void api.openSystemTool('devmgmt.msc').catch(triggerError)}
          >
            <IconGear size={13} />
            <span>{t('gen.devmgr')} (Loopback)</span>
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => void api.openSystemTool('ncpa.cpl').catch(triggerError)}
          >
            <IconGlobe size={13} />
            <span>{t('gen.netconn')} (ncpa.cpl)</span>
          </button>
        </div>
      </section>

      <div className="callout callout--warn">
        <IconWarning size={16} />
        <span>{t('net.routing_warn')}</span>
      </div>

      {showFileBrowser && (
        <FileBrowserDialog
          onSelect={(path, kind) => handleAddRuleFromBrowser(path, kind)}
          onClose={() => setShowFileBrowser(false)}
        />
      )}
    </div>
  );
};
