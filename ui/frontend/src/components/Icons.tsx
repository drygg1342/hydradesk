import React from 'react';
import type { DeviceClass } from '../api/types';

interface IconProps {
  size?: number;
  className?: string;
}

const baseProps = (size: number) => ({
  width: size,
  height: size,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.6,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
});

// ---- Tab & Shell Icons ----
export const IconWorkplaces: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...baseProps(size)}>
    <rect x="2" y="4" width="13" height="10" rx="1.5" />
    <path d="M5.5 18h6M8.5 14v4" />
    <rect x="17" y="6" width="5" height="12" rx="1" />
    <circle cx="19.5" cy="9.5" r="0.7" fill="currentColor" />
    <path d="M18.5 14h2" />
  </svg>
);

export const IconGear: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="12" r="3.2" />
    <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.08a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.08a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
  </svg>
);

export const IconSliders: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...baseProps(size)}>
    <line x1="4" y1="6" x2="20" y2="6" />
    <line x1="4" y1="12" x2="20" y2="12" />
    <line x1="4" y1="18" x2="20" y2="18" />
    <circle cx="9" cy="6" r="2" fill="var(--bg-surface, #fff)" />
    <circle cx="15" cy="12" r="2" fill="var(--bg-surface, #fff)" />
    <circle cx="8" cy="18" r="2" fill="var(--bg-surface, #fff)" />
  </svg>
);

export const IconGlobe: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="12" r="9" />
    <path d="M3 12h18M12 3a13 13 0 0 1 0 18M12 3a13 13 0 0 0 0 18" />
  </svg>
);

export const IconInfo: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="12" r="9" />
    <line x1="12" y1="11" x2="12" y2="16" />
    <circle cx="12" cy="7.5" r="0.8" fill="currentColor" />
  </svg>
);

export const IconMenu: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <line x1="4" y1="6" x2="20" y2="6" />
    <line x1="4" y1="12" x2="20" y2="12" />
    <line x1="4" y1="18" x2="20" y2="18" />
  </svg>
);

export const IconCheckCircle: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="12" r="9" />
    <path d="M8.5 12.2l2.3 2.3 4.8-5" />
  </svg>
);

export const IconClose: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <line x1="6" y1="6" x2="18" y2="18" />
    <line x1="18" y1="6" x2="6" y2="18" />
  </svg>
);

export const IconRefresh: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <path d="M21 12a9 9 0 1 1-2.64-6.36" />
    <polyline points="21 3 21 9 15 9" />
  </svg>
);

export const IconHelpCircle: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="12" r="9" />
    <path d="M9.5 9.5a2.6 2.6 0 0 1 5 .8c0 1.7-2.5 2-2.5 3.5" />
    <circle cx="12" cy="17.2" r="0.7" fill="currentColor" />
  </svg>
);

export const IconSos: React.FC<IconProps> = ({ size = 16 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
    <circle cx="12" cy="12" r="9.5" />
    <text x="12" y="14.8" textAnchor="middle" fontSize="7.5" fontWeight="800" fill="currentColor" stroke="none">
      SOS
    </text>
  </svg>
);

export const IconExit: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="12" r="9" />
    <path d="M9 12h6M13 9l3 3-3 3" />
  </svg>
);

export const IconWizard: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <path d="M4 20L15 9" />
    <path d="M15 4v3M15 11v3M10 9h3M17 9h3" />
  </svg>
);

export const IconShield: React.FC<IconProps> = ({ size = 14 }) => (
  <svg {...baseProps(size)}>
    <path d="M12 3l7 3v5c0 4.5-3 8.2-7 10-4-1.8-7-5.5-7-10V6l7-3z" />
  </svg>
);

export const IconLock: React.FC<IconProps> = ({ size = 14 }) => (
  <svg {...baseProps(size)}>
    <rect x="5" y="11" width="14" height="10" rx="2" />
    <path d="M8 11V7a4 4 0 0 1 8 0v4" />
  </svg>
);

export const IconKey: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <circle cx="8" cy="15" r="4" />
    <path d="M11 12l9-9M17 6l2 2M15 8l2 2" />
  </svg>
);

export const IconCpu: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <rect x="6" y="6" width="12" height="12" rx="1.5" />
    <path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4" />
  </svg>
);

export const IconUser: React.FC<IconProps> = ({ size = 14 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="8" r="3.5" />
    <path d="M5 20a7 7 0 0 1 14 0" />
  </svg>
);

export const IconPlay: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="12" r="9" />
    <polygon points="10,8.5 16.5,12 10,15.5" fill="currentColor" stroke="none" />
  </svg>
);

export const IconStop: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <circle cx="12" cy="12" r="9" />
    <rect x="9" y="9" width="6" height="6" fill="currentColor" stroke="none" />
  </svg>
);

export const IconFolder: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6z" />
  </svg>
);

export const IconShareNodes: React.FC<IconProps> = ({ size = 11 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
    <circle cx="18" cy="5" r="3" />
    <circle cx="6" cy="12" r="3" />
    <circle cx="18" cy="19" r="3" />
    <line x1="8.7" y1="10.7" x2="15.3" y2="6.3" />
    <line x1="8.7" y1="13.3" x2="15.3" y2="17.7" />
  </svg>
);

export const IconUnplugged: React.FC<IconProps> = ({ size = 10 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
    <path d="M18 6L6 18M9 6l2 2M13 16l2 2M7 11l-2 2a3 3 0 0 0 4 4l2-2M17 13l2-2a3 3 0 0 0-4-4l-2 2" />
  </svg>
);

export const IconCursorPointer: React.FC<IconProps> = ({ size = 11 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M5 3l14 9-6.5 1.5L10 20 5 3z" />
  </svg>
);

export const IconWarning: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <path d="M12 3L2 20h20L12 3z" />
    <line x1="12" y1="9.5" x2="12" y2="14" />
    <circle cx="12" cy="17.2" r="0.8" fill="currentColor" />
  </svg>
);

export const IconSplit: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <rect x="3" y="4" width="18" height="16" rx="1.5" />
    <line x1="12" y1="4" x2="12" y2="20" />
  </svg>
);

export const IconDiff: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <rect x="3" y="4" width="7" height="16" rx="1" />
    <rect x="14" y="4" width="7" height="16" rx="1" />
    <path d="M6.5 9v4M4.5 11h4M15.5 11h4" />
  </svg>
);

export const IconMinimize: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...baseProps(size)}>
    <line x1="5" y1="18" x2="19" y2="18" />
    <path d="M12 5v9M8.5 10.5L12 14l3.5-3.5" />
  </svg>
);

// ---- Authentic HydraDesk Hardware Device Tile Icons ----

export const DeviceClassIcon: React.FC<{ deviceClass: DeviceClass; usbTier?: string; compact?: boolean }> = ({
  deviceClass,
  usbTier,
  compact,
}) => {
  const s = compact ? 30 : 38;
  switch (deviceClass) {
    case 'keyboard':
      return (
        <svg width={compact ? 74 : 92} height={compact ? 30 : 38} viewBox="0 0 96 40" fill="none" aria-hidden="true">
          <rect x="3" y="4" width="90" height="32" rx="3" stroke="currentColor" strokeWidth="2" fill="var(--bg-surface, #fff)" />
          {/* Top row keys */}
          {[8, 16, 24, 32, 40, 48, 56, 64, 72, 80].map((x) => (
            <rect key={`r1-${x}`} x={x} y="9" width="6" height="5" rx="1" fill="currentColor" opacity="0.72" />
          ))}
          {/* Second row keys */}
          {[8, 16, 24, 32, 40, 48, 56, 64, 72, 80].map((x) => (
            <rect key={`r2-${x}`} x={x} y="17" width="6" height="5" rx="1" fill="currentColor" opacity="0.72" />
          ))}
          {/* Bottom row + Spacebar */}
          <rect x="8" y="25" width="12" height="5" rx="1" fill="currentColor" opacity="0.72" />
          <rect x="23" y="25" width="42" height="5" rx="1" fill="currentColor" opacity="0.82" />
          <rect x="68" y="25" width="18" height="5" rx="1" fill="currentColor" opacity="0.72" />
        </svg>
      );
    case 'mouse':
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <path d="M20 4c0 2-1 4-1 5" stroke="currentColor" strokeWidth="1.6" />
          <rect x="10" y="9" width="20" height="27" rx="10" stroke="currentColor" strokeWidth="2" fill="var(--bg-surface, #fff)" />
          <path d="M10 19h20" stroke="currentColor" strokeWidth="1.5" />
          <path d="M20 9v10" stroke="currentColor" strokeWidth="1.5" />
          <rect x="18.3" y="11.5" width="3.4" height="6" rx="1.6" fill="currentColor" />
        </svg>
      );
    case 'hid':
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <rect x="4" y="12" width="32" height="18" rx="8" stroke="currentColor" strokeWidth="2" fill="var(--bg-surface, #fff)" />
          <path d="M13 17v8M9 21h8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          <circle cx="27" cy="19" r="1.8" fill="currentColor" />
          <circle cx="31" cy="22" r="1.8" fill="currentColor" />
        </svg>
      );
    case 'audio_render':
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <rect x="10" y="5" width="20" height="30" rx="2.5" stroke="currentColor" strokeWidth="2" fill="var(--bg-surface, #fff)" />
          <circle cx="20" cy="13" r="3.2" stroke="currentColor" strokeWidth="1.8" />
          <circle cx="20" cy="25" r="5.5" stroke="currentColor" strokeWidth="2" />
          <circle cx="20" cy="25" r="1.8" fill="currentColor" />
        </svg>
      );
    case 'audio_capture':
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <rect x="14" y="5" width="12" height="18" rx="6" stroke="currentColor" strokeWidth="2" fill="currentColor" fillOpacity="0.14" />
          <path d="M10 19a10 10 0 0 0 20 0" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          <path d="M20 29v6M14 35h12" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
      );
    case 'camera':
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <circle cx="20" cy="18" r="10.5" stroke="currentColor" strokeWidth="2" fill="var(--bg-surface, #fff)" />
          <circle cx="20" cy="18" r="5" stroke="currentColor" strokeWidth="1.8" />
          <circle cx="20" cy="18" r="2" fill="currentColor" />
          <path d="M13 33h14M16 28.5L14 33M24 28.5L26 33" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
      );
    case 'usb_hub':
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          {/* USB trident on left + stacked ports */}
          <path d="M8 29V11M8 11l-2.5 3M8 11l2.5 3M8 23l-3-3v-3M8 21l3-3v-2" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
          <rect x="15" y="7" width="19" height="11" rx="2" stroke="currentColor" strokeWidth="1.8" fill="var(--bg-surface, #fff)" />
          <rect x="18" y="10.5" width="13" height="3.5" fill={usbTier === 'usb3' ? '#2563eb' : 'currentColor'} />
          <rect x="15" y="22" width="19" height="11" rx="2" stroke="currentColor" strokeWidth="1.8" fill="var(--bg-surface, #fff)" />
          <rect x="18" y="25.5" width="13" height="3.5" fill={usbTier === 'usb3' ? '#2563eb' : 'currentColor'} />
        </svg>
      );
    case 'smartcard':
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <rect x="5" y="9" width="30" height="22" rx="3" stroke="currentColor" strokeWidth="2" fill="var(--bg-surface, #fff)" />
          <rect x="10" y="15" width="8" height="7" rx="1" stroke="#f59e0b" strokeWidth="1.8" fill="#fef3c7" />
          <path d="M22 17h8M22 22h6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case 'video_adapter':
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <rect x="4" y="10" width="32" height="18" rx="2" stroke="currentColor" strokeWidth="2" fill="var(--bg-surface, #fff)" />
          <circle cx="14" cy="19" r="5" stroke="currentColor" strokeWidth="1.8" />
          <circle cx="27" cy="19" r="5" stroke="currentColor" strokeWidth="1.8" />
          <path d="M9 28v4h14v-4" stroke="currentColor" strokeWidth="2" />
        </svg>
      );
    default:
      return (
        <svg width={s} height={s} viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <rect x="6" y="6" width="28" height="28" rx="4" stroke="currentColor" strokeWidth="2" />
          <circle cx="20" cy="20" r="5" stroke="currentColor" strokeWidth="2" />
        </svg>
      );
  }
};
