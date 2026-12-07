import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { LogRecord, VirtualDisplayConfig, WorkplaceConfig } from '../api/types';
import { IconCpu, IconGear, IconRefresh, IconSplit, IconWarning } from '../components/Icons';
import { useApp } from '../state/AppContext';

export const ExtendedTab: React.FC = () => {
  const { config, hardware, patchDraft, openModal, addToast, triggerError, refreshHardware, t } = useApp();

  const seatCount = Math.max(2, Math.min(12, config.general.seat_count || 2));
  const logicalCores = Math.max(2, hardware.cpu.logical_cores || 8);

  const physicalDisplays = hardware.devices.filter((d) => d.device_class === 'display' && !d.is_split_zone);
  const audioRenders = hardware.devices.filter((d) => d.device_class === 'audio_render');
  const audioCaptures = hardware.devices.filter((d) => d.device_class === 'audio_capture');

  const [selectedSeatPolicy, setSelectedSeatPolicy] = useState(1);
  const [newAutostartPath, setNewAutostartPath] = useState('');
  const [splitSource, setSplitSource] = useState(physicalDisplays[0]?.output_id || physicalDisplays[0]?.id || '\\\\.\\DISPLAY1');
  const [splitLayout, setSplitLayout] = useState<'2x1' | '1x2' | '2x2'>('2x1');
  const [splitBorders, setSplitBorders] = useState(true);

  const [vWidth, setVWidth] = useState(1920);
  const [vHeight, setVHeight] = useState(1080);
  const [vHz, setVHz] = useState(60);

  const [logs, setLogs] = useState<LogRecord[]>([]);
  const [logLevelFilter, setLogLevelFilter] = useState(config.special_settings.log_verbosity || 'INFO');

  useEffect(() => {
    if (physicalDisplays[0] && !splitSource) {
      setSplitSource(physicalDisplays[0].output_id || physicalDisplays[0].id);
    }
  }, [physicalDisplays, splitSource]);

  const loadLogs = (lvl?: string) => {
    void api
      .getLogs(lvl ?? logLevelFilter, 60)
      .then((res) => setLogs(Array.isArray(res.data.logs) ? res.data.logs : []))
      .catch(() => {});
  };

  useEffect(() => {
    loadLogs();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const updateWorkplace = (seatId: number, updater: (wp: WorkplaceConfig) => WorkplaceConfig) => {
    const updated = config.workplaces.map((w) => (w.id === seatId ? updater(w) : w));
    void patchDraft({ workplaces: updated }, (prev) => ({ ...prev, workplaces: updated }));
  };

  const updateSpecial = (partial: Partial<typeof config.special_settings>) => {
    void patchDraft({ special_settings: partial }, (prev) => ({
      ...prev,
      special_settings: { ...prev.special_settings, ...partial },
    }));
  };

  // CPU Core Affinity Actions
  const toggleCore = (seatId: number, coreIndex: number) => {
    updateWorkplace(seatId, (wp) => {
      const current = wp.cpu_affinity.length > 0 ? wp.cpu_affinity : Array.from({ length: logicalCores }, (_, i) => i);
      const has = current.includes(coreIndex);
      const next = has ? current.filter((c) => c !== coreIndex) : [...current, coreIndex].sort((a, b) => a - b);
      if (next.length === 0) return wp; // never allow 0 cores
      return { ...wp, cpu_affinity: next };
    });
  };

  const applyCpuPreset = (mode: 'all' | 'even_split' | 'even_odd') => {
    const updated = config.workplaces.map((wp) => {
      if (wp.id > seatCount) return wp;
      if (mode === 'all') {
        return { ...wp, cpu_affinity: Array.from({ length: logicalCores }, (_, i) => i) };
      }
      if (mode === 'even_split') {
        const chunk = Math.max(1, Math.floor(logicalCores / seatCount));
        const start = (wp.id - 1) * chunk;
        const end = wp.id === seatCount ? logicalCores : Math.min(logicalCores, start + chunk);
        const cores = Array.from({ length: Math.max(1, end - start) }, (_, i) => (start + i) % logicalCores);
        return { ...wp, cpu_affinity: cores };
      }
      // even_odd
      const cores = Array.from({ length: logicalCores }, (_, i) => i).filter((c) => c % seatCount === (wp.id - 1) % seatCount);
      return { ...wp, cpu_affinity: cores.length > 0 ? cores : [0] };
    });
    void patchDraft({ workplaces: updated }, (prev) => ({ ...prev, workplaces: updated }));
  };

  const handleApplySplit = (enable: boolean) => {
    const disp = physicalDisplays.find((d) => (d.output_id || d.id) === splitSource) || physicalDisplays[0];
    const w = disp?.width || 1920;
    const h = disp?.height || 1080;
    const zones =
      splitLayout === '2x1'
        ? [
            { zone_id: 'zone-1', seat_id: 1, x: 0, y: 0, width: Math.floor(w / 2), height: h },
            { zone_id: 'zone-2', seat_id: 2, x: Math.floor(w / 2), y: 0, width: Math.floor(w / 2), height: h },
          ]
        : splitLayout === '1x2'
          ? [
              { zone_id: 'zone-1', seat_id: 1, x: 0, y: 0, width: w, height: Math.floor(h / 2) },
              { zone_id: 'zone-2', seat_id: 2, x: 0, y: Math.floor(h / 2), width: w, height: Math.floor(h / 2) },
            ]
          : [
              { zone_id: 'zone-1', seat_id: 1, x: 0, y: 0, width: Math.floor(w / 2), height: Math.floor(h / 2) },
              { zone_id: 'zone-2', seat_id: 2, x: Math.floor(w / 2), y: 0, width: Math.floor(w / 2), height: Math.floor(h / 2) },
              { zone_id: 'zone-3', seat_id: 3, x: 0, y: Math.floor(h / 2), width: Math.floor(w / 2), height: Math.floor(h / 2) },
              { zone_id: 'zone-4', seat_id: 4, x: Math.floor(w / 2), y: Math.floor(h / 2), width: Math.floor(w / 2), height: Math.floor(h / 2) },
            ];

    void api
      .configureDisplaySplit({
        source_display: splitSource,
        layout: splitLayout,
        enabled: enable,
        show_borders: splitBorders,
        zones,
      })
      .then(() => {
        addToast('success', enable ? `${t('wp.split_monitor')}: ${splitLayout}` : t('ext.split_disable'));
        void refreshHardware();
      })
      .catch(triggerError);
  };

  const handleAddVirtualDisplay = () => {
    const vd: VirtualDisplayConfig = {
      id: `vdisp-${Date.now().toString(36)}`,
      width: vWidth,
      height: vHeight,
      refresh_hz: vHz,
      enabled: true,
    };
    const nextList = [...(config.virtual_displays || []), vd];
    void patchDraft({ virtual_displays: nextList }, (prev) => ({ ...prev, virtual_displays: nextList }));
    void api.configureDisplaySplit({ action: 'add_virtual', ...vd }).catch(() => {});
    addToast('success', `${t('ext.vdisp_add')}: ${vWidth}x${vHeight}@${vHz}Hz`);
  };

  const handleRemoveVirtualDisplay = (id: string) => {
    const nextList = (config.virtual_displays || []).filter((v) => v.id !== id);
    void patchDraft({ virtual_displays: nextList }, (prev) => ({ ...prev, virtual_displays: nextList }));
  };

  const activeSeat = config.workplaces.find((w) => w.id === selectedSeatPolicy) || config.workplaces[0];

  const handleAddAutostart = () => {
    const trimmed = newAutostartPath.trim();
    if (!trimmed) return;
    updateWorkplace(selectedSeatPolicy, (wp) => ({
      ...wp,
      autostart_apps: [...wp.autostart_apps, { id: `auto-${Date.now()}`, path: trimmed, enabled: true }],
    }));
    setNewAutostartPath('');
  };

  const handleRemoveAutostart = (idx: number) => {
    updateWorkplace(selectedSeatPolicy, (wp) => ({
      ...wp,
      autostart_apps: wp.autostart_apps.filter((_, i) => i !== idx),
    }));
  };

  return (
    <div className="tab-page" data-testid="tab-panel-extended">
      {/* 1. CPU Core Affinity Matrix */}
      <section className="group-box" data-testid="ext-cpu-section" data-help-key="cpu-affinity">
        <div className="group-box-title">
          <span className="row-wrap">
            <IconCpu size={16} />
            <span>{t('ext.cpu_title')}</span>
          </span>
          <div className="row-wrap">
            <button type="button" className="btn btn--sm" onClick={() => applyCpuPreset('all')}>
              {t('ext.cpu_all')}
            </button>
            <button type="button" className="btn btn--sm" onClick={() => applyCpuPreset('even_split')}>
              {t('ext.cpu_split_even')}
            </button>
            <button type="button" className="btn btn--sm" onClick={() => applyCpuPreset('even_odd')}>
              {t('ext.cpu_even_odd')}
            </button>
          </div>
        </div>
        <p className="group-box-subtitle">
          {t('ext.cpu_sub', {
            model: hardware.cpu.model,
            physical: hardware.cpu.physical_cores,
            logical: logicalCores,
          })}
        </p>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {Array.from({ length: seatCount }, (_, idx) => idx + 1).map((seatId) => {
            const wp = config.workplaces.find((w) => w.id === seatId);
            const activeCores =
              wp && wp.cpu_affinity.length > 0
                ? new Set(wp.cpu_affinity)
                : new Set(Array.from({ length: logicalCores }, (_, i) => i));
            return (
              <div
                key={seatId}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: '6px 8px',
                  background: 'var(--bg-surface)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 'var(--radius-sm)',
                }}
              >
                <strong style={{ minWidth: 96, fontSize: 12 }}>
                  {wp?.name || `${t('wp.seat_prefix')} ${seatId}`}
                </strong>
                <div className="core-grid">
                  {Array.from({ length: logicalCores }, (_, c) => (
                    <button
                      key={c}
                      type="button"
                      className={`core-pill ${activeCores.has(c) ? 'active' : ''}`}
                      onClick={() => toggleCore(seatId, c)}
                      data-testid={`cpu-core-${seatId}-${c}`}
                    >
                      C{c}
                    </button>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
        <p style={{ fontSize: 11, color: 'var(--text-muted)', margin: '8px 0 0' }}>{t('ext.cpu_note')}</p>
      </section>

      {/* 2. Graphics, Cursors, GPU Isolation & DPMS */}
      <section className="group-box" data-testid="ext-gfx-section">
        <div className="group-box-title">
          <span>{t('ext.gfx_title')}</span>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() =>
              void api
                .resetVideoSubsystem()
                .then(() => addToast('info', t('ext.reset_video')))
                .catch(triggerError)
            }
            data-testid="btn-reset-video"
          >
            <IconRefresh size={13} />
            <span>{t('ext.reset_video')}</span>
          </button>
        </div>

        <div className="grid-2" style={{ marginTop: 10 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={Boolean(config.special_settings.force_bind_video_outputs || config.special_settings.forceBindOutputs)}
                onChange={(e) =>
                  updateSpecial({ force_bind_video_outputs: e.target.checked, forceBindOutputs: e.target.checked })
                }
              />
              <span>{t('ext.force_bind_outputs')}</span>
            </label>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={Boolean(config.special_settings.gpu_isolation ?? !config.special_settings.noGpuIso)}
                onChange={(e) => updateSpecial({ gpu_isolation: e.target.checked, noGpuIso: !e.target.checked })}
              />
              <span>{t('ext.gpu_isolation')}</span>
            </label>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={Boolean(config.special_settings.dpms_per_seat)}
                onChange={(e) => updateSpecial({ dpms_per_seat: e.target.checked })}
              />
              <span>{t('ext.dpms_enable')}</span>
            </label>

            <div className="row-wrap" style={{ paddingLeft: 22 }}>
              <label style={{ fontSize: 12 }}>{t('ext.dpms_timeout')}</label>
              <input
                type="number"
                className="input"
                style={{ width: 68 }}
                min={1}
                max={240}
                value={config.special_settings.dpms_idle_minutes ?? 15}
                onChange={(e) => updateSpecial({ dpms_idle_minutes: Number(e.target.value) || 15 })}
              />
              <select
                className="select"
                value={config.special_settings.dpms_action || 'dpms'}
                onChange={(e) => updateSpecial({ dpms_action: e.target.value as 'dpms' | 'blank' })}
              >
                <option value="dpms">{t('ext.dpms_action_dpms')}</option>
                <option value="blank">{t('ext.dpms_action_blank')}</option>
              </select>
            </div>

            <div className="callout">{t('ext.power_plan_tips')}</div>
          </div>

          <div>
            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6 }}>{t('ext.cursor_table')}</div>
            <table className="HydraDesk-table">
              <thead>
                <tr>
                  <th>{t('dev.display')}</th>
                  <th>{t('ext.cursor_hw')}</th>
                </tr>
              </thead>
              <tbody>
                {physicalDisplays.map((d) => {
                  const vo = config.device_assignments.video_outputs?.[d.id];
                  const isHw = Boolean(vo?.hardware_cursor ?? config.special_settings.hardware_cursor_compat);
                  return (
                    <tr key={d.id}>
                      <td>
                        <strong>{d.surface_code || '1.1'}</strong> · {d.friendly_name || d.name}
                      </td>
                      <td>
                        <select
                          className="select"
                          style={{ padding: '2px 6px', fontSize: 12 }}
                          value={isHw ? 'hw' : 'sw'}
                          onChange={(e) => {
                            const hw = e.target.value === 'hw';
                            void patchDraft({
                              device_assignments: {
                                video_outputs: {
                                  ...config.device_assignments.video_outputs,
                                  [d.id]: {
                                    output_id: vo?.output_id || d.output_id || d.id,
                                    allow_clone: Boolean(vo?.allow_clone),
                                    cloned_outputs: vo?.cloned_outputs || [],
                                    hardware_cursor: hw,
                                  },
                                },
                              },
                            });
                          }}
                        >
                          <option value="hw">{t('ext.cursor_hw')}</option>
                          <option value="sw">{t('ext.cursor_sw')}</option>
                        </select>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>{t('ext.cursor_note')}</p>
          </div>
        </div>
      </section>

      {/* 3. Virtual Displays & Split-Monitor Configurator */}
      <section className="group-box" data-testid="ext-vdisp-section">
        <h3 className="group-box-title">
          <span className="row-wrap">
            <IconSplit size={16} />
            <span>{t('ext.vdisp_title')}</span>
          </span>
        </h3>

        <div className="grid-2" style={{ marginTop: 8 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="row-wrap">
              <label style={{ fontSize: 12, fontWeight: 600 }}>{t('ext.split_source')}</label>
              <select className="select" value={splitSource} onChange={(e) => setSplitSource(e.target.value)}>
                {physicalDisplays.map((d) => (
                  <option key={d.id} value={d.output_id || d.id}>
                    {d.surface_code} — {d.friendly_name || d.name} ({d.resolution || '1920x1080'})
                  </option>
                ))}
              </select>
            </div>
            <div className="row-wrap">
              <label style={{ fontSize: 12, fontWeight: 600 }}>{t('ext.split_layout')}</label>
              <select
                className="select"
                value={splitLayout}
                onChange={(e) => setSplitLayout(e.target.value as '2x1' | '1x2' | '2x2')}
                data-testid="select-split-layout"
              >
                <option value="2x1">2x1 (Left / Right)</option>
                <option value="1x2">1x2 (Top / Bottom)</option>
                <option value="2x2">2x2 (Quad 4-Seat)</option>
              </select>
              <label className="checkbox-row">
                <input type="checkbox" checked={splitBorders} onChange={(e) => setSplitBorders(e.target.checked)} />
                <span>{t('ext.split_borders')}</span>
              </label>
            </div>
            <div className="row-wrap">
              <button type="button" className="btn btn--sm btn--primary" onClick={() => handleApplySplit(true)} data-testid="btn-apply-split">
                {t('ext.split_apply')}
              </button>
              <button type="button" className="btn btn--sm" onClick={() => handleApplySplit(false)}>
                {t('ext.split_disable')}
              </button>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="row-wrap">
              <label style={{ fontSize: 12 }}>{t('ext.vdisp_width')}</label>
              <input className="input" type="number" style={{ width: 76 }} value={vWidth} onChange={(e) => setVWidth(Number(e.target.value))} />
              <label style={{ fontSize: 12 }}>{t('ext.vdisp_height')}</label>
              <input className="input" type="number" style={{ width: 76 }} value={vHeight} onChange={(e) => setVHeight(Number(e.target.value))} />
              <label style={{ fontSize: 12 }}>{t('ext.vdisp_hz')}</label>
              <input className="input" type="number" style={{ width: 58 }} value={vHz} onChange={(e) => setVHz(Number(e.target.value))} />
              <button type="button" className="btn btn--sm" onClick={handleAddVirtualDisplay} data-testid="btn-add-vdisp">
                + {t('ext.vdisp_add')}
              </button>
            </div>
            {(config.virtual_displays || []).length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                {(config.virtual_displays || []).map((vd) => (
                  <div key={vd.id} className="row-wrap" style={{ justifyContent: 'space-between', fontSize: 12 }}>
                    <span>
                      🖥 {vd.id}: <strong>{vd.width}x{vd.height}@{vd.refresh_hz}Hz</strong>
                    </span>
                    <button type="button" className="btn btn--sm" onClick={() => handleRemoveVirtualDisplay(vd.id)}>
                      {t('btn.delete')}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </section>

      {/* 4. USB Hub FSF Isolation & Audio Routing */}
      <section className="group-box" data-testid="ext-usb-audio-section">
        <h3 className="group-box-title">{t('ext.usb_audio_title')}</h3>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 7, margin: '8px 0 12px' }}>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(config.special_settings.usb_hub_auto_assign)}
              onChange={(e) => updateSpecial({ usb_hub_auto_assign: e.target.checked })}
            />
            <span>{t('ext.usb_auto_assign')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(config.special_settings.enableFSF ?? !config.special_settings.disableFSF)}
              onChange={(e) =>
                updateSpecial({ enableFSF: e.target.checked, disableFSF: !e.target.checked, usb_fsf_isolation: e.target.checked })
              }
            />
            <span>{t('ext.usb_fsf')}</span>
          </label>
        </div>

        <table className="HydraDesk-table">
          <thead>
            <tr>
              <th>{t('gen.col_seat')}</th>
              <th>{t('ext.audio_playback')}</th>
              <th>{t('ext.audio_capture')}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: seatCount }, (_, idx) => idx + 1).map((seatId) => {
              const wp = config.workplaces.find((w) => w.id === seatId);
              return (
                <tr key={seatId}>
                  <td><strong>{wp?.name || `${t('wp.seat_prefix')} ${seatId}`}</strong></td>
                  <td>
                    <select
                      className="select"
                      style={{ width: '100%', fontSize: 12 }}
                      value={wp?.audio.default_render_id || ''}
                      onChange={(e) =>
                        updateWorkplace(seatId, (w) => ({
                          ...w,
                          audio: { ...w.audio, default_render_id: e.target.value },
                        }))
                      }
                    >
                      <option value="">—</option>
                      {audioRenders.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.friendly_name || a.name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <select
                      className="select"
                      style={{ width: '100%', fontSize: 12 }}
                      value={wp?.audio.default_capture_id || ''}
                      onChange={(e) =>
                        updateWorkplace(seatId, (w) => ({
                          ...w,
                          audio: { ...w.audio, default_capture_id: e.target.value },
                        }))
                      }
                    >
                      <option value="">—</option>
                      {audioCaptures.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.friendly_name || a.name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn btn--sm"
                      disabled={!wp?.audio.default_render_id}
                      onClick={() => {
                        if (!wp?.audio.default_render_id) return;
                        void api
                          .indicateDevice({ device_id: wp.audio.default_render_id, device_type: 'audio_render' })
                          .then(() => addToast('info', t('ext.audio_test')))
                          .catch(triggerError);
                      }}
                    >
                      🔊 {t('ext.audio_test')}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      {/* 5. Per-Seat Power Permissions, Auto-Start ({wpn}), Isolated Folder & Compatibility */}
      <section className="group-box" data-testid="ext-policy-section">
        <div className="group-box-title">
          <span>{t('ext.seat_policy_title')}</span>
          <select
            className="select"
            value={selectedSeatPolicy}
            onChange={(e) => setSelectedSeatPolicy(Number(e.target.value))}
          >
            {Array.from({ length: seatCount }, (_, idx) => idx + 1).map((n) => (
              <option key={n} value={n}>
                {config.workplaces.find((w) => w.id === n)?.name || `${t('wp.seat_prefix')} ${n}`}
              </option>
            ))}
          </select>
        </div>

        <div className="grid-2" style={{ marginTop: 10 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
            <div className="row-wrap" style={{ gap: 14 }}>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={activeSeat.power_permissions.allow_shutdown}
                  onChange={(e) =>
                    updateWorkplace(selectedSeatPolicy, (w) => ({
                      ...w,
                      power_permissions: { ...w.power_permissions, allow_shutdown: e.target.checked },
                    }))
                  }
                />
                <span>{t('ext.perm_shutdown')}</span>
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={activeSeat.power_permissions.allow_reboot}
                  onChange={(e) =>
                    updateWorkplace(selectedSeatPolicy, (w) => ({
                      ...w,
                      power_permissions: { ...w.power_permissions, allow_reboot: e.target.checked },
                    }))
                  }
                />
                <span>{t('ext.perm_reboot')}</span>
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={activeSeat.power_permissions.allow_sleep}
                  onChange={(e) =>
                    updateWorkplace(selectedSeatPolicy, (w) => ({
                      ...w,
                      power_permissions: { ...w.power_permissions, allow_sleep: e.target.checked },
                    }))
                  }
                />
                <span>{t('ext.perm_sleep')}</span>
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={activeSeat.power_permissions.allow_logoff}
                  onChange={(e) =>
                    updateWorkplace(selectedSeatPolicy, (w) => ({
                      ...w,
                      power_permissions: { ...w.power_permissions, allow_logoff: e.target.checked },
                    }))
                  }
                />
                <span>{t('ext.perm_logoff')}</span>
              </label>
            </div>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={Boolean(activeSeat.shared_pc_mode || config.special_settings.SharedPCMode)}
                onChange={(e) => {
                  updateWorkplace(selectedSeatPolicy, (w) => ({ ...w, shared_pc_mode: e.target.checked }));
                  updateSpecial({ SharedPCMode: e.target.checked });
                }}
              />
              <span>{t('ext.shared_pc_mode')}</span>
            </label>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={Boolean(config.special_settings.hide_lockscreen_power)}
                onChange={(e) => updateSpecial({ hide_lockscreen_power: e.target.checked })}
              />
              <span>{t('ext.hide_lock_power')}</span>
            </label>

            <div className="row-wrap">
              <label style={{ fontSize: 12 }}>{t('ext.isolated_folder')}:</label>
              <input
                className="input"
                style={{ flex: 1 }}
                placeholder={`C:\\Users\\Seat${selectedSeatPolicy}`}
                value={activeSeat.isolated_folder || ''}
                onChange={(e) => updateWorkplace(selectedSeatPolicy, (w) => ({ ...w, isolated_folder: e.target.value }))}
              />
            </div>

            <div className="row-wrap">
              <label style={{ fontSize: 12 }}>{t('ext.idle_timeout')}:</label>
              <input
                className="input"
                type="number"
                min={0}
                max={480}
                style={{ width: 84 }}
                value={activeSeat.session_timeout_min || 0}
                onChange={(e) =>
                  updateWorkplace(selectedSeatPolicy, (w) => ({
                    ...w,
                    session_timeout_min: Math.max(0, Number(e.target.value) || 0),
                  }))
                }
              />
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
            <label style={{ fontSize: 12, fontWeight: 600 }}>{t('ext.autostart_apps')}</label>
            <div className="row-wrap">
              <input
                className="input"
                style={{ flex: 1 }}
                placeholder={t('ext.autostart_placeholder')}
                value={newAutostartPath}
                onChange={(e) => setNewAutostartPath(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleAddAutostart()}
              />
              <button type="button" className="btn btn--sm" onClick={handleAddAutostart}>
                + {t('btn.add')}
              </button>
            </div>
            {activeSeat.autostart_apps.length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                {activeSeat.autostart_apps.map((entry, idx) => {
                  const label = typeof entry === 'string' ? entry : `${entry.path}${entry.args ? ` ${entry.args}` : ''}`;
                  return (
                    <div key={idx} className="row-wrap" style={{ justifyContent: 'space-between', fontSize: 12 }}>
                      <code style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{label}</code>
                      <button type="button" className="btn btn--sm" onClick={() => handleRemoveAutostart(idx)}>
                        ✕
                      </button>
                    </div>
                  );
                })}
              </div>
            )}

            <div style={{ borderTop: '1px solid var(--border-subtle)', paddingTop: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={Boolean(config.special_settings.steamMulti ?? true)}
                  onChange={(e) => updateSpecial({ steamMulti: e.target.checked })}
                />
                <span>{t('ext.steam_multi')}</span>
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={Boolean(config.special_settings.sandbox_gaming_compat)}
                  onChange={(e) => updateSpecial({ sandbox_gaming_compat: e.target.checked })}
                />
                <span>{t('ext.sandbox_compat')}</span>
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={Boolean(config.special_settings.sameuser0)}
                  onChange={(e) => updateSpecial({ sameuser0: e.target.checked })}
                />
                <span>{t('ext.sameuser0')}</span>
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={Boolean(config.general.windows_update_guard || config.general.block_windows_updates)}
                  onChange={(e) =>
                    void patchDraft({
                      general: { windows_update_guard: e.target.checked, block_windows_updates: e.target.checked },
                    })
                  }
                />
                <span>{t('ext.win_update_guard')}</span>
              </label>
            </div>
          </div>
        </div>
      </section>

      {/* 6. Hotkeys & 7. Special / Experimental / Log Viewer */}
      <div className="grid-2">
        <section className="group-box" data-testid="ext-hotkeys-section">
          <h3 className="group-box-title">{t('ext.hotkeys_title')}</h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 8 }}>
            <div className="row-wrap" style={{ justifyContent: 'space-between' }}>
              <span>{t('ext.hk_switch')}</span>
              <div className="row-wrap">
                <kbd className="input" style={{ padding: '3px 8px', fontWeight: 700 }}>
                  {config.hotkeys.switch_input_enabled
                    ? `${(config.hotkeys.switch_input_modifiers || ['Ctrl']).join('+')} + ${config.hotkeys.switch_input_key}`
                    : t('modal.hotkey.disabled')}
                </kbd>
                <button type="button" className="btn btn--sm" onClick={() => openModal({ type: 'hotkey' })} data-testid="btn-open-hotkey-modal">
                  {t('ext.hk_change')}
                </button>
                <button
                  type="button"
                  className="btn btn--sm"
                  onClick={() =>
                    void api
                      .switchInput()
                      .then(() => addToast('info', 'Ctrl+F12'))
                      .catch(triggerError)
                  }
                >
                  {t('ext.hk_test_switch')}
                </button>
              </div>
            </div>

            <div className="row-wrap" style={{ justifyContent: 'space-between' }}>
              <span>{t('ext.hk_lock')}</span>
              <input
                className="input"
                style={{ width: 150 }}
                value={config.hotkeys.lock_input_combo}
                onChange={(e) =>
                  void patchDraft({ hotkeys: { ...config.hotkeys, lock_input_combo: e.target.value } })
                }
              />
            </div>

            <div className="row-wrap" style={{ justifyContent: 'space-between' }}>
              <span>{t('ext.hk_emergency')}</span>
              <input
                className="input"
                style={{ width: 150 }}
                value={config.hotkeys.emergency_reset_combo}
                onChange={(e) =>
                  void patchDraft({ hotkeys: { ...config.hotkeys, emergency_reset_combo: e.target.value } })
                }
              />
            </div>
          </div>
        </section>

        <section className="group-box" data-testid="ext-advanced-logs-section">
          <div className="group-box-title">
            <span>{t('ext.adv_title')}</span>
            <div className="row-wrap">
              <button type="button" className="btn btn--sm" onClick={() => openModal({ type: 'experimental' })}>
                <IconWarning size={13} />
                <span>{t('sysmenu.experimental')}</span>
              </button>
              <button type="button" className="btn btn--sm" onClick={() => openModal({ type: 'special' })}>
                <IconGear size={13} />
                <span>{t('sysmenu.special')}</span>
              </button>
              <button type="button" className="btn btn--sm" onClick={() => openModal({ type: 'log_filter' })}>
                <span>📋</span>
              </button>
            </div>
          </div>

          <div className="row-wrap" style={{ justifyContent: 'space-between', margin: '8px 0 6px' }}>
            <select
              className="select"
              style={{ fontSize: 12 }}
              value={logLevelFilter}
              onChange={(e) => {
                setLogLevelFilter(e.target.value);
                loadLogs(e.target.value);
              }}
            >
              <option value="TRACE">TRACE</option>
              <option value="DEBUG">DEBUG</option>
              <option value="INFO">INFO</option>
              <option value="WARN">WARN</option>
              <option value="ERROR">ERROR</option>
            </select>
            <button type="button" className="btn btn--sm" onClick={() => loadLogs()}>
              <IconRefresh size={13} />
              <span>{t('ext.logs_refresh')}</span>
            </button>
          </div>

          <div
            style={{
              maxHeight: 130,
              overflowY: 'auto',
              background: 'var(--bg-input)',
              border: '1px solid var(--border-default)',
              borderRadius: 'var(--radius-sm)',
              padding: 6,
              fontFamily: 'Consolas, monospace',
              fontSize: 11,
            }}
          >
            {logs.length === 0 ? (
              <div style={{ color: 'var(--text-muted)' }}>—</div>
            ) : (
              logs.slice(0, 30).map((log, i) => (
                <div key={log.id ?? i} style={{ marginBottom: 2 }}>
                  <span style={{ color: 'var(--text-muted)' }}>{log.ts?.slice(11, 19) || ''}</span>{' '}
                  <strong>[{log.level}]</strong> {log.message}
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  );
};
