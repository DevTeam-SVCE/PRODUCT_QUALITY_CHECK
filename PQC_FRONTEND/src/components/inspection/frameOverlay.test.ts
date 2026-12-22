import test from 'node:test';
import assert from 'node:assert/strict';
import { frameColor, quadToCanvas } from './frameOverlay';

test('quadToCanvas letterboxes like object-fit: contain', () => {
  // 1920x1080 frame in a 960x960 canvas: scale 0.5, centred vertically (offset 210)
  const P = quadToCanvas([[0, 0], [1920, 0], [1920, 1080], [0, 1080]], [1920, 1080], 960, 960);
  assert.deepEqual(P[0], [0, 210]);
  assert.deepEqual(P[2], [960, 750]);
});

test('frameColor follows the backend state', () => {
  assert.equal(frameColor('captured'), '#16A36A');
  assert.equal(frameColor('adjust'), '#F0A83A');
  assert.equal(frameColor('searching'), '#EEEEEE');
});
