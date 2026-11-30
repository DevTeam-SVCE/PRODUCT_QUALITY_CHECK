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
  OverallVerdict,
} from '../../types/inspection';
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

export const VerdictIndicator: React.FC<{ verdict?: OverallVerdict }> = ({
  verdict,
}) => {
  const { t } = useAppTranslation();
  if (!verdict) {
    return (
      <span className="text-sm font-medium text-[#647586]">
        {t.results.notAvailable}
      </span>
    );
  }

  const style =
    verdict === 'PERFECT'
      ? 'text-[#16A36A] border-[#16A36A]/30 bg-[#16A36A]/8'
      : verdict === 'NOT CONFIRMED'
        ? 'text-[#7C9A10] border-[#7C9A10]/30 bg-[#7C9A10]/10'
        : 'text-[#DC5454] border-[#DC5454]/30 bg-[#DC5454]/8';

  const Icon =
    verdict === 'PERFECT'
      ? CheckCircle2
      : verdict === 'NOT CONFIRMED'
        ? AlertTriangle
        : XCircle;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 text-xs font-semibold whitespace-nowrap ${style}`}
    >
      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{t.verdicts[verdict]}</span>
    </span>
  );
};
