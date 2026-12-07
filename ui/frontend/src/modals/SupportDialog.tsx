import React, { useRef, useState } from 'react';
import { api } from '../api/client';
import { useApp } from '../state/AppContext';

interface AttachmentItem {
  id: string;
  name: string;
  content?: string;
  mime?: string;
  size?: number;
}

const REQUEST_TYPES = [
  { id: 'question', key: 'modal.support.type_1', defaultLevel: 1, locked: true },
  { id: 'activation', key: 'modal.support.type_2', defaultLevel: 2, locked: true },
  { id: 'startup_error', key: 'modal.support.type_3', defaultLevel: 3, locked: false },
  { id: 'freeze_reboot', key: 'modal.support.type_4', defaultLevel: 4, locked: false },
  { id: 'other', key: 'modal.support.type_5', defaultLevel: 3, locked: false },
] as const;

export const SupportDialog: React.FC = () => {
  const { license, closeModal, addToast, triggerError, t } = useApp();

  const [reqType, setReqType] = useState<string>('other');
  const [email, setEmail] = useState(license.client_email || '');
  const [description, setDescription] = useState('');
  const [level, setLevel] = useState<number>(3);
  const [attachments, setAttachments] = useState<AttachmentItem[]>([]);
  const [reportPath, setReportPath] = useState<string>('');
  const [building, setBuilding] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const selectedMeta = REQUEST_TYPES.find((r) => r.id === reqType) || REQUEST_TYPES[4];

  const handleReqTypeChange = (nextId: string) => {
    setReqType(nextId);
    const m = REQUEST_TYPES.find((r) => r.id === nextId);
    if (m) setLevel(m.defaultLevel);
  };

  const handleAddFiles = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files) return;
    Array.from(files).forEach((f) => {
      const reader = new FileReader();
      reader.onload = () => {
        setAttachments((prev) => [
          ...prev,
          {
            id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
            name: f.name,
            content: typeof reader.result === 'string' ? reader.result : '',
            mime: f.type || 'application/octet-stream',
            size: f.size,
          },
        ]);
      };
      if (f.size < 250_000 && (f.type.startsWith('text/') || f.name.endsWith('.log') || f.name.endsWith('.txt'))) {
        reader.readAsText(f);
      } else {
        reader.readAsDataURL(f);
      }
    });
    e.target.value = '';
  };

  const handlePasteClipboard = async () => {
    try {
      const txt = await navigator.clipboard.readText();
      if (txt) {
        setAttachments((prev) => [
          ...prev,
          {
            id: `clip-${Date.now()}`,
            name: `clipboard-${prev.length + 1}.txt`,
            content: txt,
            mime: 'text/plain',
            size: txt.length,
          },
        ]);
        addToast('info', t('modal.support.paste_clip'));
      }
    } catch {
      // Fallback: attach description snapshot if clipboard API blocked
      setAttachments((prev) => [
        ...prev,
        {
          id: `note-${Date.now()}`,
          name: `notes-${prev.length + 1}.txt`,
          content: description || 'HydraDesk clipboard note',
          mime: 'text/plain',
        },
      ]);
    }
  };

  const handleBuildReport = async (sendOnline: boolean) => {
    setBuilding(true);
    try {
      const res = await api.buildDiagnosticsReport({
        request_type: reqType,
        email: email.trim(),
        description: description.trim(),
        level,
        include_basic_hydra: level >= 1,
        include_license_info: level >= 2,
        include_basic_sysinfo: level >= 3,
        include_detailed_sysinfo: level >= 4,
        include_debug_minidumps: level >= 5,
        attachments: attachments.map((a) => ({ name: a.name, content: a.content, mime: a.mime })),
        send_online: sendOnline,
      });
      const rp = res.data.path || res.data.report_path || res.data.filename || 'HydraDesk-diagnostics-report.zip';
      setReportPath(rp);
      addToast('success', `${t('modal.support.build')}: ${rp}`);
    } catch (err) {
      triggerError(err);
    } finally {
      setBuilding(false);
    }
  };

  const levels = [
    { lvl: 1, key: 'modal.support.lvl_1' as const },
    { lvl: 2, key: 'modal.support.lvl_2' as const },
    { lvl: 3, key: 'modal.support.lvl_3' as const },
    { lvl: 4, key: 'modal.support.lvl_4' as const },
    { lvl: 5, key: 'modal.support.lvl_5' as const },
  ];

  const canSend = email.trim().length > 3 && description.trim().length > 0 && !building;

  return (
    <div className="modal-backdrop" onClick={closeModal}>
      <div className="modal-window modal-window--wide" onClick={(e) => e.stopPropagation()} data-testid="modal-support">
        <div className="modal-header">
          <h3 className="modal-title">🆘 {t('modal.support.title')}</h3>
          <button type="button" className="modal-close" onClick={closeModal}>×</button>
        </div>

        <div className="modal-body">
          <p style={{ margin: 0, fontSize: 12.5, color: 'var(--text-secondary)' }}>{t('modal.support.intro')}</p>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 220px', gap: 10 }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div className="row-wrap">
                <label style={{ width: 110, fontSize: 12.5, fontWeight: 600 }}>{t('modal.support.req_type')}</label>
                <select
                  className="select"
                  style={{ flex: 1 }}
                  value={reqType}
                  onChange={(e) => handleReqTypeChange(e.target.value)}
                  data-testid="support-request-type"
                >
                  {REQUEST_TYPES.map((rt) => (
                    <option key={rt.id} value={rt.id}>
                      {t(rt.key)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="row-wrap">
                <label style={{ width: 110, fontSize: 12.5, fontWeight: 600 }}>{t('modal.support.email')}</label>
                <input
                  className="input"
                  style={{ flex: 1 }}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="user@example.com"
                  data-testid="support-email-input"
                />
              </div>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <button
                type="button"
                className="btn"
                disabled={!canSend}
                onClick={() => void handleBuildReport(true)}
                data-testid="support-btn-send"
              >
                ✉ {t('modal.support.send')}
              </button>
              <button
                type="button"
                className="btn btn--primary"
                disabled={building}
                onClick={() => void handleBuildReport(false)}
                data-testid="support-btn-build"
              >
                📋 {t('modal.support.build')}
              </button>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <label style={{ fontSize: 12, textAlign: 'center', color: 'var(--text-secondary)' }}>
              {t('modal.support.desc_label')}
            </label>
            <textarea
              className="textarea"
              rows={5}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              data-testid="support-desc-input"
            />
          </div>

          <div className="group-box">
            <div style={{ fontWeight: 600, fontSize: 12.5, textAlign: 'center', marginBottom: 10 }}>
              {t('modal.support.group')}
            </div>

            <div className="grid-2">
              <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
                {levels.map((item) => {
                  const lockedDisabled = selectedMeta.locked && item.lvl < selectedMeta.defaultLevel;
                  return (
                    <label key={item.lvl} className="checkbox-row">
                      <input
                        type="radio"
                        name="support-report-level"
                        checked={level === item.lvl}
                        disabled={lockedDisabled}
                        onChange={() => setLevel(item.lvl)}
                        data-testid={`support-level-${item.lvl}`}
                      />
                      <span>
                        {item.lvl === 5 && <span className="reboot-mini-badge" style={{ marginRight: 5 }}>🛡</span>}
                        {t(item.key)}
                      </span>
                    </label>
                  );
                })}
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <div className="row-wrap">
                  <input ref={fileInputRef} type="file" multiple hidden onChange={handleAddFiles} />
                  <button type="button" className="btn btn--sm" onClick={() => fileInputRef.current?.click()}>
                    📎 {t('modal.support.add_files')}
                  </button>
                  <button type="button" className="btn btn--sm" onClick={() => void handlePasteClipboard()}>
                    📋 {t('modal.support.paste_clip')}
                  </button>
                </div>

                <div
                  style={{
                    minHeight: 96,
                    maxHeight: 130,
                    overflowY: 'auto',
                    border: '1px solid var(--border-default)',
                    borderRadius: 'var(--radius-sm)',
                    background: 'var(--bg-surface)',
                    padding: 6,
                  }}
                >
                  {attachments.length === 0 ? (
                    <div style={{ fontSize: 11.5, color: 'var(--text-muted)', textAlign: 'center', paddingTop: 28 }}>
                      —
                    </div>
                  ) : (
                    attachments.map((att) => (
                      <div key={att.id} className="row-wrap" style={{ justifyContent: 'space-between', fontSize: 12, marginBottom: 4 }}>
                        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>📄 {att.name}</span>
                        <button
                          type="button"
                          className="btn btn--sm"
                          style={{ color: 'var(--status-red)', padding: '1px 6px' }}
                          onClick={() => setAttachments((prev) => prev.filter((x) => x.id !== att.id))}
                        >
                          ✕
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="modal-footer" style={{ justifyContent: 'space-between' }}>
          <div className="row-wrap" style={{ flex: 1, minWidth: 0 }}>
            <button
              type="button"
              className="btn btn--sm"
              disabled={!reportPath}
              onClick={() => {
                if (!reportPath) return;
                void navigator.clipboard?.writeText(reportPath);
                addToast('info', `${t('btn.copied')}: ${reportPath}`);
              }}
            >
              💾 {t('modal.support.save_copy')}
            </button>
            <button
              type="button"
              className="link-btn"
              style={{
                fontSize: 12,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                maxWidth: 420,
              }}
              disabled={!reportPath}
              onClick={() => {
                if (!reportPath) return;
                void navigator.clipboard?.writeText(reportPath);
                addToast('info', `${t('btn.copied')}: ${reportPath}`);
              }}
              data-testid="support-report-path"
            >
              {reportPath || t('modal.support.no_file')}
            </button>
          </div>
          <button type="button" className="btn" onClick={closeModal}>{t('btn.cancel')}</button>
        </div>
      </div>
    </div>
  );
};
