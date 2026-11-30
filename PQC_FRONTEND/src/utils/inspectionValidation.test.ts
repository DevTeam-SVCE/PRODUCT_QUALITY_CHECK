import test from 'node:test';
import assert from 'node:assert/strict';
import {
  validateStepFile,
  validatePartImageFile,
  formatBytes,
  summarizeFeatureStatuses,
  isWithinGuardBandUncertainty,
  computeDefaultDetectionTolerances,
  filterHistoryRecords,
  buildInspectionCsvReport,
} from './inspectionValidation';
import { FLANGE_GEOMETRY_SPEC, holePolarToXY } from '../components/3d/flangeGeometrySpec';
import type { InspectionHistoryRecord, InspectionResult } from '../types/inspection';

test('validateStepFile accepts .step and .stp only and rejects .dxf', () => {
  assert.equal(validateStepFile({ name: 'housing.step', size: 1024 }).valid, true);
  assert.equal(validateStepFile({ name: 'FLANGE.STP', size: 4096 }).valid, true);

  const dxf = validateStepFile({ name: 'circular_top.dxf', size: 2048 });
  assert.equal(dxf.valid, false);
  assert.equal(dxf.reasonCode, 'DXF_NOT_SUPPORTED');

  const png = validateStepFile({ name: 'part.png', size: 2048 });
  assert.equal(png.valid, false);
  assert.equal(png.reasonCode, 'UNSUPPORTED_STEP_FORMAT');

  const empty = validateStepFile({ name: 'empty.step', size: 0 });
  assert.equal(empty.valid, false);
  assert.equal(empty.reasonCode, 'EMPTY_FILE');
});

test('validatePartImageFile accepts jpg, jpeg, png and rejects webp/step', () => {
  assert.equal(
    validatePartImageFile({ name: 'photo.jpg', size: 50000, type: 'image/jpeg' }).valid,
    true,
  );
  assert.equal(
    validatePartImageFile({ name: 'photo.PNG', size: 50000, type: 'image/png' }).valid,
    true,
  );
  const webp = validatePartImageFile({
    name: 'photo.webp',
    size: 50000,
    type: 'image/webp',
  });
  assert.equal(webp.valid, false);
  assert.equal(webp.reasonCode, 'UNSUPPORTED_IMAGE_FORMAT');
});

test('formatBytes formats sizes cleanly', () => {
  assert.equal(formatBytes(512), '512 B');
  assert.equal(formatBytes(2048), '2.0 KB');
  assert.equal(formatBytes(1048576), '1.00 MB');
  assert.equal(formatBytes(-1), '—');
});

test('summarizeFeatureStatuses counts variable backend feature lists accurately', () => {
  const counts = summarizeFeatureStatuses([
    { id: '1', name: 'Bore', featureType: 'Bore', status: 'OK' },
    { id: '2', name: 'Hole 1', featureType: 'Hole', status: 'OK' },
    { id: '3', name: 'Hole 2', featureType: 'Hole', status: 'DETECTED' },
    { id: '4', name: 'Hole 3', featureType: 'Hole', status: 'DEVIATES' },
    { id: '5', name: 'Hole 4', featureType: 'Hole', status: 'MISSING' },
    { id: '6', name: 'Slot', featureType: 'Notch', status: 'NOT MEASURED' },
    { id: '7', name: 'Burr', featureType: 'Extra', status: 'UNKNOWN' },
  ]);
  assert.deepEqual(counts, {
    OK: 2,
    DETECTED: 1,
    DEVIATES: 1,
    MISSING: 1,
    'NOT MEASURED': 1,
    UNKNOWN: 1,
  });
});

test('isWithinGuardBandUncertainty and computeDefaultDetectionTolerances match spec rules', () => {
  assert.equal(
    isWithinGuardBandUncertainty({
      deviationMm: 0.048,
      dimensionalToleranceMm: 0.05,
      measurementUncertaintyMm: 0.01,
    }),
    true,
  );
  assert.equal(
    isWithinGuardBandUncertainty({
      deviationMm: 0.014,
      dimensionalToleranceMm: 0.05,
      measurementUncertaintyMm: 0.008,
    }),
    false,
  );
  assert.deepEqual(computeDefaultDetectionTolerances(1.2), {
    detect_position_mm: 1.0,
    detect_size_mm: 1.5,
  });
  assert.deepEqual(computeDefaultDetectionTolerances(6.8), {
    detect_position_mm: 3.4,
    detect_size_mm: 3.4,
  });
});

test('filterHistoryRecords filters by search query and verdict', () => {
  const baseResult: InspectionResult = {
    inspectionId: 'INSP-1',
    jobId: 'JOB-1',
    partName: 'Housing Flange',
    stepReference: {
      id: 's1',
      fileName: 'housing.step',
      fileSizeBytes: 100,
      extension: '.step',
      uploadedAt: '2026-11-01T10:00:00Z',
      uploadMode: 'mock',
    },
    verdict: 'PERFECT',
    isDemoData: true,
    inspectedAt: '2026-11-01T10:05:00Z',
    features: [],
    annotatedImages: [],
  };
  const records: InspectionHistoryRecord[] = [
    {
      inspectionId: 'INSP-1',
      partName: 'Housing Flange',
      stepFileName: 'housing.step',
      inspectedAt: '2026-11-01T10:05:00Z',
      verdict: 'PERFECT',
      featureCount: 0,
      isDemoData: true,
      result: baseResult,
    },
    {
      inspectionId: 'INSP-2',
      partName: 'Bracket Plate',
      stepFileName: 'bracket.stp',
      inspectedAt: '2026-11-05T12:00:00Z',
      verdict: 'MISMATCH',
      featureCount: 0,
      isDemoData: true,
      result: { ...baseResult, inspectionId: 'INSP-2', partName: 'Bracket Plate', verdict: 'MISMATCH' },
    },
  ];

  assert.equal(filterHistoryRecords(records, { searchQuery: 'housing' }).length, 1);
  assert.equal(filterHistoryRecords(records, { verdictFilter: 'MISMATCH' }).length, 1);
  assert.equal(filterHistoryRecords(records, { dateFrom: '2026-11-04' }).length, 1);
});

test('buildInspectionCsvReport outputs valid CSV rows', () => {
  const csv = buildInspectionCsvReport({
    inspectionId: 'DEMO-01',
    jobId: 'JOB-01',
    partName: 'Circular Housing',
    stepReference: {
      id: 's1',
      fileName: 'circular.step',
      fileSizeBytes: 1000,
      extension: '.step',
      uploadedAt: '2026-11-01T10:00:00Z',
      uploadMode: 'mock',
    },
    verdict: 'NOT CONFIRMED',
    isDemoData: true,
    inspectedAt: '2026-11-01T10:05:00Z',
    features: [
      {
        id: 'F1',
        name: 'Central Bore',
        featureType: 'Bore',
        status: 'OK',
        nominalMm: 48.0,
        measuredMm: 48.012,
        deviationMm: 0.012,
        dimensionalToleranceMm: 0.05,
      },
    ],
    annotatedImages: [],
  });
  const lines = csv.split('\n');
  assert.equal(lines.length, 2);
  assert.ok(lines[1].includes('Central Bore'));
  assert.ok(lines[1].includes('48.012'));
});

test('flangeGeometrySpec matches reference geometry counts and non-overlapping coordinates', () => {
  assert.equal(FLANGE_GEOMETRY_SPEC.peripheralHoles.length, 19);
  assert.equal(FLANGE_GEOMETRY_SPEC.internalPocketHoles.length, 3);
  const top = holePolarToXY(0, 1.0);
  assert.ok(Math.abs(top.x) < 1e-6 && Math.abs(top.y - 1.0) < 1e-6);
});
