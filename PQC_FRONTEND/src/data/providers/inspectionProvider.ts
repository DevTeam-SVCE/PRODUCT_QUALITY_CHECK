import { BackendInspectionProvider } from '../adapters/backendInspectionProvider';
import type {
  ApiResult,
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

/**
 * Replaceable Data Provider Boundary.
 *
 * All UI components consume this interface rather than calling fetch() or
 * hardcoding endpoint URLs inside components. When connecting the Python
 * inspection backend, implement `BackendInspectionProvider` matching this
 * interface and swap the exported instance.
 */
export interface InspectionDataProvider {
  getStoredStepReference(): StepReferenceFile | null;
  saveStoredStepReference(stepRef: StepReferenceFile): void;
  clearStoredStepReference(): void;
  uploadStepModel(
    file: File,
    signal?: AbortSignal,
  ): Promise<ApiResult<StepReferenceFile>>;
  submitInspectionJob(
    stepRef: StepReferenceFile,
    partImage: PartImageFile,
  ): Promise<ApiResult<InspectionJob>>;
  getDemoInspectionResult(
    stepRef: StepReferenceFile,
    partImage?: PartImageFile,
  ): Promise<ApiResult<InspectionResult>>;
  listHistoryRecords(): Promise<ApiResult<InspectionHistoryRecord[]>>;
  loadDemoHistoryRecords(): Promise<ApiResult<InspectionHistoryRecord[]>>;
  clearHistoryRecords(): Promise<ApiResult<void>>;
}

const HISTORY_STORAGE_KEY = 'pqc_history_records_v1';
const ACTIVE_STEP_STORAGE_KEY = 'pqc_active_step_reference_v1';

class MockInspectionProvider implements InspectionDataProvider {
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
        isMockResponse: true,
      };
    }

    await new Promise<void>((resolve, reject) => {
      const timer = window.setTimeout(resolve, 750);
      if (signal) {
        if (signal.aborted) {
          window.clearTimeout(timer);
          reject(new DOMException('Upload cancelled', 'AbortError'));
          return;
        }
        signal.addEventListener(
          'abort',
          () => {
            window.clearTimeout(timer);
            reject(new DOMException('Upload cancelled', 'AbortError'));
          },
          { once: true },
        );
      }
    }).catch((err: unknown) => {
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw err;
      }
    });

    if (signal?.aborted) {
      return {
        ok: false,
        errorCode: 'UPLOAD_CANCELLED',
        errorMessage: 'Upload cancelled by user',
        isMockResponse: true,
      };
    }

    const ext = check.extension === '.stp' ? '.stp' : '.step';
    const stepData: StepReferenceFile = {
      id: `step-${Date.now()}`,
      fileName: file.name,
      fileSizeBytes: file.size,
      extension: ext,
      uploadedAt: new Date().toISOString(),
      uploadMode: 'mock',
      partLabel: file.name.replace(/\.(step|stp)$/i, ''),
    };
    this.saveStoredStepReference(stepData);
    return {
      ok: true,
      isMockResponse: true,
      data: stepData,
    };
  }

  async submitInspectionJob(
    stepRef: StepReferenceFile,
    partImage: PartImageFile,
  ): Promise<ApiResult<InspectionJob>> {
    await new Promise((r) => window.setTimeout(r, 600));
    return {
      ok: true,
      isMockResponse: true,
      data: {
        jobId: `JOB-PENDING-${Date.now()}`,
        state: 'awaiting_backend',
        stepReference: stepRef,
        partImage,
        createdAt: new Date().toISOString(),
        message:
          'Frontend handoff ready. Connect Python inspection backend to run real measurement extraction.',
      },
    };
  }

  async getDemoInspectionResult(
    stepRef: StepReferenceFile,
    partImage?: PartImageFile,
  ): Promise<ApiResult<InspectionResult>> {
    await new Promise((r) => window.setTimeout(r, 350));
    const demoResult = createDemoInspectionResult(stepRef, partImage);
    const existing = this.readStoredHistory();
    const record: InspectionHistoryRecord = {
      inspectionId: demoResult.inspectionId,
      partName: demoResult.partName,
      stepFileName: demoResult.stepReference.fileName,
      inspectedAt: demoResult.inspectedAt,
      verdict: demoResult.verdict,
      featureCount: demoResult.features.length,
      isDemoData: true,
      result: demoResult,
    };
    const merged = [
      record,
      ...existing.filter((r) => r.inspectionId !== record.inspectionId),
    ];
    this.writeStoredHistory(merged);
    return {
      ok: true,
      isMockResponse: true,
      data: demoResult,
    };
  }

  async listHistoryRecords(): Promise<ApiResult<InspectionHistoryRecord[]>> {
    return {
      ok: true,
      isMockResponse: true,
      data: this.readStoredHistory(),
    };
  }

  async loadDemoHistoryRecords(): Promise<ApiResult<InspectionHistoryRecord[]>> {
    const demo = createDemoHistoryRecords();
    this.writeStoredHistory(demo);
    return {
      ok: true,
      isMockResponse: true,
      data: demo,
    };
  }

  async clearHistoryRecords(): Promise<ApiResult<void>> {
    try {
      window.localStorage.removeItem(HISTORY_STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
    return { ok: true, isMockResponse: true };
  }

  private readStoredHistory(): InspectionHistoryRecord[] {
    try {
      const raw = window.localStorage.getItem(HISTORY_STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  private writeStoredHistory(records: InspectionHistoryRecord[]): void {
    try {
      window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(records));
    } catch {
      // Ignore storage quota errors
    }
  }
}

export const inspectionProvider: InspectionDataProvider =
  new BackendInspectionProvider();

