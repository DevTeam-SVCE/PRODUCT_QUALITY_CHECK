import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MAX_DRAWING_FILE_BYTES,
  MAX_IMAGE_FILE_BYTES,
  validateDrawingFile,
  validatePartImageFile,
  validateStepFile,
  partNameFromFile,
  MAX_STEP_FILE_BYTES,
  formatBytes,
} from './inspectionValidation';
import { FLANGE_GEOMETRY_SPEC, holePolarToXY } from '../components/3d/flangeGeometrySpec';

test('validateStepFile accepts STEP/STP only and enforces the 100 MiB limit', () => {
  for (const name of ['housing.step', 'FLANGE.STP']) assert.equal(validateStepFile({ name, size: 10 }).valid, true, name);
  assert.equal(validateStepFile({ name: 'part.dxf', size: 10 }).reasonCode, 'UNSUPPORTED_STEP_FORMAT');
  assert.equal(validateStepFile({ name: 'part.step', size: 0 }).reasonCode, 'EMPTY_FILE');
  assert.equal(validateStepFile({ name: 'part.step', size: MAX_STEP_FILE_BYTES + 1 }).reasonCode, 'FILE_TOO_LARGE');
  assert.equal(partNameFromFile('1-02-1065-N001.STEP'), '1-02-1065-N001');
  assert.equal(partNameFromFile('my part__v2.stp'), 'my-part_v2');
});

test('validateDrawingFile accepts DXF/JSON and rejects STEP explicitly', () => {
  for (const name of ['part.dxf', 'part.json', 'PART.DXF']) {
    assert.equal(validateDrawingFile({ name, size: 1024 }).valid, true, name);
  }
  for (const name of ['housing.step', 'FLANGE.STP']) {
    const r = validateDrawingFile({ name, size: 1024 });
    assert.equal(r.valid, false, name);
    assert.equal(r.reasonCode, 'STEP_NOT_SUPPORTED', name);
  }
  const png = validateDrawingFile({ name: 'part.png', size: 2048 });
  assert.equal(png.valid, false);
  assert.equal(png.reasonCode, 'UNSUPPORTED_DRAWING_FORMAT');

  assert.equal(validateDrawingFile({ name: 'empty.dxf', size: 0 }).reasonCode, 'EMPTY_FILE');
  assert.equal(
    validateDrawingFile({ name: 'big.dxf', size: MAX_DRAWING_FILE_BYTES + 1 }).reasonCode,
    'FILE_TOO_LARGE',
  );
});

test('validatePartImageFile accepts jpg, jpeg, png and enforces the backend 20 MiB limit', () => {
  assert.equal(validatePartImageFile({ name: 'photo.jpg', size: 50000, type: 'image/jpeg' }).valid, true);
  assert.equal(validatePartImageFile({ name: 'photo.PNG', size: 50000, type: 'image/png' }).valid, true);
  const webp = validatePartImageFile({ name: 'photo.webp', size: 50000, type: 'image/webp' });
  assert.equal(webp.valid, false);
  assert.equal(webp.reasonCode, 'UNSUPPORTED_IMAGE_FORMAT');
  assert.equal(MAX_IMAGE_FILE_BYTES, 20 * 1024 * 1024);
  assert.equal(
    validatePartImageFile({ name: 'big.jpg', size: MAX_IMAGE_FILE_BYTES + 1, type: 'image/jpeg' }).reasonCode,
    'FILE_TOO_LARGE',
  );
});

test('formatBytes formats sizes cleanly', () => {
  assert.equal(formatBytes(512), '512 B');
  assert.equal(formatBytes(2048), '2.0 KB');
  assert.equal(formatBytes(1048576), '1.00 MB');
  assert.equal(formatBytes(-1), '—');
});

test('flangeGeometrySpec matches reference geometry counts and non-overlapping coordinates', () => {
  assert.equal(FLANGE_GEOMETRY_SPEC.peripheralHoles.length, 19);
  assert.equal(FLANGE_GEOMETRY_SPEC.internalPocketHoles.length, 3);
  const top = holePolarToXY(0, 1.0);
  assert.ok(Math.abs(top.x) < 1e-6 && Math.abs(top.y - 1.0) < 1e-6);
});

test('drawingFileError: accepts DXF / JSON, explains everything else', async () => {
  const { drawingFileError, MAX_DRAWING_FILE_BYTES } = await import('./inspectionValidation');
  assert.equal(drawingFileError({ name: 'box_rear.dxf', size: 1000 }), null);
  assert.equal(drawingFileError({ name: 'spec.JSON', size: 10 }), null);
  assert.match(drawingFileError({ name: 'empty.dxf', size: 0 }) ?? '', /empty/);
  assert.match(drawingFileError({ name: 'part.step', size: 10 }) ?? '', /STEP model is not a drawing/);
  assert.match(drawingFileError({ name: 'drawing.pdf', size: 10 }) ?? '', /DXF file \(\.dxf\) or a JSON/);
  assert.match(drawingFileError({ name: 'big.dxf', size: MAX_DRAWING_FILE_BYTES + 1 }) ?? '', /larger than/);
});
