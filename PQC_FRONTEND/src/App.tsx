/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useEffect } from 'react';
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from 'react-router-dom';
import { LanguageProvider } from './i18n/LanguageContext';
import { AppShell } from './components/layout/AppShell';
import { LandingPage } from './pages/public/LandingPage';
import { AuthPages } from './pages/auth/AuthPages';
import { DashboardPage } from './pages/dashboard/DashboardPage';
import { NewInspectionPage } from './pages/inspection/NewInspectionPage';
import { HistoryReportsPage } from './pages/history/HistoryReportsPage';
import { SettingsPage } from './pages/settings/SettingsPage';
import { RequireAuth } from './components/auth/RequireAuth';

const AutostartRedirect: React.FC<{ children: React.ReactNode }> = ({
  children,
}) => {
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.get('autostart') === '1' && location.pathname === '/') {
      navigate('/app/inspect', { replace: true });
    }
  }, [location.pathname, location.search, navigate]);

  return <>{children}</>;
};

export default function App() {
  return (
    <LanguageProvider>
      <BrowserRouter>
        <AutostartRedirect>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/login" element={<AuthPages initialMode="login" />} />
            <Route path="/signup" element={<AuthPages initialMode="signup" />} />

            <Route
              path="/app"
              element={
                <RequireAuth>
                  <AppShell />
                </RequireAuth>
              }
            >
              <Route index element={<DashboardPage />} />
              <Route path="inspect" element={<NewInspectionPage />} />
              <Route path="history" element={<HistoryReportsPage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AutostartRedirect>
      </BrowserRouter>
    </LanguageProvider>
  );
}
