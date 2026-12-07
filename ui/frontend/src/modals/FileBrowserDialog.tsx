import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { FilesystemEntry } from '../api/types';
import { useApp } from '../state/AppContext';

interface FileBrowserDialogProps {
  onSelect: (path: string, kind: 'app' | 'folder') => void;
  onClose: () => void;
}

export const FileBrowserDialog: React.FC<FileBrowserDialogProps> = ({ onSelect, onClose }) => {
  const { t, triggerError } = useApp();
  const [currentPath, setCurrentPath] = useState('');
  const [parentPath, setParentPath] = useState<string | undefined>(undefined);
  const [entries, setEntries] = useState<FilesystemEntry[]>([]);
  const [selected, setSelected] = useState<FilesystemEntry | null>(null);
  const [manualPath, setManualPath] = useState('');
  const [loading, setLoading] = useState(false);

  const loadDir = (path?: string) => {
    setLoading(true);
    void api
      .browseFilesystem(path)
      .then((res) => {
        setCurrentPath(res.data.path || '');
        setParentPath(res.data.parent);
        setEntries(Array.isArray(res.data.entries) ? res.data.entries : []);
        setSelected(null);
      })
      .catch(triggerError)
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadDir('');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const canAddFolder = Boolean(selected && (selected.kind === 'folder' || selected.kind === 'drive' || selected.is_dir)) || Boolean(currentPath);
  const canAddApp = Boolean(selected && (selected.kind === 'app' || selected.kind === 'file') && (selected.is_exe || selected.name.toLowerCase().endsWith('.exe')));

  const handleAddFolder = () => {
    const target = selected && (selected.kind === 'folder' || selected.kind === 'drive' || selected.is_dir) ? selected.path : currentPath || manualPath.trim();
    if (!target) return;
    onSelect(target, 'folder');
    onClose();
  };

  const handleAddApp = () => {
    const target = selected && (selected.kind === 'app' || selected.kind === 'file') ? selected.path : manualPath.trim();
    if (!target) return;
    onSelect(target, 'app');
    onClose();
  };

  return (
    <div className="modal-backdrop" onClick={onClose} style={{ zIndex: 2500 }}>
      <div className="modal-window" onClick={(e) => e.stopPropagation()} data-testid="modal-file-browser">
        <div className="modal-header">
          <h3 className="modal-title">📁 {t('modal.fs.title')}</h3>
          <button type="button" className="modal-close" onClick={onClose}>
            ×
          </button>
        </div>

        <div className="modal-body">
          <div className="row-wrap" style={{ justifyContent: 'space-between' }}>
            <div style={{ fontSize: 12, fontFamily: 'Consolas, monospace' }}>
              <strong>{t('modal.fs.computer')}</strong> {currentPath ? `\\ ${currentPath}` : ''}
            </div>
            {currentPath && (
              <button type="button" className="btn btn--sm" onClick={() => loadDir(parentPath ?? '')}>
                ⬆ ..
              </button>
            )}
          </div>

          <div
            style={{
              height: 250,
              overflowY: 'auto',
              border: '1px solid var(--border-default)',
              borderRadius: 'var(--radius-sm)',
              background: 'var(--bg-input)',
            }}
          >
            {loading ? (
              <div style={{ padding: 12, color: 'var(--text-muted)' }}>...</div>
            ) : (
              entries.map((entry) => (
                <div
                  key={entry.path}
                  onClick={() => setSelected(entry)}
                  onDoubleClick={() => {
                    if (entry.kind === 'drive' || entry.kind === 'folder') {
                      loadDir(entry.path);
                    } else if (entry.name.toLowerCase().endsWith('.exe')) {
                      onSelect(entry.path, 'app');
                      onClose();
                    }
                  }}
                  style={{
                    padding: '5px 10px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    fontSize: 12.5,
                    background: selected?.path === entry.path ? 'var(--bg-menu-hover)' : 'transparent',
                  }}
                >
                  <span>{entry.kind === 'drive' ? '💽' : entry.kind === 'folder' ? '📁' : '⚙'}</span>
                  <span>{entry.name}</span>
                </div>
              ))
            )}
          </div>

          <div className="row-wrap">
            <label style={{ fontSize: 12 }}>{t('modal.fs.manual_path')}</label>
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder="C:\Program Files\App\app.exe"
              value={manualPath}
              onChange={(e) => setManualPath(e.target.value)}
            />
          </div>
        </div>

        <div className="modal-footer">
          <button
            type="button"
            className="btn"
            disabled={!canAddFolder && !manualPath.trim()}
            onClick={handleAddFolder}
          >
            📁 {t('modal.fs.add_folder')}
          </button>
          <button
            type="button"
            className="btn btn--primary"
            disabled={!canAddApp && !manualPath.trim()}
            onClick={handleAddApp}
          >
            ⚙ {t('modal.fs.add_app')}
          </button>
          <button type="button" className="btn" onClick={onClose}>
            {t('btn.close')}
          </button>
        </div>
      </div>
    </div>
  );
};
