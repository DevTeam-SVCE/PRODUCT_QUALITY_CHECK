import test from 'node:test';
import assert from 'node:assert/strict';
import {
  API_BASE_URL,
  ApiError,
  captureFileUrl,
  openCaptureSession,
  postCaptureFrame,
  describeApiError,
  getInspectionMeasurements,
  inspectionFileContentUrl,
  listInspections,
  submitInspection,
} from './pqcApi';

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

test('submitInspection posts multipart image, drawing and options JSON to /api/v1/inspections', async () => {
  const calls = mockFetch(200, { inspection_id: 'abc', status: 'COMPLETED' });
  const image = new Blob(['img'], { type: 'image/jpeg' });
  const drawing = new File(['0\nSECTION'], 'part.dxf');
  const res = await submitInspection({
    image,
    imageName: 'photo.jpg',
    drawing,
    options: { profile: 'drawing', mm_per_px: 0.1 },
  });
  assert.equal(res.inspection_id, 'abc');
  assert.equal(calls[0].url, `${API_BASE_URL}/api/v1/inspections`);
  assert.equal(calls[0].init?.method, 'POST');
  const form = calls[0].init?.body as FormData;
  assert.equal((form.get('image') as File).name, 'photo.jpg');
  assert.equal((form.get('drawing') as File).name, 'part.dxf');
  assert.deepEqual(JSON.parse(form.get('options') as string), { profile: 'drawing', mm_per_px: 0.1 });
});

test('submitInspection omits options and drawing when not given', async () => {
  const calls = mockFetch(200, { inspection_id: 'x' });
  await submitInspection({ image: new Blob(['i']), imageName: 'a.png' });
  const form = calls[0].init?.body as FormData;
  assert.equal(form.get('options'), null);
  assert.equal(form.get('drawing'), null);
});

test('backend error envelope becomes ApiError with code, message and details', async () => {
  mockFetch(422, {
    error_code: 'INVALID_OPTIONS',
    message: 'The options field is invalid.',
    details: [{ location: ['mm_per_px'], error_code: 'greater_than', message: 'must be > 0' }],
  });
  await assert.rejects(
    submitInspection({ image: new Blob(['i']), imageName: 'a.png' }),
    (err: unknown) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, 422);
      assert.equal(err.errorCode, 'INVALID_OPTIONS');
      assert.equal(err.details?.length, 1);
      assert.match(describeApiError(err), /INVALID_OPTIONS \(HTTP 422\).*must be > 0/);
      return true;
    },
  );
});

test('429 and 503 keep the backend error_code instead of a generic failure', async () => {
  mockFetch(429, { error_code: 'INSPECTION_CAPACITY_REACHED', message: 'full' });
  await assert.rejects(listInspections(), { errorCode: 'INSPECTION_CAPACITY_REACHED', status: 429 });
  mockFetch(503, { error_code: 'INSPECTION_DEPENDENCY_UNAVAILABLE', message: 'no OCP' });
  await assert.rejects(listInspections(), { errorCode: 'INSPECTION_DEPENDENCY_UNAVAILABLE', status: 503 });
});

test('network failure is reported as NETWORK_ERROR', async () => {
  globalThis.fetch = (async () => {
    throw new TypeError('Failed to fetch');
  }) as typeof fetch;
  await assert.rejects(listInspections(), { errorCode: 'NETWORK_ERROR', status: 0 });
});

test('list and measurements pass query parameters through unchanged', async () => {
  const calls = mockFetch(200, { inspections: [], total: 0, limit: 20, offset: 40 });
  await listInspections({ limit: 20, offset: 40, status: 'COMPLETED', profile: 'drawing' });
  assert.equal(
    calls[0].url,
    `${API_BASE_URL}/api/v1/inspections?limit=20&offset=40&status=COMPLETED&profile=drawing`,
  );
  const calls2 = mockFetch(200, { measurements: [], total: 0, limit: 1000, offset: 0 });
  await getInspectionMeasurements('id-1', { limit: 1000 });
  assert.equal(calls2[0].url, `${API_BASE_URL}/api/v1/inspections/id-1/measurements?limit=1000`);
});

test('file content URL points at the backend content endpoint', () => {
  assert.equal(
    inspectionFileContentUrl('i1', 'f1'),
    `${API_BASE_URL}/api/v1/inspections/i1/files/f1/content`,
  );
});

test('capture session: frames are posted as a JPEG body to the session frames endpoint', async () => {
  const calls = mockFetch(201, { session_id: 's1', reference_mm: [210, 297], frames_url: '/x' });
  const session = await openCaptureSession();
  assert.equal(calls[0].url, `${API_BASE_URL}/api/v1/capture/sessions`);
  assert.equal(calls[0].init?.method, 'POST');
  const calls2 = mockFetch(200, { state: 'steady', message: 'Hold steady.', hold: 0.5, captured: null });
  const frame = new Blob(['jpeg'], { type: 'image/jpeg' });
  const st = await postCaptureFrame(session.session_id, frame);
  assert.equal(st.state, 'steady');
  assert.equal(calls2[0].url, `${API_BASE_URL}/api/v1/capture/sessions/s1/frames`);
  assert.equal(calls2[0].init?.body, frame);
  assert.deepEqual(calls2[0].init?.headers, { 'Content-Type': 'image/jpeg' });
  assert.equal(captureFileUrl('/api/v1/capture/sessions/s1/captures/c1/rectified'),
    `${API_BASE_URL}/api/v1/capture/sessions/s1/captures/c1/rectified`);
});

test('capture session: an expired session surfaces CAPTURE_SESSION_NOT_FOUND', async () => {
  mockFetch(404, { error_code: 'CAPTURE_SESSION_NOT_FOUND', message: 'The capture session was not found or has expired.' });
  await assert.rejects(postCaptureFrame('gone', new Blob(['x'])), (err: unknown) =>
    err instanceof ApiError && err.errorCode === 'CAPTURE_SESSION_NOT_FOUND' && err.status === 404);
});

// ---------------------------------------------------------------------------------------------------------------
// Phase 0: verdict / scale contract, lost-response recovery, error handling, History list state
// ---------------------------------------------------------------------------------------------------------------
import { readFileSync } from 'node:fs';
import {
  errorAdvice,
  findInspectionByClientRequestId,
  isAmbiguousSubmissionError,
  newClientRequestId,
  submitInspectionWithRecovery,
} from './pqcApi';
import { historyListState, positionCellText } from '../pages/history/HistoryReportsPage';
import { generate } from '../../scripts/gen-api-types.mjs';

type Route = (url: string, init?: RequestInit) => { status: number; body?: unknown } | 'network-error';

function routeFetch(route: Route): Call[] {
  const calls: Call[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const r = route(url, init);
    if (r === 'network-error') throw new TypeError('Failed to fetch');
    return new Response(r.body === undefined ? '' : JSON.stringify(r.body), {
      status: r.status,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;
  return calls;
}

const VERDICT_RESPONSE = {
  inspection_id: 'insp-1',
  status: 'COMPLETED',
  result_status: 'REJECT',
  verdict: { verdict: 'REJECT', rule_version: 'qc-verdict-test', reasons: ['H17: missing'] },
  scale: { source: 'drawing_fit', mm_per_px: 0.21, issues: ['scale fitted from the drawing itself'] },
};

test('the generated API types are up to date with the backend OpenAPI snapshot', () => {
  const spec = JSON.parse(readFileSync(new URL('./generated/openapi.json', import.meta.url), 'utf8'));
  const committed = readFileSync(new URL('./generated/schema.ts', import.meta.url), 'utf8');
  assert.equal(generate(spec), committed, 'run `npm run gen:api`');
  // the contract the UI relies on
  assert.match(committed, /result_status: "PASS" \| "REJECT" \| "NEEDS_REVIEW" \| "DETECTION_ONLY";/);
  assert.match(committed, /source: "capture_calibration" \| "manual_entry" \| "drawing_fit" \| "none";/);
});

test('submitInspection sends client_request_id and the capture reference', async () => {
  const calls = mockFetch(200, VERDICT_RESPONSE);
  const res = await submitInspection({
    image: new Blob(['i']),
    imageName: 'cap_rectified.png',
    clientRequestId: '6f1c2f43-8e8a-4f53-9a3a-0c3d2f3b9d10',
    capture: { sessionId: 'sess1', captureId: 'cap1' },
  });
  const form = calls[0].init?.body as FormData;
  assert.equal(form.get('client_request_id'), '6f1c2f43-8e8a-4f53-9a3a-0c3d2f3b9d10');
  assert.equal(form.get('capture_session_id'), 'sess1');
  assert.equal(form.get('capture_id'), 'cap1');
  // the verdict is passed through exactly as the backend decided it
  assert.equal(res.result_status, 'REJECT');
  assert.deepEqual(res.verdict.reasons, ['H17: missing']);
  assert.equal(res.scale.source, 'drawing_fit');
});

test('lost POST response: the inspection is found by client_request_id and polled to completion', async () => {
  let polls = 0;
  const calls = routeFetch((url, init) => {
    if (init?.method === 'POST') return 'network-error';
    if (url.includes('client_request_id=')) {
      return { status: 200, body: { inspections: [{ inspection_id: 'insp-1', status: 'PROCESSING' }], total: 1 } };
    }
    if (url.endsWith('/inspections/insp-1')) {
      polls += 1;
      return { status: 200, body: { ...VERDICT_RESPONSE, status: polls < 2 ? 'PROCESSING' : 'COMPLETED' } };
    }
    return { status: 404, body: { error_code: 'NOT_FOUND', message: url } };
  });
  const out = await submitInspectionWithRecovery(
    { image: new Blob(['i']), imageName: 'a.png', clientRequestId: '11111111-2222-4333-8444-555555555555' },
    undefined,
    { pollMs: 1 },
  );
  assert.equal(out.kind, 'recovered');
  if (out.kind !== 'recovered') return;
  assert.equal(out.inspection.status, 'COMPLETED');
  assert.equal(out.inspection.result_status, 'REJECT');
  assert.equal(out.cause.errorCode, 'NETWORK_ERROR');
  assert.ok(calls.some((c) => c.url.includes('client_request_id=11111111-2222-4333-8444-555555555555')));
  assert.equal(calls.filter((c) => c.init?.method === 'POST').length, 1, 'never resubmitted');
});

test('lost POST response with nothing stored rethrows the original error', async () => {
  routeFetch((_url, init) =>
    init?.method === 'POST' ? { status: 504 } : { status: 200, body: { inspections: [], total: 0 } },
  );
  await assert.rejects(
    submitInspectionWithRecovery({ image: new Blob(['i']), imageName: 'a.png' }),
    (err: ApiError) => err.status === 504 && err.errorCode === 'HTTP_504',
  );
  assert.equal(await findInspectionByClientRequestId('x'), null);
});

test('definitive backend errors are not treated as lost responses', async () => {
  const calls = routeFetch(() => ({
    status: 415,
    body: { error_code: 'STEP_NOT_SUPPORTED', message: 'STEP/STP drawings are not supported for inspection yet.' },
  }));
  await assert.rejects(
    submitInspectionWithRecovery({ image: new Blob(['i']), imageName: 'a.png' }),
    (err: ApiError) => err.errorCode === 'STEP_NOT_SUPPORTED',
  );
  assert.equal(calls.length, 1, 'no lookup after a definitive error');
  for (const [status, code, ambiguous] of [
    [0, 'NETWORK_ERROR', true],
    [504, 'HTTP_504', true],
    [502, 'HTTP_502', true],
    [500, 'DATABASE_OUTCOME_UNCERTAIN', true],
    [504, 'INSPECTION_TIMEOUT', false], // the backend answered: stored as FAILED
    [429, 'INSPECTION_CAPACITY_REACHED', false],
    [409, 'DUPLICATE_SUBMISSION', false],
  ] as const) {
    assert.equal(isAmbiguousSubmissionError(new ApiError(status, code, 'm')), ambiguous, code);
  }
});

test('413, 415, 422, 429 and timeouts get specific operator advice', () => {
  const advice = (status: number, code: string) => errorAdvice(new ApiError(status, code, 'm')) ?? '';
  assert.match(advice(413, 'FILE_TOO_LARGE'), /too large/);
  assert.match(advice(413, 'IMAGE_PIXEL_LIMIT_EXCEEDED'), /too large/);
  assert.match(advice(415, 'STEP_NOT_SUPPORTED'), /DXF or as a JSON spec/);
  assert.match(advice(415, 'UNSUPPORTED_FILE_TYPE'), /DXF or JSON/);
  assert.match(advice(422, 'INVALID_OPTIONS'), /rejected the input/);
  assert.match(advice(429, 'INSPECTION_CAPACITY_REACHED'), /wait a moment/);
  assert.match(advice(504, 'INSPECTION_TIMEOUT'), /time limit.*FAILED/);
  assert.match(advice(504, 'HTTP_504'), /did not answer in time/);
  assert.match(describeApiError(new ApiError(429, 'INSPECTION_CAPACITY_REACHED', 'full')), /^INSPECTION_CAPACITY_REACHED \(HTTP 429\): full .*retry/);
});

test('listInspections filters by stored verdict, NOT_EVALUATED and client_request_id', async () => {
  const calls = mockFetch(200, { inspections: [], total: 0, limit: 20, offset: 0 });
  await listInspections({ result_status: 'NOT_EVALUATED', client_request_id: 'abc' });
  const url = new URL(calls[0].url);
  assert.equal(url.searchParams.get('result_status'), 'NOT_EVALUATED');
  assert.equal(url.searchParams.get('client_request_id'), 'abc');
});

test('History: a backend failure is an error, never an empty history', () => {
  const empty = { inspections: [], total: 0, limit: 20, offset: 0 };
  assert.equal(historyListState(false, 'NETWORK_ERROR: Cannot reach the backend', null, false), 'error');
  assert.equal(historyListState(false, 'HTTP_500', empty, false), 'error');
  assert.equal(historyListState(true, null, null, false), 'loading');
  assert.equal(historyListState(false, null, empty, false), 'empty');
  assert.equal(historyListState(false, null, empty, true), 'list'); // filters: "no match", not "no inspections"
});

test('client request ids are UUIDs', () => {
  assert.match(newClientRequestId(), /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
});

test('history position cell: the backend result and percentage, counts when no percentage, dash when none', () => {
  const p = { result: 'MISMATCH' as const, position_pct: 94.7, expected: 19, correct: 18, misplaced: 1, missing: 0,
    extra: 0, uncertain: 0, not_checked: 0 };
  assert.equal(positionCellText(p), 'MISMATCH · 94.7%');
  assert.equal(positionCellText({ ...p, result: 'NEEDS_REVIEW', position_pct: null, correct: 2, expected: 5 }),
    'NEEDS REVIEW · 2/5 correct');
  assert.equal(positionCellText(null), '—');
  assert.equal(positionCellText(undefined), '—');
});
