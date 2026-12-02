import React, { Suspense, lazy, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'motion/react';
import { ArrowRight, FolderOpen, ScanLine } from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';
import { describeApiError, getHealthReady, listInspections } from '../../api/pqcApi';

const FlangeViewport3D = lazy(() =>
  import('../../components/3d/FlangeViewport3D').then((m) => ({
    default: m.FlangeViewport3D,
  })),
);

/**
 * Clean minimal Dashboard:
 * - Welcome/title area + prominent New Inspection action
 * - Short explanation of the next step
 * - Calm empty state when no records exist
 * - Optional compact 3D showcase visual
 * - ZERO fabricated statistics, graphs, error logs, or fake activity tables
 */
export const DashboardPage: React.FC = () => {
  const { t, preferences, effectiveReducedMotion } = useAppTranslation();
  const [totalInspections, setTotalInspections] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [listError, setListError] = useState<string | null>(null);
  const [backendStatus, setBackendStatus] = useState<string>('checking…');

  useEffect(() => {
    const controller = new AbortController();
    // GET /api/v1/inspections?limit=1 → total
    listInspections({ limit: 1 }, controller.signal)
      .then((res) => setTotalInspections(res.total))
      .catch((err) => {
        if (!controller.signal.aborted) setListError(describeApiError(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoaded(true);
      });
    // GET /health/ready
    getHealthReady(controller.signal)
      .then((res) => setBackendStatus(`ready · database ${res.checks.database}`))
      .catch((err) => {
        if (!controller.signal.aborted) setBackendStatus(`not ready · ${describeApiError(err)}`);
      });
    return () => controller.abort();
  }, []);

  const enterProps = (delay: number) =>
    effectiveReducedMotion
      ? {}
      : {
          initial: { opacity: 0, y: 12 },
          animate: { opacity: 1, y: 0 },
          transition: { duration: 0.34, delay, ease: [0.22, 1, 0.36, 1] as const },
        };

  return (
    <div className="space-y-6">
      <motion.section
        {...enterProps(0)}
        className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8"
      >
        <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-2xl">
            <p className="text-xs font-medium text-[#647586]">
              {preferences.operatorName}
            </p>
            <h1 className="mt-1 font-display text-2xl sm:text-3xl font-bold tracking-tight text-[#17232D]">
              {t.dashboard.title}
            </h1>
            <p className="mt-2 text-sm sm:text-base text-[#455563]">
              {t.dashboard.subtitle}
            </p>
          </div>

          <div className="shrink-0">
            <Link
              to="/app/inspect"
              className="group inline-flex items-center gap-2 rounded-md bg-[#087E8B] px-5 py-3 text-sm font-semibold text-white hover:bg-[#066875] transition-all active:scale-[0.98] whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#087E8B] focus-visible:ring-offset-2 shadow-sm"
            >
              <ScanLine className="h-4 w-4" aria-hidden="true" />
              <span>{t.dashboard.primaryAction}</span>
            </Link>
          </div>
        </div>
      </motion.section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="lg:col-span-7 space-y-6">
          <motion.div
            {...enterProps(0.06)}
            className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6"
          >
            <h2 className="font-display text-base font-semibold text-[#17232D]">
              {t.dashboard.nextStepTitle}
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-[#455563]">
              {t.dashboard.nextStepBody}
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-2 sm:gap-3 text-xs text-[#647586] border-t border-[#DCE3E8] pt-4">
              <span className="rounded bg-[#F2F5F7] px-2.5 py-1 font-medium text-[#17232D]">
                1. JPG / PNG
              </span>
              <span aria-hidden="true">→</span>
              <span className="rounded bg-[#F2F5F7] px-2.5 py-1 font-medium text-[#17232D]">
                2. + optional .dxf / .json drawing
              </span>
              <span aria-hidden="true">→</span>
              <span className="rounded bg-[#F2F5F7] px-2.5 py-1 font-medium text-[#17232D]">
                3. {t.results.heading}
              </span>
            </div>
          </motion.div>

          <motion.div
            {...enterProps(0.12)}
            className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6"
          >
            <p className="mb-4 text-xs text-[#647586]">
              Backend: <span className="font-mono text-[#17232D]">{backendStatus}</span>
            </p>
            {!loaded ? (
              <p className="text-sm text-[#647586]">...</p>
            ) : listError ? (
              <p role="alert" className="text-sm text-[#DC5454]">{listError}</p>
            ) : totalInspections === 0 ? (
              <div className="flex flex-col items-start gap-3">
                <div className="rounded-lg bg-[#E9EFF2] p-2.5 text-[#647586]">
                  <FolderOpen className="h-5 w-5" aria-hidden="true" />
                </div>
                <h2 className="font-display text-base font-semibold text-[#17232D]">
                  {t.dashboard.emptyTitle}
                </h2>
                <p className="text-sm leading-relaxed text-[#647586]">
                  {t.dashboard.emptyBody}
                </p>
                <Link
                  to="/app/history"
                  className="group mt-1 inline-flex items-center gap-1.5 text-xs font-semibold text-[#087E8B] hover:text-[#066875]"
                >
                  <span>{t.dashboard.viewHistoryLink}</span>
                  <ArrowRight
                    className="h-3.5 w-3.5 transition-transform duration-200 group-hover:translate-x-0.5"
                    aria-hidden="true"
                  />
                </Link>
              </div>
            ) : (
              <div className="flex items-center justify-between gap-4">
                <div>
                  <h2 className="font-display text-base font-semibold text-[#17232D]">
                    {t.nav.historyReports}
                  </h2>
                  <p className="mt-1 text-sm text-[#455563]">
                    {totalInspections} inspection{totalInspections === 1 ? '' : 's'} stored
                  </p>
                </div>
                <Link
                  to="/app/history"
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3.5 py-2 text-xs font-semibold text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] transition-colors"
                >
                  <span>{t.dashboard.viewHistoryLink}</span>
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
            )}
          </motion.div>
        </section>

        <motion.section
          {...enterProps(0.16)}
          className="lg:col-span-5 rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 flex flex-col"
        >
          <h2 className="font-display text-base font-semibold text-[#17232D]">
            {t.dashboard.referencePreviewTitle}
          </h2>
          <p className="mt-1 text-xs text-[#647586]">
            {t.dashboard.referencePreviewCaption}
          </p>
          <div className="mt-4 flex-1 min-h-[240px] rounded-lg border border-[#DCE3E8] bg-[#17232D] bg-cad-grid overflow-hidden">
            <Suspense
              fallback={
                <div className="flex h-full items-center justify-center text-xs text-[#8495A5]">
                  Loading 3D preview...
                </div>
              }
            >
              <FlangeViewport3D
                mode="compact"
                reducedMotion={effectiveReducedMotion}
                ariaLabel={t.dashboard.referencePreviewTitle}
              />
            </Suspense>
          </div>
        </motion.section>
      </div>
    </div>
  );
};
