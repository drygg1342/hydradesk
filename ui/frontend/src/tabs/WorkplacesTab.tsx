import React, { useMemo, useState } from 'react';
import { api } from '../api/client';
import type { DeviceClass, HardwareDevice } from '../api/types';
import { ContextMenu, type ContextMenuItem } from '../components/ContextMenu';
import { DeviceTile } from '../components/DeviceTile';
import {
  IconCpu,
  IconDiff,
  IconFolder,
  IconGear,
  IconGlobe,
  IconInfo,
  IconLock,
  IconMenu,
  IconPlay,
  IconRefresh,
  IconSplit,
  IconUser,
  IconWarning,
  IconWorkplaces,
} from '../components/Icons';
import { useApp } from '../state/AppContext';
import { computeGpuConflictDeviceIds, getHubLockedParentSeat } from '../state/defaults';

interface OpenMenuState {
  x: number;
  y: number;
  items: ContextMenuItem[];
  testId: string;
}

export const WorkplacesTab: React.FC = () => {
  const {
    config,
    hardware,
    status,
    activeDeviceIds,
    hotplugDeviceIds,
    patchDraft,
    assignDeviceAction,
    refreshHardware,
    toggleHydraEnabled,
    openModal,
    setActiveTab,
    addToast,
    triggerError,
    resetAllSettings,
    t,
  } = useApp();

  const [commonExpanded, setCommonExpanded] = useState(true);
  const [inventoryFilter, setInventoryFilter] = useState(false);
  const [selectedDetailsTarget, setSelectedDetailsTarget] = useState<'system' | number>(1);
  const [editingSeatId, setEditingSeatId] = useState<number | null>(null);
  const [editingName, setEditingName] = useState('');
  const [draggingDevice, setDraggingDevice] = useState<HardwareDevice | null>(null);
  const [dragOverZone, setDragOverZone] = useState<string | null>(null);
  const [openMenu, setOpenMenu] = useState<OpenMenuState | null>(null);
  const [tooltip, setTooltip] = useState<{ x: number; y: number; text: string } | null>(null);

  const seatCount = Math.max(2, Math.min(12, config.general.seat_count || 2));
  const exclusiveMap = config.device_assignments.exclusive || {};
  const sharedMap = config.device_assignments.shared || {};
  const customIcons = config.device_assignments.custom_icons || {};
  const viewSettings = config.view_settings;
  const compactIcons = !viewSettings.auto_scale_icons || config.general.interface_style === 'compact';

  const visibleDevices = useMemo(() => {
    return hardware.devices.filter((d) => {
      if (d.device_class === 'video_adapter') return false;
      if (d.device_class === 'display' && !d.connected && !viewSettings.show_displays_without_monitors) {
        return false;
      }
      return true;
    });
  }, [hardware.devices, viewSettings.show_displays_without_monitors]);

  const gpuConflictIds = useMemo(
    () => computeGpuConflictDeviceIds(hardware.devices, exclusiveMap),
    [hardware.devices, exclusiveMap]
  );

  const getDeviceAssignmentLabel = (dev: HardwareDevice): string => {
    const hubSeat = getHubLockedParentSeat(dev, hardware.devices, exclusiveMap);
    if (hubSeat) {
      return `${t('wp.seat_prefix')} ${hubSeat} (USB)`;
    }
    const excl = exclusiveMap[dev.id];
    if (excl && excl > 0) {
      const wp = config.workplaces.find((w) => w.id === excl);
      return wp?.name || `${t('wp.seat_prefix')} ${excl}`;
    }
    const sh = sharedMap[dev.id];
    if (sh) {
      if (sh.length === 0 || sh.length >= seatCount) return t('wp.assigned_all');
      return t('wp.assigned_multi', { list: sh.join(', ') });
    }
    return t('wp.assigned_none');
  };

  // Partition devices into System unassigned, Common shared, and Seat 1..N
  const { unassignedDevices, commonDevices, seatDevicesMap } = useMemo(() => {
    const unassigned: HardwareDevice[] = [];
    const common: HardwareDevice[] = [];
    const seatMap = new Map<number, HardwareDevice[]>();
    for (let i = 1; i <= seatCount; i++) seatMap.set(i, []);

    for (const dev of visibleDevices) {
      const hubSeat = getHubLockedParentSeat(dev, hardware.devices, exclusiveMap);
      const excl = hubSeat ?? exclusiveMap[dev.id];
      const sh = sharedMap[dev.id];

      if (excl && excl >= 1 && excl <= seatCount) {
        seatMap.get(excl)?.push(dev);
      } else if (sh && Array.isArray(sh)) {
        const isAll = sh.length === 0 || sh.length >= seatCount;
        if (isAll || sh.length >= 2) {
          common.push(dev);
        }
        if (viewSettings.show_shared_devices_in_seats) {
          const targets = isAll ? Array.from({ length: seatCount }, (_, idx) => idx + 1) : sh;
          for (const sid of targets) {
            if (sid >= 1 && sid <= seatCount) seatMap.get(sid)?.push(dev);
          }
        } else if (!isAll && sh.length === 1 && sh[0] >= 1 && sh[0] <= seatCount) {
          seatMap.get(sh[0])?.push(dev);
        }
      } else {
        unassigned.push(dev);
      }
    }

    // Sort displays first inside each bucket (authentic HydraDesk layout)
    const orderRank = (cls: DeviceClass) =>
      cls === 'display' ? 0 : cls === 'keyboard' ? 1 : cls === 'mouse' ? 2 : cls === 'usb_hub' ? 3 : 4;
    const sorter = (a: HardwareDevice, b: HardwareDevice) =>
      orderRank(a.device_class) - orderRank(b.device_class) || a.name.localeCompare(b.name);

    unassigned.sort(sorter);
    common.sort(sorter);
    for (const list of seatMap.values()) list.sort(sorter);

    return { unassignedDevices: unassigned, commonDevices: common, seatDevicesMap: seatMap };
  }, [visibleDevices, hardware.devices, exclusiveMap, sharedMap, seatCount, viewSettings.show_shared_devices_in_seats]);

  const executeDrop = (dev: HardwareDevice, targetType: 'seat' | 'system' | 'common', targetSeatId?: number) => {
    if (targetType === 'common' && !dev.shareable) {
      addToast('warn', t('wp.exclusive_common_blocked'));
      return;
    }

    // Check if composite siblings or paired USB 3.0+2.0 hub should trigger Confirm Device Destination dialog
    const relatedIds = new Set<string>([dev.id]);
    if (dev.paired_hub_id) relatedIds.add(dev.paired_hub_id);
    if (Array.isArray(dev.sibling_device_ids)) {
      dev.sibling_device_ids.forEach((sid) => relatedIds.add(sid));
    }
    const relatedDevices = hardware.devices.filter((d) => relatedIds.has(d.id));

    const performAssign = (ids: string[]) => {
      if (targetType === 'system') {
        void assignDeviceAction({ device_ids: ids, device_id: ids[0], mode: 'exclusive', seat_id: 0 });
      } else if (targetType === 'common') {
        void assignDeviceAction({ device_ids: ids, device_id: ids[0], mode: 'shared', seat_ids: 'all' });
      } else if (targetSeatId) {
        void assignDeviceAction({
          device_ids: ids,
          device_id: ids[0],
          mode: 'exclusive',
          seat_id: targetSeatId,
        });
      }
    };

    if (viewSettings.confirm_drag_drop && relatedDevices.length > 1) {
      openModal({
        type: 'drag_confirm',
        devices: relatedDevices,
        targetType,
        targetSeatId,
        onConfirm: (selectedIds) => {
          if (selectedIds.length > 0) performAssign(selectedIds);
        },
      });
    } else {
      performAssign([dev.id]);
    }
  };

  const handleDragStart = (e: React.DragEvent, dev: HardwareDevice) => {
    setDraggingDevice(dev);
    setTooltip(null);
    e.dataTransfer.setData('text/plain', dev.id);
    e.dataTransfer.effectAllowed = 'move';
  };

  const handleDragOver = (e: React.DragEvent, zoneKey: string, allowed: boolean) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = allowed ? 'move' : 'none';
    setDragOverZone(zoneKey);
  };

  const handleDropOnZone = (e: React.DragEvent, targetType: 'seat' | 'system' | 'common', targetSeatId?: number) => {
    e.preventDefault();
    setDragOverZone(null);
    const devId = e.dataTransfer.getData('text/plain') || draggingDevice?.id;
    setDraggingDevice(null);
    const dev = hardware.devices.find((d) => d.id === devId);
    if (!dev) return;
    executeDrop(dev, targetType, targetSeatId);
  };

  // System Context Menu (14 authentic HydraDesk items from SPEC.md §4.3)
  const openSystemContextMenu = (x: number, y: number) => {
    const runTool = (tool: string) =>
      void api.openSystemTool(tool).catch((err) => triggerError(err));

    setOpenMenu({
      x,
      y,
      testId: 'system-context-menu',
      items: [
        {
          id: 'view_settings',
          label: t('sysmenu.view_settings'),
          icon: <IconFolder size={14} />,
          onClick: () => openModal({ type: 'term_view' }),
        },
        { id: 'sep1', separator: true },
        { id: 'users', label: t('sysmenu.users'), icon: <IconUser size={14} />, onClick: () => runTool('netplwiz') },
        { id: 'displays', label: t('sysmenu.displays'), icon: <IconWorkplaces size={14} />, onClick: () => runTool('ms-settings:display') },
        { id: 'netconn', label: t('sysmenu.netconn'), icon: <IconGlobe size={14} />, onClick: () => runTool('ncpa.cpl') },
        { id: 'devmgr', label: t('sysmenu.devmgr'), icon: <IconGear size={14} />, onClick: () => runTool('devmgmt.msc') },
        { id: 'sep2', separator: true },
        { id: 'cpu', label: t('sysmenu.cpu'), icon: <IconCpu size={14} />, onClick: () => openModal({ type: 'cpu_affinity' }) },
        { id: 'hotkey', label: t('sysmenu.hotkey'), icon: <span>⌨</span>, onClick: () => openModal({ type: 'hotkey' }) },
        { id: 'experimental', label: t('sysmenu.experimental'), icon: <IconWarning size={14} />, onClick: () => openModal({ type: 'experimental' }) },
        {
          id: 'clean_lic',
          label: t('sysmenu.clean_lic'),
          icon: <span>🧹</span>,
          onClick: () => {
            void api
              .clearLicense()
              .then(() => {
                addToast('info', t('sysmenu.clean_lic'));
                openModal({ type: 'license_history' });
              })
              .catch(triggerError);
          },
        },
        { id: 'special', label: t('sysmenu.special'), icon: <IconWarning size={14} />, onClick: () => openModal({ type: 'special' }) },
        { id: 'log_filter', label: t('sysmenu.log_filter'), icon: <span>📋</span>, onClick: () => openModal({ type: 'log_filter' }) },
        { id: 'compare_diff', label: t('sysmenu.compare_diff'), icon: <IconDiff size={14} />, onClick: () => openModal({ type: 'diff' }) },
        { id: 'check_updates', label: t('sysmenu.check_updates'), icon: <IconRefresh size={14} />, onClick: () => openModal({ type: 'check_updates' }) },
        {
          id: 'reset',
          label: t('sysmenu.reset'),
          icon: <span>↺</span>,
          danger: true,
          onClick: () => void resetAllSettings(),
        },
      ],
    });
  };

  // Workplace Context Menu (all 8 authentic actions from SPEC.md §4.4)
  const openWorkplaceContextMenu = (x: number, y: number, seatId: number) => {
    const wp = config.workplaces.find((w) => w.id === seatId);
    const live = status.workplace_states[seatId];
    const isRunning = live?.state === 'running' || (status.workplaces_running && seatId <= seatCount);
    const isLocked = Boolean(live?.input_locked || wp?.input_locked);
    const isCurrentSeat = seatId === (status.current_workplace || 1);

    setOpenMenu({
      x,
      y,
      testId: `workplace-menu-${seatId}`,
      items: [
        {
          id: 'rename',
          label: t('wpmenu.rename'),
          icon: <span>✎</span>,
          onClick: () => {
            setEditingSeatId(seatId);
            setEditingName(wp?.name || `${t('wp.seat_prefix')} ${seatId}`);
          },
        },
        {
          id: 'user',
          label: t('wpmenu.user'),
          icon: <IconUser size={14} />,
          onClick: () => openModal({ type: 'login', workplaceId: seatId }),
        },
        {
          id: 'ip',
          label: t('wpmenu.ip'),
          icon: <IconGlobe size={14} />,
          onClick: () => openModal({ type: 'ip_assign', workplaceId: seatId }),
        },
        {
          id: 'cpu',
          label: t('wpmenu.cpu'),
          icon: <IconCpu size={14} />,
          onClick: () => openModal({ type: 'cpu_affinity', workplaceId: seatId }),
        },
        {
          id: 'autostart',
          label: t('wpmenu.autostart'),
          icon: <span>🚀</span>,
          onClick: () => setActiveTab('extended'),
        },
        {
          id: 'power',
          label: t('wpmenu.power'),
          icon: <span>⏻</span>,
          onClick: () => setActiveTab('extended'),
        },
        {
          id: 'lock',
          label: isLocked ? t('wpmenu.unlock') : t('wpmenu.lock'),
          icon: <IconLock size={14} />,
          onClick: () =>
            void api
              .lockWorkplace(seatId, !isLocked)
              .then(() => addToast('info', `${t('wp.seat_prefix')} ${seatId}: ${!isLocked ? t('wpmenu.lock') : t('wpmenu.unlock')}`))
              .catch(triggerError),
        },
        { id: 'sep-wp', separator: true },
        isRunning
          ? {
              id: 'relogin',
              label: t('wpmenu.relogin'),
              icon: <IconPlay size={14} />,
              disabled: isCurrentSeat,
              onClick: () =>
                void api
                  .reloginWorkplace(seatId)
                  .then(() => addToast('info', `${t('wpmenu.relogin')}: #${seatId}`))
                  .catch(triggerError),
            }
          : {
              id: 'start',
              label: t('wpmenu.start'),
              icon: <IconPlay size={14} />,
              onClick: () =>
                void api
                  .startWorkplace(seatId)
                  .then(() => addToast('success', `${t('wp.seat_prefix')} ${seatId}: ${t('status.wp_running')}`))
                  .catch(triggerError),
            },
      ],
    });
  };

  // Device Right-Click Context Menu (all 7 HydraDesk actions from SPEC.md §4.5)
  const openDeviceContextMenu = (e: React.MouseEvent, dev: HardwareDevice) => {
    const canIndicate = ['display', 'audio_render', 'camera', 'keyboard', 'mouse', 'usb_hub'].includes(dev.device_class);
    const vo = config.device_assignments.video_outputs?.[dev.id];
    const hwCursorOn = Boolean(vo?.hardware_cursor ?? config.special_settings.hardware_cursor_compat);

    const items: ContextMenuItem[] = [
      {
        id: 'assign',
        label: t('devmenu.assign'),
        icon: <IconWorkplaces size={14} />,
        onClick: () => openModal({ type: 'device_assign', device: dev }),
      },
    ];

    if (canIndicate) {
      items.push({
        id: 'indicate',
        label: t('devmenu.indicate'),
        icon: <span>✦</span>,
        onClick: () => {
          void api
            .indicateDevice({ device_id: dev.id, device_type: dev.device_class, duration_s: 4 })
            .then(() => addToast('info', `${t('devmenu.indicate')}: ${dev.friendly_name || dev.name}`))
            .catch(triggerError);
        },
      });
    }

    if (dev.device_class === 'display') {
      items.push({
        id: 'outputs',
        label: t('devmenu.outputs'),
        icon: <IconSplit size={14} />,
        onClick: () => openModal({ type: 'video_outputs', device: dev }),
      });
      items.push({
        id: 'hwcursor',
        label: t('devmenu.hwcursor'),
        checked: hwCursorOn,
        onClick: () => {
          const next = !hwCursorOn;
          void api
            .setDeviceVideoOutputs({
              surface_id: dev.id,
              output_id: vo?.output_id || dev.output_id || dev.id,
              allow_clone: Boolean(vo?.allow_clone),
              cloned_outputs: vo?.cloned_outputs || [],
              hardware_cursor: next,
            })
            .then(() =>
              patchDraft({
                device_assignments: {
                  video_outputs: {
                    ...config.device_assignments.video_outputs,
                    [dev.id]: {
                      output_id: vo?.output_id || dev.output_id || dev.id,
                      allow_clone: Boolean(vo?.allow_clone),
                      cloned_outputs: vo?.cloned_outputs || [],
                      hardware_cursor: next,
                    },
                  },
                },
              })
            )
            .catch(triggerError);
        },
      });
    }

    if (dev.device_class === 'audio_render' || dev.device_class === 'audio_capture') {
      items.push({
        id: 'set_default',
        label: t('devmenu.set_default'),
        icon: <span>🔊</span>,
        onClick: () => {
          void api
            .setDefaultAudio(dev.id)
            .then(() => {
              addToast('success', `${t('devmenu.set_default')}: ${dev.friendly_name || dev.name}`);
              void refreshHardware();
            })
            .catch(triggerError);
        },
      });
    }

    items.push({ id: 'sep-dev', separator: true });
    items.push({
      id: 'custom_icon',
      label: t('devmenu.custom_icon'),
      icon: <span>🖼</span>,
      onClick: () => openModal({ type: 'custom_icon', device: dev }),
    });
    items.push({
      id: 'info',
      label: t('devmenu.info'),
      icon: <IconInfo size={14} />,
      onClick: () => openModal({ type: 'device_info', device: dev }),
    });

    setOpenMenu({ x: e.clientX, y: e.clientY, items, testId: 'device-context-menu' });
  };

  const commitInlineRename = (seatId: number) => {
    const trimmed = editingName.trim();
    setEditingSeatId(null);
    if (!trimmed) return;
    const updated = config.workplaces.map((w) => (w.id === seatId ? { ...w, name: trimmed } : w));
    void patchDraft({ workplaces: updated }, (prev) => ({ ...prev, workplaces: updated }));
  };

  const handleTestHighlight = () => {
    const inputDev =
      hardware.devices.find((d) => d.device_class === 'keyboard' || d.device_class === 'mouse') ||
      hardware.devices[0];
    if (!inputDev) return;
    void api
      .simulateInputActivity(inputDev.id, inputDev.device_class)
      .then(() => addToast('info', `${t('wp.test_highlight')}: ${inputDev.friendly_name || inputDev.name}`))
      .catch(triggerError);
  };

  const handleQuickSplit = () => {
    const disp = hardware.devices.find((d) => d.device_class === 'display' && !d.is_split_zone);
    if (!disp) {
      setActiveTab('extended');
      return;
    }
    const existing = config.monitor_splits.find((s) => s.enabled);
    if (existing) {
      setActiveTab('extended');
      return;
    }
    const w = disp.width || 1920;
    const h = disp.height || 1080;
    void api
      .configureDisplaySplit({
        source_display: disp.output_id || disp.id,
        layout: '2x1',
        enabled: true,
        show_borders: true,
        zones: [
          { zone_id: 'zone-1', seat_id: 1, x: 0, y: 0, width: Math.floor(w / 2), height: h },
          { zone_id: 'zone-2', seat_id: 2, x: Math.floor(w / 2), y: 0, width: Math.floor(w / 2), height: h },
        ],
      })
      .then(() => {
        addToast('success', `${t('wp.split_monitor')}: 2x1`);
        void refreshHardware();
      })
      .catch(triggerError);
  };

  const renderDeviceList = (devices: HardwareDevice[], inWholeDetailsCard = false) => {
    const listToRender: Array<{ dev: HardwareDevice; count: number }> = [];
    if (inWholeDetailsCard && viewSettings.whole_details_mode) {
      const grouped = new Map<string, { dev: HardwareDevice; count: number }>();
      for (const d of devices) {
        const key = d.device_class === 'display' ? d.id : d.device_class;
        const ex = grouped.get(key);
        if (ex) {
          ex.count += 1;
        } else {
          grouped.set(key, { dev: d, count: 1 });
        }
      }
      listToRender.push(...grouped.values());
    } else {
      devices.forEach((d) => listToRender.push({ dev: d, count: 1 }));
    }

    return listToRender.map(({ dev, count }) => {
      const sh = sharedMap[dev.id];
      const isShared = Boolean(sh && (sh.length === 0 || sh.length >= 2));
      const hubLockedSeat = getHubLockedParentSeat(dev, hardware.devices, exclusiveMap);
      const vo = config.device_assignments.video_outputs?.[dev.id];
      return (
        <DeviceTile
          key={dev.id}
          device={dev}
          isActiveInput={activeDeviceIds.has(dev.id)}
          isHotplug={hotplugDeviceIds.has(dev.id)}
          isShared={isShared}
          isGpuConflict={gpuConflictIds.has(dev.id)}
          hubLockedSeat={hubLockedSeat}
          groupCount={count}
          hardwareCursor={Boolean(vo?.hardware_cursor)}
          customIcon={customIcons[dev.id] || customIcons[dev.device_class]}
          compact={compactIcons}
          assignmentText={getDeviceAssignmentLabel(dev)}
          onDragStart={handleDragStart}
          onContextMenu={openDeviceContextMenu}
          onHoverStart={(e, text) => setTooltip({ x: e.clientX + 14, y: e.clientY + 14, text })}
          onHoverMove={(e) => setTooltip((prev) => (prev ? { ...prev, x: e.clientX + 14, y: e.clientY + 14 } : null))}
          onHoverEnd={() => setTooltip(null)}
          onDoubleClick={(d) => openModal({ type: 'device_assign', device: d })}
        />
      );
    });
  };

  const detailsDevices =
    selectedDetailsTarget === 'system'
      ? unassignedDevices
      : seatDevicesMap.get(selectedDetailsTarget) || [];

  return (
    <div className="workplaces-tab" data-testid="tab-panel-workplaces">
      {/* Action Toolbar */}
      <div className="workplaces-toolbar">
        <div className="workplaces-toolbar-actions">
          <button
            type="button"
            className="btn btn--sm"
            onClick={() =>
              void api
                .identifyMonitors(4)
                .then(() => addToast('info', t('toast.identify_sent')))
                .catch(triggerError)
            }
            data-testid="btn-identify-monitors"
          >
            <IconWorkplaces size={14} />
            <span>{t('wp.identify_monitors')}</span>
          </button>

          <button
            type="button"
            className="btn btn--sm"
            onClick={handleQuickSplit}
            data-testid="btn-split-monitor"
          >
            <IconSplit size={14} />
            <span>{t('wp.split_monitor')}</span>
          </button>

          <button
            type="button"
            className="btn btn--sm"
            onClick={() =>
              void refreshHardware()
                .then(() => addToast('info', t('toast.hw_refreshed')))
                .catch(triggerError)
            }
            data-testid="btn-refresh-hardware"
          >
            <IconRefresh size={14} />
            <span>{t('wp.refresh_hardware')}</span>
          </button>

          <button
            type="button"
            className="btn btn--sm"
            onClick={() => openModal({ type: 'profiles' })}
            data-testid="btn-profiles"
          >
            <IconFolder size={14} />
            <span>{t('wp.profiles')}</span>
          </button>

          <button
            type="button"
            className="btn btn--sm"
            onClick={handleTestHighlight}
            data-testid="btn-test-highlight"
          >
            <span>✦</span>
            <span>{t('wp.test_highlight')}</span>
          </button>

          <button
            type="button"
            className={`btn btn--sm ${inventoryFilter ? 'btn--active-toggle' : ''}`}
            onClick={() => setInventoryFilter((v) => !v)}
            data-testid="btn-inventory-toggle"
          >
            <span>{t('wp.inventory_all')} ({visibleDevices.length})</span>
          </button>
        </div>

        <div className="live-activity-banner" data-testid="live-activity-banner">
          <span className="live-activity-dot" />
          <span>{t('wp.live_banner')}</span>
        </div>
      </div>

      {/* Main Split Body: Left System Panel + Right Workplaces Grid */}
      <div className="workplaces-body">
        {/* Left Panel: Система + Общие устройства */}
        <aside
          className="system-panel"
          data-testid="system-panel"
          data-help-key="workplaces-system"
          onClick={() => setSelectedDetailsTarget('system')}
        >
          <div
            className="panel-header"
            onContextMenu={(e) => {
              e.preventDefault();
              openSystemContextMenu(e.clientX, e.clientY);
            }}
          >
            <span style={{ width: 24 }} />
            <span className="panel-header-title">{t('wp.system')}</span>
            <button
              type="button"
              className="hamburger-btn"
              onClick={(e) => {
                e.stopPropagation();
                const rect = e.currentTarget.getBoundingClientRect();
                openSystemContextMenu(rect.left, rect.bottom + 2);
              }}
              title={t('wp.system')}
              data-testid="btn-system-menu"
            >
              <IconMenu size={15} />
            </button>
          </div>

          <div className="system-pool">
            {/* Unassigned / Inventory Pool Dropzone */}
            <div
              className={`pool-dropzone ${dragOverZone === 'system' ? 'drop-valid' : ''}`}
              onDragOver={(e) => handleDragOver(e, 'system', true)}
              onDragLeave={() => setDragOverZone(null)}
              onDrop={(e) => handleDropOnZone(e, 'system')}
              data-testid="dropzone-system"
            >
              {(inventoryFilter ? visibleDevices : unassignedDevices).length === 0 ? (
                <div className="workplace-empty-hint">{t('wp.empty_pool')}</div>
              ) : (
                renderDeviceList(inventoryFilter ? visibleDevices : unassignedDevices)
              )}
            </div>

            {/* Collapsible Shared Pool: ▽ Общие устройства */}
            <button
              type="button"
              className="common-accordion-btn"
              onClick={() => setCommonExpanded((v) => !v)}
              data-testid="btn-common-accordion"
            >
              <span>{commonExpanded ? '▽' : '▷'}</span>
              <span>{t('wp.common_devices')}</span>
              <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>({commonDevices.length})</span>
            </button>

            {commonExpanded && (
              <div
                className={`pool-dropzone ${
                  dragOverZone === 'common'
                    ? draggingDevice?.shareable
                      ? 'drop-valid'
                      : 'drop-forbidden'
                    : ''
                }`}
                onDragOver={(e) => handleDragOver(e, 'common', Boolean(draggingDevice?.shareable))}
                onDragLeave={() => setDragOverZone(null)}
                onDrop={(e) => handleDropOnZone(e, 'common')}
                data-testid="dropzone-common"
              >
                {commonDevices.length === 0 ? (
                  <div className="workplace-empty-hint">{t('wp.empty_common')}</div>
                ) : (
                  renderDeviceList(commonDevices)
                )}
              </div>
            )}
          </div>
        </aside>

        {/* Right Scrollable Workplaces Grid */}
        <section className="workplaces-grid-wrap">
          <div
            className={`workplaces-grid ${viewSettings.align_workplaces ? 'workplaces-grid--aligned' : ''}`}
            data-testid="workplaces-grid"
          >
            {Array.from({ length: seatCount }, (_, idx) => idx + 1).map((seatId) => {
              const wp = config.workplaces.find((w) => w.id === seatId);
              const seatDevices = seatDevicesMap.get(seatId) || [];
              const live = status.workplace_states[seatId];
              const hasMonitor =
                seatDevices.some((d) => d.device_class === 'display') ||
                Boolean(live?.has_monitor) ||
                config.monitor_splits.some((s) => s.enabled && s.zones.some((z) => z.seat_id === seatId));
              const hasConflict = seatDevices.some((d) => gpuConflictIds.has(d.id));
              const isRunning = live?.state === 'running' || (status.workplaces_running && hasMonitor && wp?.enabled);
              const isDisabled = wp?.enabled === false;
              const isLocked = Boolean(live?.input_locked || wp?.input_locked);

              let ledClass = 'led-red';
              let ledTitle = t('wp.led_unconfigured', { id: seatId });
              if (isDisabled) {
                ledClass = 'led-gray';
                ledTitle = t('wp.led_disabled', { id: seatId });
              } else if (hasConflict) {
                ledClass = 'led-red';
                ledTitle = t('wp.led_unconfigured', { id: seatId });
              } else if (isRunning) {
                ledClass = 'led-green';
                ledTitle = t('wp.led_running', { id: seatId });
              } else if (hasMonitor) {
                ledClass = 'led-amber';
                ledTitle = seatId === 1 ? t('wp.led_seat1_hint') : t('wp.led_ready', { id: seatId });
              }

              const handleLedClick = (e: React.MouseEvent) => {
                e.stopPropagation();
                if (seatId === 1) {
                  void toggleHydraEnabled(!status.hydra_enabled);
                } else if (isRunning) {
                  void api
                    .reloginWorkplace(seatId)
                    .then(() => addToast('info', `${t('wpmenu.relogin')}: #${seatId}`))
                    .catch(triggerError);
                } else if (hasMonitor && !isDisabled) {
                  void api
                    .startWorkplace(seatId)
                    .then(() => addToast('success', `${t('wp.seat_prefix')} ${seatId}: ${t('status.wp_running')}`))
                    .catch(triggerError);
                } else {
                  addToast('warn', t('wp.led_unconfigured', { id: seatId }));
                }
              };

              const userBadge =
                (wp?.autologon?.mode === 'autologon' || wp?.autologon?.mode === 'auto') && wp.autologon.username
                  ? wp.autologon.domain
                    ? `${wp.autologon.domain}\\${wp.autologon.username}`
                    : wp.autologon.username
                  : t('wp.login_prompt');

              const zoneKey = `seat-${seatId}`;
              return (
                <div
                  key={seatId}
                  className={`workplace-card ${dragOverZone === zoneKey ? 'drop-valid' : ''} ${
                    isDisabled ? 'workplace-card--disabled' : ''
                  }`}
                  onClick={() => setSelectedDetailsTarget(seatId)}
                  onDragOver={(e) => handleDragOver(e, zoneKey, !isDisabled)}
                  onDragLeave={() => setDragOverZone(null)}
                  onDrop={(e) => handleDropOnZone(e, 'seat', seatId)}
                  data-testid={`workplace-card-${seatId}`}
                  data-help-key="workplace-card"
                >
                  {/* Workplace Header: LED | Inline-Editable Title | ☰ */}
                  <div
                    className="panel-header"
                    onContextMenu={(e) => {
                      e.preventDefault();
                      openWorkplaceContextMenu(e.clientX, e.clientY, seatId);
                    }}
                  >
                    <button
                      type="button"
                      className={`led-btn ${ledClass}`}
                      title={ledTitle}
                      onClick={handleLedClick}
                      data-testid={`workplace-led-${seatId}`}
                    />

                    {editingSeatId === seatId ? (
                      <input
                        className="input wp-title-input"
                        value={editingName}
                        autoFocus
                        onChange={(e) => setEditingName(e.target.value)}
                        onBlur={() => commitInlineRename(seatId)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') commitInlineRename(seatId);
                          if (e.key === 'Escape') setEditingSeatId(null);
                        }}
                        data-testid={`workplace-rename-input-${seatId}`}
                      />
                    ) : (
                      <button
                        type="button"
                        className="wp-title-btn"
                        title={t('wpmenu.rename')}
                        onClick={(e) => {
                          e.stopPropagation();
                          setEditingSeatId(seatId);
                          setEditingName(wp?.name || `${t('wp.seat_prefix')} ${seatId}`);
                        }}
                        data-testid={`workplace-title-${seatId}`}
                      >
                        {wp?.name || `${t('wp.seat_prefix')} ${seatId}`}
                      </button>
                    )}

                    <button
                      type="button"
                      className="hamburger-btn"
                      onClick={(e) => {
                        e.stopPropagation();
                        const rect = e.currentTarget.getBoundingClientRect();
                        openWorkplaceContextMenu(rect.left - 190, rect.bottom + 2, seatId);
                      }}
                      title={wp?.name || `${t('wp.seat_prefix')} ${seatId}`}
                      data-testid={`workplace-menu-btn-${seatId}`}
                    >
                      <IconMenu size={15} />
                    </button>
                  </div>

                  {/* Metadata Sub-Strip */}
                  <div className="workplace-meta-strip">
                    <span
                      className="meta-chip"
                      style={{ cursor: 'pointer' }}
                      onClick={(e) => {
                        e.stopPropagation();
                        openModal({ type: 'login', workplaceId: seatId });
                      }}
                    >
                      👤 {userBadge}
                    </span>
                    {wp?.network?.ipv4 && (
                      <span
                        className="meta-chip"
                        style={{ cursor: 'pointer' }}
                        onClick={(e) => {
                          e.stopPropagation();
                          openModal({ type: 'ip_assign', workplaceId: seatId });
                        }}
                      >
                        🌐 {wp.network.ipv4}
                      </span>
                    )}
                    {isLocked && <span className="meta-chip meta-chip--locked">🔒 {t('status.wp_locked')}</span>}
                    {wp && wp.cpu_affinity.length > 0 && (
                      <span className="meta-chip">⚙ {t('wp.cores_short', { count: wp.cpu_affinity.length })}</span>
                    )}
                  </div>

                  {/* Assigned Device Tiles */}
                  <div className="workplace-devices" data-testid={`workplace-devices-${seatId}`}>
                    {seatDevices.length === 0 ? (
                      <div className="workplace-empty-hint">{t('wp.drop_here')}</div>
                    ) : (
                      renderDeviceList(seatDevices, true)
                    )}
                  </div>
                </div>
              );
            })}

            {/* Dimmed "Нет лицензии" preview card when seatCount < 12 */}
            {seatCount < 12 && (
              <div className="workplace-card workplace-card--unlicensed" data-testid="workplace-card-unlicensed">
                <div className="panel-header">
                  <span className="led-btn led-gray" style={{ cursor: 'default' }} />
                  <span className="panel-header-title" style={{ color: 'var(--text-muted)' }}>
                    {t('wp.no_license')}
                  </span>
                  <span style={{ width: 24 }} />
                </div>
                <div className="workplace-devices" style={{ alignItems: 'center', justifyContent: 'center' }}>
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => openModal({ type: 'activation' })}
                  >
                    {t('gen.btn_register')} ({seatCount} → 12)
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Optional Classic Whole-Details Bottom Inspector Pane */}
          {viewSettings.whole_details_mode && (
            <div className="details-inspector" data-testid="whole-details-inspector">
              <div style={{ fontWeight: 600, marginBottom: 6, fontSize: 12 }}>
                {t('wp.details_title', {
                  target:
                    selectedDetailsTarget === 'system'
                      ? t('wp.system')
                      : config.workplaces.find((w) => w.id === selectedDetailsTarget)?.name ||
                        `${t('wp.seat_prefix')} ${selectedDetailsTarget}`,
                })}
              </div>
              <table className="HydraDesk-table">
                <thead>
                  <tr>
                    <th>{t('modal.dragconfirm.col_dev')}</th>
                    <th>ID</th>
                    <th>{t('gen.col_status')}</th>
                  </tr>
                </thead>
                <tbody>
                  {detailsDevices.map((d) => (
                    <tr key={d.id}>
                      <td>{d.friendly_name || d.name}</td>
                      <td style={{ fontFamily: 'monospace', fontSize: 11 }}>{d.pnp_id || d.id}</td>
                      <td>{d.connected ? t('dev.connected') : t('dev.disconnected')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {/* Floating Context Menu */}
      {openMenu && (
        <ContextMenu
          x={openMenu.x}
          y={openMenu.y}
          items={openMenu.items}
          testId={openMenu.testId}
          onClose={() => setOpenMenu(null)}
        />
      )}

      {/* Floating HydraDesk Hover Tooltip */}
      {tooltip && (
        <div
          className="hydra-tooltip"
          style={{
            left: Math.min(tooltip.x, window.innerWidth - 430),
            top: Math.min(tooltip.y, window.innerHeight - 90),
          }}
        >
          {tooltip.text}
        </div>
      )}
    </div>
  );
};
