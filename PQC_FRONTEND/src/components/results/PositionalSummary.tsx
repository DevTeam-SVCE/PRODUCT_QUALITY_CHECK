import React from 'react';
import { AlertTriangle, CheckCircle2, HelpCircle, XCircle } from 'lucide-react';
import type { PositionCheck, PositionCounts } from '../../api/pqcApi';
import type * as Schema from '../../api/generated/schema';

/**
 * The operator's first view: feature presence and positional verification as decided by the backend
 * (verdict.position_check). The frontend never computes the result or a percentage: a percentage the backend did
 * not give (a feature could not be checked) is shown as counts only.
 */

type ResultStyle = { box: string; text: string; label: string; icon: React.ReactNode };

const RESULT_STYLE: Record<PositionCheck['result'], ResultStyle> = {
  MATCHED: {
    box: 'border-[#16A36A]/50 bg-[#16A36A]/10',
    text: 'text-[#0E7A4E]',
    label: 'MATCHED',
    icon: <CheckCircle2 className="h-7 w-7 text-[#16A36A]" aria-hidden="true" />,
  },
  MISMATCH: {
    box: 'border-[#DC5454]/50 bg-[#DC5454]/10',
    text: 'text-[#B53A3A]',
    label: 'MISMATCH',
    icon: <XCircle className="h-7 w-7 text-[#DC5454]" aria-hidden="true" />,
  },
  NEEDS_REVIEW: {
    box: 'border-[#E5A12A]/55 bg-[#E5A12A]/12',
    text: 'text-[#94620B]',
    label: 'NEEDS REVIEW',
    icon: <HelpCircle className="h-7 w-7 text-[#E5A12A]" aria-hidden="true" />,
  },
};

// an unknown word (should not happen: the backend maps older words) is shown as needing review, never as a pass
const styleFor = (result: string): ResultStyle =>
  RESULT_STYLE[result as PositionCheck['result']] ?? { ...RESULT_STYLE.NEEDS_REVIEW, label: result };

const POSITION_LABEL: Record<Schema.PositionFeature['position'], string> = {
  correct: 'Correct',
  misplaced: 'Misplaced',
  uncertain: 'Cannot decide',
  missing: 'Missing',
  not_checked: 'Not checkable',
};

const POSITION_TONE: Record<Schema.PositionFeature['position'], string> = {
  correct: 'text-[#0E7A4E]',
  misplaced: 'text-[#B53A3A]',
  missing: 'text-[#B53A3A]',
  uncertain: 'text-[#94620B]',
  not_checked: 'text-[#94620B]',
};

/** "0.63" for a backend millimetre value; an em dash when the backend gave none (never 0). */
export function mmText(v: number | null | undefined, digits = 2): string {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : '—';
}

const PROBLEM_LABEL: Record<Schema.PositionDefect['problem'], string> = {
  missing: 'Missing',
  misplaced: 'Incorrectly positioned',
  wrong_size: 'Different size',
  extra: 'Extra (not in the drawing)',
  pattern: 'Pattern / spacing does not match',
};

const KIND_LABEL: Record<string, string> = { hole: 'Holes', opening: 'Openings', contour: 'Cut-outs' };

/** "94.7%" for a backend percentage; null when the backend gave none. */
export function percentText(pct: number | null | undefined): string | null {
  return typeof pct === 'number' && Number.isFinite(pct) ? `${pct.toFixed(1)}%` : null;
}

const Row: React.FC<{ label: string; value: React.ReactNode; testId?: string; emphasis?: 'bad' | 'warn' }> = ({
  label,
  value,
  testId,
  emphasis,
}) => (
  <div className="flex items-baseline justify-between gap-4 border-b border-[#DCE3E8]/70 py-1.5 last:border-0">
    <dt className="text-sm text-[#455563]">{label}</dt>
    <dd
      data-testid={testId}
      className={`font-mono text-sm font-semibold tabular-nums ${
        emphasis === 'bad' ? 'text-[#B53A3A]' : emphasis === 'warn' ? 'text-[#94620B]' : 'text-[#17232D]'
      }`}
    >
      {value}
    </dd>
  </div>
);

const Counts: React.FC<{ c: PositionCounts; prefix: string }> = ({ c, prefix }) => {
  const detection = percentText(c.detection_pct);
  return (
    <dl className="grid grid-cols-2 gap-x-6 sm:grid-cols-4">
      <Row label="Expected" value={c.expected} testId={`${prefix}-expected`} />
      <Row label="Detected" value={`${c.detected}/${c.expected}`} testId={`${prefix}-detected`} />
      <Row label="Correctly positioned" value={`${c.correct}/${c.expected}`} testId={`${prefix}-correct`} />
      <Row label="Misplaced" value={c.misplaced} testId={`${prefix}-misplaced`} emphasis={c.misplaced ? 'bad' : undefined} />
      <Row label="Missing" value={c.missing} testId={`${prefix}-missing`} emphasis={c.missing ? 'bad' : undefined} />
      <Row label="Extra" value={c.extra ?? 0} testId={`${prefix}-extra`} emphasis={c.extra ? 'bad' : undefined} />
      <Row label="Cannot decide" value={c.uncertain} testId={`${prefix}-uncertain`} emphasis={c.uncertain ? 'warn' : undefined} />
      <Row label="Not checkable" value={c.not_checked} testId={`${prefix}-not-checked`} emphasis={c.not_checked ? 'warn' : undefined} />
      <Row
        label="Detection"
        value={detection ?? 'not calculable'}
        testId={`${prefix}-detection-pct`}
        emphasis={detection ? undefined : 'warn'}
      />
    </dl>
  );
};

export const PositionalSummary: React.FC<{ check: PositionCheck }> = ({ check }) => {
  const style = styleFor(check.result);
  const kinds = Object.entries(check.by_kind ?? {});
  const reasons = check.reasons ?? [];
  const defects = check.defects ?? [];
  const features = check.features ?? [];
  const affected = features.filter((f) => f.position !== 'correct');
  const extras = features.length ? check.extras ?? [] : [];
  // stand out from the surface without a physical wall (stain?): listed, never counted as extras
  const marks = features.length ? check.surface_marks ?? [] : [];
  const captureWarnings = ((check.capture_quality as { warnings?: unknown } | null | undefined)?.warnings ?? []) as string[];
  // with a per-feature list, missing / misplaced / extra are in the affected-features table; reports of an older
  // rule have none, and all their defects are listed here
  const listedDefects = features.length
    ? defects.filter((d) => d.problem === 'pattern' || d.problem === 'wrong_size')
    : defects;
  // reports of an older rule carry no per-feature list: their uncertain / not-checked notes are shown instead
  const legacyUndecided = features.length ? [] : [...(check.uncertain ?? []), ...(check.not_checked ?? [])];
  const patternUndecided = features.length ? (check.uncertain ?? []).filter((u) => u.kind === 'pattern') : [];
  const position = percentText(check.totals.position_pct);
  const t = check.totals;
  const unconfirmed = check.confirmed === false || !check.trusted_comparison;
  return (
    <section
      data-testid="position-check"
      data-result={check.result}
      className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6"
      aria-labelledby="position-check-heading"
    >
      <h2 id="position-check-heading" className="font-display text-xl font-bold text-[#17232D]">
        Feature position inspection
      </h2>

      <div className={`mt-4 flex flex-wrap items-start gap-3 rounded-lg border px-4 py-3 ${style.box}`}>
        {style.icon}
        <div className="min-w-0 flex-1">
          <p className="text-xs font-medium uppercase tracking-wide text-[#647586]">Result</p>
          <p data-testid="position-result" className={`font-display text-2xl font-bold ${style.text}`}>
            {style.label}
          </p>
          {unconfirmed && (
            <p data-testid="position-unconfirmed" className="mt-0.5 text-xs font-semibold text-[#94620B]">
              Not confirmed: the photo cannot decide; possible problems are listed for a check on the part.
            </p>
          )}
          {check.summary && (
            <p data-testid="position-defect-summary" className="mt-1 text-sm text-[#17232D]">
              <span className="font-semibold">{check.result === 'MISMATCH' ? 'Defect identified:' : 'Possible defect:'}</span>{' '}
              {check.summary}
            </p>
          )}
        </div>
        <div className="text-right">
          <p className="text-xs font-medium uppercase tracking-wide text-[#647586]">Correctly positioned</p>
          <p data-testid="pos-total-position-pct" className={`font-display text-2xl font-bold tabular-nums ${position ? 'text-[#17232D]' : 'text-[#94620B]'}`}>
            {position ?? 'not calculable'}
          </p>
          <p className="font-mono text-xs text-[#455563]">
            {t.correct} of {t.expected} expected
          </p>
        </div>
      </div>

      {reasons.length > 0 && (
        <ul data-testid="position-reasons" className="mt-2 list-disc pl-5 text-xs text-[#455563]">
          {reasons.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
      )}

      <div className="mt-4 rounded-lg border border-[#DCE3E8] p-4">
        <Counts c={t} prefix="pos-total" />
      </div>

      {captureWarnings.length > 0 && (
        <div data-testid="position-capture-quality" className="mt-3 rounded-lg border border-[#E9D7A8] bg-[#FFF9EC] px-4 py-2">
          <p className="text-xs font-semibold text-[#94620B]">Photo limits this comparison</p>
          <ul className="mt-1 list-disc pl-5 text-xs text-[#455563]">
            {captureWarnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {(affected.length > 0 || extras.length > 0 || marks.length > 0) && (
        <div className="mt-4 overflow-x-auto">
          <h3 className="text-sm font-semibold text-[#17232D]">Affected features</h3>
          <table data-testid="position-affected" className="mt-1 w-full text-left text-xs">
            <thead className="text-[#647586]">
              <tr>
                <th className="py-1 pr-3 font-medium">Feature</th>
                <th className="py-1 pr-3 font-medium">Position</th>
                <th className="py-1 pr-3 text-right font-medium">Deviation (mm)</th>
                <th className="py-1 pr-3 text-right font-medium">Limit (mm)</th>
                <th className="py-1 pr-3 text-right font-medium">± Uncertainty (mm)</th>
                <th className="py-1 pr-3 font-medium">Why</th>
              </tr>
            </thead>
            <tbody>
              {affected.map((f) => (
                <tr key={f.feature_id} data-testid={`pos-feature-${f.feature_id}`} className="border-t border-[#DCE3E8] align-top">
                  <td className="py-1 pr-3 font-mono font-semibold text-[#17232D]">{f.feature_id}</td>
                  <td className={`py-1 pr-3 font-semibold ${POSITION_TONE[f.position]}`}>
                    {f.presence === 'cannot_decide' ? 'Presence undecided' : POSITION_LABEL[f.position]}
                  </td>
                  <td className="py-1 pr-3 text-right font-mono tabular-nums">{mmText(f.deviation_mm)}</td>
                  <td className="py-1 pr-3 text-right font-mono tabular-nums">{mmText(f.limit_mm)}</td>
                  <td className="py-1 pr-3 text-right font-mono tabular-nums">{mmText(f.uncertainty_mm)}</td>
                  <td className="py-1 pr-3 text-[#455563]">{f.reason ?? ''}</td>
                </tr>
              ))}
              {extras.map((e) => (
                <tr key={e.feature_id} data-testid={`pos-feature-${e.feature_id}`} className="border-t border-[#DCE3E8] align-top">
                  <td className="py-1 pr-3 font-mono font-semibold text-[#17232D]">{e.feature_id}</td>
                  <td className="py-1 pr-3 font-semibold text-[#B53A3A]">Extra</td>
                  <td className="py-1 pr-3 text-right font-mono">—</td>
                  <td className="py-1 pr-3 text-right font-mono">—</td>
                  <td className="py-1 pr-3 text-right font-mono">—</td>
                  <td className="py-1 pr-3 text-[#455563]">
                    {e.kind === 'hole' ? 'a round feature' : 'a feature'} not in the drawing
                    {e.at_mm?.length === 2 && e.at_mm.every((v) => typeof v === 'number')
                      ? ` at (${mmText(e.at_mm[0], 1)}, ${mmText(e.at_mm[1], 1)}) mm`
                      : ''}
                  </td>
                </tr>
              ))}
              {marks.map((m) => (
                <tr key={m.feature_id} data-testid={`pos-feature-${m.feature_id}`} className="border-t border-[#DCE3E8] align-top">
                  <td className="py-1 pr-3 font-mono font-semibold text-[#17232D]">{m.feature_id}</td>
                  <td className="py-1 pr-3 font-semibold text-[#94620B]">Surface mark</td>
                  <td className="py-1 pr-3 text-right font-mono">—</td>
                  <td className="py-1 pr-3 text-right font-mono">—</td>
                  <td className="py-1 pr-3 text-right font-mono">—</td>
                  <td className="py-1 pr-3 text-[#455563]">
                    not counted as an extra feature{m.reason ? `: ${m.reason}` : ''}; check it on the part
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(listedDefects.length > 0 || patternUndecided.length > 0) && (
        <ul data-testid="position-defects" className="mt-3 space-y-1 text-xs">
          {listedDefects.map((d, i) => (
            <li key={i} className="flex flex-wrap gap-x-2">
              <span className="font-mono font-semibold text-[#B53A3A]">{d.feature_id}</span>
              <span className="font-medium text-[#17232D]">{PROBLEM_LABEL[d.problem]}</span>
              <span className="text-[#455563]">— {d.detail}</span>
            </li>
          ))}
          {patternUndecided.map((u, i) => (
            <li key={`u${i}`} className="flex flex-wrap gap-x-2">
              <span className="font-mono font-semibold text-[#94620B]">{u.feature_id}</span>
              <span className="text-[#455563]">— {u.reason}</span>
            </li>
          ))}
        </ul>
      )}

      {legacyUndecided.length > 0 && (
        <details className="mt-4 text-xs" data-testid="position-undecided">
          <summary className="cursor-pointer font-semibold text-[#94620B]">
            <AlertTriangle className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />
            {legacyUndecided.length} check(s) this photo cannot decide
          </summary>
          <ul className="mt-1 list-disc pl-5 text-[#455563]">
            {legacyUndecided.map((u, i) => (
              <li key={i}>
                <span className="font-mono">{u.feature_id}</span>: {u.reason}
              </li>
            ))}
          </ul>
        </details>
      )}

      {kinds.length > 1 && (
        <details className="mt-4 text-xs">
          <summary className="cursor-pointer font-semibold text-[#455563]">By feature type</summary>
          <table data-testid="position-by-kind" className="mt-1 w-full text-left text-xs">
            <thead className="text-[#647586]">
              <tr>
                <th className="py-1 pr-3 font-medium">Feature type</th>
                <th className="py-1 pr-3 font-medium">Expected</th>
                <th className="py-1 pr-3 font-medium">Correct</th>
                <th className="py-1 pr-3 font-medium">Misplaced</th>
                <th className="py-1 pr-3 font-medium">Missing</th>
                <th className="py-1 pr-3 font-medium">Extra</th>
                <th className="py-1 pr-3 font-medium">Cannot decide</th>
              </tr>
            </thead>
            <tbody className="font-mono tabular-nums text-[#17232D]">
              {kinds.map(([kind, c]) => (
                <tr key={kind} className="border-t border-[#DCE3E8]">
                  <td className="py-1 pr-3 font-sans">{KIND_LABEL[kind] ?? kind}</td>
                  <td className="py-1 pr-3">{c.expected}</td>
                  <td className="py-1 pr-3">{c.correct}</td>
                  <td className="py-1 pr-3">{c.misplaced}</td>
                  <td className="py-1 pr-3">{c.missing}</td>
                  <td className="py-1 pr-3">{c.extra ?? 0}</td>
                  <td className="py-1 pr-3">{c.uncertain + c.not_checked}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}

      <p className="mt-4 text-[11px] text-[#647586]">
        Presence and position only. Each feature is compared with a reference fitted without it; its uncertainty
        comes from the measurement precision. Sizes and tolerances are in the technical details below.
        {check.basis ? ` Basis: ${check.basis}.` : ''}
      </p>
    </section>
  );
};
