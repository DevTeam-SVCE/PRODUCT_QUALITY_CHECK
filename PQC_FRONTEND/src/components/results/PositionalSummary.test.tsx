import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { LanguageProvider } from '../../i18n/LanguageContext';
import { PositionalSummary, mmText, percentText } from './PositionalSummary';
import { InspectionResultsView } from './InspectionResultsView';
import type { InspectionStatusResponse, PositionCheck, PositionCounts } from '../../api/pqcApi';

const counts = (over: Partial<PositionCounts>): PositionCounts => ({
  expected: 19, detected: 19, missing: 0, not_checked: 0, correct: 19, misplaced: 0, uncertain: 0, wrong_size: 0,
  extra: 0, detection_pct: 100, position_pct: 100, ...over,
});

const check = (over: Partial<PositionCheck>): PositionCheck => ({
  rule_version: 'position-check-2026-12-28.1',
  result: 'MATCHED',
  confirmed: true,
  trusted_comparison: true,
  by_kind: { hole: counts({}) },
  totals: counts({}),
  defects: [],
  uncertain: [],
  not_checked: [],
  extras: [],
  pattern_checks: [],
  summary: null,
  reasons: ['all 19 expected features found and verified in position; no extra features; pattern checks agree'],
  basis: 'positions relative to the drawing',
  ...over,
});

const html = (c: PositionCheck) => renderToStaticMarkup(<PositionalSummary check={c} />);

test('percentText shows backend percentages only', () => {
  assert.equal(percentText(94.73), '94.7%');
  assert.equal(percentText(null), null);
  assert.equal(percentText(undefined), null);
});

test('a matched part: the backend result, 19/19 detected and positioned, 100%', () => {
  const out = html(check({}));
  assert.match(out, /data-result="MATCHED"/);
  assert.match(out, /data-testid="position-result"[^>]*>MATCHED</);
  assert.doesNotMatch(out, /data-testid="position-unconfirmed"/);
  assert.match(out, /data-testid="pos-total-detected"[^>]*>19\/19</);
  assert.match(out, /data-testid="pos-total-correct"[^>]*>19\/19</);
  assert.match(out, /data-testid="pos-total-position-pct"[^>]*>100\.0%</);
  assert.doesNotMatch(out, /Defect identified/);
  assert.doesNotMatch(out, /diameter|radius|Ø/i); // no dimensional detail in the summary
});

test('one hole out of position: MISMATCH, 18/19, 94.7 % and the defect named', () => {
  const t = counts({ correct: 18, misplaced: 1, position_pct: 94.7 });
  const out = html(check({
    result: 'MISMATCH', totals: t, by_kind: { hole: t },
    defects: [{ feature_id: 'H7', kind: 'hole', problem: 'misplaced', detail: '1.50 mm from its drawing position (limit 0.50 mm)', deviation_mm: 1.5 }],
    summary: 'One hole is incorrectly positioned (H7).', reasons: [],
  }));
  assert.match(out, /data-result="MISMATCH"/);
  assert.match(out, /data-testid="pos-total-correct"[^>]*>18\/19</);
  assert.match(out, /data-testid="pos-total-misplaced"[^>]*>1</);
  assert.match(out, /data-testid="pos-total-missing"[^>]*>0</);
  assert.match(out, /data-testid="pos-total-extra"[^>]*>0</);
  assert.match(out, /94\.7%/);
  assert.match(out, /Defect identified:<\/span> One hole is incorrectly positioned \(H7\)\./);
  assert.match(out, /Incorrectly positioned/);
});

test('a percentage the backend could not calculate is never shown; undecided checks are listed', () => {
  const t = counts({ detected: 18, not_checked: 1, correct: 17, uncertain: 1, detection_pct: null, position_pct: null });
  const out = html(check({
    result: 'NEEDS_REVIEW', confirmed: false, totals: t, by_kind: { hole: t, opening: counts({ expected: 1, detected: 1, correct: 1 }) },
    uncertain: [{ feature_id: 'H2', kind: 'hole', reason: '0.45 mm from its drawing position: within the photo uncertainty' }],
    not_checked: [{ feature_id: 'H9', kind: 'hole', reason: 'outside the photo' }],
    reasons: ['1 feature(s) could not be checked in this photo: H9'],
  }));
  assert.match(out, /data-result="NEEDS_REVIEW"/);
  assert.match(out, /data-testid="position-result"[^>]*>NEEDS REVIEW</);
  assert.match(out, /data-testid="position-unconfirmed"/);
  assert.match(out, /data-testid="pos-total-detection-pct"[^>]*>not calculable</);
  assert.match(out, /data-testid="pos-total-position-pct"[^>]*>not calculable</);
  assert.doesNotMatch(out, /\d+\.\d%/);
  assert.match(out, /data-testid="position-by-kind"/); // two feature types: one row each
  assert.match(out, /2 check\(s\) this photo cannot decide/);
  assert.match(out, /H9<\/span>: outside the photo/);
});

test('MISMATCH lists the affected feature IDs with deviation, limit and uncertainty; correct ones are not listed', () => {
  const t = counts({ expected: 5, detected: 4, correct: 2, misplaced: 1, missing: 1, uncertain: 1, extra: 1,
    position_pct: 40, detection_pct: 80 });
  const out = html(check({
    result: 'MISMATCH', totals: t, by_kind: { hole: t },
    affected_features: ['H1', 'H2', 'H4', 'U1'],
    features: [
      { feature_id: 'H1', kind: 'hole', position: 'misplaced', deviation_mm: 1.234, limit_mm: 0.5, uncertainty_mm: 0.11, reason: '1.23 mm from its drawing position (limit 0.50 mm)' },
      { feature_id: 'H2', kind: 'hole', position: 'missing', deviation_mm: null, limit_mm: 0.5, uncertainty_mm: null, reason: 'not found where the drawing places it' },
      { feature_id: 'H3', kind: 'hole', position: 'correct', deviation_mm: 0.1, limit_mm: 0.5, uncertainty_mm: 0.1, reason: null },
      { feature_id: 'H4', kind: 'hole', position: 'uncertain', deviation_mm: 0.48, limit_mm: 0.5, uncertainty_mm: 0.1, reason: 'within its uncertainty of the limit' },
      { feature_id: 'H5', kind: 'hole', position: 'correct', deviation_mm: 0.2, limit_mm: 0.5, uncertainty_mm: 0.1, reason: null },
    ],
    extras: [{ feature_id: 'U1', kind: 'hole', size_mm: 6, at_mm: [10, -20] }],
    summary: 'One hole is missing (H2); One hole is incorrectly positioned (H1); One extra feature not in the drawing (U1).',
    reasons: [],
  }));
  assert.match(out, /data-testid="pos-total-position-pct"[^>]*>40\.0%</);
  assert.match(out, /2 of 5 expected/);
  assert.match(out, /data-testid="pos-feature-H1"[\s\S]*?Misplaced[\s\S]*?1\.23[\s\S]*?0\.50[\s\S]*?0\.11/);
  assert.match(out, /data-testid="pos-feature-H2"[\s\S]*?Missing[\s\S]*?—/); // no deviation: a dash, never 0
  assert.match(out, /data-testid="pos-feature-H4"[\s\S]*?Cannot decide/);
  assert.match(out, /data-testid="pos-feature-U1"[\s\S]*?Extra/);
  assert.doesNotMatch(out, /pos-feature-H3|pos-feature-H5/);
  assert.match(out, /Defect identified:/);
  assert.doesNotMatch(out, /diameter|radius|Ø/i);
});

test('an unconfirmed result says so and calls a listed problem possible, not identified', () => {
  const t = counts({ expected: 5, correct: 2, uncertain: 3, position_pct: null });
  const out = html(check({ result: 'NEEDS_REVIEW', confirmed: false, totals: t, by_kind: { hole: t },
    summary: 'One hole is incorrectly positioned (H4).', features: [], reasons: [] }));
  assert.match(out, /data-testid="position-unconfirmed"/);
  assert.match(out, /Possible defect:/);
  assert.doesNotMatch(out, /Defect identified/);
  assert.match(out, /data-testid="pos-total-position-pct"[^>]*>not calculable</);
});

test('mmText never substitutes a zero', () => {
  assert.equal(mmText(null), '—');
  assert.equal(mmText(undefined), '—');
  assert.equal(mmText(0), '0.00');
  assert.equal(mmText(0.6261), '0.63');
});

const base: InspectionStatusResponse = {
  inspection_id: 'insp-1', status: 'COMPLETED', profile: 'auto',
  created_at: '2026-12-23T10:00:00Z', completed_at: '2026-12-23T10:00:20Z', result_status: 'NEEDS_REVIEW',
};

const renderView = (inspection: InspectionStatusResponse, report: Record<string, unknown> | null = null, onChoose?: (n: string) => void) =>
  renderToStaticMarkup(
    <LanguageProvider>
      <InspectionResultsView inspection={inspection} report={report} measurements={[]} totalMeasurements={0} files={[]}
        onChooseDrawing={onChoose} />
    </LanguageProvider>,
  );

test('the results view leads with the positional summary; measurements become collapsed technical detail', () => {
  const out = renderView({ ...base, verdict: { verdict: 'NEEDS_REVIEW', rule_version: 'r1', reasons: ['tolerances not approved'], position_check: check({}) } });
  assert.ok(out.indexOf('data-testid="position-check"') < out.indexOf('data-testid="qc-verdict"'));
  assert.match(out, /<details data-testid="feature-measurements"[^>]*>/);
  assert.doesNotMatch(out, /<details open="" data-testid="feature-measurements"/);
  // without a positional summary (older inspections) the details stay open as before
  const legacy = renderView({ ...base, verdict: { verdict: 'NEEDS_REVIEW', rule_version: 'r1', reasons: [] } });
  assert.doesNotMatch(legacy, /data-testid="position-check"/);
  assert.match(legacy, /<details open="" data-testid="feature-measurements"/);
});

test('an ambiguous identification asks which product it is and offers both drawings', () => {
  const report = {
    source_files: { drawing: 'circular_top.dxf' },
    drawing_identification: {
      method: 'automatic_identification', matched: true, status: 'ambiguous', name: 'circular_top.dxf',
      runner_up: { drawing: 'circular_rear.dxf', score: 0.88 },
    },
  };
  const out = renderView({ ...base, verdict: { verdict: 'NEEDS_REVIEW', rule_version: 'r1', reasons: [],
    position_check: check({ result: 'NEEDS_REVIEW', trusted_comparison: false, confirmed: false }) } }, report, () => undefined);
  assert.match(out, /data-testid="identification-choice"/);
  assert.match(out, /Inspect as circular_top\.dxf/);
  assert.match(out, /Inspect as circular_rear\.dxf/);
});

test('an undecided hole, a surface mark and capture warnings (rule 2026-12-28.2): shown, never as missing/extra', () => {
  const t = counts({ expected: 21, detected: 20, correct: 20, not_checked: 1, cannot_decide: 1, detection_pct: null, position_pct: null });
  const out = html(check({
    rule_version: 'position-check-2026-12-28.2',
    result: 'NEEDS_REVIEW', confirmed: false, totals: t, by_kind: { hole: t },
    features: [
      { feature_id: 'H1', kind: 'hole', position: 'correct', presence: 'found', deviation_mm: 0.1, limit_mm: 0.5, uncertainty_mm: 0.1 },
      { feature_id: 'H17', kind: 'hole', position: 'not_checked', presence: 'cannot_decide', limit_mm: 0.5,
        reason: 'presence cannot be decided from this photo' },
    ],
    surface_marks: [{ feature_id: 'M1', size_mm: 3.0, at_mm: [169.7, -107.4], reason: 'its boundary is not round' }],
    uncertain: [{ feature_id: 'M1', kind: 'surface_mark', reason: 'stands out from the surface but shows no physical wall' }],
    capture_quality: { model: 'homography', warnings: ['H17: presence cannot be decided from this photo'] },
    reasons: [],
  }));
  assert.match(out, /data-testid="pos-feature-H17"[\s\S]*?Presence undecided/);
  assert.match(out, /data-testid="pos-feature-M1"[\s\S]*?Surface mark[\s\S]*?not counted as an extra feature/);
  assert.match(out, /data-testid="position-capture-quality"[\s\S]*?presence cannot be decided/);
  assert.doesNotMatch(out, /text-\[#B53A3A\]">Extra</); // no extra row
  assert.match(out, /data-testid="pos-total-missing"[^>]*>0</);
});
