import React, { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { AlertTriangle, Download, Info, Printer, X } from 'lucide-react';
import type { InspectionFeatureResult, InspectionResult } from '../../types/inspection';
import {
  buildInspectionCsvReport,
  formatMm,
  isWithinGuardBandUncertainty,
  summarizeFeatureStatuses,
} from '../../utils/inspectionValidation';
import {
  FeatureStatusIndicator,
  VerdictIndicator,
} from '../ui/StatusBadge';
import { useAppTranslation } from '../../i18n/LanguageContext';

interface InspectionResultsViewProps {
  result: InspectionResult;
}

export const InspectionResultsView: React.FC<InspectionResultsViewProps> = ({
  result,
}) => {
  const { t, effectiveReducedMotion } = useAppTranslation();
  const [selectedFeatureId, setSelectedFeatureId] = useState<string | null>(
    null,
  );
  const [activeImageIdx, setActiveImageIdx] = useState(0);

  const CORE_STATUSES = [
    'OK',
    'DETECTED',
    'DEVIATES',
    'MISSING',
    'NOT MEASURED',
  ] as const;

  const statusCounts = useMemo(
    () => summarizeFeatureStatuses(result.features),
    [result.features],
  );

  const extraStatusKeys = useMemo(
    () =>
      Object.keys(statusCounts).filter(
        (key) =>
          !(CORE_STATUSES as readonly string[]).includes(key) &&
          statusCounts[key] > 0,
      ),
    [statusCounts],
  );

  const selectedFeature: InspectionFeatureResult | undefined = useMemo(
    () => result.features.find((f) => f.id === selectedFeatureId),
    [result.features, selectedFeatureId],
  );

  const activeImage = result.annotatedImages[activeImageIdx];
  const hasAnyUncertainty = result.features.some(
    (f) => f.measurementUncertaintyMm !== undefined && f.measurementUncertaintyMm !== null,
  );

  const triggerDownload = (content: string, mime: string, filename: string) => {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const handleExportCsv = () => {
    const csv = buildInspectionCsvReport(result);
    triggerDownload(
      csv,
      'text/csv;charset=utf-8',
      `${result.inspectionId}_report.csv`,
    );
  };

  const handleExportJson = () => {
    triggerDownload(
      JSON.stringify(result, null, 2),
      'application/json;charset=utf-8',
      `${result.inspectionId}_report.json`,
    );
  };

  const handlePrintReport = () => {
    window.print();
  };

  return (
    <div className="space-y-6">
      {result.isDemoData && (
        <div
          role="note"
          className="flex items-center gap-2.5 rounded-lg border border-[#3985D6]/40 bg-[#3985D6]/10 px-4 py-3 text-xs sm:text-sm font-medium text-[#17232D]"
        >
          <Info className="h-4 w-4 shrink-0 text-[#3985D6]" aria-hidden="true" />
          <span>{t.results.demoBanner}</span>
        </div>
      )}

      {result.warnings && result.warnings.length > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-[#E5A12A]/45 bg-[#E5A12A]/12 px-4 py-3 text-xs text-[#17232D]"
        >
          <div className="flex items-center gap-2 font-semibold text-[#94620B]">
            <AlertTriangle className="h-4 w-4 shrink-0 text-[#E5A12A]" aria-hidden="true" />
            <span>{t.results.warningsTitle}</span>
          </div>
          <ul className="mt-1.5 list-disc pl-5 space-y-0.5 text-[#455563]">
            {result.warnings.map((warn, idx) => (
              <li key={idx}>{warn}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Result Header Metadata */}
      <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h2 className="font-display text-xl font-bold text-[#17232D]">
              {t.results.heading}
            </h2>
            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[#647586]">
              <span>
                {t.results.partLabel}:{' '}
                <strong className="font-medium text-[#17232D]">
                  {result.partName}
                </strong>
              </span>
              <span aria-hidden="true">·</span>
              <span>
                {t.results.stepFileLabel}:{' '}
                <span className="font-mono text-[#17232D]">
                  {result.stepReference.fileName}
                </span>
              </span>
              <span aria-hidden="true">·</span>
              <span className="font-mono tabular-nums">
                {result.inspectionId}
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <span className="text-xs text-[#647586]">
                {t.results.verdictLabel}:
              </span>
              <VerdictIndicator verdict={result.verdict} />
            </div>

            <div className="no-print flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleExportCsv}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-1.5 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] transition-colors whitespace-nowrap"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t.results.exportCsv}</span>
              </button>
              <button
                type="button"
                onClick={handleExportJson}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-1.5 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] transition-colors whitespace-nowrap"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t.results.exportJson}</span>
              </button>
              <button
                type="button"
                onClick={handlePrintReport}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-1.5 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] transition-colors whitespace-nowrap"
              >
                <Printer className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t.results.printReport}</span>
              </button>
            </div>
          </div>
        </div>

        {/* Dynamic Status Summary Strip derived strictly from result.features */}
        <div className="mt-5 grid grid-cols-2 gap-3 border-t border-[#DCE3E8] pt-4 sm:grid-cols-3 lg:grid-cols-6">
          <motion.div
            initial={effectiveReducedMotion ? false : { opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25 }}
            className="rounded-lg bg-[#F2F5F7] px-3 py-2"
          >
            <span className="text-[11px] text-[#647586]">
              {t.results.featuresCountLabel}
            </span>
            <p className="mt-0.5 font-mono text-base font-semibold text-[#17232D] tabular-nums">
              {result.features.length}
            </p>
          </motion.div>
          {CORE_STATUSES.map((st, idx) => (
            <motion.div
              key={st}
              initial={effectiveReducedMotion ? false : { opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25, delay: 0.04 * (idx + 1) }}
              className="rounded-lg bg-[#F2F5F7] px-3 py-2 flex flex-col justify-between gap-1"
            >
              <FeatureStatusIndicator status={st} />
              <p className="font-mono text-base font-semibold text-[#17232D] tabular-nums">
                {statusCounts[st] ?? 0}
              </p>
            </motion.div>
          ))}
          {extraStatusKeys.map((st) => (
            <motion.div
              key={st}
              initial={effectiveReducedMotion ? false : { opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25 }}
              className="rounded-lg bg-[#F2F5F7] px-3 py-2 flex flex-col justify-between gap-1"
            >
              <FeatureStatusIndicator status={st} />
              <p className="font-mono text-base font-semibold text-[#17232D] tabular-nums">
                {statusCounts[st]}
              </p>
            </motion.div>
          ))}
        </div>
      </section>

      {/* Annotated Image + Dynamic Feature Table */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Annotated Visual Overlay */}
        <section className="xl:col-span-4 rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-5 flex flex-col">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-display text-base font-semibold text-[#17232D]">
              {t.results.annotatedViewTitle}
            </h3>
            {selectedFeatureId && (
              <button
                type="button"
                onClick={() => setSelectedFeatureId(null)}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#087E8B] hover:text-[#066875]"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t.results.clearSelection}</span>
              </button>
            )}
          </div>
          <p className="mt-1 text-xs text-[#647586]">
            {t.results.annotatedViewHint}
          </p>

          {result.annotatedImages.length > 1 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {result.annotatedImages.map((img, idx) => (
                <button
                  key={img.label}
                  type="button"
                  onClick={() => setActiveImageIdx(idx)}
                  className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                    idx === activeImageIdx
                      ? 'bg-[#087E8B] text-white'
                      : 'bg-[#E9EFF2] text-[#455563] hover:text-[#17232D]'
                  }`}
                >
                  {img.label}
                </button>
              ))}
            </div>
          )}

          <div className="relative mt-4 aspect-square w-full overflow-hidden rounded-lg border border-[#DCE3E8] bg-[#17232D]">
            {activeImage ? (
              <>
                <img
                  src={activeImage.imageUrl}
                  alt={activeImage.label}
                  referrerPolicy="no-referrer"
                  className="h-full w-full object-contain"
                />
                {/* Interactive markers rendered for features that supply coordinates */}
                <div className="pointer-events-none absolute inset-0">
                  {result.features.map((feat) => {
                    if (!feat.position) return null;
                    const unit = feat.position.unit ?? 'percent';
                    if (unit !== 'percent') return null;
                    const isSelected = feat.id === selectedFeatureId;
                    const strokeColor =
                      feat.status === 'OK'
                        ? '#16A36A'
                        : feat.status === 'DETECTED'
                          ? '#A4B83D'
                          : feat.status === 'DEVIATES'
                            ? '#DC5454'
                            : feat.status === 'MISSING'
                              ? '#C44E91'
                              : '#8495A5';

                    return (
                      <motion.button
                        key={feat.id}
                        type="button"
                        aria-label={`${feat.name} (${feat.status})`}
                        animate={
                          isSelected && !effectiveReducedMotion
                            ? { scale: [1, 1.18, 1.08] }
                            : { scale: 1 }
                        }
                        transition={{ duration: 0.35 }}
                        onClick={() =>
                          setSelectedFeatureId((prev) =>
                            prev === feat.id ? null : feat.id,
                          )
                        }
                        style={{
                          left: `${feat.position.x}%`,
                          top: `${feat.position.y}%`,
                          borderColor: strokeColor,
                        }}
                        className={`pointer-events-auto absolute -translate-x-1/2 -translate-y-1/2 rounded-full border-2 transition-colors ${
                          isSelected
                            ? 'h-8 w-8 bg-[#35D0BE]/25 ring-2 ring-white'
                            : 'h-5 w-5 bg-[#17232D]/40 hover:scale-110'
                        }`}
                        title={`${feat.name} — ${feat.status}`}
                      />
                    );
                  })}
                </div>
              </>
            ) : (
              <div className="flex h-full items-center justify-center p-6 text-center text-xs text-[#8495A5]">
                {t.results.noImageAvailable}
              </div>
            )}
          </div>

          <AnimatePresence>
            {selectedFeature && (
              <motion.div
                key={selectedFeature.id}
                initial={effectiveReducedMotion ? false : { opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={effectiveReducedMotion ? undefined : { opacity: 0, y: -4 }}
                transition={{ duration: 0.2 }}
                className="mt-4 rounded-lg border border-[#DCE3E8] bg-[#F2F5F7] p-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[#17232D]">
                    {selectedFeature.name}
                  </span>
                  <FeatureStatusIndicator status={selectedFeature.status} />
                </div>
                <div className="mt-2 grid grid-cols-3 gap-2 font-mono tabular-nums text-[#455563]">
                  <div>
                    <span className="block text-[10px] text-[#647586]">
                      {t.results.colNominal}
                    </span>
                    {formatMm(selectedFeature.nominalMm)}
                  </div>
                  <div>
                    <span className="block text-[10px] text-[#647586]">
                      {t.results.colMeasured}
                    </span>
                    {formatMm(selectedFeature.measuredMm)}
                  </div>
                  <div>
                    <span className="block text-[10px] text-[#647586]">
                      {t.results.colDeviation}
                    </span>
                    {formatMm(selectedFeature.deviationMm, true)}
                  </div>
                </div>
                {isWithinGuardBandUncertainty(selectedFeature) && (
                  <p className="mt-2 inline-flex items-center gap-1 rounded border border-[#E5A12A]/45 bg-[#E5A12A]/12 px-2 py-0.5 text-[11px] font-medium text-[#94620B]">
                    <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
                    <span>{t.results.cantVerifyLabel}</span>
                  </p>
                )}
              </motion.div>
            )}
          </AnimatePresence>
        </section>

        {/* Variable Feature Table */}
        <section className="xl:col-span-8 rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-5 overflow-hidden">
          <h3 className="font-display text-base font-semibold text-[#17232D]">
            {t.results.featureTableTitle}
          </h3>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full border-collapse text-left text-[11px] sm:text-xs">
              <thead>
                <tr className="border-b border-[#DCE3E8] text-[#647586]">
                  <th className="py-2 pr-2 font-medium">{t.results.colFeature}</th>
                  <th className="py-2 px-1.5 font-medium">{t.results.colStatus}</th>
                  <th className="py-2 px-1.5 text-right font-medium leading-tight">
                    {t.results.colNominal}
                    <span className="block text-[10px] font-normal text-[#8495A5]">(mm)</span>
                  </th>
                  <th className="py-2 px-1.5 text-right font-medium leading-tight">
                    {t.results.colMeasured}
                    <span className="block text-[10px] font-normal text-[#8495A5]">(mm)</span>
                  </th>
                  <th className="py-2 px-1.5 text-right font-medium leading-tight">
                    {t.results.colDeviation}
                    <span className="block text-[10px] font-normal text-[#8495A5]">(mm)</span>
                  </th>
                  <th className="py-2 px-1.5 text-right font-medium leading-tight">
                    {t.results.colTolerance}
                    <span className="block text-[10px] font-normal text-[#8495A5]">(mm)</span>
                  </th>
                  {hasAnyUncertainty && (
                    <th className="py-2 px-1.5 text-right font-medium leading-tight">
                      {t.results.colUncertainty}
                      <span className="block text-[10px] font-normal text-[#8495A5]">(mm)</span>
                    </th>
                  )}
                  <th className="py-2 pl-2 font-medium">{t.results.colNotes}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DCE3E8]">
                {result.features.map((feat) => {
                  const isSelected = feat.id === selectedFeatureId;
                  return (
                    <tr
                      key={feat.id}
                      onClick={() =>
                        setSelectedFeatureId((prev) =>
                          prev === feat.id ? null : feat.id,
                        )
                      }
                      className={`cursor-pointer transition-colors ${
                        isSelected
                          ? 'bg-[#087E8B]/8'
                          : 'hover:bg-[#F2F5F7]'
                      }`}
                    >
                      <td className="py-2.5 pr-2 min-w-[115px]">
                        <div className="font-medium text-[#17232D]">
                          {feat.name}
                        </div>
                        <div className="text-[11px] text-[#647586]">
                          {feat.featureType}
                          {feat.markerId ? ` · ${feat.markerId}` : ''}
                        </div>
                      </td>
                      <td className="py-2.5 px-1.5">
                        <div className="flex flex-col items-start gap-1">
                          <FeatureStatusIndicator status={feat.status} />
                          {isWithinGuardBandUncertainty(feat) && (
                            <span className="inline-flex items-center gap-1 text-[10px] font-medium text-[#94620B]">
                              <AlertTriangle className="h-3 w-3 shrink-0 text-[#E5A12A]" aria-hidden="true" />
                              <span>{t.results.cantVerifyLabel}</span>
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#17232D]">
                        {feat.nominalMm != null ? feat.nominalMm.toFixed(3) : '—'}
                      </td>
                      <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#17232D]">
                        {feat.measuredMm != null ? feat.measuredMm.toFixed(3) : '—'}
                      </td>
                      <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#17232D]">
                        {feat.deviationMm != null
                          ? `${feat.deviationMm > 0 ? '+' : ''}${feat.deviationMm.toFixed(3)}`
                          : '—'}
                      </td>
                      <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#647586]">
                        {feat.dimensionalToleranceMm != null
                          ? `±${feat.dimensionalToleranceMm.toFixed(3)}`
                          : '—'}
                      </td>
                      {hasAnyUncertainty && (
                        <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#647586]">
                          {feat.measurementUncertaintyMm != null
                            ? `±${feat.measurementUncertaintyMm.toFixed(3)}`
                            : '—'}
                        </td>
                      )}
                      <td className="py-2.5 pl-2 text-[#455563] min-w-[100px]">
                        {feat.notes || '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Optional backend-supplied measurement uncertainty / guard-band notes & tolerance config */}
      {(result.guardBandNote || result.softWallNote || result.tolerance) && (
        <section className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {result.guardBandNote && (
            <div className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-4">
              <h4 className="font-display text-xs font-semibold text-[#17232D]">
                {t.results.guardBandTitle}
              </h4>
              <p className="mt-1.5 text-xs leading-relaxed text-[#455563]">
                {result.guardBandNote}
              </p>
            </div>
          )}
          {result.softWallNote && (
            <div className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-4">
              <h4 className="font-display text-xs font-semibold text-[#17232D]">
                {t.results.softWallTitle}
              </h4>
              <p className="mt-1.5 text-xs leading-relaxed text-[#455563]">
                {result.softWallNote}
              </p>
            </div>
          )}
          {result.tolerance && (
            <div className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-4">
              <h4 className="font-display text-xs font-semibold text-[#17232D]">
                {t.results.toleranceConfigTitle}
              </h4>
              <dl className="mt-2 grid grid-cols-3 gap-2 font-mono text-[11px] tabular-nums text-[#455563]">
                <div>
                  <dt className="text-[10px] text-[#647586]">default_mm</dt>
                  <dd className="font-semibold text-[#17232D]">
                    {result.tolerance.default_mm != null
                      ? `${result.tolerance.default_mm} mm`
                      : '—'}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#647586]">detect_pos</dt>
                  <dd className="font-semibold text-[#17232D]">
                    {result.tolerance.detect_position_mm != null
                      ? `${result.tolerance.detect_position_mm} mm`
                      : '—'}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-[#647586]">detect_size</dt>
                  <dd className="font-semibold text-[#17232D]">
                    {result.tolerance.detect_size_mm != null
                      ? `${result.tolerance.detect_size_mm} mm`
                      : '—'}
                  </dd>
                </div>
              </dl>
            </div>
          )}
        </section>
      )}
    </div>
  );
};
