// Limits and extensions mirror the backend defaults (pqc-backend/.env.example):
// PQC_MAX_IMAGE_UPLOAD_BYTES, PQC_MAX_DRAWING_UPLOAD_BYTES,
// PQC_SUPPORTED_IMAGE_EXTENSIONS, PQC_SUPPORTED_DRAWING_EXTENSIONS.
// The backend still validates every upload; these checks only give early feedback.
export const MAX_IMAGE_FILE_BYTES = 20 * 1024 * 1024; // 20 MiB
export const MAX_DRAWING_FILE_BYTES = 50 * 1024 * 1024; // 50 MiB
export const DRAWING_EXTENSIONS = ['.dxf', '.json'] as const;
/** Rejected explicitly (backend: 415 STEP_NOT_SUPPORTED) until the parts library supports STEP with an approved view. */
export const UNSUPPORTED_DRAWING_EXTENSIONS = ['.step', '.stp'] as const;

export interface FileValidationResult {
  valid: boolean;
  extension?: string;
  reasonCode?:
    | 'EMPTY_FILE'
    | 'UNSUPPORTED_DRAWING_FORMAT'
    | 'STEP_NOT_SUPPORTED'
    | 'UNSUPPORTED_IMAGE_FORMAT'
    | 'UNSUPPORTED_STEP_FORMAT'
    | 'FILE_TOO_LARGE';
}

export function getFileExtension(fileName: string): string {
  const trimmed = fileName.trim().toLowerCase();
  const lastDot = trimmed.lastIndexOf('.');
  if (lastDot === -1 || lastDot === trimmed.length - 1) {
    return '';
  }
  return trimmed.slice(lastDot);
}

export function validateDrawingFile(file: {
  name: string;
  size: number;
}): FileValidationResult {
  if (file.size <= 0) {
    return { valid: false, reasonCode: 'EMPTY_FILE' };
  }
  const ext = getFileExtension(file.name);
  if ((UNSUPPORTED_DRAWING_EXTENSIONS as readonly string[]).includes(ext)) {
    return { valid: false, extension: ext, reasonCode: 'STEP_NOT_SUPPORTED' };
  }
  if (!(DRAWING_EXTENSIONS as readonly string[]).includes(ext)) {
    return { valid: false, extension: ext, reasonCode: 'UNSUPPORTED_DRAWING_FORMAT' };
  }
  if (file.size > MAX_DRAWING_FILE_BYTES) {
    return { valid: false, extension: ext, reasonCode: 'FILE_TOO_LARGE' };
  }
  return { valid: true, extension: ext };
}

/** STEP model of a new module (POST /api/v1/library/parts; backend limit max_step_upload_bytes, 100 MiB). */
export const MAX_STEP_FILE_BYTES = 100 * 1024 * 1024;
export const STEP_EXTENSIONS = ['.step', '.stp'] as const;

export function validateStepFile(file: { name: string; size: number }): FileValidationResult {
  if (file.size <= 0) return { valid: false, reasonCode: 'EMPTY_FILE' };
  const ext = getFileExtension(file.name);
  if (!(STEP_EXTENSIONS as readonly string[]).includes(ext)) {
    return { valid: false, extension: ext, reasonCode: 'UNSUPPORTED_STEP_FORMAT' };
  }
  if (file.size > MAX_STEP_FILE_BYTES) return { valid: false, extension: ext, reasonCode: 'FILE_TOO_LARGE' };
  return { valid: true, extension: ext };
}

/** A part name the parts library accepts (backend PART_NAME): derived from the STEP file name by default. */
export function partNameFromFile(fileName: string): string {
  return fileName
    .replace(/\.(step|stp)$/i, '')
    .replace(/[^A-Za-z0-9_.-]+/g, '-')
    .replace(/_{2,}/g, '_')
    .replace(/\.{2,}/g, '.')
    .replace(/^[^A-Za-z0-9]+/, '')
    .slice(0, 64);
}

export function validatePartImageFile(file: {
  name: string;
  size: number;
  type?: string;
}): FileValidationResult {
  if (file.size <= 0) {
    return { valid: false, reasonCode: 'EMPTY_FILE' };
  }
  const ext = getFileExtension(file.name);
  const validExt = ext === '.jpg' || ext === '.jpeg' || ext === '.png';
  const validMime =
    !file.type ||
    file.type === 'image/jpeg' ||
    file.type === 'image/jpg' ||
    file.type === 'image/png';

  if (!validExt || !validMime) {
    return {
      valid: false,
      extension: ext,
      reasonCode: 'UNSUPPORTED_IMAGE_FORMAT',
    };
  }
  if (file.size > MAX_IMAGE_FILE_BYTES) {
    return { valid: false, extension: ext, reasonCode: 'FILE_TOO_LARGE' };
  }
  return { valid: true, extension: ext };
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) {
    return '—';
  }
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

/** Operator message for a drawing file the frontend can already tell the backend would reject, else null. */
export function drawingFileError(file: { name: string; size: number }): string | null {
  const v = validateDrawingFile(file);
  if (v.valid) return null;
  switch (v.reasonCode) {
    case 'EMPTY_FILE':
      return `${file.name} is empty.`;
    case 'STEP_NOT_SUPPORTED':
      return `${file.name}: a STEP model is not a drawing. Register a new module with its STEP file in the panel above, or choose a DXF / JSON drawing.`;
    case 'FILE_TOO_LARGE':
      return `${file.name} is larger than ${formatBytes(MAX_DRAWING_FILE_BYTES)}.`;
    default:
      return `${file.name}: choose a DXF file (.dxf) or a JSON drawing spec (.json).`;
  }
}
