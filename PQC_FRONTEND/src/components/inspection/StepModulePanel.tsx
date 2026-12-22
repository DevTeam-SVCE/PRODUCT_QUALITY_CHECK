import React, { forwardRef, useRef, useState } from 'react';
import { AlertCircle, FileBox, Trash2, Upload } from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';
import { MAX_STEP_FILE_BYTES, formatBytes } from '../../utils/inspectionValidation';

export interface StepModulePanelProps {
  stepFile: File | null;
  moduleName: string;
  onModuleNameChange: (name: string) => void;
  stepError: string | null;
  /** A chosen STEP file (already validated by the page), or undefined when the picker was cancelled. */
  onStepSelected: (file: File | undefined) => void;
  onRemoveStep: () => void;
  /** Set while a specific drawing file is chosen: a STEP registration would not be used. */
  disabledReason?: string | null;
}

/**
 * New module: its STEP file is registered in the parts library (POST /api/v1/library/parts) before the photo is
 * inspected. Existing modules need no file: the backend selects their DXF file from the parts library.
 */
export const StepModulePanel = forwardRef<HTMLElement, StepModulePanelProps>(function StepModulePanel(
  { stepFile, moduleName, onModuleNameChange, stepError, onStepSelected, onRemoveStep, disabledReason },
  ref,
) {
  const { t } = useAppTranslation();
  const stepInputRef = useRef<HTMLInputElement | null>(null);
  const [isDraggingStep, setIsDraggingStep] = useState(false);
  const handleStepSelected = onStepSelected;
  const handleRemoveStep = () => {
    onRemoveStep();
    if (stepInputRef.current) stepInputRef.current.value = '';
  };
  const setModuleName = onModuleNameChange;

  return (
    <section
      ref={ref}
      aria-labelledby="step-heading"
      className="scroll-mt-6 rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8"
    >
      <h2 id="step-heading" className="font-display text-xl font-bold text-[#17232D]">
        New module? Upload STEP file (optional)
      </h2>
      <p className="mt-1 text-xs text-[#647586]">
        Existing modules need no file: the backend identifies the part in the photo and selects its DXF file
        from the parts library automatically. Upload a STEP file (.step or .stp, up to{' '}
        {formatBytes(MAX_STEP_FILE_BYTES)}) only to register a genuinely new module: the backend converts it
        into DXF files, adds them to the parts library, and this photo is then inspected against them. A STEP
        file of a module that is already in the library is not added again.
      </p>

      {stepFile ? (
        <div className="mt-5 flex flex-col gap-3 rounded-lg border border-[#DCE3E8] bg-[#E9EFF2] p-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="truncate font-mono text-sm font-semibold text-[#17232D]">{stepFile.name}</p>
              <p className="mt-0.5 text-xs text-[#647586] tabular-nums">
                STEP file · {formatBytes(stepFile.size)}
              </p>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => stepInputRef.current?.click()}
                className="rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-2 text-xs font-medium text-[#455563] hover:text-[#17232D]"
              >
                {t.inspection.stage1ReplaceBtn}
              </button>
              <button
                type="button"
                onClick={handleRemoveStep}
                className="inline-flex items-center gap-1 rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-2 text-xs font-medium text-[#DC5454] hover:border-[#DC5454]"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t.inspection.stage1RemoveBtn}</span>
              </button>
            </div>
          </div>
          <label className="text-xs font-medium text-[#455563]">
            New module name
            <input
              value={moduleName}
              onChange={(e) => setModuleName(e.target.value)}
              maxLength={64}
              className="mt-1 w-full rounded-md border border-[#DCE3E8] bg-white px-3 py-2 font-mono text-sm text-[#17232D] focus:border-[#087E8B] focus:outline-none"
            />
          </label>
        </div>
      ) : (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDraggingStep(true);
          }}
          onDragLeave={() => setIsDraggingStep(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDraggingStep(false);
            handleStepSelected(e.dataTransfer.files?.[0]);
          }}
          className={`mt-5 flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors ${
            isDraggingStep ? 'border-[#087E8B] bg-[#087E8B]/5' : 'border-[#DCE3E8] bg-[#F2F5F7]'
          }`}
        >
          <div className="rounded-lg bg-[#FFFFFF] p-3 border border-[#DCE3E8] text-[#087E8B]">
            <FileBox className="h-7 w-7" aria-hidden="true" />
          </div>
          <button
            type="button"
            onClick={() => stepInputRef.current?.click()}
            className="mt-4 inline-flex items-center gap-2 rounded-md border border-[#087E8B] bg-[#FFFFFF] px-4 py-2 text-sm font-semibold text-[#087E8B] hover:bg-[#087E8B] hover:text-white transition-colors"
          >
            <Upload className="h-4 w-4" aria-hidden="true" />
            <span>Upload STEP File</span>
          </button>
        </div>
      )}
      <input
        ref={stepInputRef}
        type="file"
        accept=".step,.stp"
        className="hidden"
        onChange={(e) => handleStepSelected(e.target.files?.[0])}
      />

      {stepError && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2.5 rounded-lg border border-[#DC5454]/40 bg-[#DC5454]/8 px-4 py-3 text-xs sm:text-sm text-[#DC5454]"
        >
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
          <span>{stepError}</span>
        </div>
      )}
    </section>
  );
});
