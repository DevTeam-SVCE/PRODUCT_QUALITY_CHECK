import type { CameraPermissionState } from '../types/inspection';
import { FLANGE_GEOMETRY_SPEC, holePolarToXY } from '../components/3d/flangeGeometrySpec';

export type CameraFacingMode = 'environment' | 'user';
export type BrowserPermissionState = 'granted' | 'prompt' | 'denied' | 'unknown';

export interface VideoInputOption {
  deviceId: string;
  label: string;
}

export function isCameraApiAvailable(): boolean {
  return (
    typeof navigator !== 'undefined' &&
    Boolean(navigator.mediaDevices) &&
    typeof navigator.mediaDevices.getUserMedia === 'function'
  );
}

export function buildCameraConstraints(
  facingMode: CameraFacingMode,
  deviceId?: string | null,
  size: { width: number; height: number } = { width: 1280, height: 720 },
): MediaStreamConstraints {
  if (deviceId) {
    return {
      video: {
        deviceId: { exact: deviceId },
        width: { ideal: size.width },
        height: { ideal: size.height },
      },
      audio: false,
    };
  }

  return {
    video: {
      facingMode: { ideal: facingMode },
      width: { ideal: size.width },
      height: { ideal: size.height },
    },
    audio: false,
  };
}

/** Resolution the capture page asks for: the A4 reference frame needs >= 2 px/mm (same as the camera app). */
export const CAPTURE_RESOLUTION = { width: 1920, height: 1080 } as const;

/**
 * Open the rear camera at CAPTURE_RESOLUTION; when the driver rejects those constraints (desktop webcams), retry
 * once with { video: true }. Throws the final getUserMedia error (classify it with classifyCameraError).
 */
export async function openCameraStream(
  getUserMedia: (c: MediaStreamConstraints) => Promise<MediaStream> = (c) => navigator.mediaDevices.getUserMedia(c),
): Promise<MediaStream> {
  try {
    return await getUserMedia(buildCameraConstraints('environment', null, CAPTURE_RESOLUTION));
  } catch (err) {
    if (!shouldRetryWithBasicConstraints(err)) throw err;
    return getUserMedia({ video: true, audio: false });
  }
}

export function extractErrorName(err: unknown): string {
  if (err && typeof err === 'object' && 'name' in err) {
    const name = (err as { name?: unknown }).name;
    if (typeof name === 'string') return name;
  }
  return '';
}

export function shouldRetryWithBasicConstraints(err: unknown): boolean {
  const errName = extractErrorName(err);
  return (
    errName === 'OverconstrainedError' ||
    errName === 'ConstraintNotSatisfiedError' ||
    errName === 'TypeError'
  );
}

export function classifyCameraError(
  err: unknown,
  options: { isSecureContext: boolean; hasMediaDevices: boolean },
): CameraPermissionState {
  if (!options.isSecureContext) {
    return 'insecure_context';
  }
  if (!options.hasMediaDevices) {
    return 'unavailable';
  }

  const errName = extractErrorName(err);
  if (
    errName === 'NotAllowedError' ||
    errName === 'PermissionDeniedError' ||
    errName === 'PermissionDismissedError'
  ) {
    return 'denied';
  }
  if (errName === 'SecurityError') {
    return 'insecure_context';
  }
  if (
    errName === 'NotReadableError' ||
    errName === 'TrackStartError' ||
    errName === 'AbortError'
  ) {
    return 'busy';
  }
  if (
    errName === 'NotFoundError' ||
    errName === 'DevicesNotFoundError' ||
    errName === 'OverconstrainedError' ||
    errName === 'ConstraintNotSatisfiedError'
  ) {
    return 'unavailable';
  }
  return 'error';
}

export async function queryCameraPermission(): Promise<{
  state: BrowserPermissionState;
  statusObj: PermissionStatus | null;
}> {
  if (
    typeof navigator === 'undefined' ||
    !navigator.permissions ||
    typeof navigator.permissions.query !== 'function'
  ) {
    return { state: 'unknown', statusObj: null };
  }

  try {
    const status = await navigator.permissions.query({
      name: 'camera' as PermissionName,
    });
    const state: BrowserPermissionState =
      status.state === 'granted' ||
      status.state === 'prompt' ||
      status.state === 'denied'
        ? status.state
        : 'unknown';
    return { state, statusObj: status };
  } catch {
    return { state: 'unknown', statusObj: null };
  }
}

export async function listVideoInputDevices(): Promise<VideoInputOption[]> {
  if (
    typeof navigator === 'undefined' ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.enumerateDevices !== 'function'
  ) {
    return [];
  }

  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices
      .filter((d) => d.kind === 'videoinput')
      .map((d, idx) => ({
        deviceId: d.deviceId,
        label: d.label || `Camera ${idx + 1}`,
      }));
  } catch {
    return [];
  }
}

export function renderSampleFlangePhotoBlob(): Promise<{
  blob: Blob;
  width: number;
  height: number;
} | null> {
  return new Promise((resolve) => {
    const size = 900;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      resolve(null);
      return;
    }

    ctx.fillStyle = '#1C2833';
    ctx.fillRect(0, 0, size, size);

    const cx = size / 2;
    const cy = size / 2;
    const scale = 175;
    const {
      outerRadius,
      rimInnerRadius,
      channelInnerRadius,
      centralBoreRadius,
      notchStartDeg,
      notchEndDeg,
      peripheralHoles,
      internalPocketHoles,
    } = FLANGE_GEOMETRY_SPEC;

    const grad = ctx.createRadialGradient(
      cx - 40,
      cy - 40,
      40,
      cx,
      cy,
      outerRadius * scale,
    );
    grad.addColorStop(0, '#D4DCE3');
    grad.addColorStop(0.55, '#B4BFC9');
    grad.addColorStop(1, '#8D9BA8');
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(cx, cy, outerRadius * scale, 0, Math.PI * 2);
    ctx.fill();

    ctx.save();
    ctx.fillStyle = '#1C2833';
    ctx.beginPath();
    const startRad = ((notchStartDeg - 90) * Math.PI) / 180;
    const endRad = ((notchEndDeg - 90) * Math.PI) / 180;
    ctx.arc(cx, cy, outerRadius * scale + 3, startRad, endRad, false);
    ctx.arc(cx, cy, rimInnerRadius * scale, endRad, startRad, true);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    ctx.fillStyle = '#738290';
    ctx.beginPath();
    ctx.arc(cx, cy, rimInnerRadius * scale, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#C8D2DC';
    ctx.beginPath();
    ctx.arc(cx, cy, channelInnerRadius * scale, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#1C2833';
    ctx.beginPath();
    ctx.arc(cx, cy, centralBoreRadius * scale, 0, Math.PI * 2);
    ctx.fill();

    for (const h of [...peripheralHoles, ...internalPocketHoles]) {
      const pt = holePolarToXY(h.angleDeg, outerRadius * h.radiusRatio);
      ctx.fillStyle = '#1C2833';
      ctx.beginPath();
      ctx.arc(
        cx + pt.x * scale,
        cy - pt.y * scale,
        h.holeRadius * scale,
        0,
        Math.PI * 2,
      );
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.28)';
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    canvas.toBlob(
      (blob) => {
        if (!blob) {
          resolve(null);
          return;
        }
        resolve({ blob, width: size, height: size });
      },
      'image/jpeg',
      0.92,
    );
  });
}
