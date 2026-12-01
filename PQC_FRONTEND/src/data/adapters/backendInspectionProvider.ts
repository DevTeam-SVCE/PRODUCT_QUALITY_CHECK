import type {
  ApiResult,
  InspectionAnnotatedImage,
  InspectionFeatureResult,
  InspectionHistoryRecord,
  InspectionJob,
  InspectionResult,
  PartImageFile,
  StepReferenceFile,
} from '../../types/inspection';
import {
  createDemoHistoryRecords,
  createDemoInspectionResult,
} from '../../mocks/demoInspectionData';
import { validateStepFile } from '../../utils/inspectionValidation';
import type { InspectionDataProvider } from '../providers/inspectionProvider';

const API_BASE_URL = (
  import.meta.env.VITE_INSPECTION_API_BASE_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '');

const ACTIVE_STEP_STORAGE_KEY = 'pqc_active_step_reference_v1';

let cachedStepFile: File | null = null;

function mapBackendStatusToVerdict(
  resultStatus?: string | null,
  hasDetectedFeatures = false,
): InspectionResult['verdict'] {
  if (!resultStatus) return hasDetectedFeatures ? 'PERFECT' : 'NOT CONFIRMED';
  const upper = resultStatus.toUpperCase();
  if (upper === 'PASS' || upper === 'OK' || upper === 'PERFECT') return 'PERFECT';
  if (upper === 'FAIL' || upper === 'MISMATCH' || upper === 'REJECT')
    return 'MISMATCH';
  return 'NOT CONFIRMED';
}

function mapMeasurementToFeature(
  m: Record<string, any>,
  idx: number,
): InspectionFeatureResult {
  const nominal = m.nominal ?? {};
  const measured = m.measured ?? {};
  const nominalMm = typeof nominal.d === 'number' ? nominal.d : null;
  const measuredMm = typeof measured.size === 'number' ? measured.size : null;
  const deviationMm =
    typeof m.diameter_dev_mm === 'number'
      ? m.diameter_dev_mm
      : typeof m.position_dev_mm === 'number'
        ? m.position_dev_mm
        : nominalMm !== null && measuredMm !== null
          ? Number((measuredMm - nominalMm).toFixed(3))
          : null;

  return {
    id: String(m.feature_id ?? m.id ?? `FEAT-${idx + 1}`),
    markerId: String(m.feature_id ?? m.id ?? `${idx + 1}`),
    name: String(m.feature_id ?? m.id ?? `Feature ${idx + 1}`),
    featureType: String(m.kind ?? m.shape ?? 'hole'),
    status: String(m.status ?? 'UNKNOWN'),
    nominalMm,
    measuredMm,
    deviationMm,
    notes: m.note ?? undefined,
  };
}

function extractFeaturesFromReport(
  report?: Record<string, any> | null,
): InspectionFeatureResult[] {
  if (!report || typeof report !== 'object') return [];
  const extracted: InspectionFeatureResult[] = [];

  if (report.outer_rim_fit && typeof report.outer_rim_fit.d === 'number') {
    extracted.push({
      id: 'OUTER-RIM',
      markerId: 'RIM',
      name: 'Outer Rim Diameter (px)',
      featureType: 'outer_diameter',
      status: 'OK',
      nominalMm: null,
      measuredMm: Number(report.outer_rim_fit.d.toFixed(2)),
      deviationMm: null,
    });
  }

  if (report.bore && typeof report.bore.d === 'number') {
    extracted.push({
      id: 'CENTER-BORE',
      markerId: 'BORE',
      name: 'Center Bore Diameter (px)',
      featureType: 'bore',
      status: 'OK',
      nominalMm: null,
      measuredMm: Number(report.bore.d.toFixed(2)),
      deviationMm: null,
    });
  }

  const holes: Array<Record<string, any>> = Array.isArray(report.holes)
    ? report.holes
    : Array.isArray(report.holes_generic)
      ? report.holes_generic
      : [];

  holes.forEach((h, idx) => {
    const num = h.n ?? idx + 1;
    const dia = typeof h.d === 'number' ? Number(h.d.toFixed(2)) : null;
    extracted.push({
      id: `HOLE-${num}`,
      markerId: `H${num}`,
      name: `Hole #${num} (${h.type || h.shape || 'round'})`,
      featureType: String(h.type || 'hole'),
      status: h.quality_ok === false ? 'DEVIATES' : 'DETECTED',
      nominalMm: null,
      measuredMm: dia,
      deviationMm: null,
      notes:
        typeof h.R === 'number'
          ? `Bolt circle R=${h.R.toFixed(1)}px, angle=${Number(h.ang ?? 0).toFixed(1)}°`
          : undefined,
    });
  });

  return extracted;
}

function buildAnnotatedImagesFromFiles(
  files: Array<Record<string, any>>,
): InspectionAnnotatedImage[] {
  const annotatedImages: InspectionAnnotatedImage[] = [];

  const annotatedMeta = files.find((f) => f.kind === 'ANNOTATED_IMAGE');
  if (annotatedMeta?.content_url) {
    annotatedImages.push({
      label: 'Annotated Inspection Overlay',
      imageUrl: `${API_BASE_URL}${annotatedMeta.content_url}`,
      kind: 'annotated',
    });
  }

  const sourceMeta = files.find((f) => f.kind === 'SOURCE_IMAGE');
  if (sourceMeta?.content_url) {
    annotatedImages.push({
      label: 'Captured Part Image',
      imageUrl: `${API_BASE_URL}${sourceMeta.content_url}`,
      kind: 'original',
    });
  }

  return annotatedImages;
}

function parseInspectionPayload(
  payload: Record<string, any>,
  stepRef: StepReferenceFile,
  partImage?: PartImageFile,
): InspectionResult {
  const files: Array<Record<string, any>> = Array.isArray(payload.files)
    ? payload.files
    : [];
  const annotatedImages = buildAnnotatedImagesFromFiles(files);

  const rawMeasurements: Array<Record<string, any>> = Array.isArray(
    payload.measurements,
  )
    ? payload.measurements
    : [];

  const features =
    rawMeasurements.length > 0
      ? rawMeasurements.map(mapMeasurementToFeature)
      : extractFeaturesFromReport(payload.report);

  return {
    inspectionId: String(payload.inspection_id),
    jobId: String(payload.inspection_id),
    partName: stepRef.partLabel || stepRef.fileName,
    stepReference: stepRef,
    partImage,
    verdict: mapBackendStatusToVerdict(payload.result_status, features.length > 0),
    isDemoData: false,
    inspectedAt: payload.completed_at || payload.created_at || new Date().toISOString(),
    features,
    annotatedImages,
  };
}

export class BackendInspectionProvider implements InspectionDataProvider {
  getStoredStepReference(): StepReferenceFile | null {
    try {
      const raw = window.localStorage.getItem(ACTIVE_STEP_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw) as StepReferenceFile | null;
      if (parsed && typeof parsed.fileName === 'string' && parsed.fileName.length > 0) {
        return parsed;
      }
      return null;
    } catch {
      return null;
    }
  }

  saveStoredStepReference(stepRef: StepReferenceFile): void {
    try {
      window.localStorage.setItem(ACTIVE_STEP_STORAGE_KEY, JSON.stringify(stepRef));
    } catch {
      // Ignore storage quota errors
    }
  }

  clearStoredStepReference(): void {
    cachedStepFile = null;
    try {
      window.localStorage.removeItem(ACTIVE_STEP_STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
  }

  async uploadStepModel(
    file: File,
    signal?: AbortSignal,
  ): Promise<ApiResult<StepReferenceFile>> {
    const check = validateStepFile(file);
    if (!check.valid) {
      return {
        ok: false,
        errorCode:
          check.reasonCode === 'FILE_TOO_LARGE'
            ? 'FILE_TOO_LARGE'
            : 'INVALID_FORMAT',
        errorMessage: check.reasonCode,
      };
    }

    if (signal?.aborted) {
      return {
        ok: false,
        errorCode: 'UPLOAD_CANCELLED',
        errorMessage: 'Upload cancelled by user',
      };
    }

    cachedStepFile = file;
    const ext = check.extension === '.stp' ? '.stp' : '.step';
    const stepData: StepReferenceFile = {
      id: `step-${Date.now()}`,
      fileName: file.name,
      fileSizeBytes: file.size,
      extension: ext,
      uploadedAt: new Date().toISOString(),
      uploadMode: 'backend',
      partLabel: file.name.replace(/\.(step|stp)$/i, ''),
    };
    this.saveStoredStepReference(stepData);
    return { ok: true, data: stepData };
  }

  async submitInspectionJob(
    stepRef: StepReferenceFile,
    partImage: PartImageFile,
  ): Promise<ApiResult<InspectionJob>> {
    try {
      let imageBlob: Blob;
      if (partImage.rawFile) {
        imageBlob = partImage.rawFile;
      } else {
        const fetched = await fetch(partImage.previewUrl);
        imageBlob = await fetched.blob();
      }

      const formData = new FormData();
      formData.append('image', imageBlob, partImage.fileName);

      if (cachedStepFile && cachedStepFile.size > 200) {
        formData.append('drawing', cachedStepFile, cachedStepFile.name);
        formData.append('options', JSON.stringify({ profile: 'drawing' }));
      } else {
        formData.append('options', JSON.stringify({ profile: 'auto' }));
      }

      const response = await fetch(`${API_BASE_URL}/api/v1/inspections`, {
        method: 'POST',
        body: formData,
      });

      const payload = await response.json();
      if (!response.ok) {
        return {
          ok: false,
          errorCode: 'UPLOAD_FAILED',
          errorMessage:
            payload?.message || `Backend returned HTTP ${response.status}`,
        };
      }

      const result = parseInspectionPayload(payload, stepRef, partImage);

      return {
        ok: true,
        data: {
          jobId: String(payload.inspection_id),
          state: 'completed',
          stepReference: stepRef,
          partImage,
          createdAt: payload.created_at || new Date().toISOString(),
          progressPercent: 100,
          message: 'Inspection completed by PartVision backend.',
          result,
        },
      };
    } catch (err: unknown) {
      return {
        ok: false,
        errorCode: 'UNKNOWN_ERROR',
        errorMessage:
          err instanceof Error
            ? err.message
            : 'Could not reach PartVision backend at ' + API_BASE_URL,
      };
    }
  }

  async getDemoInspectionResult(
    stepRef: StepReferenceFile,
    partImage?: PartImageFile,
  ): Promise<ApiResult<InspectionResult>> {
    return {
      ok: true,
      isMockResponse: true,
      data: createDemoInspectionResult(stepRef, partImage),
    };
  }

  async listHistoryRecords(): Promise<ApiResult<InspectionHistoryRecord[]>> {
    try {
      const response = await fetch(`${API_BASE_URL}/api/v1/inspections?limit=25`);
      if (!response.ok) {
        return { ok: true, data: [] };
      }
      const data = await response.json();
      const items: Array<Record<string, any>> = Array.isArray(data.inspections)
        ? data.inspections
        : [];

      const completedItems = items.filter(
        (item) => String(item.status || '').toUpperCase() === 'COMPLETED',
      );

      const records: InspectionHistoryRecord[] = await Promise.all(
        completedItems.map(async (item) => {
          const id = String(item.inspection_id);
          let files: Array<Record<string, any>> = [];
          let reportObj: Record<string, any> | null = null;

          try {
            const [filesRes, reportRes] = await Promise.all([
              fetch(`${API_BASE_URL}/api/v1/inspections/${id}/files`),
              fetch(`${API_BASE_URL}/api/v1/inspections/${id}/report`),
            ]);

            if (filesRes.ok) {
              const filesJson = await filesRes.json();
              if (Array.isArray(filesJson?.files)) {
                files = filesJson.files;
              }
            }

            if (reportRes.ok) {
              let reportJson = await reportRes.json();
              if (typeof reportJson === 'string') {
                reportJson = JSON.parse(reportJson);
              }
              reportObj = reportJson?.report ?? reportJson ?? null;
            }
          } catch {
            // Keep empty fallback if sub-endpoints fail
          }

          const annotatedImages = buildAnnotatedImagesFromFiles(files);
          const features = extractFeaturesFromReport(reportObj);
          const sourceImage = files.find((f) => f.kind === 'SOURCE_IMAGE');
          const partLabel =
            sourceImage?.original_filename ||
            reportObj?.source_files?.image ||
            `Inspection ${id.slice(0, 8)}`;

          const stepRef: StepReferenceFile = {
            id: `step-${id}`,
            fileName: `${item.profile || 'auto'}_inspection.step`,
            fileSizeBytes: 0,
            extension: '.step',
            uploadedAt: item.created_at,
            uploadMode: 'backend',
            partLabel,
          };

          const verdict = mapBackendStatusToVerdict(
            item.result_status,
            features.length > 0,
          );
          const inspectedAt = item.completed_at || item.created_at;

          return {
            inspectionId: id,
            partName: partLabel,
            stepFileName: stepRef.fileName,
            inspectedAt,
            verdict,
            featureCount: features.length,
            isDemoData: false,
            result: {
              inspectionId: id,
              jobId: id,
              partName: partLabel,
              stepReference: stepRef,
              verdict,
              isDemoData: false,
              inspectedAt,
              features,
              annotatedImages,
            },
          };
        }),
      );

      return { ok: true, data: records };
    } catch {
      return { ok: true, data: [] };
    }
  }

  async loadDemoHistoryRecords(): Promise<ApiResult<InspectionHistoryRecord[]>> {
    return {
      ok: true,
      isMockResponse: true,
      data: createDemoHistoryRecords(),
    };
  }

  async clearHistoryRecords(): Promise<ApiResult<void>> {
    return { ok: true };
  }
}
