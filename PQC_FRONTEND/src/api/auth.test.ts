import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError, listInspections, login, logout, register } from './pqcApi';
import { clearSession, getSession, getToken, onSessionChange, setSession } from './session';
import { authDecision } from '../components/auth/RequireAuth';
import { describeAuthError } from '../pages/auth/AuthPages';

type Call = { url: string; init?: RequestInit };

function mockFetch(status: number, body: unknown): Call[] {
  const calls: Call[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return new Response(body === undefined ? '' : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;
  return calls;
}

const future = new Date(Date.now() + 3600_000).toISOString();
const sessionBody = { access_token: 'tok-123', token_type: 'bearer', expires_at: future,
  user: { id: 'u1', email: 'op@example.com', display_name: 'Op' } };

test('login stores the session and later requests carry the bearer token', async () => {
  clearSession();
  const calls = mockFetch(200, sessionBody);
  await login('op@example.com', 'correct horse');
  assert.equal(calls[0].url.endsWith('/api/v1/auth/login'), true);
  assert.deepEqual(JSON.parse(String(calls[0].init?.body)), { email: 'op@example.com', password: 'correct horse' });
  assert.equal(getToken(), 'tok-123');
  const later = mockFetch(200, { items: [], total: 0, limit: 20, offset: 0 });
  await listInspections({});
  assert.equal(new Headers(later[0].init?.headers).get('Authorization'), 'Bearer tok-123');
  clearSession();
});

test('without a session no Authorization header is sent', async () => {
  clearSession();
  const calls = mockFetch(200, { items: [], total: 0, limit: 20, offset: 0 });
  await listInspections({});
  assert.equal(new Headers(calls[0].init?.headers).get('Authorization'), null);
});

test('a 401 for the session clears it; other errors keep it', async () => {
  setSession({ token: 't', expiresAt: future, user: { id: 'u', email: 'a@b.c' } });
  mockFetch(500, { error_code: 'INSPECTION_PROCESSING_FAILED', message: 'x' });
  await assert.rejects(listInspections({}));
  assert.equal(getToken(), 't');
  let notified: unknown = 'not called';
  const off = onSessionChange((s) => (notified = s));
  mockFetch(401, { error_code: 'INVALID_SESSION', message: 'expired' });
  await assert.rejects(listInspections({}), (e: unknown) => e instanceof ApiError && e.errorCode === 'INVALID_SESSION');
  assert.equal(getToken(), null);
  assert.equal(notified, null);
  off();
});

test('an expired stored session is ignored', () => {
  setSession({ token: 't', expiresAt: new Date(Date.now() - 1000).toISOString(), user: { id: 'u', email: 'a@b.c' } });
  assert.equal(getSession(), null);
});

test('register sends the display name; logout revokes on the backend and clears locally', async () => {
  clearSession();
  const calls = mockFetch(201, sessionBody);
  await register('op@example.com', 'correct horse', 'Plant 2');
  assert.equal(JSON.parse(String(calls[0].init?.body)).display_name, 'Plant 2');
  const out = mockFetch(204, undefined);
  await logout();
  assert.equal(out[0].url.endsWith('/api/v1/auth/logout'), true);
  assert.equal(new Headers(out[0].init?.headers).get('Authorization'), 'Bearer tok-123');
  assert.equal(getToken(), null);
});

test('route guard: login only when the backend requires it and there is no session', () => {
  assert.equal(authDecision({ auth_required: true }, false), 'login');
  assert.equal(authDecision({ auth_required: true }, true), 'allow');
  assert.equal(authDecision({ auth_required: false }, false), 'allow');
  assert.equal(authDecision(null, false), 'allow'); // backend unreachable: pages show their own errors
});

test('auth errors are phrased for the operator', () => {
  assert.match(describeAuthError(new ApiError(401, 'INVALID_CREDENTIALS', 'x')), /incorrect/);
  assert.match(describeAuthError(new ApiError(403, 'REGISTRATION_CLOSED', 'x')), /administrator/);
  assert.match(describeAuthError(new ApiError(409, 'EMAIL_ALREADY_REGISTERED', 'x')), /sign in instead/);
});
