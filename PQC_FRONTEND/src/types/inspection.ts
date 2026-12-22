export type LanguageCode = 'en' | 'kn' | 'hi';

export type CoreFeatureStatus =
  | 'OK'
  | 'DETECTED'
  | 'DEVIATES'
  | 'MISSING'
  | 'NOT MEASURED';

export type FeatureStatus = CoreFeatureStatus | 'UNKNOWN' | (string & {});

export type CameraPermissionState =
  | 'idle'
  | 'requesting'
  | 'active'
  | 'denied'
  | 'unavailable'
  | 'busy'
  | 'insecure_context'
  | 'error';

export interface PartImageFile {
  id: string;
  fileName: string;
  fileSizeBytes: number;
  mimeType: 'image/jpeg' | 'image/png';
  /** demo_sample: the synthetic flange drawn by the DEMO button, never a camera image. */
  source: 'camera' | 'upload' | 'demo_sample';
  previewUrl: string;
  capturedAt: string;
  width?: number;
  height?: number;
  rawFile?: File;
  /** Scale from the A4 reference-frame capture (backend capture session), sent as options.mm_per_px. */
  mmPerPx?: number;
  /** Backend capture id when the image is a rectified reference-frame capture. */
  captureId?: string;
  /** Capture session of captureId: sent with the inspection so the backend can verify the capture's scale. */
  captureSessionId?: string;
}

export interface OperatorPreferences {
  operatorName: string;
  stationLabel: string;
  units: 'mm';
  reducedMotionOverride: boolean;
}
