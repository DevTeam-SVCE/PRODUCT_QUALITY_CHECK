import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ProductSelector, productOptions } from './ProductSelector';

const drawings = [
  { file: 'bracket-7__pz.dxf', part: 'bracket-7', view: 'pz', source: 'added' as const, has_step_model: true },
  { file: 'circular_top.dxf', part: 'circular_top', view: null, source: 'builtin' as const },
  { file: 'box_front.dxf', part: 'box_front', view: null, source: 'builtin' as const },
];

test('library drawings become product options: built-in first, new modules with their face', () => {
  assert.deepEqual(productOptions(drawings), [
    { value: 'box_front.dxf', label: 'box_front' },
    { value: 'circular_top.dxf', label: 'circular_top' },
    { value: 'bracket-7__pz.dxf', label: 'bracket-7 — +Z face' },
  ]);
});

test('automatic identification is the default; a drawing or STEP file disables the selector', () => {
  const out = renderToStaticMarkup(<ProductSelector value={null} onChange={() => undefined} drawings={drawings} loadError={null} />);
  assert.match(out, /<option value="" selected="">Identify automatically from the photo \(recommended\)<\/option>/);
  assert.match(out, /bracket-7 — \+Z face/);
  const off = renderToStaticMarkup(
    <ProductSelector value={null} onChange={() => undefined} drawings={drawings} loadError={null} disabledReason="A drawing file is chosen." />,
  );
  assert.match(off, /data-testid="product-selector-disabled"/);
  assert.doesNotMatch(off, /<select/);
});
