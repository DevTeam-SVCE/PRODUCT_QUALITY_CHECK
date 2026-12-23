import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { LanguageProvider } from '../../i18n/LanguageContext';
import { InspectionResultsView } from './InspectionResultsView';
import type { FeatureMeasurement, InspectionStatusResponse } from '../../api/pqcApi';

const base: InspectionStatusResponse = {
  inspection_id: 'insp-1',
  status: 'COMPLETED',
  profile: 'drawing',
  created_at: '2026-12-02T10:00:00Z',
  completed_at: '2026-12-02T10:00:20Z',
};

const hole: FeatureMeasurement = {
  feature_id: 'H1',
  kind: 'hole',
  status: 'OK',
  dimension_check: 'OK',
  nominal: { x: 148.5, y: -105, d: 29 },
  measured: { x: 148.551, y: -105.057, size: 29.045 },
  position_dev_mm: 0.076,
  diameter_dev_mm: 0.045,
  tol_mm: 0.5,
  pos_tol_mm: 0.5,
  tolerance_source: 'default_experimental',
  qc_status: 'NOT_CONFIGURED',
};

function render(inspection: InspectionStatusResponse, report: Record<string, unknown> | null, rows: FeatureMeasurement[] = []) {
  return renderToStaticMarkup(
    <LanguageProvider>
      <InspectionResultsView
        inspection={inspection}
        report={report}
        measurements={rows}
        totalMeasurements={rows.length}
        files={[]}
      />
    </LanguageProvider>,
  );
}

test('shows the backend verdict, its reasons and the scale source; never computes one', () => {
  const html = render(
    {
      ...base,
      result_status: 'NEEDS_REVIEW',
      verdict: {
        verdict: 'NEEDS_REVIEW',
        rule_version: 'r1',
        reasons: ['14 feature(s) NOT_CONFIGURED: H1'],
        feature_counts: { NOT_CONFIGURED: 1 },
      },
      scale: {
        source: 'drawing_fit',
        mm_per_px: 0.21,
        independent: false,
        validated: false,
        issues: ['scale fitted from the drawing itself'],
      },
    },
    { dims_px: { outer_d: 812.5 } },
    [hole],
  );
  assert.match(html, /data-verdict="NEEDS_REVIEW"/);
  assert.match(html, /14 feature\(s\) NOT_CONFIGURED: H1/);
  assert.match(html, /fitted from the drawing itself/);
  assert.match(html, /QC feature counts/);
  assert.match(html, /not independent/);
  // all features OK in the engine is still not shown as PASS: the verdict is the backend's
  assert.doesNotMatch(html, /data-verdict="PASS"/);
});

test('shows the product model, an ambiguous identification, comparison doubts and tolerance sources', () => {
  const html = render(
    {
      ...base,
      result_status: 'NEEDS_REVIEW',
      verdict: {
        verdict: 'NEEDS_REVIEW',
        rule_version: 'qc-verdict-2026-12-09.1',
        reasons: ['the drawing identification is ambiguous'],
        comparison_doubts: ['the drawing identification is ambiguous (circular_top.dxf vs circular_rear.dxf, margin 0.01)'],
        tolerances: { by_source: { default_experimental: 24 }, not_approved: ['H1', 'H2'] },
      },
    },
    {
      drawing_identification: {
        method: 'automatic_identification',
        matched: true,
        name: 'circular_top.dxf',
        status: 'ambiguous',
        score: 0.9,
        runner_up: { drawing: 'circular_rear.dxf', score: 0.89 },
        product_model: { model: 'circular', label: 'Circular model', face: 'top face' },
      },
    },
  );
  assert.match(html, /data-testid="product-model"[^>]*>Circular model — top face/);
  assert.match(html, /data-testid="drawing-ambiguous"/);
  assert.match(html, /circular_rear\.dxf<!-- --> scored|circular_rear\.dxf scored/);
  assert.match(html, /data-testid="qc-comparison-doubts"/);
  assert.match(html, /24 default experimental/);
  assert.match(html, /2 feature\(s\) without an approved tolerance/);
});

test('pixel measurements are labelled px and never converted or labelled mm', () => {
  const html = render(
    { ...base, result_status: 'DETECTION_ONLY', profile: 'inspect',
      verdict: { verdict: 'DETECTION_ONLY', rule_version: 'r1', reasons: ['photo-only'] },
      scale: { source: 'manual_entry', mm_per_px: 0.25, issues: [] } },
    { dims_px: { outer_d: 812.5 }, mm_per_px: 0.25 },
  );
  assert.match(html, /812\.50 px/);
  assert.doesNotMatch(html, /203\.1/); // 812.5 x 0.25: no frontend conversion
  assert.doesNotMatch(html, /mm \(px/);
  assert.match(html, /length \(px\)/);
});

test('drawing feature values carry mm units, tolerance and its source', () => {
  const html = render({ ...base, result_status: 'NEEDS_REVIEW',
    verdict: { verdict: 'NEEDS_REVIEW', rule_version: 'r1', reasons: [] } }, null, [hole]);
  assert.match(html, /nominal x \/ y \/ Ø or L×W \(mm\)/);
  assert.match(html, /measured x \/ y \/ Ø or L×W \(mm\)/);
  assert.match(html, /148\.551 \/ -105\.057 \/ 29\.045/);
  assert.match(html, /0\.50 \/ 0\.50/);
  assert.match(html, /default_experimental/);
  assert.match(html, /Size: default_experimental/);
  assert.match(html, /Position: default_experimental/);
  assert.match(html, /QC basis: default_experimental/);
  assert.match(html, /NOT_CONFIGURED/);
});

test('inspections stored before verdicts show NOT EVALUATED and no inferred verdict', () => {
  const legacy = { ...hole, measured: null, qc_status: null, tolerance_source: null, tol_mm: null, pos_tol_mm: null };
  const html = render({ ...base, result_status: null, verdict: null, scale: null }, null, [legacy]);
  assert.match(html, /data-verdict="NOT_EVALUATED"/);
  assert.match(html, /stored before the backend computed QC verdicts/);
  assert.match(html, /not evaluated/);
  assert.doesNotMatch(html, /data-verdict="(PASS|REJECT)"/);
});

test('no frontend source defines or derives the old PERFECT / NOT CONFIRMED / MISMATCH verdicts', () => {
  const root = join(process.cwd(), 'src');
  const files: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      // generated from the backend's OpenAPI schema: the backend's own result names (e.g. position_check.result)
      if (statSync(path).isDirectory()) {
        if (path !== join(root, 'api', 'generated')) walk(path);
      }
      else if (/\.(ts|tsx)$/.test(name) && !name.endsWith('.test.ts') && !name.endsWith('.test.tsx')) files.push(path);
    }
  };
  walk(root);
  const offenders = files.filter((f) => /'PERFECT'|"PERFECT"|'NOT CONFIRMED'|OverallVerdict/.test(readFileSync(f, 'utf8')));
  assert.deepEqual(offenders, []);
});

test('states the measurement basis: image estimate, its uncertainty, and that accuracy is not validated', () => {
  const html = render(
    {
      ...base,
      result_status: 'NEEDS_REVIEW',
      scale: {
        source: 'drawing_fit',
        mm_per_px: 0.26,
        independent: false,
        validated: false,
        issues: [],
        measurement_basis: {
          kind: 'image_estimate',
          accuracy_validated: false,
          statement: 'Image-based estimates, not physical measurements: the scale is fitted from the drawing itself.',
          image_uncertainty_mm: { edge: 0.21, hole_position: 0.12 },
          uncertainty_excludes: ['lens distortion'],
        },
      },
    },
    null,
  );
  assert.match(html, /data-testid="measurement-basis"/);
  assert.match(html, /image-based estimate/);
  assert.match(html, /not physical measurements/);
  assert.match(html, /edge ±0\.21 mm/);
  assert.match(html, /excludes lens distortion/);
  assert.match(html, /Physical accuracy not validated/);
});

test('an opening shows its length × width and its size deviation', () => {
  const opening: FeatureMeasurement = {
    feature_id: 'W1',
    kind: 'opening',
    status: 'DEVIATES',
    dimension_check: 'DEVIATES',
    nominal: { x: 150.88, y: -105, length: 25.675, width: 25.65 },
    measured: { x: 150.9, y: -105.2, length: 17.49, width: 15.56 },
    size_dev_mm: -10.09,
    tol_mm: 0.5,
    pos_tol_mm: 0.5,
    tolerance_source: 'default_experimental',
  };
  const html = render({ ...base, result_status: 'NEEDS_REVIEW' }, null, [opening]);
  assert.match(html, /25\.675×25\.650/);
  assert.match(html, /17\.490×15\.560/);
  assert.match(html, /-10\.090/);
});
