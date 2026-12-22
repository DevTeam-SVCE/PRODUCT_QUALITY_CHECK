import React, { useEffect, useState } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { getAuthConfig } from '../../api/pqcApi';
import { getToken, onSessionChange } from '../../api/session';

/** What to do with a visit to /app, from the backend's auth configuration and this tab's session. */
export function authDecision(config: { auth_required: boolean } | null, hasToken: boolean): 'allow' | 'login' {
  // backend unreachable (config null): let the pages load and show their own connection errors
  if (config && config.auth_required && !hasToken) return 'login';
  return 'allow';
}

/**
 * Guards the workspace (/app). When the backend requires login (GET /api/v1/auth/config) and this tab has no
 * session, it sends the operator to /login; a session cleared later (expired, revoked: a 401) does the same.
 */
export const RequireAuth: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const location = useLocation();
  const [config, setConfig] = useState<{ auth_required: boolean } | null | undefined>(undefined);
  const [hasToken, setHasToken] = useState(() => getToken() !== null);

  useEffect(() => {
    const controller = new AbortController();
    getAuthConfig(controller.signal)
      .then(setConfig)
      .catch(() => setConfig(null));
    const off = onSessionChange((s) => setHasToken(s !== null));
    return () => {
      controller.abort();
      off();
    };
  }, []);

  if (config === undefined) {
    return <div className="p-6 text-sm text-[#647586]" data-testid="auth-checking">Checking sign-in…</div>;
  }
  if (authDecision(config, hasToken) === 'login') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
};
