import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { LanguageProvider } from '../../i18n/LanguageContext';
import { PositionalSummary, percentText } from './PositionalSummary';
import { InspectionResultsView } from './InspectionResultsView';
import type { InspectionStatusResponse, PositionCheck, PositionCounts } from '../../api/pqcApi';

const counts = (over: Partial<PositionCounts>): PositionCounts => ({
  expected: 19, detected: 19, missing: 0, not_checked: 0, correct: 19, misplaced: 0, uncertain: 0, wrong_size: 0,
  extra: 0, detection_pct: 100, position_pct: 100, ...over,
});

const check = (over: Partial<PositionCheck>): PositionCheck => ({
  rule_version: 'position-check-2026-12-23.1',
  result: 'PERFECT',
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

test('a perfect part: the backend result, 19/19 detected and positioned, 100%', () => {
  const out = html(check({}));
  assert.match(out, /data-result="PERFECT"/);
  assert.match(out, /data-testid="position-result"[^>]*>PERFECT</);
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
    result: 'INCONCLUSIVE', totals: t, by_kind: { hole: t, opening: counts({ expected: 1, detected: 1, correct: 1 }) },
    uncertain: [{ feature_id: 'H2', kind: 'hole', reason: '0.45 mm from its drawing position: within the photo uncertainty' }],
    not_checked: [{ feature_id: 'H9', kind: 'hole', reason: 'outside the photo' }],
    reasons: ['1 feature(s) could not be checked in this photo: H9'],
  }));
  assert.match(out, /data-result="INCONCLUSIVE"/);
  assert.match(out, /data-testid="pos-total-detection-pct"[^>]*>not calculable</);
  assert.match(out, /data-testid="pos-total-position-pct"[^>]*>not calculable</);
  assert.doesNotMatch(out, /\d+\.\d%/);
  assert.match(out, /data-testid="position-by-kind"/); // two feature types: one row each
  assert.match(out, /2 check\(s\) this photo cannot decide/);
  assert.match(out, /H9<\/span>: outside the photo/);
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
    position_check: check({ result: 'INCONCLUSIVE', trusted_comparison: false }) } }, report, () => undefined);
  assert.match(out, /data-testid="identification-choice"/);
  assert.match(out, /Inspect as circular_top\.dxf/);
  assert.match(out, /Inspect as circular_rear\.dxf/);
});
