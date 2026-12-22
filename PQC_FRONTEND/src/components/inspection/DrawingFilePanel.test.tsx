import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { DrawingFilePanel } from './DrawingFilePanel';
import { headerDxfText } from '../../pages/inspection/NewInspectionPage';

const noop = () => {};

test('drawing panel: empty, chosen, disabled by a STEP file, and an error', () => {
  const empty = renderToStaticMarkup(
    <DrawingFilePanel drawingFile={null} drawingError={null} onDrawingSelected={noop} onRemoveDrawing={noop} />,
  );
  assert.match(empty, /Choose DXF \/ JSON drawing/);
  assert.match(empty, /accept=".dxf,.json"/);

  const file = new File(['0\nSECTION'], 'box_rear.dxf');
  const chosen = renderToStaticMarkup(
    <DrawingFilePanel drawingFile={file} drawingError={null} onDrawingSelected={noop} onRemoveDrawing={noop} />,
  );
  assert.match(chosen, /data-testid="drawing-file-name">box_rear\.dxf/);

  const disabled = renderToStaticMarkup(
    <DrawingFilePanel drawingFile={null} drawingError={null} onDrawingSelected={noop} onRemoveDrawing={noop}
      disabledReason="A new module STEP file (m.step) is chosen" />,
  );
  assert.match(disabled, /drawing-file-disabled/);
  assert.doesNotMatch(disabled, /Choose DXF \/ JSON drawing/);

  const error = renderToStaticMarkup(
    <DrawingFilePanel drawingFile={null} drawingError="x.pdf: choose a DXF file" onDrawingSelected={noop}
      onRemoveDrawing={noop} />,
  );
  assert.match(error, /role="alert"/);
});

test('stage-3 header names the chosen drawing while submitting, then what the backend used', () => {
  const file = new File(['x'], 'box_rear.dxf');
  assert.match(headerDxfText(true, null, '', null, file), /comparing with the chosen drawing box_rear\.dxf/);
  assert.match(headerDxfText(true, null, '', null, null), /selecting the DXF file/);
  assert.equal(headerDxfText(true, null, 'inspect', null, file), 'no DXF file (image-only profile)');
  const detail = {
    inspection: { inspection_id: 'i', status: 'COMPLETED', profile: 'auto' },
    report: { source_files: { drawing: 'box_rear.dxf' } },
    files: [],
  } as never;
  assert.equal(headerDxfText(false, detail, '', null, file), 'DXF file box_rear.dxf');
});
