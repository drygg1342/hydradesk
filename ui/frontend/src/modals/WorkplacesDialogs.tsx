import React, { useState } from 'react';
import { api } from '../api/client';
import type { HardwareDevice } from '../api/types';
import { HydraMonitorGraphic } from '../components/HydraLogo';
import { useApp } from '../state/AppContext';

const PROHIBITED_HOTKEYS = new Set([
  'C', 'V', 'X', 'Z', 'A', 'S', 'P', 'F4', 'TAB', 'ESCAPE', 'ESC', 'DELETE', 'DEL',
]);

/* ==================== 1. Video Outputs & Cloning (gui_monitorconnection) ==================== */
export const VideoOutDialog: React.FC<{ device: HardwareDevice }> = ({ device }) => {
  const { config, hardware, patchDraft, closeModal, triggerError, t } = useApp();
  const existing = config.device_assignments.video_outputs?.[device.id];
  const gpuDisplays = hardware.devices.filter(
    (d) =>
      d.device_class === 'display' &&
      (d.gpu_name === device.gpu_name || d.adapter_index === device.adapter_index)
  );

  const [selectedOutputs, setSelectedOutputs] = useState<string[]>(() => {
    const primary = existing?.output_id || device.output_id || device.id;
    return Array.from(new Set([primary, ...(existing?.cloned_outputs || [])]));
  });
  const [allowClone, setAllowClone] = useState<boolean>(Boolean(existing?.allow_clone));

  const toggleOutput = (outId: string) => {
    if (!allowClone) {
      setSelectedOutputs([outId]);
      return;
    }
    setSelectedOutputs((prev) => {
      if (prev.includes(outId)) {
        return prev.length > 1 ? prev.filter((x) => x !== outId) : prev;
      }
      return [...prev, outId];
    });
  };

  const handleSave = async () => {
    const primary = selectedOutputs[0] || device.output_id || device.id;
    const cloned = allowClone ? selectedOutputs.slice(1) : [];
    try {
      await api.setDeviceVideoOutputs({
        surface_id: device.id,
        output_id: primary,
        allow_clone: allowClone,
        cloned_outputs: cloned,
        hardware_cursor: existing?.hardware_cursor,
      });
      await patchDraft({
        device_assignments: {
          video_outputs: {
            ...config.device_assignments.video_outputs,
            [device.id]: {
              output_id: primary,
              allow_clone: allowClone,
              cloned_outputs: cloned,
              hardware_cursor: existing?.hardware_cursor,
            },
          },
        },
      });
      closeModal();
    } catch (err) {
      triggerError(err);
    }
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-video-outputs">
        <div className="modal-header">
          <h3 className="modal-title">🖥 {t('modal.video.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div style={{ display: 'flex', gap: 18, alignItems: 'flex-start' }}>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
              <HydraMonitorGraphic surfaceCode={device.surface_code || '1.1'} />
              <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{device.gpu_name || 'GPU'}</div>
            </div>
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 8 }}>
              {gpuDisplays.map((out) => {
                const outId = out.output_id || out.id;
                const checked = selectedOutputs.includes(outId);
                return (
                  <label
                    key={out.id}
                    className="checkbox-row"
                    style={{
                      padding: '6px 9px',
                      border: checked ? '1.5px solid var(--accent-primary)' : '1px solid var(--border-subtle)',
                      borderRadius: 'var(--radius-sm)',
                      fontWeight: checked ? 600 : 400,
                      background: checked ? 'var(--bg-tile-hover)' : 'var(--bg-panel)',
                    }}
                  >
                    <input type="checkbox" checked={checked} onChange={() => toggleOutput(outId)} />
                    <span>
                      {out.friendly_name || out.name} {out.output_type || ''}{' '}
                      {out.surface_code ? `(${t('modal.video.used_by', { code: out.surface_code })})` : ''}
                    </span>
                  </label>
                );
              })}

              <label className="checkbox-row" style={{ marginTop: 6 }}>
                <input type="checkbox" checked={allowClone} onChange={(e) => setAllowClone(e.target.checked)} />
                <span>{t('modal.video.allow_clone')}</span>
              </label>
            </div>
          </div>
          <div style={{ fontStyle: 'italic', fontSize: 12, color: 'var(--status-amber)' }}>
            ⚠ {t('modal.video.warning')}
          </div>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={() => void handleSave()}>{t('btn.save')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 2. CPU Core Affinity Modal ==================== */
export const CpuAffinityDialog: React.FC<{ workplaceId?: number }> = ({ workplaceId }) => {
  const { config, hardware, patchDraft, closeModal, t } = useApp();
  const logical = Math.max(2, hardware.cpu.logical_cores || 8);
  const seatCount = Math.max(2, Math.min(12, config.general.seat_count || 2));
  const seats = workplaceId ? [workplaceId] : Array.from({ length: seatCount }, (_, i) => i + 1);

  const [masks, setMasks] = useState<Record<number, number[]>>(() => {
    const m: Record<number, number[]> = {};
    for (const s of seats) {
      const wp = config.workplaces.find((w) => w.id === s);
      m[s] = wp && wp.cpu_affinity.length > 0 ? [...wp.cpu_affinity] : Array.from({ length: logical }, (_, i) => i);
    }
    return m;
  });

  const toggle = (s: number, core: number) => {
    setMasks((prev) => {
      const curr = prev[s] || [];
      const next = curr.includes(core) ? curr.filter((c) => c !== core) : [...curr, core].sort((a, b) => a - b);
      if (next.length === 0) return prev;
      return { ...prev, [s]: next };
    });
  };

  const handleSave = async () => {
    const updated = config.workplaces.map((w) => (masks[w.id] ? { ...w, cpu_affinity: masks[w.id] } : w));
    await patchDraft({ workplaces: updated }, (prev) => ({ ...prev, workplaces: updated }));
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-cpu-affinity">
        <div className="modal-header">
          <h3 className="modal-title">⚙ {t('ext.cpu_title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
            {t('ext.cpu_sub', { model: hardware.cpu.model, physical: hardware.cpu.physical_cores, logical })}
          </div>
          {seats.map((s) => (
            <div key={s} className="group-box">
              <div style={{ fontWeight: 600, marginBottom: 6 }}>
                {config.workplaces.find((w) => w.id === s)?.name || `${t('wp.seat_prefix')} ${s}`}
              </div>
              <div className="core-grid">
                {Array.from({ length: logical }, (_, c) => (
                  <button
                    key={c}
                    type="button"
                    className={`core-pill ${(masks[s] || []).includes(c) ? 'active' : ''}`}
                    onClick={() => toggle(s, c)}
                  >
                    CPU {c}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={() => void handleSave()}>{t('btn.ok')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 3. Input Switch Hotkey (gui_inputdevswitcher) ==================== */
export const HotkeyDialog: React.FC = () => {
  const { config, patchDraft, closeModal, t } = useApp();
  const [enabled, setEnabled] = useState(config.hotkeys.switch_input_enabled);
  const [keyVal, setKeyVal] = useState(config.hotkeys.switch_input_key || 'F12');
  const [errorMsg, setErrorMsg] = useState('');

  const handleKeyCapture = (e: React.KeyboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    if (['Control', 'Shift', 'Alt', 'Meta'].includes(e.key)) return;
    const norm = e.key.length === 1 ? e.key.toUpperCase() : e.key.toUpperCase();
    if (PROHIBITED_HOTKEYS.has(norm)) {
      setErrorMsg(t('modal.hotkey.prohibited', { key: norm }));
      return;
    }
    setErrorMsg('');
    setEnabled(true);
    setKeyVal(e.key.length === 1 ? e.key.toUpperCase() : e.key);
  };

  const handleOk = async () => {
    await patchDraft(
      {
        hotkeys: {
          ...config.hotkeys,
          switch_input_enabled: enabled,
          switch_input_modifiers: ['Ctrl'],
          switch_input_key: enabled ? keyVal : '',
        },
      },
      (prev) => ({
        ...prev,
        hotkeys: {
          ...prev.hotkeys,
          switch_input_enabled: enabled,
          switch_input_modifiers: ['Ctrl'],
          switch_input_key: enabled ? keyVal : '',
        },
      })
    );
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-hotkey">
        <div className="modal-header">
          <h3 className="modal-title">⌨ {t('modal.hotkey.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <p style={{ margin: 0, fontSize: 12.5 }}>{t('modal.hotkey.desc')}</p>
          <div className="callout callout--warn" style={{ fontWeight: 600, fontSize: 12 }}>
            {t('modal.hotkey.warn')}
          </div>
          <div className="row-wrap" style={{ justifyContent: 'center', padding: '6px 0' }}>
            <strong style={{ fontSize: 15 }}>Ctrl +</strong>
            <input
              className="input"
              style={{ width: 150, textAlign: 'center', fontWeight: 700 }}
              readOnly
              value={enabled ? keyVal : t('modal.hotkey.disabled')}
              placeholder={t('modal.hotkey.press_key')}
              onKeyDown={handleKeyCapture}
              data-testid="hotkey-capture-input"
            />
          </div>
          {errorMsg && (
            <div style={{ color: 'var(--status-red)', fontSize: 12, fontWeight: 600 }} data-testid="hotkey-error">
              {errorMsg}
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button
            type="button"
            className="btn"
            onClick={() => {
              setEnabled(false);
              setKeyVal('');
              setErrorMsg('');
            }}
            data-testid="hotkey-btn-reset"
          >
            {t('btn.reset')}
          </button>
          <button type="button" className="btn btn--primary" onClick={() => void handleOk()} data-testid="hotkey-btn-ok">
            {t('btn.ok')}
          </button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 4. Workplace Panel View Settings (gui_termviewsettings) ==================== */
export const TermViewDialog: React.FC = () => {
  const { config, patchDraft, closeModal, t } = useApp();
  const [vs, setVs] = useState({ ...config.view_settings });

  const handleOk = async () => {
    await patchDraft({ view_settings: vs }, (prev) => ({ ...prev, view_settings: vs }));
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-termview">
        <div className="modal-header">
          <h3 className="modal-title">🖼 {t('modal.termview.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div className="group-box">
            <div style={{ fontSize: 12.5, fontWeight: 600, marginBottom: 8 }}>
              {t('modal.termview.duration', { sec: vs.insert_indication_duration })}
            </div>
            <input
              type="range"
              min={2}
              max={20}
              step={2}
              value={vs.insert_indication_duration}
              onChange={(e) => setVs({ ...vs, insert_indication_duration: Number(e.target.value) })}
              style={{ width: '100%' }}
              data-testid="termview-duration-slider"
            />
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: 'var(--text-muted)' }}>
              {[2, 4, 6, 8, 10, 12, 14, 16, 18, 20].map((v) => (
                <span key={v}>{v}s</span>
              ))}
            </div>
          </div>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={vs.show_displays_without_monitors}
              onChange={(e) => setVs({ ...vs, show_displays_without_monitors: e.target.checked })}
            />
            <span>{t('modal.termview.no_mon')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={vs.show_shared_devices_in_seats}
              onChange={(e) => setVs({ ...vs, show_shared_devices_in_seats: e.target.checked })}
            />
            <span>{t('modal.termview.show_common')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={vs.auto_scale_icons}
              onChange={(e) => setVs({ ...vs, auto_scale_icons: e.target.checked })}
            />
            <span>{t('modal.termview.scale_icons')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={vs.align_workplaces}
              onChange={(e) => setVs({ ...vs, align_workplaces: e.target.checked })}
            />
            <span>{t('modal.termview.align_wp')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(vs.whole_details_mode)}
              onChange={(e) => setVs({ ...vs, whole_details_mode: e.target.checked })}
            />
            <span>{t('modal.termview.whole_details')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={vs.confirm_drag_drop}
              onChange={(e) => setVs({ ...vs, confirm_drag_drop: e.target.checked })}
            />
            <span>{t('modal.termview.confirm_dnd')}</span>
          </label>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={() => void handleOk()}>{t('btn.ok')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 5. Device Assignment Dialog (gui_settermtodev) ==================== */
export const DeviceAssignDialog: React.FC<{ device: HardwareDevice }> = ({ device }) => {
  const { config, assignDeviceAction, closeModal, t } = useApp();
  const seatCount = Math.max(2, Math.min(12, config.general.seat_count || 2));
  const seats = Array.from({ length: seatCount }, (_, i) => i + 1);

  const initExclusive = config.device_assignments.exclusive[device.id] ?? 0;
  const initShared = config.device_assignments.shared[device.id];

  const [selectedSeat, setSelectedSeat] = useState<number>(initExclusive);
  const [selectedSeats, setSelectedSeats] = useState<number[]>(() => {
    if (initShared) return initShared.length === 0 ? seats : initShared;
    if (initExclusive > 0) return [initExclusive];
    return [];
  });

  const allChecked = device.shareable && selectedSeats.length === seats.length;

  const handleOk = async () => {
    if (!device.shareable) {
      await assignDeviceAction({ device_id: device.id, mode: 'exclusive', seat_id: selectedSeat });
    } else if (selectedSeats.length === 0) {
      await assignDeviceAction({ device_id: device.id, mode: 'exclusive', seat_id: 0 });
    } else if (selectedSeats.length === 1) {
      await assignDeviceAction({ device_id: device.id, mode: 'exclusive', seat_id: selectedSeats[0] });
    } else if (selectedSeats.length === seats.length) {
      await assignDeviceAction({ device_id: device.id, mode: 'shared', seat_ids: 'all' });
    } else {
      await assignDeviceAction({ device_id: device.id, mode: 'shared', seat_ids: selectedSeats });
    }
    closeModal();
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-device-assign">
        <div className="modal-header">
          <h3 className="modal-title">{t('modal.devassign.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div style={{ fontWeight: 600 }}>{device.friendly_name || device.name}</div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
            {!device.shareable ? (
              <>
                <label className="checkbox-row">
                  <input
                    type="radio"
                    name="excl-seat"
                    checked={selectedSeat === 0}
                    onChange={() => setSelectedSeat(0)}
                  />
                  <span>{t('modal.devassign.to_none')}</span>
                </label>
                {seats.map((s) => (
                  <label key={s} className="checkbox-row">
                    <input
                      type="radio"
                      name="excl-seat"
                      checked={selectedSeat === s}
                      onChange={() => setSelectedSeat(s)}
                    />
                    <span>{config.workplaces.find((w) => w.id === s)?.name || `${t('wp.seat_prefix')} ${s}`}</span>
                  </label>
                ))}
              </>
            ) : (
              <>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={allChecked}
                    onChange={(e) => setSelectedSeats(e.target.checked ? seats : [])}
                  />
                  <strong>{t('modal.devassign.to_all')}</strong>
                </label>
                {seats.map((s) => (
                  <label key={s} className="checkbox-row" style={{ paddingLeft: 12 }}>
                    <input
                      type="checkbox"
                      checked={selectedSeats.includes(s)}
                      onChange={(e) =>
                        setSelectedSeats((prev) =>
                          e.target.checked ? [...prev, s].sort((a, b) => a - b) : prev.filter((x) => x !== s)
                        )
                      }
                    />
                    <span>{config.workplaces.find((w) => w.id === s)?.name || `${t('wp.seat_prefix')} ${s}`}</span>
                  </label>
                ))}
              </>
            )}
          </div>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={() => void handleOk()}>{t('btn.ok')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 6. Confirm Device Destination (gui_selectdevdialog) ==================== */
export const DragConfirmDialog: React.FC<{
  devices: HardwareDevice[];
  targetType: 'seat' | 'system' | 'common';
  targetSeatId?: number;
  onConfirm: (selectedIds: string[]) => void;
}> = ({ devices, targetType, targetSeatId, onConfirm }) => {
  const { config, closeModal, t } = useApp();
  const [checked, setChecked] = useState<Set<string>>(() => new Set(devices.map((d) => d.id)));

  const targetText =
    targetType === 'system'
      ? t('wp.system')
      : targetType === 'common'
        ? t('wp.assigned_all')
        : `${t('wp.seat_prefix')} ${targetSeatId}`;

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-drag-confirm">
        <div className="modal-header">
          <h3 className="modal-title">{t('modal.dragconfirm.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <p style={{ margin: 0, fontSize: 12.5 }}>{t('modal.dragconfirm.intro')}</p>
          <table className="HydraDesk-table">
            <thead>
              <tr>
                <th>{t('modal.dragconfirm.col_dev')}</th>
                <th>{t('modal.dragconfirm.col_change')}</th>
              </tr>
            </thead>
            <tbody>
              {devices.map((d) => {
                const prevSeat = config.device_assignments.exclusive[d.id];
                const prevText = prevSeat ? `${t('wp.seat_prefix')} ${prevSeat}` : t('wp.system');
                return (
                  <tr key={d.id}>
                    <td>
                      <label className="checkbox-row">
                        <input
                          type="checkbox"
                          checked={checked.has(d.id)}
                          onChange={(e) =>
                            setChecked((prev) => {
                              const next = new Set(prev);
                              if (e.target.checked) next.add(d.id);
                              else next.delete(d.id);
                              return next;
                            })
                          }
                        />
                        <span>{d.friendly_name || d.name}</span>
                      </label>
                    </td>
                    <td>
                      {prevText} <strong>=&gt; {targetText}</strong>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="modal-footer">
          <button
            type="button"
            className="btn btn--primary"
            onClick={() => {
              onConfirm(Array.from(checked));
              closeModal();
            }}
          >
            {t('btn.ok')}
          </button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 7. Device Info & Custom Icon Picker ==================== */
export const DeviceInfoDialog: React.FC<{ device: HardwareDevice }> = ({ device }) => {
  const { closeModal, t } = useApp();
  const rows: Array<[string, string]> = [
    ['Name', device.friendly_name || device.name],
    ['Class', device.device_class],
    ['ID', device.id],
    ['PnP Instance ID', device.pnp_id || '—'],
    ['VID / PID', device.vid_pid || '—'],
    ['ContainerID', device.container_id || '—'],
    ['Parent USB Hub', device.parent_hub_id || '—'],
    ['GPU / Output', device.gpu_name ? `${device.gpu_name} (${device.output_type || ''})` : '—'],
    ['Resolution', device.resolution ? `${device.resolution} @ ${device.refresh_hz || 60}Hz` : '—'],
    ['Status', device.connected ? t('dev.connected') : t('dev.disconnected')],
  ];

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-device-info">
        <div className="modal-header">
          <h3 className="modal-title">ℹ {t('modal.devinfo.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <table className="HydraDesk-table">
            <tbody>
              {rows.map(([k, v]) => (
                <tr key={k}>
                  <td style={{ fontWeight: 600, width: 150 }}>{k}</td>
                  <td className="selectable" style={{ fontFamily: 'Consolas, monospace', fontSize: 12, wordBreak: 'break-all' }}>
                    {v}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={closeModal}>{t('btn.close')}</button>
        </div>
      </div>
    </div>
  );
};

export const CustomIconDialog: React.FC<{ device: HardwareDevice }> = ({ device }) => {
  const { config, patchDraft, closeModal, addToast, triggerError, t } = useApp();
  const [preview, setPreview] = useState<string>(config.device_assignments.custom_icons?.[device.id] || '');
  const [fileName, setFileName] = useState('custom.png');

  const handleFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') setPreview(reader.result);
    };
    reader.readAsDataURL(file);
  };

  const handleSave = async () => {
    try {
      await api.setDeviceCustomIcon({ device_id: device.id, icon_name: fileName, data_url: preview });
      const nextIcons = { ...(config.device_assignments.custom_icons || {}) };
      if (preview) nextIcons[device.id] = preview;
      else delete nextIcons[device.id];
      await patchDraft({ device_assignments: { custom_icons: nextIcons } });
      addToast('success', t('modal.customicon.title'));
      closeModal();
    } catch (err) {
      triggerError(err);
    }
  };

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--narrow" onClick={(e) => e.stopPropagation()} data-testid="modal-custom-icon">
        <div className="modal-header">
          <h3 className="modal-title">🖼 {t('modal.customicon.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>
        <div className="modal-body">
          <div style={{ fontWeight: 600 }}>{device.friendly_name || device.name}</div>
          <input type="file" accept="image/png,image/svg+xml,image/jpeg" onChange={handleFile} />
          {preview && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <img src={preview} alt="preview" style={{ width: 48, height: 48, objectFit: 'contain', border: '1px solid var(--border-default)', padding: 4 }} />
              <button type="button" className="btn btn--sm" onClick={() => setPreview('')}>{t('btn.reset')}</button>
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn--primary" onClick={() => void handleSave()}>{t('btn.save')}</button>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};
