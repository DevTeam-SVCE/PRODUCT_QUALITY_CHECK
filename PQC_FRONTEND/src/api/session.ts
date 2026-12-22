/**
 * Login session of this browser tab: the bearer token from POST /api/v1/auth/login (or /register) and the user.
 * Kept in sessionStorage (cleared when the tab closes); never in a cookie or in URLs. Every API request adds
 * "Authorization: Bearer <token>" while a session exists (pqcApi.withAuth).
 */
export interface SessionUser {
  id: string;
  email: string;
  display_name?: string | null;
}

export interface StoredSession {
  token: string;
  expiresAt: string;
  user: SessionUser;
}

const KEY = 'pqc.session';
type Listener = (session: StoredSession | null) => void;
const listeners = new Set<Listener>();
let memory: StoredSession | null = null; // fallback when sessionStorage is unavailable (tests, private mode)

function storage(): Storage | null {
  try {
    return typeof window !== 'undefined' && window.sessionStorage ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

export function getSession(): StoredSession | null {
  const s = storage();
  let session = memory;
  if (s) {
    try {
      const raw = s.getItem(KEY);
      session = raw ? (JSON.parse(raw) as StoredSession) : null;
    } catch {
      session = null;
    }
  }
  if (session && Date.parse(session.expiresAt) <= Date.now()) {
    clearSession();
    return null;
  }
  return session;
}

export function getToken(): string | null {
  return getSession()?.token ?? null;
}

export function setSession(session: StoredSession): void {
  memory = session;
  storage()?.setItem(KEY, JSON.stringify(session));
  listeners.forEach((l) => l(session));
}

export function clearSession(): void {
  memory = null;
  storage()?.removeItem(KEY);
  listeners.forEach((l) => l(null));
}

export function onSessionChange(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
