import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import {
  AlertCircle,
  ArrowLeft,
  Loader2,
} from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';
import {
  ApiError,
  addLibraryPart,
  describeApiError,
  listLibraryParts,
  newClientRequestId,
  submitInspectionWithRecovery,
  type AddPartResponse,
  type InspectionOptions,
  type InspectionProfile,
  type LibraryDrawing,
} from '../../api/pqcApi';
import { loadInspectionDetail, type InspectionDetail } from '../../api/inspectionDetail';
import type { PartImageFile } from '../../types/inspection';
import {
  MAX_STEP_FILE_BYTES,
  formatBytes,
  drawingFileError,
  partNameFromFile,
  validateStepFile,
} from '../../utils/inspectionValidation';
import { selectedDxf } from '../../components/results/InspectionResultsView';
import { InspectionResultsView } from '../../components/results/InspectionResultsView';
import { NewPartFromStepPanel } from '../../components/inspection/NewPartFromStepPanel';
import { PartCapturePanel } from '../../components/inspection/PartCapturePanel';
import { StepModulePanel } from '../../components/inspection/StepModulePanel';
import { DrawingFilePanel } from '../../components/inspection/DrawingFilePanel';
import { ProductSelector } from '../../components/inspection/ProductSelector';

type WorkflowStage = 1 | 2 | 3;

export const NewInspectionPage: React.FC = () => {
  const { t, effectiveReducedMotion } = useAppTranslation();
  const [stage, setStage] = useState<WorkflowStage>(1);

  // Existing modules need no file: the backend selects the matching DXF file from the parts library. A STEP file
  // is chosen only to register a genuinely new module (POST /api/v1/library/parts) before this inspection runs.
  const [stepFile, setStepFile] = useState<File | null>(null);
  const [moduleName, setModuleName] = useState('');
  const [stepError, setStepError] = useState<string | null>(null);
  // A STEP file the operator chose but that was rejected: blocks submission until removed/replaced.
  const [rejectedStep, setRejectedStep] = useState<string | null>(null);
  const [registration, setRegistration] = useState<string | null>(null);
  // Optional: one specific drawing file (DXF / JSON) instead of the parts library. Exclusive with a STEP file.
  const [drawingFile, setDrawingFile] = useState<File | null>(null);
  const [drawingError, setDrawingError] = useState<string | null>(null);
  const drawingPanelRef = useRef<HTMLElement | null>(null);

  // Product: identified automatically (null) or a parts-library drawing chosen by the user (options.library_drawing).
  const [libraryDrawing, setLibraryDrawing] = useState<string | null>(null);
  const [libraryDrawings, setLibraryDrawings] = useState<LibraryDrawing[] | null>(null);
  const [libraryError, setLibraryError] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    listLibraryParts(controller.signal)
      .then((r) => setLibraryDrawings(r.drawings))
      .catch((err) => {
        if (!(err instanceof DOMException && err.name === 'AbortError')) setLibraryError(describeApiError(err));
      });
    return () => controller.abort();
  }, [registration]); // reloaded after a new module was registered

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

  const handleStepSelected = (file: File | undefined) => {
    if (!file) return;
    const check = validateStepFile(file);
    if (!check.valid) {
      setStepFile(null);
      setRejectedStep(file.name);
      setStepError(
        check.reasonCode === 'EMPTY_FILE'
          ? t.inspection.stage1ErrorEmpty
          : check.reasonCode === 'FILE_TOO_LARGE'
            ? `File is larger than ${formatBytes(MAX_STEP_FILE_BYTES)}.`
            : `${file.name}: choose the new module's 3D model as a STEP file (.step or .stp).`,
      );
      return;
    }
    setStepError(null);
    setRejectedStep(null);
    setStepFile(file);
    setModuleName(partNameFromFile(file.name));
  };

  const handleRemoveStep = () => {
    setStepFile(null);
    setModuleName('');
    setStepError(null);
    setRejectedStep(null);
  };

  const handleDrawingSelected = (file: File | undefined) => {
    if (!file) return;
    const error = drawingFileError(file);
    setDrawingError(error);
    setDrawingFile(error ? null : file);
  };

  const handleRemoveDrawing = () => {
    setDrawingFile(null);
    setDrawingError(null);
  };

  /** Register the new module from its STEP file. Returns false when the inspection must not run. */
  const registerNewModule = async (signal: AbortSignal): Promise<boolean> => {
    if (!stepFile) return true;
    try {
      const added: AddPartResponse = await addLibraryPart(stepFile, moduleName.trim(), signal);
      setRegistration(
        `New module ${added.part} registered from ${stepFile.name}: ${added.added.length} DXF file(s) added to ` +
          `the parts library (${added.added.map((v) => `${v.file}, ${v.face}`).join('; ')}).`,
      );
      handleRemoveStep();
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.errorCode === 'ALREADY_IN_LIBRARY') {
        // Not a new module: its DXF files are already in the library, so nothing is added and the photo is
        // matched against the existing DXF files.
        setRegistration(`${stepFile.name} is not a new module: ${err.message} No DXF file was added.`);
        handleRemoveStep();
        return true;
      }
      setSubmitError(`The new module could not be registered from ${stepFile.name}: ${describeApiError(err)}`);
      return false;
    }
  };

  const buildOptions = (chosen: string | null = libraryDrawing): { options: InspectionOptions; error: string | null } => {
    const options: InspectionOptions = {};
    if (rejectedStep) {
      return {
        options,
        error: `The STEP file ${rejectedStep} was rejected. Remove it or choose a .step/.stp file.`,
      };
    }
    if (stepFile && !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(moduleName.trim())) {
      return { options, error: 'Module name: 1-64 letters, digits, "_", "-" or ".".' };
    }
    if (drawingFile && stepFile) {
      return { options, error: 'Choose either a specific drawing file or a new module STEP file, not both.' };
    }
    if (drawingFile && profile === 'inspect') {
      return { options, error: `profile 'inspect' is photo-only and would not use the drawing ${drawingFile.name}.` };
    }
    if (stepFile && profile === 'inspect') {
      return { options, error: "profile 'inspect' is photo-only and would not use the new module's DXF files." };
    }
    if (chosen && (drawingFile || stepFile)) {
      return { options, error: 'Choose either a product from the parts library or a drawing / STEP file, not both.' };
    }
    if (chosen && profile === 'inspect') {
      return { options, error: `profile 'inspect' is photo-only and would not use the chosen product ${chosen}.` };
    }
    if (chosen) options.library_drawing = chosen;
    if (profile) options.profile = profile;
    if (mmPerPx.trim()) {
      const value = Number(mmPerPx);
      if (!Number.isFinite(value) || value <= 0 || value > 1000) {
        return { options, error: 'mm_per_px must be a number greater than 0 and at most 1000.' };
      }
      options.mm_per_px = value;
    }
    return { options, error: null };
  };

  const handleSubmit = async (chosen: string | null = libraryDrawing) => {
    if (!partImage?.rawFile) return;
    const { options, error } = buildOptions(chosen);
    setStage(3);
    setDetail(null);
    setRecoveredNotice(null);
    setRegistration(null);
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
      if (!(await registerNewModule(controller.signal))) return;
      const outcome = await submitInspectionWithRecovery(
        {
          image: partImage.rawFile,
          imageName: partImage.fileName,
          // a chosen drawing file is compared as is; otherwise the backend selects a DXF file from the library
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
    handleRemoveStep();
    setRegistration(null);
    if (partImage?.previewUrl.startsWith('blob:')) URL.revokeObjectURL(partImage.previewUrl);
    setPartImage(null);
    setDetail(null);
    setRecoveredNotice(null);
    setSubmitError(null);
    setProfile('');
    setLibraryDrawing(null);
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
              stepFileName={stepFile?.name ?? null}
              partImage={partImage}
              onPartImageChange={handlePartImageChange}
              onRequestScrollToDrawing={() =>
                drawingPanelRef.current?.scrollIntoView({
                  behavior: effectiveReducedMotion ? 'auto' : 'smooth',
                  block: 'start',
                })
              }
              onContinueToInspection={() => void handleSubmit()}
              partHeightMm={partHeightMm}
            />

            <ProductSelector
              value={libraryDrawing}
              onChange={setLibraryDrawing}
              drawings={libraryDrawings}
              loadError={libraryError}
              disabledReason={
                drawingFile
                  ? `A drawing file (${drawingFile.name}) is chosen: the photo is compared with it.`
                  : stepFile
                    ? `A new module STEP file (${stepFile.name}) is chosen: its DXF files are used.`
                    : null
              }
            />

            {/* Existing modules: DXF file selected by the backend. New module: STEP file → parts library. */}
            <StepModulePanel
              ref={drawingPanelRef}
              stepFile={stepFile}
              moduleName={moduleName}
              onModuleNameChange={setModuleName}
              stepError={stepError}
              onStepSelected={handleStepSelected}
              onRemoveStep={handleRemoveStep}
            />

            <DrawingFilePanel
              drawingFile={drawingFile}
              drawingError={drawingError}
              onDrawingSelected={handleDrawingSelected}
              onRemoveDrawing={handleRemoveDrawing}
              disabledReason={stepFile ? `A new module STEP file (${stepFile.name}) is chosen: its DXF files are used.` : null}
            />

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
                    <option value="">backend default (auto: select the DXF file from the parts library)</option>
                    <option value="auto">auto (select the DXF file from the parts library)</option>
                    <option value="inspect">inspect (image only: no DXF file)</option>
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
              stepFileName={stepFile?.name ?? null}
              partImage={partImage}
              onPartImageChange={handlePartImageChange}
              onBackToDrawing={() => setStage(1)}
              onContinueToInspection={() => void handleSubmit()}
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
                    <span className="font-mono text-[#17232D]" data-testid="stage3-dxf">
                      {headerDxfText(submitting, detail, profile, stepFile, drawingFile)}
                    </span>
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
                    {stepFile
                      ? 'Registering the new module from its STEP file (POST /api/v1/library/parts), then '
                      : ''}
                    POST /api/v1/inspections selects the DXF file and runs the engine synchronously; this can take a
                    while.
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
                    onClick={() => void handleSubmit()}
                    className="rounded-md bg-[#087E8B] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#066875]"
                  >
                    Retry
                  </button>
                </div>
              )}
            </section>

            {registration && (
              <div role="status" data-testid="module-registration" className="rounded-lg border border-[#16A36A]/40 bg-[#16A36A]/8 px-4 py-3 text-xs text-[#17232D]">
                {registration}
              </div>
            )}
            {recoveredNotice && (
              <div role="status" className="rounded-lg border border-[#3985D6]/40 bg-[#3985D6]/10 px-4 py-3 text-xs text-[#17232D]">
                {recoveredNotice}
              </div>
            )}
            {detail && !submitting && isUnidentified(detail.report) && (
              <NewPartFromStepPanel onAddedRerun={() => void handleSubmit()} />
            )}
            {detail && (
              <InspectionResultsView
                inspection={detail.inspection}
                report={detail.report}
                measurements={detail.measurements}
                totalMeasurements={detail.totalMeasurements}
                measurementUnits={detail.measurementUnits}
                files={detail.files}
                onChooseDrawing={(name) => {
                  setLibraryDrawing(name);
                  void handleSubmit(name);
                }}
              />
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};

/** The photo was submitted without a drawing and the parts library had no match for it. */
function isUnidentified(report: unknown): boolean {
  const ident = (report as { drawing_identification?: { method?: unknown; matched?: unknown } } | null)
    ?.drawing_identification;
  return ident?.method === 'automatic_identification' && ident.matched !== true;
}

/** Stage-3 header: the drawing file the backend actually used (from its report once it has answered). */
export function headerDxfText(
  submitting: boolean,
  detail: InspectionDetail | null,
  profile: string,
  stepFile: File | null,
  drawingFile: File | null = null,
): string {
  if (submitting) {
    if (profile === 'inspect') return 'no DXF file (image-only profile)';
    if (drawingFile) return `comparing with the chosen drawing ${drawingFile.name}…`;
    return stepFile ? `registering ${stepFile.name}, then selecting the DXF file…` : 'selecting the DXF file…';
  }
  if (!detail) return '—';
  const dxf = selectedDxf(detail.report, detail.files, detail.inspection.profile);
  if (!dxf.name) return dxf.reason;
  return dxf.auto ? `DXF file ${dxf.name} (selected automatically)` : `DXF file ${dxf.name}`;
}
