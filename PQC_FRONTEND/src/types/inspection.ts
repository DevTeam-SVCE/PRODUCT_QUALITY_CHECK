export type LanguageCode = 'en' | 'kn' | 'hi';

export type CoreFeatureStatus =
  | 'OK'
  | 'DETECTED'
  | 'DEVIATES'
  | 'MISSING'
  | 'NOT MEASURED';

export type FeatureStatus = CoreFeatureStatus | 'UNKNOWN' | (string & {});

export type OverallVerdict = 'PERFECT' | 'NOT CONFIRMED' | 'MISMATCH';

export type StepUploadStatus =
  | 'idle'
  | 'selected'
  | 'validating'
  | 'uploading'
  | 'success'
  | 'error'
  | 'cancelled';

export type CameraPermissionState =
  | 'idle'
  | 'requesting'
  | 'active'
  | 'denied'
  | 'unavailable'
  | 'busy'
  | 'insecure_context'
  | 'error';

export type InspectionProcessingState =
  | 'idle'
  | 'ready'
  | 'processing'
  | 'awaiting_backend'
  | 'completed'
  | 'partial'
  | 'error';

export interface StepReferenceFile {
  id: string;
  fileName: string;
  fileSizeBytes: number;
  extension: '.step' | '.stp';
  uploadedAt: string;
  uploadMode: 'mock' | 'backend';
  partLabel?: string;
}

export interface PartImageFile {
  id: string;
  fileName: string;
  fileSizeBytes: number;
  mimeType: 'image/jpeg' | 'image/png';
  source: 'camera' | 'upload';
  previewUrl: string;
  capturedAt: string;
  width?: number;
  height?: number;
  rawFile?: File;
}

export interface InspectionFeatureCoordinate {
  x: number; // Normalized 0..100 or pixel coordinate depending on imageDimensions
  y: number;
  radius?: number;
  unit?: 'percent' | 'px';
}

export interface InspectionFeatureResult {
  id: string;
  markerId?: string;
  name: string;
  featureType: string;
  status: FeatureStatus;
  nominalMm?: number | null;
  measuredMm?: number | null;
  deviationMm?: number | null;
  dimensionalToleranceMm?: number | null;
  detectionToleranceMm?: number | null;
  measurementUncertaintyMm?: number | null;
  guardBandCantVerify?: boolean;
  position?: InspectionFeatureCoordinate;
  measurementMethod?: string;
  notes?: string;
}

export interface ToleranceConfig {
  default_mm?: number;
  detect_position_mm?: number;
  detect_size_mm?: number;
}

export interface InspectionAnnotatedImage {
  label: string;
  imageUrl: string;
  kind: 'annotated' | 'original' | 'alignment_overlay';
  width?: number;
  height?: number;
}

export interface InspectionReport {
  reportId: string;
  generatedAt: string;
  exportFormats: Array<'csv' | 'json'>;
  inspectorNote?: string;
}

export interface InspectionResult {
  inspectionId: string;
  jobId: string;
  partName: string;
  stepReference: StepReferenceFile;
  partImage?: PartImageFile;
  verdict?: OverallVerdict;
  isDemoData: boolean;
  inspectedAt: string;
  processingDurationMs?: number;
  features: InspectionFeatureResult[];
  annotatedImages: InspectionAnnotatedImage[];
  report?: InspectionReport;
  tolerance?: ToleranceConfig;
  guardBandNote?: string;
  softWallNote?: string;
  warnings?: string[];
}

export interface InspectionJob {
  jobId: string;
  state: InspectionProcessingState;
  stepReference: StepReferenceFile;
  partImage: PartImageFile;
  createdAt: string;
  progressPercent?: number;
  message?: string;
  result?: InspectionResult;
  errorMessage?: string;
}

export interface InspectionHistoryRecord {
  inspectionId: string;
  partName: string;
  stepFileName: string;
  inspectedAt: string;
  verdict?: OverallVerdict;
  featureCount: number;
  isDemoData: boolean;
  result: InspectionResult;
}

export interface ApiResult<T> {
  ok: boolean;
  data?: T;
  errorCode?:
    | 'INVALID_FORMAT'
    | 'FILE_TOO_LARGE'
    | 'UPLOAD_CANCELLED'
    | 'UPLOAD_FAILED'
    | 'BACKEND_PENDING'
    | 'NOT_FOUND'
    | 'UNKNOWN_ERROR';
  errorMessage?: string;
  isMockResponse?: boolean;
}

export interface OperatorPreferences {
  operatorName: string;
  stationLabel: string;
  units: 'mm';
  reducedMotionOverride: boolean;
}
