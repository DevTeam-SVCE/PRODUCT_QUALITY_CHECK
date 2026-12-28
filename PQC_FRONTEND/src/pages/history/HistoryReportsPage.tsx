import { AuthedFileLink } from '../../components/files/AuthedFile';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { AnimatePresence, motion } from 'motion/react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle, Download, FileBarChart2, FolderOpen, Loader2, RefreshCw } from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';
import {
  describeApiError,
  listInspections,
  type InspectionHistoryResponse,
  type InspectionProfile,
  type InspectionStatus,
  type PositionHeadline,
  type ResultStatusFilter,
} from '../../api/pqcApi';
import { loadInspectionDetail, type InspectionDetail } from '../../api/inspectionDetail';
import { formatBytes } from '../../utils/inspectionValidation';
import { InspectionResultsView } from '../../components/results/InspectionResultsView';
import { QcVerdictBadge } from '../../components/ui/StatusBadge';

type ActiveTab = 'history' | 'analysis' | 'reports';

const PAGE_SIZE = 20;
/**
 * What the History list shows. A failed GET /inspections is an error, never "no inspections": the empty state
 * is only shown after the backend answered with total 0 (and no filter is narrowing it).
 */
export function historyListState(
  loading: boolean,
  error: string | null,
  page: InspectionHistoryResponse | null,
  hasFilters: boolean,
): 'error' | 'loading' | 'empty' | 'list' {
  if (error) return 'error';
  if (!page) return 'loading';
  if (page.total === 0 && !hasFilters && !loading) return 'empty';
  return 'list';
}

const POSITION_STYLE: Record<PositionHeadline['result'], string> = {
  MATCHED: 'text-[#0E7A4E] border-[#16A36A]/30 bg-[#16A36A]/8',
  MISMATCH: 'text-[#B53A3A] border-[#DC5454]/30 bg-[#DC5454]/8',
  NEEDS_REVIEW: 'text-[#94620B] border-[#E5A12A]/40 bg-[#E5A12A]/10',
};

/** The history list's positional cell: the backend's result, its percentage (or the counts when it gave none). */
export function positionCellText(p: PositionHeadline | null | undefined): string {
  if (!p) return '—';
  const word = p.result === 'NEEDS_REVIEW' ? 'NEEDS REVIEW' : p.result;
  const pct = typeof p.position_pct === 'number' && Number.isFinite(p.position_pct) ? `${p.position_pct.toFixed(1)}%` : null;
  return `${word} · ${pct ?? `${p.correct}/${p.expected} correct`}`;
}

const formatTime = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : '—');

const formatSummary = (summary: Record<string, unknown> | null | undefined) =>
  summary && Object.keys(summary).length > 0
    ? Object.entries(summary)
        .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
        .join(', ')
    : '—';

const STATUS_STYLE: Record<InspectionStatus, string> = {
  COMPLETED: 'text-[#16A36A] border-[#16A36A]/30 bg-[#16A36A]/8',
  PROCESSING: 'text-[#3985D6] border-[#3985D6]/30 bg-[#3985D6]/8',
  FAILED: 'text-[#DC5454] border-[#DC5454]/30 bg-[#DC5454]/8',
};

export const HistoryReportsPage: React.FC = () => {
  const { t, effectiveReducedMotion } = useAppTranslation();
  const [activeTab, setActiveTab] = useState<ActiveTab>('history');

  // GET /api/v1/inspections query parameters
  const [offset, setOffset] = useState(0);
  const [statusFilter, setStatusFilter] = useState<'' | InspectionStatus>('');
  const [profileFilter, setProfileFilter] = useState<'' | InspectionProfile>('');
  const [resultStatusFilter, setResultStatusFilter] = useState<'' | ResultStatusFilter>('');
  const [reloadKey, setReloadKey] = useState(0);

  const [page, setPage] = useState<InspectionHistoryResponse | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<InspectionDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setListLoading(true);
    setListError(null);
    listInspections(
      {
        limit: PAGE_SIZE,
        offset,
        status: statusFilter || undefined,
        profile: profileFilter || undefined,
        result_status: resultStatusFilter || undefined,
      },
      controller.signal,
    )
      .then((res) => {
        setPage(res);
        setSelectedId((prev) =>
          prev && res.inspections.some((i) => i.inspection_id === prev)
            ? prev
            : (res.inspections[0]?.inspection_id ?? null),
        );
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setPage(null);
        setListError(describeApiError(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setListLoading(false);
      });
    return () => controller.abort();
  }, [offset, statusFilter, profileFilter, resultStatusFilter, reloadKey]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    const controller = new AbortController();
    setDetailLoading(true);
    setDetailError(null);
    loadInspectionDetail(selectedId, controller.signal)
      .then(setDetail)
      .catch((err) => {
        if (controller.signal.aborted) return;
        setDetail(null);
        setDetailError(describeApiError(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setDetailLoading(false);
      });
    return () => controller.abort();
  }, [selectedId, reloadKey]);

  const resetPaging = useCallback(<T,>(setter: (v: T) => void) => (v: T) => {
    setOffset(0);
    setter(v);
  }, []);

  const chartData = useMemo(
    () =>
      (detail?.measurements ?? [])
        .filter((m) => m.position_dev_mm != null || m.diameter_dev_mm != null)
        .map((m) => ({
          name: m.feature_id,
          position_dev_mm: m.position_dev_mm,
          diameter_dev_mm: m.diameter_dev_mm,
        })),
    [detail],
  );

  const total = page?.total ?? 0;
  const inspections = page?.inspections ?? [];
  const hasFilters = Boolean(statusFilter || profileFilter || resultStatusFilter);
  const listState = historyListState(listLoading, listError, page, hasFilters);

  const selectClass =
    'w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-xs text-[#17232D] focus:border-[#087E8B] focus:outline-none';

  const tabMotion = {
    initial: effectiveReducedMotion ? false : { opacity: 0, y: 8 },
    animate: { opacity: 1, y: 0 },
    exit: effectiveReducedMotion ? undefined : { opacity: 0, y: -6 },
    transition: effectiveReducedMotion ? { duration: 0 } : { duration: 0.2 },
  };

  const detailBlock = detailLoading ? (
    <div className="flex items-center gap-2 text-sm text-[#087E8B]">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      <span>Loading inspection…</span>
    </div>
  ) : detailError ? (
    <div role="alert" className="flex items-start gap-2 rounded-lg border border-[#DC5454]/40 bg-[#DC5454]/8 px-4 py-3 text-xs text-[#DC5454]">
      <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{detailError}</span>
    </div>
  ) : null;

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h1 className="font-display text-2xl font-bold tracking-tight text-[#17232D]">
              {t.history.title}
            </h1>
            <p className="mt-1 text-sm text-[#455563]">
              {total} inspection{total === 1 ? '' : 's'} in the backend database
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div role="tablist" aria-label="History and Reports sections" className="inline-flex rounded-lg bg-[#E9EFF2] p-1">
              {(
                [
                  { id: 'history', label: t.history.tabHistory },
                  { id: 'analysis', label: t.history.tabAnalysis },
                  { id: 'reports', label: t.history.tabReports },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`relative rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors whitespace-nowrap ${
                    activeTab === tab.id ? 'text-[#17232D]' : 'text-[#455563] hover:text-[#17232D]'
                  }`}
                >
                  {activeTab === tab.id && (
                    <motion.span
                      layoutId={effectiveReducedMotion ? undefined : 'history-tab-pill'}
                      transition={{ type: 'spring', stiffness: 440, damping: 34 }}
                      className="absolute inset-0 rounded-md bg-[#FFFFFF] shadow-sm"
                    />
                  )}
                  <span className="relative z-10">{tab.label}</span>
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => setReloadKey((k) => k + 1)}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#17232D] hover:border-[#087E8B]"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Refresh</span>
            </button>
          </div>
        </div>
      </section>

      {listState === 'error' ? (
        <section role="alert" className="rounded-xl border border-[#DC5454]/40 bg-[#DC5454]/8 p-6 text-sm text-[#DC5454]">
          <div className="flex items-start gap-2">
            <AlertCircle className="h-5 w-5 shrink-0" aria-hidden="true" />
            <span>{listError}</span>
          </div>
        </section>
      ) : listState === 'empty' ? (
        <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-8 sm:p-12 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-lg bg-[#E9EFF2] text-[#647586]">
            <FolderOpen className="h-6 w-6" aria-hidden="true" />
          </div>
          <h2 className="mt-4 font-display text-lg font-semibold text-[#17232D]">{t.history.emptyTitle}</h2>
          <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-[#647586]">
            No inspections are stored in the backend yet.
          </p>
          <Link
            to="/app/inspect"
            className="mt-6 inline-block rounded-md bg-[#087E8B] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#066875] transition-colors"
          >
            {t.history.startFirstBtn}
          </Link>
        </section>
      ) : (
        <AnimatePresence mode="wait">
          {activeTab === 'history' && (
            <motion.div key="tab-history" {...tabMotion} className="space-y-6">
              <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-5 space-y-4">
                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  <select
                    aria-label="status"
                    value={statusFilter}
                    onChange={(e) => resetPaging(setStatusFilter)(e.target.value as '' | InspectionStatus)}
                    className={selectClass}
                  >
                    <option value="">All statuses</option>
                    <option value="COMPLETED">COMPLETED</option>
                    <option value="PROCESSING">PROCESSING</option>
                    <option value="FAILED">FAILED</option>
                  </select>
                  <select
                    aria-label="profile"
                    value={profileFilter}
                    onChange={(e) => resetPaging(setProfileFilter)(e.target.value as '' | InspectionProfile)}
                    className={selectClass}
                  >
                    <option value="">All profiles</option>
                    <option value="auto">auto</option>
                    <option value="inspect">inspect</option>
                    <option value="drawing">drawing</option>
                  </select>
                  <select
                    aria-label="QC verdict"
                    value={resultStatusFilter}
                    onChange={(e) => resetPaging(setResultStatusFilter)(e.target.value as '' | ResultStatusFilter)}
                    className={selectClass}
                  >
                    <option value="">All QC verdicts</option>
                    <option value="PASS">PASS</option>
                    <option value="REJECT">REJECT</option>
                    <option value="NEEDS_REVIEW">NEEDS REVIEW</option>
                    <option value="DETECTION_ONLY">DETECTION ONLY</option>
                    <option value="NOT_EVALUATED">NOT EVALUATED (stored before verdicts)</option>
                  </select>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full min-w-[720px] border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#DCE3E8] text-[#647586]">
                        <th className="py-2.5 pr-3 font-medium">inspection_id</th>
                        <th className="py-2.5 px-3 font-medium">created_at</th>
                        <th className="py-2.5 px-3 font-medium">status</th>
                        <th className="py-2.5 px-3 font-medium">profile</th>
                        <th className="py-2.5 px-3 font-medium">position</th>
                        <th className="py-2.5 px-3 font-medium">QC verdict</th>
                        <th className="py-2.5 px-3 font-medium">scale</th>
                        <th className="py-2.5 px-3 font-medium">engine summary</th>
                        <th className="py-2.5 pl-3" />
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#DCE3E8]">
                      {inspections.map((rec) => (
                        <tr
                          key={rec.inspection_id}
                          className={rec.inspection_id === selectedId ? 'bg-[#087E8B]/8' : 'hover:bg-[#F2F5F7]'}
                        >
                          <td className="py-3 pr-3 font-mono text-[11px] text-[#17232D]">{rec.inspection_id}</td>
                          <td className="py-3 px-3 text-[#455563] whitespace-nowrap">{formatTime(rec.created_at)}</td>
                          <td className="py-3 px-3">
                            <span className={`rounded border px-2 py-0.5 font-semibold ${STATUS_STYLE[rec.status]}`}>
                              {rec.status}
                            </span>
                          </td>
                          <td className="py-3 px-3 font-mono text-[#17232D]">{rec.profile ?? '—'}</td>
                          <td className="py-3 px-3 whitespace-nowrap" data-testid={`history-position-${rec.inspection_id}`}>
                            {rec.position ? (
                              <span className={`rounded border px-2 py-0.5 font-semibold ${POSITION_STYLE[rec.position.result]}`}>
                                {positionCellText(rec.position)}
                              </span>
                            ) : (
                              '—'
                            )}
                          </td>
                          <td className="py-3 px-3">
                            {rec.status === 'COMPLETED' ? <QcVerdictBadge verdict={rec.result_status} /> : '—'}
                          </td>
                          <td className="py-3 px-3 font-mono text-[11px] text-[#455563]">{rec.scale_source ?? '—'}</td>
                          <td className="py-3 px-3 font-mono text-[11px] text-[#455563]">{formatSummary(rec.summary)}</td>
                          <td className="py-3 pl-3 text-right">
                            <button
                              type="button"
                              onClick={() => setSelectedId(rec.inspection_id)}
                              className="rounded border border-[#DCE3E8] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#087E8B] hover:border-[#087E8B]"
                            >
                              {t.history.openDetailsBtn}
                            </button>
                          </td>
                        </tr>
                      ))}
                      {!listLoading && inspections.length === 0 && (
                        <tr>
                          <td colSpan={8} className="py-6 text-center text-[#647586]">
                            No inspections match these filters.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>

                <div className="flex items-center justify-between text-xs text-[#647586]">
                  <span>
                    {total === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
                    {listLoading ? ' · loading…' : ''}
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={offset === 0 || listLoading}
                      onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
                      className="rounded border border-[#DCE3E8] px-3 py-1 font-medium text-[#17232D] disabled:opacity-40"
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      disabled={offset + PAGE_SIZE >= total || listLoading}
                      onClick={() => setOffset((o) => o + PAGE_SIZE)}
                      className="rounded border border-[#DCE3E8] px-3 py-1 font-medium text-[#17232D] disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                </div>
              </section>

              {detailBlock}
              {!detailLoading && detail && (
                <InspectionResultsView
                  inspection={detail.inspection}
                  report={detail.report}
                  measurements={detail.measurements}
                  totalMeasurements={detail.totalMeasurements}
                  measurementUnits={detail.measurementUnits}
                  files={detail.files}
                />
              )}
            </motion.div>
          )}

          {activeTab === 'analysis' && (
            <motion.section key="tab-analysis" {...tabMotion} className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
              {detailBlock}
              {!detailLoading && detail && chartData.length > 0 ? (
                <div>
                  <h2 className="font-display text-base font-semibold text-[#17232D]">
                    {t.history.analysisChartTitle}
                  </h2>
                  <p className="mt-1 font-mono text-xs text-[#647586]">{detail.inspection.inspection_id}</p>
                  <div className="mt-6 h-[340px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chartData} margin={{ top: 16, right: 24, left: 8, bottom: 16 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#DCE3E8" />
                        <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#455563' }} />
                        <YAxis tick={{ fontSize: 12, fill: '#455563' }} unit=" mm" />
                        <Tooltip formatter={(val: unknown) => `${val} mm`} />
                        <Legend />
                        <ReferenceLine y={0} stroke="#17232D" />
                        <Bar dataKey="position_dev_mm" fill="#087E8B" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="diameter_dev_mm" fill="#E5A12A" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              ) : (
                !detailLoading && (
                  <div className="py-10 text-center">
                    <FileBarChart2 className="mx-auto h-8 w-8 text-[#8495A5]" aria-hidden="true" />
                    <h2 className="mt-3 font-display text-base font-semibold text-[#17232D]">
                      {t.history.analysisEmptyTitle}
                    </h2>
                    <p className="mt-1 text-sm text-[#647586]">
                      Deviations come from GET /measurements, which only has rows for inspections run with a
                      drawing. Select one in the History tab.
                    </p>
                  </div>
                )
              )}
            </motion.section>
          )}

          {activeTab === 'reports' && (
            <motion.section key="tab-reports" {...tabMotion} className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 space-y-4">
              {detailBlock}
              {!detailLoading && detail ? (
                <>
                  <p className="text-xs text-[#647586]">
                    Files stored by the backend for{' '}
                    <span className="font-mono text-[#17232D]">{detail.inspection.inspection_id}</span>
                  </p>
                  {detail.files.map((f) => (
                    <div
                      key={f.file_id}
                      className="flex flex-col gap-3 rounded-lg border border-[#DCE3E8] bg-[#F2F5F7] p-4 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0 text-xs">
                        <span className="font-semibold text-[#17232D]">{f.kind}</span>
                        <p className="mt-1 font-mono text-[#455563] break-all">
                          {f.original_filename ?? f.file_id} · {f.media_type ?? '—'} ·{' '}
                          {f.size_bytes != null ? formatBytes(f.size_bytes) : '—'}
                        </p>
                      </div>
                      <AuthedFileLink
                        inspectionId={detail.inspection.inspection_id}
                        fileId={f.file_id}
                        fileName={f.original_filename}
                        className="no-print inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B]"
                      >
                        <Download className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Download</span>
                      </AuthedFileLink>
                    </div>
                  ))}
                </>
              ) : (
                !detailLoading && <p className="text-sm text-[#647586]">Select an inspection in the History tab.</p>
              )}
            </motion.section>
          )}
        </AnimatePresence>
      )}
    </div>
  );
};
