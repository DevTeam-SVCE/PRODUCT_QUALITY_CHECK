import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CircleSlash,
  Eye,
  HelpCircle,
  XCircle,
} from 'lucide-react';
import type {
  CoreFeatureStatus,
  FeatureStatus,
} from '../../types/inspection';
import type { ResultStatus } from '../../api/pqcApi';
import { useAppTranslation } from '../../i18n/LanguageContext';

const STATUS_STYLES: Record<
  CoreFeatureStatus | 'UNKNOWN',
  { color: string; bg: string; border: string }
> = {
  OK: {
    color: 'text-[#16A36A]',
    bg: 'bg-[#16A36A]/8',
    border: 'border-[#16A36A]/30',
  },
  DETECTED: {
    color: 'text-[#6A791D]',
    bg: 'bg-[#A4B83D]/14',
    border: 'border-[#A4B83D]/55',
  },
  DEVIATES: {
    color: 'text-[#DC5454]',
    bg: 'bg-[#DC5454]/8',
    border: 'border-[#DC5454]/30',
  },
  MISSING: {
    color: 'text-[#A23674]',
    bg: 'bg-[#C44E91]/12',
    border: 'border-[#C44E91]/45',
  },
  'NOT MEASURED': {
    color: 'text-[#647586]',
    bg: 'bg-[#8495A5]/10',
    border: 'border-[#8495A5]/30',
  },
  UNKNOWN: {
    color: 'text-[#B57614]',
    bg: 'bg-[#E5A12A]/14',
    border: 'border-[#E5A12A]/45',
  },
};

const FALLBACK_STYLE = {
  color: 'text-[#647586]',
  bg: 'bg-[#E9EFF2]',
  border: 'border-[#DCE3E8]',
};

export const FeatureStatusIndicator: React.FC<{ status: FeatureStatus }> = ({
  status,
}) => {
  const { t } = useAppTranslation();
  const style =
    (STATUS_STYLES as Record<string, { color: string; bg: string; border: string }>)[
      status
    ] ?? FALLBACK_STYLE;

  const Icon =
    status === 'OK'
      ? CheckCircle2
      : status === 'DETECTED'
        ? Eye
        : status === 'DEVIATES'
          ? AlertTriangle
          : status === 'MISSING'
            ? XCircle
            : status === 'NOT MEASURED'
              ? CircleSlash
              : HelpCircle;

  const label = (t.statuses as Record<string, string>)[status] ?? status;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-xs font-medium whitespace-nowrap ${style.color} ${style.bg} ${style.border}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
};

/**
 * The backend's overall QC verdict (result_status). The frontend never computes or infers it:
 * null means the backend stored no verdict (inspection from before verdicts existed, or not completed).
 */
export const QcVerdictBadge: React.FC<{ verdict: ResultStatus | null | undefined; large?: boolean }> = ({
  verdict,
  large = false,
}) => {
  const { t } = useAppTranslation();
  const key = verdict ?? 'NOT_EVALUATED';
  const style =
    key === 'PASS'
      ? 'text-[#16A36A] border-[#16A36A]/40 bg-[#16A36A]/10'
      : key === 'REJECT'
        ? 'text-[#DC5454] border-[#DC5454]/40 bg-[#DC5454]/10'
        : key === 'NEEDS_REVIEW'
          ? 'text-[#94620B] border-[#E5A12A]/50 bg-[#E5A12A]/12'
          : key === 'DETECTION_ONLY'
            ? 'text-[#3985D6] border-[#3985D6]/40 bg-[#3985D6]/10'
            : 'text-[#647586] border-[#DCE3E8] bg-[#F2F5F7]';
  const Icon = key === 'PASS' ? CheckCircle2 : key === 'REJECT' ? XCircle : AlertTriangle;
  return (
    <span
      data-verdict={key}
      className={`inline-flex items-center gap-1.5 rounded border font-semibold whitespace-nowrap ${
        large ? 'px-3.5 py-1.5 text-base' : 'px-2 py-0.5 text-xs'
      } ${style}`}
    >
      <Icon className={large ? 'h-5 w-5 shrink-0' : 'h-3.5 w-3.5 shrink-0'} aria-hidden="true" />
      <span>{t.verdicts[key]}</span>
    </span>
  );
};
