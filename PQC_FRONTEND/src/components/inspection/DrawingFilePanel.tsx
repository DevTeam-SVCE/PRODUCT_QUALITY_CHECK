import React, { useRef } from 'react';
import { AlertCircle, FileText, Trash2, Upload } from 'lucide-react';
import { MAX_DRAWING_FILE_BYTES, formatBytes } from '../../utils/inspectionValidation';

export interface DrawingFilePanelProps {
  drawingFile: File | null;
  drawingError: string | null;
  /** A chosen file (validated by the page), or undefined when the picker was cancelled. */
  onDrawingSelected: (file: File | undefined) => void;
  onRemoveDrawing: () => void;
  /** Set while a STEP file is chosen: the new module's DXF files are used instead. */
  disabledReason?: string | null;
}

/**
 * Optional: compare the photo with one specific drawing file (DXF or JSON spec) instead of letting the backend
 * select a DXF file from the parts library. The file is sent as the `drawing` part of POST /api/v1/inspections;
 * the backend validates it again (format, size, parseability) and reports what was wrong.
 */
export const DrawingFilePanel: React.FC<DrawingFilePanelProps> = ({
  drawingFile,
  drawingError,
  onDrawingSelected,
  onRemoveDrawing,
  disabledReason,
}) => {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const remove = () => {
    onRemoveDrawing();
    if (inputRef.current) inputRef.current.value = '';
  };
  return (
    <section
      aria-labelledby="drawing-file-heading"
      data-testid="drawing-file-panel"
      className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8"
    >
      <h2 id="drawing-file-heading" className="font-display text-xl font-bold text-[#17232D]">
        Specific drawing file (optional)
      </h2>
      <p className="mt-1 text-xs text-[#647586]">
        Leave empty to let the backend identify the part and select its DXF file from the parts library. Choose a
        DXF file or a JSON drawing spec (up to {formatBytes(MAX_DRAWING_FILE_BYTES)}) only to compare this photo with
        that exact drawing; the parts library is then not used.
      </p>

      {drawingFile ? (
        <div className="mt-5 flex flex-col gap-3 rounded-lg border border-[#DCE3E8] bg-[#E9EFF2] p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <p className="truncate font-mono text-sm font-semibold text-[#17232D]" data-testid="drawing-file-name">
              {drawingFile.name}
            </p>
            <p className="mt-0.5 text-xs text-[#647586] tabular-nums">Drawing file · {formatBytes(drawingFile.size)}</p>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-2 text-xs font-medium text-[#455563] hover:text-[#17232D]"
            >
              Replace
            </button>
            <button
              type="button"
              onClick={remove}
              className="inline-flex items-center gap-1 rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-2 text-xs font-medium text-[#DC5454] hover:border-[#DC5454]"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Remove</span>
            </button>
          </div>
        </div>
      ) : disabledReason ? (
        <p className="mt-5 rounded-lg bg-[#F2F5F7] px-4 py-3 text-xs text-[#647586]" data-testid="drawing-file-disabled">
          {disabledReason}
        </p>
      ) : (
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="mt-5 inline-flex items-center gap-2 rounded-md border border-[#087E8B] bg-[#FFFFFF] px-4 py-2 text-sm font-semibold text-[#087E8B] hover:bg-[#087E8B] hover:text-white transition-colors"
        >
          <FileText className="h-4 w-4" aria-hidden="true" />
          <Upload className="h-4 w-4" aria-hidden="true" />
          <span>Choose DXF / JSON drawing</span>
        </button>
      )}
      <input
        ref={inputRef}
        type="file"
        accept=".dxf,.json"
        className="hidden"
        data-testid="drawing-file-input"
        onChange={(e) => onDrawingSelected(e.target.files?.[0])}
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
  );
};
