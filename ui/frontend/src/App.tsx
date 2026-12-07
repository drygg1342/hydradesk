import React from 'react';
import { BottomBar } from './components/BottomBar';
import { Header } from './components/Header';
import { ModalHost } from './modals/ModalHost';
import { AppProvider, useApp } from './state/AppContext';
import { AboutTab } from './tabs/AboutTab';
import { ExtendedTab } from './tabs/ExtendedTab';
import { GeneralTab } from './tabs/GeneralTab';
import { NetworkTab } from './tabs/NetworkTab';
import { WorkplacesTab } from './tabs/WorkplacesTab';

const AppShell: React.FC = () => {
  const { activeTab, toasts, dismissToast } = useApp();

  return (
    <div className="app-shell">
      <Header />

      <main className="main-content">
        {activeTab === 'workplaces' && <WorkplacesTab />}
        {activeTab === 'general' && <GeneralTab />}
        {activeTab === 'extended' && <ExtendedTab />}
        {activeTab === 'network' && <NetworkTab />}
        {activeTab === 'about' && <AboutTab />}
      </main>

      <BottomBar />
      <ModalHost />

      {/* Toast Notification Stack */}
      <div className="toast-container" aria-live="polite">
        {toasts.map((toast) => (
          <div key={toast.id} className={`toast toast--${toast.level}`} data-testid="toast-item">
            <div>
              <div style={{ fontWeight: 600 }}>{toast.title}</div>
              {toast.body && <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>{toast.body}</div>}
            </div>
            <button
              type="button"
              className="modal-close"
              style={{ width: 20, height: 20, fontSize: 14 }}
              onClick={() => dismissToast(toast.id)}
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </div>
  );
};

export const App: React.FC = () => (
  <AppProvider>
    <AppShell />
  </AppProvider>
);

export default App;
