import React from 'react';
import type { HardwareDevice } from '../api/types';
import { useApp } from '../state/AppContext';
import { HydraMonitorGraphic } from './HydraLogo';
import { DeviceClassIcon, IconCursorPointer, IconShareNodes, IconUnplugged } from './Icons';

export interface DeviceTileProps {
  device: HardwareDevice;
  isActiveInput?: boolean;
  isHotplug?: boolean;
  isShared?: boolean;
  isGpuConflict?: boolean;
  isArrested?: boolean;
  hubLockedSeat?: number | null;
  groupCount?: number;
  hardwareCursor?: boolean;
  customIcon?: string;
  compact?: boolean;
  assignmentText: string;
  onDragStart: (e: React.DragEvent, device: HardwareDevice) => void;
  onContextMenu: (e: React.MouseEvent, device: HardwareDevice) => void;
  onHoverStart: (e: React.MouseEvent, text: string) => void;
  onHoverMove: (e: React.MouseEvent) => void;
  onHoverEnd: () => void;
  onDoubleClick?: (device: HardwareDevice) => void;
}

export const DeviceTile: React.FC<DeviceTileProps> = ({
  device,
  isActiveInput,
  isHotplug,
  isShared,
  isGpuConflict,
  isArrested,
  hubLockedSeat,
  groupCount,
  hardwareCursor,
  customIcon,
  compact,
  assignmentText,
  onDragStart,
  onContextMenu,
  onHoverStart,
  onHoverMove,
  onHoverEnd,
  onDoubleClick,
}) => {
  const { t } = useApp();

  const classLabelKey = `dev.${device.device_class}` as Parameters<typeof t>[0];
  const classLabel = t(classLabelKey);

  // Exact HydraDesk hover tooltip format (SPEC.md §4.5)
  const buildTooltip = (): string => {
    if (device.device_class === 'display') {
      const model = device.friendly_name || device.name;
      const out = device.output_type ? ` ${device.output_type}` : '';
      const gpu = device.gpu_name ? ` ${t('dev.on_gpu')} ${device.gpu_name}` : '';
      const res = device.resolution
        ? ` (${device.resolution}${device.refresh_hz ? `@${device.refresh_hz}Hz` : ''})`
        : '';
      return `${classLabel}: ${model}${out}${gpu}${res} (${t('wp.assigned_to', { target: assignmentText })})`;
    }
    const vid = device.vid_pid ? ` [${device.vid_pid}]` : '';
    const extraLock = hubLockedSeat ? `\n${t('wp.hub_locked_hint')}` : '';
    return `${classLabel}: ${device.friendly_name || device.name}${vid} (${t('wp.assigned_to', {
      target: assignmentText,
    })})${extraLock}`;
  };

  const classes = ['device-tile'];
  if (device.device_class === 'display') classes.push('device-tile--display');
  if (device.device_class === 'keyboard') classes.push('device-tile--keyboard');
  if (isActiveInput) classes.push('device-tile--active');
  if (isHotplug) classes.push('device-tile--hotplug');
  if (!device.connected) classes.push('device-tile--disconnected');
  if (isGpuConflict) classes.push('device-tile--conflict');
  if (isArrested) classes.push('device-tile--arrested');
  if (hubLockedSeat) classes.push('device-tile--hub-locked');

  const usbDepth = device.device_class === 'usb_hub' ? Math.min(5, Math.max(0, device.usb_depth || 0)) : 0;
  const canDrag = !hubLockedSeat && !isArrested;

  return (
    <div
      className={classes.join(' ')}
      draggable={canDrag}
      onDragStart={(e) => {
        if (!canDrag) {
          e.preventDefault();
          return;
        }
        onDragStart(e, device);
      }}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onContextMenu(e, device);
      }}
      onMouseEnter={(e) => onHoverStart(e, buildTooltip())}
      onMouseMove={onHoverMove}
      onMouseLeave={onHoverEnd}
      onDoubleClick={() => onDoubleClick?.(device)}
      data-testid={`device-tile-${device.device_class}`}
      data-device-id={device.id}
      data-active={isActiveInput ? 'true' : 'false'}
      data-hotplug={isHotplug ? 'true' : 'false'}
    >
      {/* State 4: Shared top-left circular nodes badge */}
      {isShared && (
        <span className="device-badge-shared" title={t('wp.common_devices')}>
          <IconShareNodes size={10} />
        </span>
      )}

      {/* State 5: Disconnected unplugged icon */}
      {!device.connected && (
        <span className="device-badge-unplugged" title={t('dev.disconnected')}>
          <IconUnplugged size={10} />
        </span>
      )}

      {/* State 6: GPU Conflict red ! badge */}
      {isGpuConflict && (
        <span className="device-badge-conflict" title={t('status.wp_conflict')}>
          !
        </span>
      )}

      {/* Hub Lock Indicator */}
      {hubLockedSeat && (
        <span className="device-badge-hublock" title={t('wp.hub_locked_hint')}>
          🔒
        </span>
      )}

      {/* USB Hub Red Depth Notches */}
      {usbDepth > 0 && (
        <span className="usb-depth-notches" aria-hidden="true">
          {Array.from({ length: usbDepth }).map((_, i) => (
            <span key={i} className="usb-depth-notch" />
          ))}
        </span>
      )}

      {/* Primary Visual Icon / HydraDesk Blue-Screen Monitor Graphic */}
      {customIcon && customIcon.startsWith('data:image') ? (
        <img
          src={customIcon}
          alt={device.name}
          style={{ width: compact ? 30 : 38, height: compact ? 30 : 38, objectFit: 'contain' }}
        />
      ) : device.device_class === 'display' ? (
        <HydraMonitorGraphic
          surfaceCode={device.surface_code || '1.1'}
          disconnected={!device.connected}
          isVirtual={device.is_virtual}
          isSplit={device.is_split_zone}
          compact={compact}
        />
      ) : (
        <DeviceClassIcon deviceClass={device.device_class} usbTier={device.usb_tier} compact={compact} />
      )}

      {/* Compact caption under display or custom named devices */}
      {device.device_class === 'display' && (
        <div className="device-tile-caption" style={{ maxWidth: compact ? 124 : 150 }}>
          {device.friendly_name || device.name}
          {device.resolution ? ` · ${device.resolution}` : ''}
        </div>
      )}

      {/* Hardware Cursor Framed Badge */}
      {device.device_class === 'display' && hardwareCursor && (
        <span className="device-badge-hwcursor" title={t('devmenu.hwcursor')}>
          <IconCursorPointer size={10} />
        </span>
      )}

      {/* Default Audio Device Indicator */}
      {(device.device_class === 'audio_render' || device.device_class === 'audio_capture') && device.is_default && (
        <span className="device-badge-default" title={t('devmenu.set_default')}>
          ✓
        </span>
      )}

      {/* State 3: Hotplug Pulsing Dot */}
      {isHotplug && <span className="device-badge-hotplug-dot" />}

      {/* State 8: Grouped (*N Whole-Details mode) */}
      {groupCount && groupCount > 1 && <span className="device-badge-group">*{groupCount}</span>}
    </div>
  );
};
