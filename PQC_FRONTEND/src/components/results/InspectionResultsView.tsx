import React, { useMemo, useState } from 'react';
import { AlertTriangle, Download, Info, Printer } from 'lucide-react';
import {
  type EngineReport,
  type FeatureMeasurement,
  type InspectionFileMetadata,
  type InspectionMeasurementsResponse,
  type InspectionStatusResponse,
  type ScaleInfo,
} from '../../api/pqcApi';
import { formatBytes } from '../../utils/inspectionValidation';
import { AuthedFileLink, AuthedImage } from '../files/AuthedFile';
import { FeatureStatusIndicator, QcVerdictBadge } from '../ui/StatusBadge';
import { useAppTranslation } from '../../i18n/LanguageContext';
import { PositionalSummary } from './PositionalSummary';

/**
 * The DXF file the backend actually used for this inspection: the report's source_files.drawing, or (when there
 * is no report, e.g. a FAILED run) the stored SOURCE_DRAWING file. `auto` = selected from the parts library.
 */
export function selectedDxf(
  report: EngineReport | null,
  files: InspectionFileMetadata[],
  profile?: string | null,
): { name: string | null; auto: boolean; reason: string } {
  const ident = asRecord(report?.drawing_identification);
  const auto = ident?.method === 'automatic_identification' && ident.matched === true;
  const fromReport = asRecord(report?.source_files)?.drawing;
  const stored = files.find((f) => f.kind === 'SOURCE_DRAWING');
  const name =
    typeof fromReport === 'string' ? fromReport : stored ? (stored.original_filename ?? 'stored DXF file') : null;
  let reason = 'no DXF file';
  if (!name) {
    if (ident?.method === 'automatic_identification') reason = 'no DXF file: part not identified in the parts library';
    else if (profile === 'inspect') reason = 'no DXF file (image-only profile)';
    else if (!report) reason = 'no DXF file recorded';
  }
  return { name, auto, reason };
}

export interface InspectionResultsViewProps {
  /** GET /inspections/{id} (or the same fields from the POST /inspections response). */
  inspection: InspectionStatusResponse;
  /** GET /inspections/{id}/report → report (null while not COMPLETED). */
  report: EngineReport | null;
  /** GET /inspections/{id}/measurements → measurements. */
  measurements: FeatureMeasurement[];
  /** GET /inspections/{id}/measurements → total. */
  totalMeasurements: number;
  /** GET /inspections/{id}/measurements → units (what the feature values are in). */
  measurementUnits?: InspectionMeasurementsResponse['units'] | null;
  /** GET /inspections/{id}/files → files. */
  files: InspectionFileMetadata[];
  /** Re-run with this parts-library drawing (the user settles an ambiguous identification). */
  onChooseDrawing?: (drawing: string) => void;
}

/** What the millimetre values are (backend scale.measurement_basis.kind). */
const MEASUREMENT_KIND_LABEL: Record<NonNullable<ScaleInfo['measurement_basis']>['kind'], string> = {
  calibrated_measurement: 'calibrated measurement',
  image_estimate: 'image-based estimate',
  pixels_only: 'pixels only',
};

/** Size of a feature: Ø for holes, length × width for openings. */
function sizeText(v: { d?: number | null; size?: number | null; length?: number | null; width?: number | null } | null | undefined, key: 'd' | 'size'): string {
  if (!v) return '—';
  if (v.length != null && v.width != null) return `${num(v.length)}×${num(v.width)}`;
  return num(v[key]);
}

/** How each backend scale source is described to the operator. */
const SCALE_LABEL: Record<ScaleInfo['source'], string> = {
  capture_calibration: 'A4 reference-frame capture calibration (verified by the backend)',
  manual_entry: 'manually entered scale (not independently calibrated)',
  drawing_fit: 'fitted from the drawing itself (not independent of the part)',
  none: 'no scale: image values are in pixels',
};

const QC_STATUS_STYLE: Record<string, string> = {
  VERIFIED: 'text-[#16A36A]',
  CONFIRMED_DEFECT: 'text-[#DC5454] font-semibold',
  NOT_CONFIGURED: 'text-[#94620B]',
  NEEDS_REVIEW: 'text-[#94620B]',
  UNEXPECTED_FEATURE: 'text-[#94620B]',
};

const IMAGE_KIND_ORDER = ['ANNOTATED_IMAGE', 'SOURCE_IMAGE', 'DEBUG_IMAGE'] as const;
const IMAGE_KIND_LABEL: Record<string, string> = {
  ANNOTATED_IMAGE: 'Annotated',
  SOURCE_IMAGE: 'Source photo',
  DEBUG_IMAGE: 'Debug',
};
/** Report arrays whose length is a feature count worth showing. */
const REPORT_FEATURE_LISTS = [
  'holes',
  'off_circle_holes',
  'holes_generic',
  'notches',
  'patterns',
  'pockets',
  'rings',
] as const;

const asRecord = (v: unknown): Record<string, unknown> | null =>
  v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
const asNumber = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;
const asStringList = (v: unknown): string[] =>
  Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];

const num = (v: number | null | undefined, digits = 3) =>
  v == null ? '—' : v.toFixed(digits);

const formatTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString() : '—';

const formatSummaryValue = (v: unknown): string =>
  v == null ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v);

export const InspectionResultsView: React.FC<InspectionResultsViewProps> = ({
  inspection,
  report,
  measurements,
  totalMeasurements,
  measurementUnits,
  files,
  onChooseDrawing,
}) => {
  const { t } = useAppTranslation();
  const id = inspection.inspection_id;

  const imageFiles = useMemo(
    () =>
      IMAGE_KIND_ORDER.flatMap((kind) => files.filter((f) => f.kind === kind)),
    [files],
  );
  const [activeImageId, setActiveImageId] = useState<string | null>(null);
  const activeImage =
    imageFiles.find((f) => f.file_id === activeImageId) ?? imageFiles[0] ?? null;

  const reportJsonFile = files.find((f) => f.kind === 'REPORT_JSON');
  const measurementsCsvFile = files.find((f) => f.kind === 'MEASUREMENTS_CSV');

  const sourceFiles = asRecord(report?.source_files);
  const dxf = selectedDxf(report, files, inspection.profile);
  const identification = asRecord(report?.drawing_identification);
  const identifiedScore = typeof identification?.score === 'number' ? identification.score : null;
  const productModel = asRecord(identification?.product_model) ?? asRecord(inspection.verdict?.identification?.product_model);
  const identificationStatus =
    typeof identification?.status === 'string'
      ? identification.status
      : typeof inspection.verdict?.identification?.status === 'string'
        ? (inspection.verdict.identification.status as string)
        : null;
  const runnerUp = asRecord(identification?.runner_up);
  const warnings = asStringList(report?.warnings);
  const notes = asStringList(report?.notes);
  const dimsPx = asRecord(report?.dims_px);
  const scale = inspection.scale ?? null;
  const verdict = inspection.verdict ?? null;
  const posUnit = measurementUnits?.nominal_and_measured ?? 'mm (drawing coordinates)';
  const outline = asRecord(report?.outline);
  const featureCounts = REPORT_FEATURE_LISTS.filter((k) => Array.isArray(report?.[k])).map(
    (k) => [k, (report![k] as unknown[]).length] as const,
  );
  const summaryEntries = Object.entries(inspection.summary ?? {});
  const positionCheck = verdict?.position_check ?? null;
  // the two drawings an ambiguous identification could not separate (library file names)
  const ambiguousChoices =
    identificationStatus === 'ambiguous'
      ? [dxf.name, typeof runnerUp?.drawing === 'string' ? runnerUp.drawing : null].filter(
          (n): n is string => typeof n === 'string' && n.length > 0,
        )
      : [];

  return (
    <div className="space-y-6">
      {inspection.status === 'FAILED' && (
        <div
          role="alert"
          className="rounded-lg border border-[#DC5454]/40 bg-[#DC5454]/8 px-4 py-3 text-xs sm:text-sm text-[#DC5454]"
        >
          <strong>{inspection.error_code ?? 'FAILED'}</strong>
          {inspection.error_message ? `: ${inspection.error_message}` : ''}
        </div>
      )}

      {positionCheck && inspection.status === 'COMPLETED' && <PositionalSummary check={positionCheck} />}

      {ambiguousChoices.length > 0 && (
        <div
          data-testid="identification-choice"
          className="rounded-lg border border-[#E5A12A]/55 bg-[#FFF8EC] px-4 py-3 text-sm text-[#17232D]"
        >
          <p className="font-semibold text-[#8A5A12]">Which product is this? The photo fits two drawings almost equally well.</p>
          <p className="mt-0.5 text-xs text-[#455563]">
            Nothing is confirmed until the drawing is settled. Choose the correct one to inspect this photo against it.
          </p>
          {onChooseDrawing && (
            <div className="mt-2 flex flex-wrap gap-2">
              {ambiguousChoices.map((name) => (
                <button
                  key={name}
                  type="button"
                  onClick={() => onChooseDrawing(name)}
                  className="rounded-md border border-[#087E8B] bg-[#FFFFFF] px-3 py-1.5 font-mono text-xs font-semibold text-[#087E8B] hover:bg-[#087E8B] hover:text-white"
                >
                  Inspect as {name}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {warnings.length > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-[#E5A12A]/45 bg-[#E5A12A]/12 px-4 py-3 text-xs text-[#17232D]"
        >
          <div className="flex items-center gap-2 font-semibold text-[#94620B]">
            <AlertTriangle className="h-4 w-4 shrink-0 text-[#E5A12A]" aria-hidden="true" />
            <span>
              {t.results.warningsTitle} ({warnings.length})
            </span>
          </div>
          <ul className="mt-1.5 list-disc pl-5 space-y-0.5 text-[#455563]">
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {notes.length > 0 && (
        <div className="rounded-lg border border-[#3985D6]/40 bg-[#3985D6]/10 px-4 py-3 text-xs text-[#17232D]">
          <div className="flex items-center gap-2 font-semibold">
            <Info className="h-4 w-4 shrink-0 text-[#3985D6]" aria-hidden="true" />
            <span>Engine notes ({notes.length})</span>
          </div>
          <ul className="mt-1.5 list-disc pl-5 space-y-0.5 text-[#455563]">
            {notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Header */}
      <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <h2 className="font-display text-xl font-bold text-[#17232D]">
              {t.results.heading}
            </h2>
            <dl className="mt-2 grid grid-cols-1 gap-x-6 gap-y-1 text-xs text-[#647586] sm:grid-cols-2">
              <div>
                ID: <span className="font-mono text-[#17232D] break-all">{id}</span>
              </div>
              <div>
                Status: <strong className="text-[#17232D]">{inspection.status}</strong>
              </div>
              <div>
                Profile: <span className="font-mono text-[#17232D]">{inspection.profile ?? '—'}</span>
              </div>
              <div>
                Image:{' '}
                <span className="font-mono text-[#17232D]">
                  {typeof sourceFiles?.image === 'string' ? sourceFiles.image : '—'}
                </span>
              </div>
              <div>
                DXF file:{' '}
                <span className="font-mono text-[#17232D]" data-testid="selected-dxf">
                  {dxf.name ?? dxf.reason}
                </span>
                {identification?.method === 'automatic_identification' && identification.matched === true && (
                  <span data-testid="drawing-identified" className="ml-2 text-xs text-[#647586]">
                    (selected automatically from the parts library
                    {identifiedScore !== null ? `, match score ${identifiedScore.toFixed(2)}` : ''})
                  </span>
                )}
                {identificationStatus === 'ambiguous' && (
                  <span data-testid="drawing-ambiguous" className="ml-2 text-xs font-semibold text-[#B7791F]">
                    AMBIGUOUS: {typeof runnerUp?.drawing === 'string' ? runnerUp.drawing : 'another drawing'} scored
                    almost as well; no defect is confirmed and the result needs review
                  </span>
                )}
                {identification?.method === 'automatic_identification' && identification.matched !== true && (
                  <span data-testid="drawing-not-identified" className="ml-2 text-xs text-[#647586]">
                    (not identified in the parts library)
                  </span>
                )}
                {identification?.method === 'user_selected' && (
                  <span data-testid="drawing-user-selected" className="ml-2 text-xs text-[#647586]">(chosen by you from the parts library)</span>
                )}
                {identification?.method === 'uploaded_library_drawing' && (
                  <span className="ml-2 text-xs text-[#647586]">(parts library DXF file)</span>
                )}
              </div>
              {productModel && (
                <div>
                  Product model:{' '}
                  <span data-testid="product-model" className="text-[#17232D]">
                    {typeof productModel.label === 'string' ? productModel.label : String(productModel.model)}
                    {typeof productModel.face === 'string' ? ` — ${productModel.face}` : ''}
                  </span>
                </div>
              )}
              <div>
                Completed: <span className="text-[#17232D]">{formatTime(inspection.completed_at)}</span>
              </div>
            </dl>
          </div>

          <div className="flex flex-col items-start gap-3 lg:items-end">
            {inspection.status === 'COMPLETED' && (
              <div className="flex items-center gap-2">
                <span className="text-xs text-[#647586]">QC verdict</span>
                <QcVerdictBadge verdict={inspection.result_status} large />
              </div>
            )}

            <div className="no-print flex flex-wrap items-center gap-2">
              {measurementsCsvFile && (
                <AuthedFileLink
                  inspectionId={id}
                  fileId={measurementsCsvFile.file_id}
                  fileName={measurementsCsvFile.original_filename}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-1.5 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] whitespace-nowrap"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t.results.exportCsv}</span>
                </AuthedFileLink>
              )}
              {reportJsonFile && (
                <AuthedFileLink
                  inspectionId={id}
                  fileId={reportJsonFile.file_id}
                  fileName={reportJsonFile.original_filename}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-1.5 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] whitespace-nowrap"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t.results.exportJson}</span>
                </AuthedFileLink>
              )}
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-1.5 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] whitespace-nowrap"
              >
                <Printer className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t.results.printReport}</span>
              </button>
            </div>
          </div>
        </div>

        {inspection.status === 'COMPLETED' && (
          <details open={!positionCheck} className="mt-5 group">
          <summary className="no-print cursor-pointer text-xs font-semibold text-[#455563]">
            Technical details: QC release rules, tolerances, scale and measurement basis
          </summary>
          <div
            data-testid="qc-verdict"
            className="mt-5 rounded-lg border border-[#DCE3E8] bg-[#F2F5F7] px-4 py-3 text-xs text-[#17232D]"
          >
            {verdict ? (
              <>
                <p className="font-semibold">
                  Why {inspection.result_status?.replace('_', ' ')} (decided by the backend, rule {verdict.rule_version})
                </p>
                <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[#455563]">
                  {verdict.reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
                {verdict.comparison_doubts && verdict.comparison_doubts.length > 0 && (
                  <div data-testid="qc-comparison-doubts" className="mt-2 rounded border border-[#E0A53A]/60 bg-[#FFF8EC] px-2 py-1.5">
                    <p className="font-semibold text-[#8A5A12]">
                      The comparison with the drawing is in doubt, so no defect is confirmed and the part cannot pass:
                    </p>
                    <ul className="mt-1 list-disc pl-5 text-[#455563]">
                      {verdict.comparison_doubts.map((d, i) => (
                        <li key={i}>{d}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {verdict.tolerances && (
                  <p data-testid="qc-tolerance-sources" className="mt-1.5 text-[11px] text-[#647586]">
                    Tolerance sources:{' '}
                    {Object.entries((verdict.tolerances.by_source ?? {}) as Record<string, number>)
                      .map(([src, n]) => `${n} ${src.replace(/_/g, ' ')}`)
                      .join(', ') || 'none'}
                    {Array.isArray(verdict.tolerances.not_approved) && verdict.tolerances.not_approved.length > 0
                      ? ` — ${verdict.tolerances.not_approved.length} feature(s) without an approved tolerance (not verifiable, never confirmed out of tolerance)`
                      : ''}
                  </p>
                )}
                {verdict.required_features && (
                  <p className="mt-1.5 text-[11px] text-[#647586]">Required features: {verdict.required_features}.</p>
                )}
                {verdict.feature_counts && Object.keys(verdict.feature_counts).length > 0 && (
                  <div data-testid="qc-feature-counts" className="mt-3 border-t border-[#DCE3E8] pt-2">
                    <p className="font-semibold">QC feature counts</p>
                    <div className="mt-1 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
                      {Object.entries(verdict.feature_counts).map(([status, count]) => (
                        <div key={status} className="rounded bg-[#FFFFFF] px-2 py-1">
                          <span className="text-[11px] text-[#647586]">{status}</span>
                          <p className="font-mono font-semibold tabular-nums">{count}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            ) : (
              <p className="text-[#647586]">
                NOT EVALUATED: this inspection was stored before the backend computed QC verdicts. Its feature
                results are shown as stored; no verdict is inferred from them.
              </p>
            )}
            {scale && (
              <div data-testid="scale-source" className="mt-3 border-t border-[#DCE3E8] pt-2">
                <p>
                  <span className="font-semibold">Scale:</span> {SCALE_LABEL[scale.source]}
                  {scale.mm_per_px != null ? ` · ${scale.mm_per_px.toFixed(5)} mm/px` : ''}
                  {` · ${scale.independent ? 'independent' : 'not independent'}`}
                  {` · ${scale.validated ? 'validated' : 'not validated'}`}
                </p>
                {scale.measurement_basis && (
                  <p data-testid="measurement-basis" className="mt-1">
                    <span className="font-semibold">Measurements:</span>{' '}
                    {MEASUREMENT_KIND_LABEL[scale.measurement_basis.kind]} — {scale.measurement_basis.statement}
                    {scale.measurement_basis.image_uncertainty_mm && (
                      <span className="text-[#647586]">
                        {' '}
                        Image-noise uncertainty only:{' '}
                        {Object.entries(scale.measurement_basis.image_uncertainty_mm)
                          .map(([k, v]) => `${k.replace(/_/g, ' ')} ±${v.toFixed(2)} mm`)
                          .join(', ')}
                        {(scale.measurement_basis.uncertainty_excludes ?? []).length > 0 &&
                          ` (excludes ${(scale.measurement_basis.uncertainty_excludes ?? []).join(', ')})`}
                        .
                      </span>
                    )}
                    {!scale.measurement_basis.accuracy_validated && (
                      <span className="font-semibold text-[#9A5B00]"> Physical accuracy not validated.</span>
                    )}
                  </p>
                )}
                {(scale.issues ?? []).length > 0 && (
                  <ul className="mt-1 list-disc pl-5 text-[#647586]">
                    {(scale.issues ?? []).map((issue, i) => (
                      <li key={i}>{issue}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
          </details>
        )}

        {summaryEntries.length > 0 && (
          <div className="mt-5 border-t border-[#DCE3E8] pt-4">
            <p className="text-[11px] font-medium text-[#647586]">Engine summary (not QC verdict counts)</p>
            <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {summaryEntries.map(([key, value]) => (
                <div key={key} className="rounded-lg bg-[#F2F5F7] px-3 py-2">
                  <span className="text-[11px] text-[#647586]">{key}</span>
                  <p className="mt-0.5 font-mono text-base font-semibold text-[#17232D] tabular-nums">
                    {formatSummaryValue(value)}
                  </p>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Images from GET /files → content */}
        <section className="xl:col-span-5 rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-5 flex flex-col">
          <h3 className="font-display text-base font-semibold text-[#17232D]">
            {t.results.annotatedViewTitle}
          </h3>
          {imageFiles.length > 1 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {imageFiles.map((f) => (
                <button
                  key={f.file_id}
                  type="button"
                  onClick={() => setActiveImageId(f.file_id)}
                  className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                    f.file_id === activeImage?.file_id
                      ? 'bg-[#087E8B] text-white'
                      : 'bg-[#E9EFF2] text-[#455563] hover:text-[#17232D]'
                  }`}
                >
                  {IMAGE_KIND_LABEL[f.kind] ?? f.kind}
                </button>
              ))}
            </div>
          )}
          <div className="relative mt-4 w-full overflow-hidden rounded-lg border border-[#DCE3E8] bg-[#17232D]">
            {activeImage ? (
              <AuthedFileLink
                inspectionId={id}
                fileId={activeImage.file_id}
                fileName={activeImage.original_filename}
                target="_blank"
                rel="noreferrer"
                title="Open full size"
              >
                <AuthedImage
                  inspectionId={id}
                  fileId={activeImage.file_id}
                  alt={IMAGE_KIND_LABEL[activeImage.kind] ?? activeImage.kind}
                  className="w-full object-contain"
                />
              </AuthedFileLink>
            ) : (
              <div className="flex aspect-square items-center justify-center p-6 text-center text-xs text-[#8495A5]">
                {t.results.noImageAvailable}
              </div>
            )}
          </div>
        </section>

        {/* Photo-pipeline image analysis from the engine report: always in pixels (dims_px) */}
        <section className="xl:col-span-7 rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-5 space-y-5">
          <div>
            <h3 className="font-display text-base font-semibold text-[#17232D]">
              Image analysis (photo pipeline, pixels)
            </h3>
            <p className="mt-1 text-xs text-[#647586]">
              These lengths are the engine&apos;s pixel measurements (dims_px) and are shown in px only; they are not
              converted here. Counts are what the photo pipeline found, independent of the drawing check below.
            </p>
          </div>

          {(outline || featureCounts.length > 0) && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {typeof outline?.shape === 'string' && (
                <div className="rounded-lg bg-[#F2F5F7] px-3 py-2">
                  <span className="text-[11px] text-[#647586]">outline.shape</span>
                  <p className="font-mono text-sm font-semibold text-[#17232D]">{outline.shape}</p>
                </div>
              )}
              {featureCounts.map(([key, count]) => (
                <div key={key} className="rounded-lg bg-[#F2F5F7] px-3 py-2">
                  <span className="text-[11px] text-[#647586]">{key}</span>
                  <p className="font-mono text-sm font-semibold text-[#17232D] tabular-nums">{count}</p>
                </div>
              ))}
            </div>
          )}

          {dimsPx && Object.keys(dimsPx).length > 0 ? (
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#DCE3E8] text-[#647586]">
                  <th className="py-2 pr-2 font-medium">dims_px</th>
                  <th className="py-2 px-2 text-right font-medium">length (px)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DCE3E8]">
                {Object.entries(dimsPx).map(([key, value]) => {
                  const px = asNumber(value);
                  return (
                    <tr key={key}>
                      <td className="py-2 pr-2 font-mono text-[#17232D]">{key}</td>
                      <td className="py-2 px-2 text-right font-mono tabular-nums text-[#17232D]">
                        {px == null ? '—' : `${num(px, 2)} px`}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <p className="text-xs text-[#647586]">No dims_px in this report.</p>
          )}
        </section>
      </div>

      {/* Drawing feature results from GET /measurements: technical detail once the positional summary is shown */}
      <details open={!positionCheck} data-testid="feature-measurements" className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-5 overflow-hidden">
        <summary className="cursor-pointer font-display text-base font-semibold text-[#17232D]">
          {t.results.featureTableTitle}
          {positionCheck ? <span className="ml-2 text-xs font-normal text-[#647586]">(measurements and tolerances)</span> : null}
        </summary>
        <p className="mt-1 text-xs text-[#647586]">
          DXF comparison feature results ({measurements.length} of {totalMeasurements}), only produced when a DXF file
          is selected or submitted. Positions and sizes in {posUnit}; deviations and tolerances in mm. Engine status is
          evidence; the QC status column is the backend&apos;s evaluation of it.
        </p>
        {measurements.length === 0 ? (
          <p className="mt-4 text-xs text-[#647586]">No DXF comparison measurements for this inspection.</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full border-collapse text-left text-[11px] sm:text-xs">
              <thead>
                <tr className="border-b border-[#DCE3E8] text-[#647586]">
                  <th className="py-2 pr-2 font-medium">{t.results.colFeature}</th>
                  <th className="py-2 px-1.5 font-medium">{t.results.colStatus}</th>
                  <th className="py-2 px-1.5 font-medium">dimension check</th>
                  <th className="py-2 px-1.5 font-medium">QC status</th>
                  <th className="py-2 px-1.5 text-right font-medium">nominal x / y / Ø or L×W (mm)</th>
                  <th className="py-2 px-1.5 text-right font-medium">measured x / y / Ø or L×W (mm)</th>
                  <th className="py-2 px-1.5 text-right font-medium">position dev (mm)</th>
                  <th className="py-2 px-1.5 text-right font-medium">Ø / size dev (mm)</th>
                  <th className="py-2 px-1.5 text-right font-medium">tol size / pos (mm)</th>
                  <th className="py-2 px-1.5 font-medium">tolerance sources</th>
                  <th className="py-2 pl-2 font-medium">{t.results.colNotes}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DCE3E8]">
                {measurements.map((m) => (
                  <tr key={m.feature_id}>
                    <td className="py-2.5 pr-2 min-w-[100px]">
                      <div className="font-medium text-[#17232D]">{m.feature_id}</div>
                      <div className="text-[11px] text-[#647586]">
                        {[m.kind, m.shape].filter(Boolean).join(' · ') || '—'}
                      </div>
                    </td>
                    <td className="py-2.5 px-1.5">
                      <FeatureStatusIndicator status={m.status} />
                    </td>
                    <td className="py-2.5 px-1.5 text-[#455563]">{m.dimension_check ?? '—'}</td>
                    <td
                      className={`py-2.5 px-1.5 whitespace-nowrap ${QC_STATUS_STYLE[m.qc_status ?? ''] ?? 'text-[#647586]'}`}
                      title={m.qc_reason ?? undefined}
                    >
                      {m.qc_status ?? 'not evaluated'}
                    </td>
                    <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#17232D]">
                      {num(m.nominal?.x)} / {num(m.nominal?.y)} / {sizeText(m.nominal, 'd')}
                    </td>
                    <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#17232D]">
                      {m.measured ? `${num(m.measured.x)} / ${num(m.measured.y)} / ${sizeText(m.measured, 'size')}` : '—'}
                    </td>
                    <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#17232D]">
                      {num(m.position_dev_mm)}
                    </td>
                    <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#17232D]">
                      {num(m.diameter_dev_mm ?? m.size_dev_mm)}
                    </td>
                    <td className="py-2.5 px-1.5 text-right font-mono tabular-nums whitespace-nowrap text-[#17232D]">
                      {m.tol_mm == null && m.pos_tol_mm == null ? '—' : `${num(m.tol_mm, 2)} / ${num(m.pos_tol_mm, 2)}`}
                    </td>
                    <td className="py-2.5 px-1.5 whitespace-nowrap text-[#455563]">
                      <div>Size: {m.size_tolerance_source ?? m.tolerance_source ?? '—'}</div>
                      <div>Position: {m.position_tolerance_source ?? m.tolerance_source ?? '—'}</div>
                      <div>QC basis: {m.tolerance_source ?? '—'}</div>
                    </td>
                    <td className="py-2.5 pl-2 text-[#455563] min-w-[100px]">{m.note || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>

      {/* All stored files from GET /files */}
      <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-5">
        <h3 className="font-display text-base font-semibold text-[#17232D]">Stored files</h3>
        {files.length === 0 ? (
          <p className="mt-3 text-xs text-[#647586]">No files recorded for this inspection.</p>
        ) : (
          <ul className="mt-3 divide-y divide-[#DCE3E8] text-xs">
            {files.map((f) => (
              <li key={f.file_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <div className="min-w-0">
                  <span className="font-semibold text-[#17232D]">{f.kind}</span>{' '}
                  <span className="font-mono text-[#455563] break-all">{f.original_filename ?? f.file_id}</span>
                  <span className="ml-2 text-[#647586]">
                    {f.size_bytes != null ? formatBytes(f.size_bytes) : ''}
                  </span>
                </div>
                <AuthedFileLink
                  inspectionId={id}
                  fileId={f.file_id}
                  fileName={f.original_filename}
                  className="no-print inline-flex items-center gap-1 rounded border border-[#DCE3E8] px-2.5 py-1 font-medium text-[#087E8B] hover:border-[#087E8B]"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Download</span>
                </AuthedFileLink>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
};
