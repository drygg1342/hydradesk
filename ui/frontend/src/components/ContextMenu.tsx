import React, { useEffect, useRef } from 'react';

export interface ContextMenuItem {
  id: string;
  label?: string;
  icon?: React.ReactNode;
  checked?: boolean;
  disabled?: boolean;
  danger?: boolean;
  separator?: boolean;
  onClick?: () => void;
}

interface ContextMenuProps {
  x: number;
  y: number;
  items: ContextMenuItem[];
  onClose: () => void;
  testId?: string;
}

export const ContextMenu: React.FC<ContextMenuProps> = ({ x, y, items, onClose, testId }) => {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onMouseDown = (ev: MouseEvent) => {
      if (ref.current && !ref.current.contains(ev.target as Node)) {
        onClose();
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') onClose();
    };
    window.addEventListener('mousedown', onMouseDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('mousedown', onMouseDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [onClose]);

  const menuW = 280;
  const estH = Math.min(440, items.length * 30 + 16);
  const clampedX = Math.max(8, Math.min(x, window.innerWidth - menuW - 8));
  const clampedY = Math.max(8, Math.min(y, window.innerHeight - estH - 8));

  return (
    <div
      ref={ref}
      className="context-menu"
      style={{ left: clampedX, top: clampedY }}
      role="menu"
      data-testid={testId || 'context-menu'}
    >
      {items.map((item, idx) =>
        item.separator ? (
          <div key={`sep-${idx}`} className="context-menu-sep" />
        ) : (
          <button
            key={item.id}
            type="button"
            role="menuitem"
            className="context-menu-item"
            disabled={item.disabled}
            style={item.danger ? { color: 'var(--status-red)' } : undefined}
            onClick={() => {
              onClose();
              item.onClick?.();
            }}
            data-testid={`menu-item-${item.id}`}
          >
            <span style={{ width: 18, display: 'inline-flex', justifyContent: 'center', flexShrink: 0 }}>
              {item.checked !== undefined ? (item.checked ? '✓' : '') : item.icon}
            </span>
            <span style={{ flex: 1 }}>{item.label}</span>
          </button>
        )
      )}
    </div>
  );
};
