import React from 'react';

/** Original HydraDesk geometric multi-head crest emblem (cyan / emerald / violet nodes) */
export const HydraCrestEmblem: React.FC<{ size?: number }> = ({ size = 22 }) => (
  <svg width={size} height={size} viewBox="0 0 28 28" fill="none" aria-hidden="true">
    {/* Hub stem & branches */}
    <path
      d="M14 23V14M14 14L6.5 8.5M14 14L21.5 8.5M14 14V5.5"
      stroke="#0284C7"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
    {/* Three independent head nodes */}
    <polygon points="14,2 17.2,5.2 14,8.4 10.8,5.2" fill="#06B6D4" />
    <polygon points="6,5.5 9.2,8.7 6,11.9 2.8,8.7" fill="#10B981" />
    <polygon points="22,5.5 25.2,8.7 22,11.9 18.8,8.7" fill="#8B5CF6" />
    {/* Shared base core */}
    <rect x="10.5" y="20" width="7" height="5" rx="1.5" fill="#0284C7" />
  </svg>
);

/** Full HydraDesk geometric wordmark with multi-head crest */
export const HydraWordmark: React.FC<{ width?: number; showSubLabel?: boolean }> = ({
  width = 220,
  showSubLabel = true,
}) => {
  const height = Math.round(width * 0.4);
  return (
    <svg
      width={width}
      height={height}
      viewBox="0 0 280 112"
      fill="none"
      role="img"
      aria-label="HydraDesk"
    >
      {/* Multi-head geometric crest on the left */}
      <g transform="translate(8, 18)">
        <path
          d="M28 64V36M28 36L10 20M28 36L46 20M28 36V12"
          stroke="#0284C7"
          strokeWidth="4.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <polygon points="28,2 36,10 28,18 20,10" fill="#06B6D4" />
        <polygon points="10,12 18,20 10,28 2,20" fill="#10B981" />
        <polygon points="46,12 54,20 46,28 38,20" fill="#8B5CF6" />
        <rect x="19" y="56" width="18" height="12" rx="3" fill="#0284C7" />
      </g>

      {showSubLabel && (
        <text
          x="74"
          y="34"
          fontFamily="'Segoe UI', Arial, sans-serif"
          fontWeight="700"
          fontSize="13"
          fill="#06B6D4"
          letterSpacing="1.6"
        >
          MULTISEAT SUITE
        </text>
      )}

      {/* Bold HYDRADESK wordmark */}
      <text
        x="72"
        y="78"
        fontFamily="'Segoe UI', 'Arial Black', Arial, sans-serif"
        fontWeight="900"
        fontSize="40"
        letterSpacing="-1.2"
      >
        <tspan fill="#0284C7">HYDRA</tspan>
        <tspan fill="var(--logo-desk, #0F172A)">DESK</tspan>
      </text>
    </svg>
  );
};

/** Sleek HydraDesk ocean-blue Monitor Tile Graphic with A.S surface code (1.1, 1.2, 2.1) */
export const HydraMonitorGraphic: React.FC<{
  surfaceCode: string;
  disconnected?: boolean;
  isVirtual?: boolean;
  isSplit?: boolean;
  compact?: boolean;
}> = ({ surfaceCode, disconnected, isVirtual, isSplit, compact }) => {
  const w = compact ? 116 : 142;
  const h = compact ? 68 : 82;
  const gradId = `hydraMonGrad-${surfaceCode.replace(/[^a-zA-Z0-9]/g, '')}`;

  return (
    <svg width={w} height={h} viewBox="0 0 156 90" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor={disconnected ? '#94a3b8' : isVirtual ? '#22d3ee' : '#0ea5e9'} />
          <stop offset="100%" stopColor={disconnected ? '#64748b' : isVirtual ? '#0284c7' : '#0369a1'} />
        </linearGradient>
      </defs>
      {/* Monitor Outer Bezel */}
      <rect x="6" y="3" width="144" height="72" rx="4" fill="#0f172a" />
      {/* Ocean Blue Screen */}
      <rect x="11" y="8" width="134" height="62" rx="1.5" fill={`url(#${gradId})`} />

      {/* Subtle Hydra crest watermark inside screen */}
      <g transform="translate(18, 16)" opacity="0.92">
        <path
          d="M14 24V14M14 14L6 8M14 14L22 8M14 14V5"
          stroke="#e0f2fe"
          strokeWidth="2"
          strokeLinecap="round"
        />
        <circle cx="14" cy="4.5" r="2.6" fill="#67e8f9" />
        <circle cx="5.5" cy="8" r="2.6" fill="#6ee7b7" />
        <circle cx="22.5" cy="8" r="2.6" fill="#c4b5fd" />
        <rect x="10.5" y="21" width="7" height="4" rx="1" fill="#e0f2fe" />
      </g>

      {/* Mini HYDRADESK label */}
      <text
        x="48"
        y="36"
        fontFamily="'Segoe UI', Arial, sans-serif"
        fontWeight="800"
        fontSize="13"
        letterSpacing="-0.3"
        fill="#f8fafc"
      >
        HYDRA
      </text>

      {/* Optional Virtual/Split badge top-right inside screen */}
      {(isVirtual || isSplit) && (
        <g>
          <rect x="102" y="11" width="38" height="12" rx="2" fill="rgba(15,23,42,0.72)" />
          <text x="121" y="20" textAnchor="middle" fontFamily="'Segoe UI', Arial" fontSize="8" fontWeight="700" fill="#ffffff">
            {isSplit ? 'SPLIT' : 'VIRT'}
          </text>
        </g>
      )}

      {/* Surface Code (e.g. 1.1, 1.2, 2.1) bottom-right inside screen */}
      <text
        x="140"
        y="65"
        textAnchor="end"
        fontFamily="'Segoe UI', Arial, sans-serif"
        fontWeight="800"
        fontSize="16"
        fill="#ffffff"
      >
        {surfaceCode}
      </text>

      {/* Stand Neck & Base */}
      <rect x="69" y="75" width="18" height="8" fill="#0f172a" />
      <rect x="46" y="83" width="64" height="5" rx="2" fill="#0f172a" />
    </svg>
  );
};
