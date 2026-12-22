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

test('openCameraStream asks for the capture resolution, falls back once, and surfaces permission errors', async () => {
  const { openCameraStream, CAPTURE_RESOLUTION, classifyCameraError } = await import('./cameraAccess');
  const fakeStream = { id: 'stream' } as unknown as MediaStream;

  const asked: MediaStreamConstraints[] = [];
  const ok = await openCameraStream(async (c) => {
    asked.push(c);
    return fakeStream;
  });
  assert.equal(ok, fakeStream);
  const video = asked[0].video as MediaTrackConstraints;
  assert.deepEqual(video.width, { ideal: CAPTURE_RESOLUTION.width });
  assert.deepEqual(video.facingMode, { ideal: 'environment' });

  const tries: MediaStreamConstraints[] = [];
  const fallback = await openCameraStream(async (c) => {
    tries.push(c);
    if (tries.length === 1) throw new DOMException('too much', 'OverconstrainedError');
    return fakeStream;
  });
  assert.equal(fallback, fakeStream);
  assert.deepEqual(tries[1], { video: true, audio: false });

  let calls = 0;
  await assert.rejects(
    openCameraStream(async () => {
      calls += 1;
      throw new DOMException('no', 'NotAllowedError');
    }),
    (err: unknown) => classifyCameraError(err, { isSecureContext: true, hasMediaDevices: true }) === 'denied',
  );
  assert.equal(calls, 1); // a refused permission is not retried
});
