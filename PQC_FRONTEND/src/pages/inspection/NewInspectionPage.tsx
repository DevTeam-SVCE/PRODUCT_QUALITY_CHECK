import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import {
  AlertCircle,
  ArrowLeft,
  FileBox,
  Loader2,
  Trash2,
  Upload,
} from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';
import {
  describeApiError,
  newClientRequestId,
  submitInspectionWithRecovery,
  type InspectionOptions,
  type InspectionProfile,
} from '../../api/pqcApi';
import { loadInspectionDetail, type InspectionDetail } from '../../api/inspectionDetail';
import type { PartImageFile } from '../../types/inspection';
import {
  MAX_DRAWING_FILE_BYTES,
  formatBytes,
  validateDrawingFile,
} from '../../utils/inspectionValidation';
import { InspectionResultsView } from '../../components/results/InspectionResultsView';
import { PartCapturePanel } from '../../components/inspection/PartCapturePanel';

type WorkflowStage = 1 | 2 | 3;

export const NewInspectionPage: React.FC = () => {
  const { t, effectiveReducedMotion } = useAppTranslation();
  const [stage, setStage] = useState<WorkflowStage>(1);

  // Optional drawing sent as the `drawing` multipart field.
  const [drawingFile, setDrawingFile] = useState<File | null>(null);
  const [drawingError, setDrawingError] = useState<string | null>(null);
  // A drawing the operator chose but that was rejected (e.g. STEP): blocks submission until removed/replaced,
  // so the inspection never silently runs photo-only instead.
  const [rejectedDrawing, setRejectedDrawing] = useState<string | null>(null);
  const [isDraggingDrawing, setIsDraggingDrawing] = useState(false);
  const drawingInputRef = useRef<HTMLInputElement | null>(null);
  const drawingPanelRef = useRef<HTMLElement | null>(null);

  // `options` multipart field (InspectionOptions). Empty = backend defaults.
  const [profile, setProfile] = useState<'' | InspectionProfile>('');
  const [mmPerPx, setMmPerPx] = useState('');
  // Height of the measured face above the A4 sheet: the capture corrects the mm scale for it.
  const [partHeight, setPartHeight] = useState('');
  const partHeightValue = Number(partHeight);
  const partHeightMm =
    partHeight.trim() && Number.isFinite(partHeightValue) && partHeightValue > 0 && partHeightValue <= 300
      ? partHeightValue
      : 0;

  const [partImage, setPartImage] = useState<PartImageFile | null>(null);

  // A reference-frame capture comes with its calibration: fill mm_per_px from it (still editable),
  // and clear a value that came from a previous capture when the image changes.
  const autoMmPerPxRef = useRef<string | null>(null);
  const handlePartImageChange = useCallback((image: PartImageFile | null) => {
    const previousAuto = autoMmPerPxRef.current;
    const nextAuto = image?.mmPerPx !== undefined ? String(image.mmPerPx) : null;
    autoMmPerPxRef.current = nextAuto;
    setPartImage(image);
    setMmPerPx((current) => nextAuto ?? (previousAuto !== null && current === previousAuto ? '' : current));
  }, []);

  // The submitted inspection, loaded exactly as History loads it (GET /{id}, /report, /measurements, /files),
  // so the immediate result and History always show the same thing.
  const [detail, setDetail] = useState<InspectionDetail | null>(null);
  const [recoveredNotice, setRecoveredNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const submitAbortRef = useRef<AbortController | null>(null);

  useEffect(() => () => submitAbortRef.current?.abort(), []);

  const scrollTop = () =>
    window.scrollTo({ top: 0, behavior: effectiveReducedMotion ? 'auto' : 'smooth' });

  const handleDrawingSelected = (file: File | undefined) => {
    if (!file) return;
    const check = validateDrawingFile(file);
    if (!check.valid) {
      setDrawingFile(null);
      setRejectedDrawing(file.name);
      setDrawingError(
        check.reasonCode === 'EMPTY_FILE'
          ? t.inspection.stage1ErrorEmpty
          : check.reasonCode === 'FILE_TOO_LARGE'
            ? `File is larger than ${formatBytes(MAX_DRAWING_FILE_BYTES)}.`
            : check.reasonCode === 'STEP_NOT_SUPPORTED'
              ? `${file.name}: STEP/STP drawings are not supported yet. Upload the drawing as DXF or as a JSON spec.`
              : 'Unsupported drawing format. Use .dxf or .json.',
      );
      return;
    }
    setDrawingError(null);
    setRejectedDrawing(null);
    setDrawingFile(file);
  };

  const handleRemoveDrawing = () => {
    setDrawingFile(null);
    setDrawingError(null);
    setRejectedDrawing(null);
    if (drawingInputRef.current) drawingInputRef.current.value = '';
    if (profile === 'drawing') setProfile('');
  };

  const buildOptions = (): { options: InspectionOptions; error: string | null } => {
    const options: InspectionOptions = {};
    if (rejectedDrawing) {
      return {
        options,
        error:
          `The drawing ${rejectedDrawing} was rejected. Remove it or choose a DXF/JSON drawing; ` +
          'the inspection is not run without it.',
      };
    }
    if (profile) options.profile = profile;
    if (mmPerPx.trim()) {
      const value = Number(mmPerPx);
      if (!Number.isFinite(value) || value <= 0 || value > 1000) {
        return { options, error: 'mm_per_px must be a number greater than 0 and at most 1000.' };
      }
      options.mm_per_px = value;
    }
    if (profile === 'drawing' && !drawingFile) {
      return { options, error: "profile 'drawing' needs a drawing file." };
    }
    return { options, error: null };
  };

  const handleSubmit = async () => {
    if (!partImage?.rawFile) return;
    const { options, error } = buildOptions();
    setStage(3);
    setDetail(null);
    setRecoveredNotice(null);
    scrollTop();
    if (error) {
      setSubmitError(error);
      return;
    }
    setSubmitError(null);
    setSubmitting(true);
    const controller = new AbortController();
    submitAbortRef.current = controller;
    try {
      const outcome = await submitInspectionWithRecovery(
        {
          image: partImage.rawFile,
          imageName: partImage.fileName,
          drawing: drawingFile,
          options,
          clientRequestId: newClientRequestId(),
          capture:
            partImage.captureId && partImage.captureSessionId
              ? { sessionId: partImage.captureSessionId, captureId: partImage.captureId }
              : null,
        },
        controller.signal,
      );
      const inspectionId =
        outcome.kind === 'completed' ? outcome.response.inspection_id : outcome.inspection.inspection_id;
      if (outcome.kind === 'recovered') {
        setRecoveredNotice(
          `The response was lost (${outcome.cause.errorCode}); this result was recovered from the backend by its ` +
            'request id. It was not submitted twice.',
        );
      }
      setDetail(await loadInspectionDetail(inspectionId, controller.signal));
    } catch (err) {
      setSubmitError(describeApiError(err));
    } finally {
      setSubmitting(false);
      submitAbortRef.current = null;
    }
  };

  const handleCancelSubmit = () => submitAbortRef.current?.abort();

  const handleResetAll = () => {
    submitAbortRef.current?.abort();
    handleRemoveDrawing();
    if (partImage?.previewUrl.startsWith('blob:')) URL.revokeObjectURL(partImage.previewUrl);
    setPartImage(null);
    setDetail(null);
    setRecoveredNotice(null);
    setSubmitError(null);
    setProfile('');
    setMmPerPx('');
    setPartHeight('');
    setStage(1);
  };

  const stageMotion = {
    initial: effectiveReducedMotion ? false : { opacity: 0, x: 18 },
    animate: { opacity: 1, x: 0 },
    exit: effectiveReducedMotion ? undefined : { opacity: 0, x: -18 },
    transition: effectiveReducedMotion
      ? { duration: 0 }
      : { duration: 0.26, ease: [0.22, 1, 0.36, 1] as const },
  };

  const stageButton = (n: WorkflowStage, label: string, enabled: boolean) => (
    <li>
      <button
        type="button"
        disabled={!enabled}
        onClick={() => setStage(n)}
        className={`rounded-md border px-3 py-1.5 whitespace-nowrap transition-colors disabled:cursor-not-allowed ${
          stage === n
            ? 'border-[#087E8B] bg-[#087E8B] text-white'
            : enabled
              ? 'border-[#087E8B]/40 bg-[#087E8B]/8 text-[#087E8B] hover:bg-[#087E8B]/15'
              : 'border-[#DCE3E8] bg-[#F2F5F7] text-[#647586]'
        }`}
      >
        {label}
      </button>
    </li>
  );

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h1 className="font-display text-2xl font-bold tracking-tight text-[#17232D]">
              {t.inspection.pageHeading}
            </h1>
            <p className="mt-1 text-sm text-[#455563]">{t.inspection.pageSupport}</p>
          </div>
          <ol className="flex flex-wrap items-center gap-2 text-xs font-medium">
            {stageButton(1, '1. Photo, drawing & options', true)}
            {stageButton(2, '2. Capture part image', true)}
            {stageButton(3, t.inspection.stage3Indicator, Boolean(partImage))}
          </ol>
        </div>
      </section>

      <AnimatePresence mode="wait">
        {stage === 1 && (
          <motion.div key="stage-1" {...stageMotion} className="mx-auto max-w-4xl space-y-6">
            <PartCapturePanel
              variant="quick"
              headingId="quick-capture-heading"
              drawingFileName={drawingFile?.name ?? null}
              partImage={partImage}
              onPartImageChange={handlePartImageChange}
              onRequestScrollToDrawing={() =>
                drawingPanelRef.current?.scrollIntoView({
                  behavior: effectiveReducedMotion ? 'auto' : 'smooth',
                  block: 'start',
                })
              }
              onContinueToInspection={handleSubmit}
              partHeightMm={partHeightMm}
            />

            {/* Optional drawing → `drawing` field */}
            <section
              ref={drawingPanelRef}
              aria-labelledby="drawing-heading"
              className="scroll-mt-6 rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8"
            >
              <h2 id="drawing-heading" className="font-display text-xl font-bold text-[#17232D]">
                Reference drawing (optional)
              </h2>
              <p className="mt-1 text-xs text-[#647586]">
                .dxf or .json, up to {formatBytes(MAX_DRAWING_FILE_BYTES)}. Sent with the photo; without a drawing
                the result is DETECTION ONLY. STEP/STP is not supported yet and is rejected (never run photo-only
                instead).
              </p>

              {drawingFile ? (
                <div className="mt-5 flex flex-col gap-3 rounded-lg border border-[#DCE3E8] bg-[#E9EFF2] p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <p className="truncate font-mono text-sm font-semibold text-[#17232D]">{drawingFile.name}</p>
                    <p className="mt-0.5 text-xs text-[#647586] tabular-nums">{formatBytes(drawingFile.size)}</p>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => drawingInputRef.current?.click()}
                      className="rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-2 text-xs font-medium text-[#455563] hover:text-[#17232D]"
                    >
                      {t.inspection.stage1ReplaceBtn}
                    </button>
                    <button
                      type="button"
                      onClick={handleRemoveDrawing}
                      className="inline-flex items-center gap-1 rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-2 text-xs font-medium text-[#DC5454] hover:border-[#DC5454]"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{t.inspection.stage1RemoveBtn}</span>
                    </button>
                  </div>
                </div>
              ) : (
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setIsDraggingDrawing(true);
                  }}
                  onDragLeave={() => setIsDraggingDrawing(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setIsDraggingDrawing(false);
                    handleDrawingSelected(e.dataTransfer.files?.[0]);
                  }}
                  className={`mt-5 flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors ${
                    isDraggingDrawing ? 'border-[#087E8B] bg-[#087E8B]/5' : 'border-[#DCE3E8] bg-[#F2F5F7]'
                  }`}
                >
                  <div className="rounded-lg bg-[#FFFFFF] p-3 border border-[#DCE3E8] text-[#087E8B]">
                    <FileBox className="h-7 w-7" aria-hidden="true" />
                  </div>
                  <button
                    type="button"
                    onClick={() => drawingInputRef.current?.click()}
                    className="mt-4 inline-flex items-center gap-2 rounded-md border border-[#087E8B] bg-[#FFFFFF] px-4 py-2 text-sm font-semibold text-[#087E8B] hover:bg-[#087E8B] hover:text-white transition-colors"
                  >
                    <Upload className="h-4 w-4" aria-hidden="true" />
                    <span>Choose drawing</span>
                  </button>
                </div>
              )}
              <input
                ref={drawingInputRef}
                type="file"
                accept=".dxf,.json"
                className="hidden"
                onChange={(e) => handleDrawingSelected(e.target.files?.[0])}
              />

              {drawingError && (
                <div
                  role="alert"
                  className="mt-4 flex items-start gap-2.5 rounded-lg border border-[#DC5454]/40 bg-[#DC5454]/8 px-4 py-3 text-xs sm:text-sm text-[#DC5454]"
                >
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
                  <span>{drawingError}</span>
                </div>
              )}
            </section>

            {/* `options` field */}
            <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8">
              <h2 className="font-display text-xl font-bold text-[#17232D]">Inspection options</h2>
              <p className="mt-1 text-xs text-[#647586]">
                Leave blank to use the backend defaults (profile auto, no scale = results in pixels).
              </p>
              <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
                <label className="text-xs font-medium text-[#455563]">
                  profile
                  <select
                    value={profile}
                    onChange={(e) => setProfile(e.target.value as '' | InspectionProfile)}
                    className="mt-1 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D] focus:border-[#087E8B] focus:outline-none"
                  >
                    <option value="">backend default (auto)</option>
                    <option value="auto">auto</option>
                    <option value="inspect">inspect (image only)</option>
                    <option value="drawing" disabled={!drawingFile}>
                      drawing (needs a drawing)
                    </option>
                  </select>
                </label>
                <label className="text-xs font-medium text-[#455563]">
                  mm_per_px (scale)
                  <input
                    type="number"
                    inputMode="decimal"
                    min="0"
                    step="any"
                    value={mmPerPx}
                    onChange={(e) => setMmPerPx(e.target.value)}
                    placeholder="e.g. 0.1234"
                    className="mt-1 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D] focus:border-[#087E8B] focus:outline-none"
                  />
                  {partImage?.mmPerPx !== undefined && mmPerPx === String(partImage.mmPerPx) ? (
                    <span className="mt-1 block text-[11px] font-normal text-[#16A36A]">
                      From the A4 reference-frame capture ({partImage.captureId}); the backend verifies it against
                      the capture before using it as capture_calibration.
                    </span>
                  ) : (
                    mmPerPx.trim() && (
                      <span className="mt-1 block text-[11px] font-normal text-[#94620B]">
                        Typed or edited by hand: recorded as manual_entry, which can never give a PASS.
                      </span>
                    )
                  )}
                </label>
                <label className="text-xs font-medium text-[#455563]">
                  part height above the A4 sheet (mm)
                  <input
                    type="number"
                    inputMode="decimal"
                    min="0"
                    max="300"
                    step="any"
                    value={partHeight}
                    onChange={(e) => setPartHeight(e.target.value)}
                    placeholder="0 = measured face lies on the sheet"
                    className="mt-1 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D] focus:border-[#087E8B] focus:outline-none"
                  />
                  <span className="mt-1 block text-[11px] font-normal text-[#647586]">
                    Thickness of the part (measured face to sheet). Used by the camera capture to correct the mm
                    scale; set it before capturing.
                  </span>
                </label>
              </div>
            </section>
          </motion.div>
        )}

        {stage === 2 && (
          <motion.div key="stage-2" {...stageMotion}>
            <PartCapturePanel
              variant="stage2"
              headingId="stage2-heading"
              drawingFileName={drawingFile?.name ?? null}
              partImage={partImage}
              onPartImageChange={handlePartImageChange}
              onBackToDrawing={() => setStage(1)}
              onContinueToInspection={handleSubmit}
              partHeightMm={partHeightMm}
            />
          </motion.div>
        )}

        {stage === 3 && partImage && (
          <motion.div key="stage-3" {...stageMotion} className="space-y-6">
            <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h2 className="font-display text-xl font-bold text-[#17232D]">
                    {t.inspection.stage3Heading}
                  </h2>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[#647586]">
                    <span className="font-mono text-[#17232D]">{partImage.fileName}</span>
                    <span aria-hidden="true">·</span>
                    <span className="font-mono text-[#17232D]">{drawingFile?.name ?? 'no drawing'}</span>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {!submitting && (
                    <button
                      type="button"
                      onClick={() => setStage(1)}
                      className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3.5 py-2 text-xs font-medium text-[#17232D] hover:border-[#087E8B]"
                    >
                      <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{t.inspection.stage3BackToImageBtn}</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={submitting ? handleCancelSubmit : handleResetAll}
                    className="rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3.5 py-2 text-xs font-medium text-[#455563] hover:text-[#17232D]"
                  >
                    {submitting ? t.inspection.stage1CancelBtn : t.inspection.stage3StartAnotherBtn}
                  </button>
                </div>
              </div>

              {submitting && (
                <div className="mt-8 space-y-3">
                  <div className="flex items-center gap-3 text-sm font-medium text-[#087E8B]">
                    <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
                    <span>{t.inspection.stage3Processing}</span>
                  </div>
                  <p className="text-xs text-[#647586]">
                    POST /api/v1/inspections runs the engine synchronously; this can take a while.
                  </p>
                </div>
              )}

              {submitError && !submitting && (
                <div
                  role="alert"
                  className="mt-6 flex flex-wrap items-start justify-between gap-3 rounded-lg border border-[#DC5454]/40 bg-[#DC5454]/8 px-4 py-3 text-xs sm:text-sm text-[#DC5454]"
                >
                  <div className="flex items-start gap-2.5">
                    <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
                    <span>{submitError}</span>
                  </div>
                  <button
                    type="button"
                    onClick={handleSubmit}
                    className="rounded-md bg-[#087E8B] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#066875]"
                  >
                    Retry
                  </button>
                </div>
              )}
            </section>

            {recoveredNotice && (
              <div role="status" className="rounded-lg border border-[#3985D6]/40 bg-[#3985D6]/10 px-4 py-3 text-xs text-[#17232D]">
                {recoveredNotice}
              </div>
            )}
            {detail && (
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
      </AnimatePresence>
    </div>
  );
};
