import {
  getInspection,
  getInspectionMeasurements,
  getInspectionReport,
  listInspectionFiles,
  type EngineReport,
  type FeatureMeasurement,
  type InspectionFileMetadata,
  type InspectionMeasurementsResponse,
  type InspectionStatusResponse,
} from './pqcApi';

export const MEASUREMENTS_PAGE = 1000;

/** Everything one inspection screen shows. The New Inspection result and History both load it through here. */
export interface InspectionDetail {
  inspection: InspectionStatusResponse;
  report: EngineReport | null;
  measurements: FeatureMeasurement[];
  totalMeasurements: number;
  measurementUnits: InspectionMeasurementsResponse['units'] | null;
  files: InspectionFileMetadata[];
}

/** GET /{id}, then /report + /measurements + /files (report and measurements only exist once COMPLETED). */
export async function loadInspectionDetail(id: string, signal?: AbortSignal): Promise<InspectionDetail> {
  const inspection = await getInspection(id, signal);
  const completed = inspection.status === 'COMPLETED';
  const [report, measurements, files] = await Promise.all([
    completed ? getInspectionReport(id, signal) : Promise.resolve(null),
    completed ? getInspectionMeasurements(id, { limit: MEASUREMENTS_PAGE }, signal) : Promise.resolve(null),
    listInspectionFiles(id, signal),
  ]);
  return {
    inspection,
    report: report?.report ?? null,
    measurements: measurements?.measurements ?? [],
    totalMeasurements: measurements?.total ?? 0,
    measurementUnits: measurements?.units ?? null,
    files: files.files,
  };
}
