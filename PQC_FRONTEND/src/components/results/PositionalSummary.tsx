import React from 'react';
import { AlertTriangle, CheckCircle2, HelpCircle, XCircle } from 'lucide-react';
import type { PositionCheck, PositionCounts } from '../../api/pqcApi';
import type * as Schema from '../../api/generated/schema';

/**
 * The operator's first view: feature presence and positional verification as decided by the backend
 * (verdict.position_check). The frontend never computes the result or a percentage: a percentage the backend did
 * not give (a feature could not be checked) is shown as counts only.
 */

const RESULT_STYLE: Record<PositionCheck['result'], { box: string; text: string; icon: React.ReactNode }> = {
  PERFECT: {
    box: 'border-[#16A36A]/50 bg-[#16A36A]/10',
    text: 'text-[#0E7A4E]',
    icon: <CheckCircle2 className="h-7 w-7 text-[#16A36A]" aria-hidden="true" />,
  },
  MISMATCH: {
    box: 'border-[#DC5454]/50 bg-[#DC5454]/10',
    text: 'text-[#B53A3A]',
    icon: <XCircle className="h-7 w-7 text-[#DC5454]" aria-hidden="true" />,
  },
  INCONCLUSIVE: {
    box: 'border-[#E5A12A]/55 bg-[#E5A12A]/12',
    text: 'text-[#94620B]',
    icon: <HelpCircle className="h-7 w-7 text-[#E5A12A]" aria-hidden="true" />,
  },
};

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
  const position = percentText(c.position_pct);
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <div className="rounded-lg border border-[#DCE3E8] bg-[#FFFFFF] p-4">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-[#647586]">Feature detection</h4>
        <dl className="mt-2">
          <Row label="Expected features" value={c.expected} testId={`${prefix}-expected`} />
          <Row label="Detected" value={`${c.detected}/${c.expected}`} testId={`${prefix}-detected`} />
          {c.not_checked > 0 && (
            <Row label="Not checkable in this photo" value={c.not_checked} testId={`${prefix}-not-checked`} emphasis="warn" />
          )}
          <Row
            label="Detection accuracy"
            value={detection ?? 'not calculable'}
            testId={`${prefix}-detection-pct`}
            emphasis={detection ? undefined : 'warn'}
          />
        </dl>
      </div>
      <div className="rounded-lg border border-[#DCE3E8] bg-[#FFFFFF] p-4">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-[#647586]">Positional verification</h4>
        <dl className="mt-2">
          <Row label="Correctly positioned" value={`${c.correct}/${c.expected}`} testId={`${prefix}-correct`} />
          <Row label="Incorrectly positioned" value={c.misplaced} testId={`${prefix}-misplaced`} emphasis={c.misplaced ? 'bad' : undefined} />
          <Row label="Missing" value={c.missing} testId={`${prefix}-missing`} emphasis={c.missing ? 'bad' : undefined} />
          <Row label="Extra" value={c.extra ?? 0} testId={`${prefix}-extra`} emphasis={c.extra ? 'bad' : undefined} />
          {c.uncertain > 0 && (
            <Row label="Cannot decide from this photo" value={c.uncertain} testId={`${prefix}-uncertain`} emphasis="warn" />
          )}
          <Row
            label="Positional accuracy"
            value={position ?? 'not calculable'}
            testId={`${prefix}-position-pct`}
            emphasis={position ? undefined : 'warn'}
          />
        </dl>
      </div>
    </div>
  );
};

export const PositionalSummary: React.FC<{ check: PositionCheck }> = ({ check }) => {
  const style = RESULT_STYLE[check.result];
  const kinds = Object.entries(check.by_kind ?? {});
  const undecided = [...(check.uncertain ?? []), ...(check.not_checked ?? [])];
  const reasons = check.reasons ?? [];
  const defects = check.defects ?? [];
  return (
    <section
      data-testid="position-check"
      data-result={check.result}
      className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6"
      aria-labelledby="position-check-heading"
    >
      <h2 id="position-check-heading" className="font-display text-xl font-bold text-[#17232D]">
        Feature &amp; position inspection
      </h2>

      <div className={`mt-4 flex items-start gap-3 rounded-lg border px-4 py-3 ${style.box}`}>
        {style.icon}
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-[#647586]">Final result</p>
          <p data-testid="position-result" className={`font-display text-2xl font-bold ${style.text}`}>
            {check.result}
          </p>
          {check.summary && (
            <p data-testid="position-defect-summary" className="mt-1 text-sm text-[#17232D]">
              <span className="font-semibold">Defect identified:</span> {check.summary}
            </p>
          )}
          {reasons.length > 0 && (
            <ul data-testid="position-reasons" className="mt-1 list-disc pl-5 text-xs text-[#455563]">
              {reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="mt-4">
        <Counts c={check.totals} prefix="pos-total" />
      </div>

      {kinds.length > 1 && (
        <div className="mt-4 overflow-x-auto">
          <table data-testid="position-by-kind" className="w-full text-left text-xs">
            <thead className="text-[#647586]">
              <tr>
                <th className="py-1 pr-3 font-medium">Feature type</th>
                <th className="py-1 pr-3 font-medium">Expected</th>
                <th className="py-1 pr-3 font-medium">Detected</th>
                <th className="py-1 pr-3 font-medium">Correctly positioned</th>
                <th className="py-1 pr-3 font-medium">Incorrectly positioned</th>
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
                  <td className="py-1 pr-3">{c.detected}</td>
                  <td className="py-1 pr-3">{c.correct}</td>
                  <td className="py-1 pr-3">{c.misplaced}</td>
                  <td className="py-1 pr-3">{c.missing}</td>
                  <td className="py-1 pr-3">{c.extra ?? 0}</td>
                  <td className="py-1 pr-3">{c.uncertain + c.not_checked}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {defects.length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm font-semibold text-[#17232D]">Defective features</h3>
          <ul data-testid="position-defects" className="mt-1 space-y-1 text-sm">
            {defects.map((d, i) => (
              <li key={i} className="flex flex-wrap gap-x-2">
                <span className="font-mono font-semibold text-[#B53A3A]">{d.feature_id}</span>
                <span className="font-medium text-[#17232D]">{PROBLEM_LABEL[d.problem]}</span>
                <span className="text-[#455563]">— {d.detail}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {undecided.length > 0 && (
        <details className="mt-4 text-xs" data-testid="position-undecided">
          <summary className="cursor-pointer font-semibold text-[#94620B]">
            <AlertTriangle className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />
            {undecided.length} check(s) this photo cannot decide
          </summary>
          <ul className="mt-1 list-disc pl-5 text-[#455563]">
            {undecided.map((u, i) => (
              <li key={i}>
                <span className="font-mono">{u.feature_id}</span>: {u.reason}
              </li>
            ))}
          </ul>
        </details>
      )}

      <p className="mt-4 text-[11px] text-[#647586]">
        Presence and position only; sizes and tolerances are in the technical details below.
        {check.basis ? ` Basis: ${check.basis}.` : ''}
      </p>
    </section>
  );
};
