import React, { useEffect } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { TOKEN_KEY } from './lib/api';
import { connectEvents } from './lib/ws';
import { syncDesktopApiBase } from './lib/desktop';
import { AuthProvider, clearSession, useAuth } from './hooks/useAuth';
import { AppShell } from './components/layout/AppShell';
import { LoginPage } from './pages/LoginPage';
import { DashboardPage } from './pages/DashboardPage';
import { JobsPage } from './pages/JobsPage';
import { SourcesPage } from './pages/SourcesPage';
import { DiscoveryPage } from './pages/DiscoveryPage';
import { KeywordsPage } from './pages/KeywordsPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { MonitoringPage } from './pages/MonitoringPage';
import { SettingsPage } from './pages/SettingsPage';
import { AdminUsersPage } from './pages/AdminUsersPage';

function Protected({ children }: { children: React.ReactNode }) {
  const token = localStorage.getItem(TOKEN_KEY);
  const location = useLocation();
  if (!token) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <>{children}</>;
}

function LiveEvents() {
  const queryClient = useQueryClient();
  useEffect(() => connectEvents(queryClient), [queryClient]);
  return null;
}

function AppRoutes() {
  const { user, isLoading } = useAuth();
  if (isLoading && !user) {
    return (
      <div data-testid="auth-loading" className="flex min-h-[50vh] items-center justify-center text-sm text-muted">
        Загрузка…
      </div>
    );
  }
  if (user?.role !== 'admin') {
    return (
      <Routes>
        <Route path="/jobs" element={<JobsPage />} />
        <Route path="*" element={<Navigate to="/jobs" replace />} />
      </Routes>
    );
  }
  return (
    <Routes>
      <Route path="/" element={<DashboardPage />} />
      <Route path="/jobs" element={<JobsPage />} />
      <Route path="/sources" element={<SourcesPage />} />
      <Route path="/discovery" element={<DiscoveryPage />} />
      <Route path="/keywords" element={<KeywordsPage />} />
      <Route path="/analytics" element={<AnalyticsPage />} />
      <Route path="/monitoring" element={<MonitoringPage />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="/admin" element={<AdminUsersPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function ProtectedApp() {
  const queryClient = useQueryClient();
  useEffect(() => {
    void syncDesktopApiBase().catch(() => undefined);
  }, [queryClient]);
  return (
    <AuthProvider enabled logout={clearSession}>
      <LiveEvents />
      <AppShell>
        <AppRoutes />
      </AppShell>
    </AuthProvider>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="/login/:provider?" element={<LoginPage />} />
      <Route
        path="/*"
        element={
          <Protected>
            <ProtectedApp />
          </Protected>
        }
      />
    </Routes>
  );
}

export default App;

