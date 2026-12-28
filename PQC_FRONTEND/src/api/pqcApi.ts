/**
 * Direct HTTP client for the PartVision FastAPI backend.
 *
 * One function per backend endpoint. Inspection request/response types are GENERATED from the
 * backend OpenAPI schema (./generated/schema.ts); capture types are declared below because those
 * endpoints return untyped JSON. Responses are returned as the backend sends them: no renaming,
 * no unit conversion, no invented verdicts (the QC verdict is the backend's result_status).
 *
 *   GET  /health/live
 *   GET  /health/ready
 *   POST /api/v1/inspections
 *   GET  /api/v1/inspections
 *   GET  /api/v1/inspections/{id}
 *   GET  /api/v1/inspections/{id}/report
 *   GET  /api/v1/inspections/{id}/files
 *   GET  /api/v1/inspections/{id}/files/{file_id}/content
 *   GET  /api/v1/inspections/{id}/measurements
 *   POST /api/v1/capture/sessions (+ /frames, /retake, /capture, /close, /captures/...)
 *   GET/POST /api/v1/capture/lens-calibration (+ /reset)
 */

import { clearSession, getToken, setSession, type StoredSession } from './session';

export const API_BASE_URL: string = (
  import.meta.env?.VITE_INSPECTION_API_BASE_URL ||
  // Node (tests / e2e) has no import.meta.env: allow the same variable from the process environment
  (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env
    ?.VITE_INSPECTION_API_BASE_URL ||
  'http://127.0.0.1:8000'
).replace(/\/+$/, '');

const V1 = `${API_BASE_URL}/api/v1`;

// ---------------------------------------------------------------------------
// Backend schema types: GENERATED from the backend OpenAPI schema (src/api/generated/schema.ts,
// `npm run gen:api`). Do not re-declare them here; the generated file is the contract.
// ---------------------------------------------------------------------------

import type * as Schema from './generated/schema';

export type InspectionOptions = Schema.InspectionOptions;
export type InspectionFileMetadata = Schema.InspectionFileMetadata;
export type InspectionFileKind = Schema.InspectionFileMetadata['kind'];
export type FeatureMeasurement = Schema.FeatureMeasurement;
export type InspectionSubmissionResponse = Schema.InspectionSubmissionResponse;
export type InspectionStatusResponse = Schema.InspectionStatusResponse;
export type InspectionHistoryItem = Schema.InspectionHistoryItem;
export type InspectionHistoryResponse = Schema.InspectionHistoryResponse;
export type InspectionReportResponse = Schema.InspectionReportResponse;
export type InspectionFilesResponse = Schema.InspectionFilesResponse;
export type InspectionMeasurementsResponse = Schema.InspectionMeasurementsResponse;
export type QCVerdict = Schema.QCVerdict;
export type ScaleInfo = Schema.ScaleInfo;
export type AddPartResponse = Schema.AddPartResponse;
export type LibraryListResponse = Schema.LibraryListResponse;
export type LibraryDrawing = Schema.LibraryDrawing;
/** Feature presence + positional verification, computed only by the backend (partvision/positional.py). */
export type PositionCheck = Schema.PositionCheck;
export type PositionCounts = Schema.PositionCounts;
export type PositionFeature = Schema.PositionFeature;
export type PositionHeadline = Schema.PositionHeadline;

export type InspectionStatus = Schema.InspectionStatusResponse['status'];
export type InspectionProfile = NonNullable<Schema.InspectionOptions['profile']>;
/** Overall QC verdict. Computed only by the backend; the frontend never derives or infers it. */
export type ResultStatus = Schema.QCVerdict['verdict'];
/** History filter: a stored verdict, or NOT_EVALUATED (completed inspections stored before verdicts existed). */
export type ResultStatusFilter = ResultStatus | 'NOT_EVALUATED';
export type ScaleSource = Schema.ScaleInfo['source'];

export const RESULT_STATUSES: readonly ResultStatus[] = ['PASS', 'REJECT', 'NEEDS_REVIEW', 'DETECTION_ONLY'];

/** Engine report: shape is engine-defined, so it is kept as an open record. */
export type EngineReport = Record<string, unknown>;

export interface HealthLiveResponse {
  status: 'live';
}

export interface HealthReadyResponse {
  status: 'ready';
  checks: { database: string };
}

// ---------------------------------------------------------------------------
// Errors: backend envelope { error_code, message, details? }
// ---------------------------------------------------------------------------

export interface ApiErrorDetail {
  location: Array<string | number> | null;
  error_code: string;
  message: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly details: ApiErrorDetail[] | null;

  constructor(status: number, errorCode: string, message: string, details: ApiErrorDetail[] | null = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.errorCode = errorCode;
    this.details = details;
  }
}

/** What the operator can do about an error, by error code / HTTP status (null when nothing specific applies). */
export function errorAdvice(err: ApiError): string | null {
  switch (err.errorCode) {
    case 'STEP_NOT_SUPPORTED':
      return 'STEP/STP drawings are not accepted yet: upload the drawing as DXF or as a JSON spec.';
    case 'UNSUPPORTED_FILE_TYPE':
      return 'Use a JPEG/PNG photo and a DXF or JSON drawing.';
    case 'FILE_TOO_LARGE':
    case 'IMAGE_PIXEL_LIMIT_EXCEEDED':
    case 'REQUEST_TOO_LARGE':
      return 'The file is too large for the backend limits: use a smaller file or a lower resolution photo.';
    case 'INSPECTION_CAPACITY_REACHED':
      return 'The backend is already running its maximum number of inspections: wait a moment and retry.';
    case 'INSPECTION_TIMEOUT':
      return 'Processing took longer than the backend time limit; the inspection is stored as FAILED.';
    case 'DUPLICATE_SUBMISSION':
      return 'This exact submission was already received; open it from History.';
    case 'NETWORK_ERROR':
      return 'Check that the backend is running and reachable from this device.';
    case 'DATABASE_OUTCOME_UNCERTAIN':
      return 'The backend could not confirm the result was saved; check History before retrying.';
    default:
      break;
  }
  if (err.status === 413) return 'The upload is too large for the backend limits.';
  if (err.status === 415) return 'This file type is not supported.';
  if (err.status === 422) return 'The backend rejected the input; check the files and options.';
  if (err.status === 429) return 'The backend is busy: wait a moment and retry.';
  if (err.status === 502 || err.status === 503 || err.status === 504) {
    return 'The backend or a proxy in front of it did not answer in time.';
  }
  return null;
}

/** Human-readable text for any error thrown by this module. */
export function describeApiError(err: unknown): string {
  if (err instanceof ApiError) {
    const detail = err.details?.map((d) => d.message).join('; ');
    const head = err.status ? `${err.errorCode} (HTTP ${err.status})` : err.errorCode;
    const advice = errorAdvice(err);
    return `${head}: ${err.message}${detail ? ` — ${detail}` : ''}${advice ? ` ${advice}` : ''}`;
  }
  if (err instanceof DOMException && err.name === 'AbortError') return 'Request cancelled.';
  return err instanceof Error ? err.message : String(err);
}

/** init with "Authorization: Bearer <token>" added while this tab has a login session. */
export function withAuth(init: RequestInit = {}): RequestInit {
  const token = getToken();
  if (!token) return init;
  const headers = new Headers(init.headers ?? {});
  headers.set('Authorization', `Bearer ${token}`);
  return { ...init, headers };
}

/** A 401 for the session means it is gone (expired, revoked, or login now required): forget it locally. */
function handleUnauthorized(status: number, code: string): void {
  if (status === 401 && (code === 'INVALID_SESSION' || code === 'AUTHENTICATION_REQUIRED')) clearSession();
}

async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, withAuth(init));
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err;
    throw new ApiError(0, 'NETWORK_ERROR', `Cannot reach the backend at ${API_BASE_URL}.`);
  }

  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }

  if (!response.ok) {
    const envelope = (body ?? {}) as {
      error_code?: unknown;
      message?: unknown;
      details?: unknown;
      detail?: unknown;
    };
    if (typeof envelope.error_code === 'string') {
      handleUnauthorized(response.status, envelope.error_code);
      throw new ApiError(
        response.status,
        envelope.error_code,
        typeof envelope.message === 'string' ? envelope.message : response.statusText,
        Array.isArray(envelope.details) ? (envelope.details as ApiErrorDetail[]) : null,
      );
    }
    // /health/ready uses FastAPI's default { detail } shape on 503.
    throw new ApiError(
      response.status,
      `HTTP_${response.status}`,
      envelope.detail !== undefined ? JSON.stringify(envelope.detail) : response.statusText || 'Request failed.',
    );
  }

  if (body === null) {
    throw new ApiError(response.status, 'INVALID_RESPONSE', 'The backend returned a non-JSON response.');
  }
  return body as T;
}

function query(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') search.set(key, String(value));
  }
  const s = search.toString();
  return s ? `?${s}` : '';
}

const id = (value: string) => encodeURIComponent(value);

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

/** GET /health/live */
export function getHealthLive(signal?: AbortSignal): Promise<HealthLiveResponse> {
  return request(`${API_BASE_URL}/health/live`, { signal });
}

/** GET /health/ready — rejects with ApiError(503) when the database is unavailable. */
export function getHealthReady(signal?: AbortSignal): Promise<HealthReadyResponse> {
  return request(`${API_BASE_URL}/health/ready`, { signal });
}

export interface SubmitInspectionInput {
  image: Blob;
  imageName: string;
  /** .dxf or .json (STEP/STP is rejected by the backend with 415 STEP_NOT_SUPPORTED). */
  drawing?: File | null;
  options?: InspectionOptions | null;
  /** Client-generated UUID: lets the client find the inspection if the response is lost. */
  clientRequestId?: string;
  /** The reference-frame capture the image came from: the backend verifies it and uses its calibration. */
  capture?: { sessionId: string; captureId: string } | null;
}

/**
 * POST /api/v1/inspections (multipart).
 * Runs synchronously on the backend and returns the completed result, including the backend's QC verdict
 * (result_status + verdict) and the scale source (scale).
 */
export function submitInspection(
  input: SubmitInspectionInput,
  signal?: AbortSignal,
): Promise<InspectionSubmissionResponse> {
  const form = new FormData();
  form.append('image', input.image, input.imageName);
  if (input.drawing) form.append('drawing', input.drawing, input.drawing.name);
  if (input.options && Object.keys(input.options).length > 0) {
    form.append('options', JSON.stringify(input.options));
  }
  if (input.clientRequestId) form.append('client_request_id', input.clientRequestId);
  if (input.capture) {
    form.append('capture_session_id', input.capture.sessionId);
    form.append('capture_id', input.capture.captureId);
  }
  return request(`${V1}/inspections`, { method: 'POST', body: form, signal });
}

/** Errors after which the request may have reached the backend and the inspection may exist anyway. */
export function isAmbiguousSubmissionError(err: unknown): boolean {
  if (!(err instanceof ApiError)) return false;
  if (err.errorCode === 'NETWORK_ERROR' || err.errorCode === 'DATABASE_OUTCOME_UNCERTAIN') return true;
  // a proxy timeout / gateway error has no backend error_code (HTTP_5xx)
  return err.errorCode.startsWith('HTTP_') && [502, 503, 504].includes(err.status);
}

export type SubmissionOutcome =
  | { kind: 'completed'; response: InspectionSubmissionResponse }
  /** The response was lost but the backend has the inspection (found by client_request_id). */
  | { kind: 'recovered'; inspection: InspectionStatusResponse; cause: ApiError };

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener('abort', () => {
      clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    });
  });

/**
 * submitInspection with lost-response recovery: when the answer is lost (network error, proxy timeout, uncertain
 * database outcome) the inspection is looked up by its client_request_id and, while the backend is still
 * processing it, polled until it completes or fails. Rethrows the original error when nothing was stored.
 */
export async function submitInspectionWithRecovery(
  input: SubmitInspectionInput,
  signal?: AbortSignal,
  opts: { pollMs?: number; maxWaitMs?: number } = {},
): Promise<SubmissionOutcome> {
  const clientRequestId = input.clientRequestId ?? newClientRequestId();
  try {
    return { kind: 'completed', response: await submitInspection({ ...input, clientRequestId }, signal) };
  } catch (err) {
    if (!isAmbiguousSubmissionError(err)) throw err;
    const cause = err as ApiError;
    let found: InspectionHistoryItem | null;
    try {
      found = await findInspectionByClientRequestId(clientRequestId, signal);
    } catch {
      throw cause;
    }
    if (!found) throw cause;
    const pollMs = opts.pollMs ?? 2000;
    const deadline = Date.now() + (opts.maxWaitMs ?? 15 * 60 * 1000);
    let inspection = await getInspection(found.inspection_id, signal);
    while (inspection.status === 'PROCESSING' && Date.now() < deadline) {
      await sleep(pollMs, signal);
      inspection = await getInspection(found.inspection_id, signal);
    }
    return { kind: 'recovered', inspection, cause };
  }
}

export function newClientRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const b = Array.from({ length: 16 }, () => Math.floor(Math.random() * 256));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = b.map((x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/** GET /api/v1/inspections?client_request_id=… (null when the backend has no such inspection). */
export async function findInspectionByClientRequestId(
  clientRequestId: string,
  signal?: AbortSignal,
): Promise<InspectionHistoryItem | null> {
  const page = await listInspections({ client_request_id: clientRequestId, limit: 1 }, signal);
  return page.inspections[0] ?? null;
}

/** GET /api/v1/inspections */
export function listInspections(
  params: {
    limit?: number;
    offset?: number;
    status?: InspectionStatus;
    profile?: InspectionProfile;
    result_status?: ResultStatusFilter;
    client_request_id?: string;
  } = {},
  signal?: AbortSignal,
): Promise<InspectionHistoryResponse> {
  return request(`${V1}/inspections${query(params)}`, { signal });
}

/** GET /api/v1/inspections/{id} */
export function getInspection(inspectionId: string, signal?: AbortSignal): Promise<InspectionStatusResponse> {
  return request(`${V1}/inspections/${id(inspectionId)}`, { signal });
}

/** GET /api/v1/inspections/{id}/report — 409 REPORT_NOT_READY until COMPLETED. */
export function getInspectionReport(inspectionId: string, signal?: AbortSignal): Promise<InspectionReportResponse> {
  return request(`${V1}/inspections/${id(inspectionId)}/report`, { signal });
}

/** GET /api/v1/inspections/{id}/files */
export function listInspectionFiles(inspectionId: string, signal?: AbortSignal): Promise<InspectionFilesResponse> {
  return request(`${V1}/inspections/${id(inspectionId)}/files`, { signal });
}

/** URL of GET /api/v1/inspections/{id}/files/{file_id}/content (usable in <img src> and links). */
export function inspectionFileContentUrl(inspectionId: string, fileId: string): string {
  return `${V1}/inspections/${id(inspectionId)}/files/${id(fileId)}/content`;
}

/** GET /api/v1/inspections/{id}/files/{file_id}/content as a Blob. */
export async function downloadInspectionFile(inspectionId: string, fileId: string, signal?: AbortSignal): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(inspectionFileContentUrl(inspectionId, fileId), withAuth({ signal }));
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err;
    throw new ApiError(0, 'NETWORK_ERROR', `Cannot reach the backend at ${API_BASE_URL}.`);
  }
  if (!response.ok) {
    let code = `HTTP_${response.status}`;
    let message = response.statusText || 'Download failed.';
    try {
      const body = await response.json();
      if (typeof body?.error_code === 'string') code = body.error_code;
      if (typeof body?.message === 'string') message = body.message;
    } catch {
      // non-JSON error body
    }
    handleUnauthorized(response.status, code);
    throw new ApiError(response.status, code, message);
  }
  return response.blob();
}

/** GET /api/v1/inspections/{id}/measurements — 409 MEASUREMENTS_NOT_READY until COMPLETED. */
export function getInspectionMeasurements(
  inspectionId: string,
  params: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<InspectionMeasurementsResponse> {
  return request(`${V1}/inspections/${id(inspectionId)}/measurements${query(params)}`, { signal });
}

// ---------------------------------------------------------------------------
// Live reference-frame capture (api/v1/capture.py)
//
//   POST /api/v1/capture/sessions
//   POST /api/v1/capture/sessions/{id}/frames      (JPEG body)
//   POST /api/v1/capture/sessions/{id}/retake
//   POST /api/v1/capture/sessions/{id}/capture     (manual capture, applied to the next frame)
//   POST /api/v1/capture/sessions/{id}/close
//   GET  /api/v1/capture/sessions/{id}/captures/{cid}/{rectified|original|detection|calibration}
// ---------------------------------------------------------------------------

export type CaptureState =
  | 'search'
  | 'partial'
  | 'detecting'
  | 'adjust'
  | 'steady'
  | 'ready'
  | 'capturing'
  | 'captured';

export interface CaptureGate {
  ok: boolean;
  msg: string | null;
  detail: string;
  pending?: boolean;
}

export interface CaptureResult {
  capture_id: string;
  /** Session the capture belongs to: send it with the inspection (capture_session_id) for scale verification. */
  session_id: string;
  timestamp: string;
  manual: boolean;
  failing_checks_at_capture: string[];
  mm_per_px: number;
  px_per_mm: number;
  rectified_wh: [number, number];
  orientation: 'portrait' | 'landscape';
  tilt_deg: number | null;
  alignment_score: number | null;
  sharpness_score: number | null;
  finalize_ms: number | null;
  /** Camera model used: "calibrated…" (lens calibration) or "assumed (…no lens correction)". */
  lens: string;
  /** Height of the measured face above the A4 sheet that the scale was corrected for (0 = sheet plane). */
  part_height_mm: number;
  scale_plane: string;
  /** mm per px on the A4 sheet itself (equals mm_per_px when part_height_mm is 0). */
  mm_per_px_reference_plane: number;
  rectified_url: string;
  original_url: string;
  detection_url: string;
  calibration_url: string;
}

export interface CaptureSessionResponse {
  session_id: string;
  reference_mm: [number, number];
  part_height_mm: number;
  lens_calibrated: boolean;
  frames_url: string;
}

export interface LensCalibrationStatus {
  calibrated: boolean;
  /** 'api' (made from chessboard photos via the API) or 'PQC_CAMERA_INTRINSICS' (server file). */
  source: string | null;
  image_size?: [number, number];
  rms_px?: number | null;
  photos?: number | null;
  board?: string | null;
  created_at?: string | null;
}

export interface LensCalibrationResult extends LensCalibrationStatus {
  per_photo: Array<{ index: number; ok: boolean; reason: string | null }>;
  warning: string | null;
}

export interface CaptureFrameResponse {
  session_id: string;
  frame_index: number;
  state: CaptureState;
  message: string;
  hint: string;
  error: string | null;
  /** Progress of the hold-steady window, 0..1. */
  hold: number;
  /** Corners of the detected reference frame in frame pixels (TL, TR, BR, BL), or null. */
  quad: Array<[number, number]> | null;
  frame_wh: [number, number] | null;
  gates: Record<string, CaptureGate>;
  groups: Record<string, { status: 'idle' | 'ok' | 'pending' | 'fail'; detail: string }>;
  metrics: Record<string, unknown>;
  /** Set on the frame that was captured. */
  captured: CaptureResult | null;
  last_capture: CaptureResult | null;
  processing_ms: number;
}

const captureSession = (sessionId: string) => `${V1}/capture/sessions/${id(sessionId)}`;

/** POST /api/v1/capture/sessions — part_height_mm: height of the measured face above the A4 sheet. */
export function openCaptureSession(
  options: { part_height_mm?: number } = {},
  signal?: AbortSignal,
): Promise<CaptureSessionResponse> {
  const body = options.part_height_mm ? JSON.stringify({ part_height_mm: options.part_height_mm }) : undefined;
  return request(`${V1}/capture/sessions`, {
    method: 'POST',
    body,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    signal,
  });
}

/** POST /api/v1/capture/sessions/{id}/frames: one camera frame; captures when every check passes. */
export function postCaptureFrame(sessionId: string, frame: Blob, signal?: AbortSignal): Promise<CaptureFrameResponse> {
  return request(`${captureSession(sessionId)}/frames`, {
    method: 'POST',
    body: frame,
    headers: { 'Content-Type': frame.type || 'image/jpeg' },
    signal,
  });
}

/** POST /api/v1/capture/sessions/{id}/retake */
export function retakeCapture(sessionId: string, signal?: AbortSignal): Promise<{ ok: true }> {
  return request(`${captureSession(sessionId)}/retake`, { method: 'POST', signal });
}

/** POST /api/v1/capture/sessions/{id}/capture: manual capture (needs all four frame corners visible). */
export function requestManualCapture(sessionId: string, signal?: AbortSignal): Promise<{ ok: true }> {
  return request(`${captureSession(sessionId)}/capture`, { method: 'POST', signal });
}

/** POST /api/v1/capture/sessions/{id}/close */
export function closeCaptureSession(sessionId: string, signal?: AbortSignal): Promise<{ ok: true }> {
  return request(`${captureSession(sessionId)}/close`, { method: 'POST', signal, keepalive: true });
}

/** GET /api/v1/capture/lens-calibration */
export function getLensCalibration(signal?: AbortSignal): Promise<LensCalibrationStatus> {
  return request(`${V1}/capture/lens-calibration`, { signal });
}

/**
 * POST /api/v1/capture/lens-calibration (multipart): chessboard photos from the capture camera stream.
 * board = inner corners COLSxROWS (a 10x7-square board is 9x6).
 */
export function createLensCalibration(
  input: { photos: Blob[]; board: string; squareMm: number },
  signal?: AbortSignal,
): Promise<LensCalibrationResult> {
  const form = new FormData();
  input.photos.forEach((photo, i) => form.append('photos', photo, `chessboard_${i + 1}.jpg`));
  form.append('board', input.board);
  form.append('square_mm', String(input.squareMm));
  return request(`${V1}/capture/lens-calibration`, { method: 'POST', body: form, signal });
}

/** POST /api/v1/capture/lens-calibration/reset */
export function resetLensCalibration(signal?: AbortSignal): Promise<LensCalibrationStatus> {
  return request(`${V1}/capture/lens-calibration/reset`, { method: 'POST', signal });
}

/** Absolute URL for a capture file path returned by the backend (e.g. CaptureResult.rectified_url). */
export function captureFileUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

/** GET a capture file (e.g. the rectified PNG) as a Blob. */
export async function downloadCaptureFile(path: string, signal?: AbortSignal): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(captureFileUrl(path), withAuth({ signal }));
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err;
    throw new ApiError(0, 'NETWORK_ERROR', `Cannot reach the backend at ${API_BASE_URL}.`);
  }
  if (!response.ok) {
    let code = `HTTP_${response.status}`;
    let message = response.statusText || 'Download failed.';
    try {
      const body = await response.json();
      if (typeof body?.error_code === 'string') code = body.error_code;
      if (typeof body?.message === 'string') message = body.message;
    } catch {
      // non-JSON error body
    }
    handleUnauthorized(response.status, code);
    throw new ApiError(response.status, code, message);
  }
  return response.blob();
}


// --- parts library -------------------------------------------------------------------------------------------

/** Predefined drawings a photo is matched against when it is submitted without a drawing. */
export function listLibraryParts(signal?: AbortSignal): Promise<LibraryListResponse> {
  return request(`${V1}/library/parts`, { signal });
}

/**
 * Add a new part from its STEP model: the backend converts every face with holes/openings to a drawing and
 * adds it to the parts library, skipping faces that are already there. Photos of the part are then matched
 * automatically.
 */
export function addLibraryPart(step: File, name: string, signal?: AbortSignal): Promise<AddPartResponse> {
  const form = new FormData();
  form.append('step', step, step.name);
  form.append('name', name);
  return request(`${V1}/library/parts`, { method: 'POST', body: form, signal });
}

// ---------------------------------------------------------------------------
// Authentication (POST/GET /api/v1/auth/*)
// ---------------------------------------------------------------------------

export interface AuthConfig {
  auth_required: boolean;
  registration_open: boolean;
  has_users: boolean;
}

interface SessionResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: StoredSession['user'];
}

function storeSession(r: SessionResponse): StoredSession {
  const session = { token: r.access_token, expiresAt: r.expires_at, user: r.user };
  setSession(session);
  return session;
}

/** GET /api/v1/auth/config: whether login is required and whether an account can be created now. */
export function getAuthConfig(signal?: AbortSignal): Promise<AuthConfig> {
  return request(`${V1}/auth/config`, { signal });
}

/** POST /api/v1/auth/login; stores the session in this tab. */
export async function login(email: string, password: string, signal?: AbortSignal): Promise<StoredSession> {
  return storeSession(await request<SessionResponse>(`${V1}/auth/login`, {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password }),
  }));
}

/** POST /api/v1/auth/register (first account always; others only when the backend allows registration). */
export async function register(email: string, password: string, displayName?: string, signal?: AbortSignal): Promise<StoredSession> {
  return storeSession(await request<SessionResponse>(`${V1}/auth/register`, {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password, display_name: displayName || null }),
  }));
}

/** POST /api/v1/auth/logout (revokes the session on the backend), then forgets it locally. */
export async function logout(): Promise<void> {
  try {
    if (getToken()) await fetch(`${V1}/auth/logout`, withAuth({ method: 'POST' }));
  } catch {
    // offline: the local session is still cleared; the backend session expires on its own
  } finally {
    clearSession();
  }
}
