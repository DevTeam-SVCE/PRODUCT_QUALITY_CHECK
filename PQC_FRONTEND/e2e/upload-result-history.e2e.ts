/**
 * End-to-end: real FastAPI backend + real engine + PostgreSQL, through the frontend API client.
 *
 *   upload (photo + drawing) -> immediate result -> History list -> History detail (same loader as the UI)
 *
 * Run against a DISPOSABLE backend (never the production database):
 *   VITE_INSPECTION_API_BASE_URL=http://127.0.0.1:8002 PQC_E2E_ASSETS=../pqc-backend npm run test:e2e
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import {
  ApiError,
  findInspectionByClientRequestId,
  getHealthReady,
  listInspections,
  newClientRequestId,
  submitInspection,
  submitInspectionWithRecovery,
} from '../src/api/pqcApi';
import { loadInspectionDetail } from '../src/api/inspectionDetail';

const ASSETS = process.env.PQC_E2E_ASSETS ?? join(process.cwd(), '..', 'pqc-backend');
const asset = (name: string, type: string) => new File([readFileSync(join(ASSETS, name))], name.split('/').pop()!, { type });

test('backend is reachable and ready', async () => {
  const ready = await getHealthReady();
  assert.equal(ready.status, 'ready');
});

test('upload -> result -> history: drawing inspection with the backend verdict', { timeout: 600_000 }, async () => {
  const clientRequestId = newClientRequestId();
  const photo = asset('photo1.jpeg', 'image/jpeg');
  const res = await submitInspection({
    image: photo,
    imageName: photo.name,
    drawing: asset('dxf_files/circular_top.dxf', 'application/dxf'),
    options: { profile: 'drawing' },
    clientRequestId,
  });

  // immediate result: backend verdict and scale source
  assert.equal(res.status, 'COMPLETED');
  assert.ok(['PASS', 'REJECT', 'NEEDS_REVIEW'].includes(res.result_status));
  assert.notEqual(res.result_status, 'PASS', 'DXF tolerances are default_experimental: never PASS');
  assert.equal(res.verdict.verdict, res.result_status);
  assert.ok(res.verdict.reasons.length > 0);
  assert.equal(res.scale.source, 'drawing_fit');
  assert.equal((res.verdict.alignment as { reliable?: boolean }).reliable, true);
  assert.ok(res.total_measurements > 0);

  // History list: found by verdict filter and by client request id
  const byVerdict = await listInspections({ result_status: res.result_status, limit: 100 });
  assert.ok(byVerdict.inspections.some((i) => i.inspection_id === res.inspection_id));
  const found = await findInspectionByClientRequestId(clientRequestId);
  assert.equal(found?.inspection_id, res.inspection_id);
  assert.equal(found?.result_status, res.result_status);
  assert.equal(found?.scale_source, 'drawing_fit');

  // History detail (the loader both screens use) shows the same feature results as the immediate response
  const detail = await loadInspectionDetail(res.inspection_id);
  assert.equal(detail.inspection.result_status, res.result_status);
  assert.deepEqual(detail.inspection.verdict?.reasons, res.verdict.reasons);
  assert.equal(detail.totalMeasurements, res.total_measurements);
  const immediate = Object.fromEntries(res.measurements.map((m) => [m.id as string, m.status as string]));
  const history = Object.fromEntries(detail.measurements.map((m) => [m.feature_id, m.status]));
  assert.deepEqual(history, immediate);
  const h1 = detail.measurements.find((m) => m.feature_id === 'H1');
  assert.ok(h1?.measured && typeof h1.measured.size === 'number', 'measured values persisted');
  assert.equal(h1?.tolerance_source, 'default_experimental');
  assert.ok(h1?.qc_status);
  assert.equal(detail.measurementUnits?.nominal_and_measured, 'mm (drawing coordinates)');
  assert.ok(detail.files.some((f) => f.kind === 'REPORT_JSON'));

  // the same request id cannot create a second inspection
  await assert.rejects(
    submitInspection({ image: photo, imageName: photo.name, clientRequestId }),
    (err: ApiError) => err.status === 409 && err.errorCode === 'DUPLICATE_SUBMISSION',
  );
});

test('photo without a drawing: the part is identified in the drawing library and checked', { timeout: 600_000 }, async () => {
  const photo = asset('photo5.jpeg', 'image/jpeg');
  const out = await submitInspectionWithRecovery({ image: photo, imageName: photo.name });
  assert.equal(out.kind, 'completed');
  if (out.kind !== 'completed') return;
  assert.notEqual(out.response.result_status, 'DETECTION_ONLY');
  assert.equal(out.response.profile, 'drawing');
  const ident = out.response.report?.drawing_identification as Record<string, unknown> | undefined;
  assert.equal(ident?.matched, true);
  assert.equal(ident?.name, 'box_rear.dxf'); // benchmark_truth.json: photo5 -> box_rear.dxf
  const detail = await loadInspectionDetail(out.response.inspection_id);
  assert.ok(detail.files.some((f) => f.kind === 'SOURCE_DRAWING' && f.original_filename === 'box_rear.dxf'));
});

test('explicit photo-only inspection is DETECTION_ONLY with pixel units', { timeout: 600_000 }, async () => {
  const photo = asset('photo5.jpeg', 'image/jpeg');
  const out = await submitInspectionWithRecovery({ image: photo, imageName: photo.name, options: { profile: 'inspect' } });
  assert.equal(out.kind, 'completed');
  if (out.kind !== 'completed') return;
  assert.equal(out.response.result_status, 'DETECTION_ONLY');
  assert.equal(out.response.scale.source, 'none');
  assert.equal(out.response.scale.units?.image_dims, 'px');
  assert.equal(out.response.scale.units?.image_dims_mm_available, false);
});

test('STEP drawing is rejected explicitly and nothing is stored', async () => {
  const before = (await listInspections({ limit: 1 })).total;
  const step = new File(['ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;'], 'part.step', { type: 'model/step' });
  const photo = asset('photo1.jpeg', 'image/jpeg');
  await assert.rejects(
    submitInspection({ image: photo, imageName: photo.name, drawing: step }),
    (err: ApiError) => err.status === 415 && err.errorCode === 'STEP_NOT_SUPPORTED',
  );
  assert.equal((await listInspections({ limit: 1 })).total, before);
});
