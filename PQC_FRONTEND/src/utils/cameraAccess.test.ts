import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildCameraConstraints,
  classifyCameraError,
  shouldRetryWithBasicConstraints,
} from './cameraAccess.ts';

test('classifyCameraError maps permission, hardware, busy, and context errors accurately', () => {
  assert.equal(
    classifyCameraError(
      { name: 'NotAllowedError' },
      { isSecureContext: true, hasMediaDevices: true },
    ),
    'denied',
  );
  assert.equal(
    classifyCameraError(
      { name: 'PermissionDeniedError' },
      { isSecureContext: true, hasMediaDevices: true },
    ),
    'denied',
  );
  assert.equal(
    classifyCameraError(
      { name: 'SecurityError' },
      { isSecureContext: true, hasMediaDevices: true },
    ),
    'insecure_context',
  );
  assert.equal(
    classifyCameraError(
      { name: 'NotAllowedError' },
      { isSecureContext: false, hasMediaDevices: true },
    ),
    'insecure_context',
  );
  assert.equal(
    classifyCameraError(
      { name: 'NotFoundError' },
      { isSecureContext: true, hasMediaDevices: true },
    ),
    'unavailable',
  );
  assert.equal(
    classifyCameraError(
      { name: 'NotReadableError' },
      { isSecureContext: true, hasMediaDevices: true },
    ),
    'busy',
  );
  assert.equal(
    classifyCameraError(
      { name: 'TrackStartError' },
      { isSecureContext: true, hasMediaDevices: true },
    ),
    'busy',
  );
  assert.equal(
    classifyCameraError(null, { isSecureContext: true, hasMediaDevices: false }),
    'unavailable',
  );
  assert.equal(
    classifyCameraError(new Error('Unknown failure'), {
      isSecureContext: true,
      hasMediaDevices: true,
    }),
    'error',
  );
});

test('shouldRetryWithBasicConstraints identifies overconstrained and type errors', () => {
  assert.equal(shouldRetryWithBasicConstraints({ name: 'OverconstrainedError' }), true);
  assert.equal(
    shouldRetryWithBasicConstraints({ name: 'ConstraintNotSatisfiedError' }),
    true,
  );
  assert.equal(shouldRetryWithBasicConstraints({ name: 'TypeError' }), true);
  assert.equal(shouldRetryWithBasicConstraints({ name: 'NotAllowedError' }), false);
});

test('buildCameraConstraints uses exact deviceId when provided and ideal facingMode otherwise', () => {
  const byFacing = buildCameraConstraints('environment');
  assert.deepEqual(byFacing, {
    video: {
      facingMode: { ideal: 'environment' },
      width: { ideal: 1280 },
      height: { ideal: 720 },
    },
    audio: false,
  });

  const byDevice = buildCameraConstraints('user', 'cam-usb-01');
  assert.deepEqual(byDevice, {
    video: {
      deviceId: { exact: 'cam-usb-01' },
      width: { ideal: 1280 },
      height: { ideal: 720 },
    },
    audio: false,
  });
});
