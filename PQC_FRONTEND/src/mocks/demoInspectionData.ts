import type {
  InspectionHistoryRecord,
  InspectionResult,
  PartImageFile,
  StepReferenceFile,
} from '../types/inspection';
import { FLANGE_GEOMETRY_SPEC, holePolarToXY } from '../components/3d/flangeGeometrySpec';

/**
 * Generates an SVG data-URI schematic diagram of the machined circular housing
 * strictly for optional DEMO DATA inspection result previews.
 * Never loaded automatically into Dashboard or History by default.
 */
function buildDemoAnnotatedDiagramUri(): string {
  const cx = 300;
  const cy = 300;
  const scale = 118;
  const rOuter = FLANGE_GEOMETRY_SPEC.outerRadius * scale;
  const rRimInner = FLANGE_GEOMETRY_SPEC.rimInnerRadius * scale;
  const rHub = FLANGE_GEOMETRY_SPEC.channelInnerRadius * scale;
  const rBore = FLANGE_GEOMETRY_SPEC.centralBoreRadius * scale;

  const holesSvg = FLANGE_GEOMETRY_SPEC.peripheralHoles
    .map((h) => {
      const p = holePolarToXY(h.angleDeg, FLANGE_GEOMETRY_SPEC.outerRadius * h.radiusRatio);
      const sx = cx + p.x * scale;
      const sy = cy - p.y * scale;
      const sr = h.holeRadius * scale;
      return `<circle cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="${sr.toFixed(1)}" fill="#1E2832" stroke="#647586" stroke-width="1.2"/>`;
    })
    .join('');

  const pocketHolesSvg = FLANGE_GEOMETRY_SPEC.internalPocketHoles
    .map((h) => {
      const p = holePolarToXY(h.angleDeg, FLANGE_GEOMETRY_SPEC.outerRadius * h.radiusRatio);
      const sx = cx + p.x * scale;
      const sy = cy - p.y * scale;
      const sr = h.holeRadius * scale;
      return `<circle cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="${sr.toFixed(1)}" fill="#1E2832" stroke="#647586" stroke-width="1.2"/>`;
    })
    .join('');

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" width="600" height="600">
    <rect width="600" height="600" fill="#17232D"/>
    <g stroke="#263544" stroke-width="1">
      <line x1="300" y1="20" x2="300" y2="580" stroke-dasharray="4 4"/>
      <line x1="20" y1="300" x2="580" y2="300" stroke-dasharray="4 4"/>
    </g>
    <circle cx="${cx}" cy="${cy}" r="${rOuter}" fill="#9BA6B2" stroke="#DCE3E8" stroke-width="2"/>
    <circle cx="${cx}" cy="${cy}" r="${rRimInner}" fill="#6B7785" stroke="#455563" stroke-width="1.5"/>
    <circle cx="${cx}" cy="${cy}" r="${rHub}" fill="#B8C2CC" stroke="#DCE3E8" stroke-width="1.5"/>
    <circle cx="${cx}" cy="${cy}" r="${rBore}" fill="#17232D" stroke="#DCE3E8" stroke-width="2"/>
    ${holesSvg}
    ${pocketHolesSvg}
    <text x="20" y="34" fill="#8495A5" font-family="monospace" font-size="13">DEMO DATA · ILLUSTRATIVE SCHEMATIC OVERLAY</text>
  </svg>`;

  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

export function createDemoInspectionResult(
  stepRef?: StepReferenceFile,
  partImg?: PartImageFile,
): InspectionResult {
  const diagramUrl = buildDemoAnnotatedDiagramUri();
  const sampleStep: StepReferenceFile = stepRef ?? {
    id: 'demo-step-1',
    fileName: 'circular_housing_rev_c.step',
    fileSizeBytes: 2_480_120,
    extension: '.step',
    uploadedAt: '2026-11-28T09:10:00.000Z',
    uploadMode: 'mock',
    partLabel: 'Circular Machined Housing (DEMO)',
  };

  // Convert key showcase geometry coordinates to percent (0..100) for the 600x600 diagram
  const toPct = (angleDeg: number, radiusRatio: number) => {
    const p = holePolarToXY(angleDeg, FLANGE_GEOMETRY_SPEC.outerRadius * radiusRatio);
    const xPct = 50 + (p.x * 118 * 100) / 600;
    const yPct = 50 - (p.y * 118 * 100) / 600;
    return { x: Number(xPct.toFixed(1)), y: Number(yPct.toFixed(1)), unit: 'percent' as const };
  };

  return {
    inspectionId: 'DEMO-INSP-001',
    jobId: 'DEMO-JOB-001',
    partName: sampleStep.partLabel ?? sampleStep.fileName.replace(/\.(step|stp)$/i, ''),
    stepReference: sampleStep,
    partImage: partImg,
    verdict: 'NOT CONFIRMED',
    isDemoData: true,
    inspectedAt: new Date().toISOString(),
    processingDurationMs: 1420,
    guardBandNote:
      'DEMO NOTE: Guard-band evaluation applies when backend measurement uncertainty overlaps the upper/lower tolerance limit.',
    softWallNote:
      'DEMO NOTE: Soft-wall chamfer lighting may widen edge uncertainty on blind counterbores.',
    annotatedImages: [
      {
        label: 'Annotated Schematic Overlay (DEMO DATA)',
        imageUrl: partImg?.previewUrl || diagramUrl,
        kind: 'annotated',
        width: 600,
        height: 600,
      },
      {
        label: 'Reference Geometry Map (DEMO DATA)',
        imageUrl: diagramUrl,
        kind: 'alignment_overlay',
        width: 600,
        height: 600,
      },
    ],
    features: [
      {
        id: 'F-BORE-01',
        markerId: 'M01',
        name: 'Central Bore Diameter',
        featureType: 'Bore',
        status: 'OK',
        nominalMm: 48.0,
        measuredMm: 48.014,
        deviationMm: 0.014,
        dimensionalToleranceMm: 0.05,
        detectionToleranceMm: 0.15,
        measurementUncertaintyMm: 0.008,
        position: { x: 50, y: 50, radius: 9.4, unit: 'percent' },
        measurementMethod: 'Sub-pixel circle fit (DEMO)',
        notes: 'Within bilateral tolerance.',
      },
      {
        id: 'F-PH-01',
        markerId: 'M02',
        name: 'Peripheral Hole PH-01 (353°)',
        featureType: 'Through-Hole',
        status: 'OK',
        nominalMm: 6.8,
        measuredMm: 6.81,
        deviationMm: 0.01,
        dimensionalToleranceMm: 0.05,
        measurementUncertaintyMm: 0.01,
        position: toPct(353, 0.89),
        measurementMethod: 'Edge contour fit (DEMO)',
      },
      {
        id: 'F-PH-05',
        markerId: 'M03',
        name: 'Peripheral Pin Hole PH-05 (45°)',
        featureType: 'Pin Hole',
        status: 'DETECTED',
        nominalMm: 4.4,
        measuredMm: 4.452,
        deviationMm: 0.052,
        dimensionalToleranceMm: 0.04,
        measurementUncertaintyMm: 0.015,
        position: toPct(45, 0.89),
        measurementMethod: 'Edge contour fit (DEMO)',
        notes: 'Detected at nominal position; exceeds dimensional tolerance.',
      },
      {
        id: 'F-PH-11',
        markerId: 'M04',
        name: 'Peripheral Pin Hole PH-11 (151°)',
        featureType: 'Pin Hole',
        status: 'DEVIATES',
        nominalMm: 4.4,
        measuredMm: 4.19,
        deviationMm: -0.21,
        dimensionalToleranceMm: 0.04,
        detectionToleranceMm: 0.12,
        measurementUncertaintyMm: 0.018,
        position: toPct(151, 0.89),
        notes: 'Undersized opening beyond detection tolerance.',
      },
      {
        id: 'F-IH-02',
        markerId: 'M05',
        name: 'Internal Pocket Hole IH-02 (200°)',
        featureType: 'Recessed Port',
        status: 'MISSING',
        nominalMm: 5.2,
        measuredMm: null,
        deviationMm: null,
        dimensionalToleranceMm: 0.05,
        position: toPct(200, 0.72),
        notes: 'Expected hole not detected in illuminated pocket.',
      },
      {
        id: 'F-NOTCH-01',
        markerId: 'M06',
        name: 'Outer Rim Notch Depth (308°–348°)',
        featureType: 'Rim Cutout',
        status: 'NOT MEASURED',
        nominalMm: 11.0,
        measuredMm: null,
        deviationMm: null,
        dimensionalToleranceMm: 0.1,
        position: toPct(328, 0.88),
        notes: 'Shadow occlusion across rim wall from single camera angle.',
      },
    ],
    report: {
      reportId: 'RPT-DEMO-001',
      generatedAt: new Date().toISOString(),
      exportFormats: ['csv', 'json'],
      inspectorNote: 'DEMO DATA fixture generated for frontend verification.',
    },
  };
}

export function createDemoHistoryRecords(): InspectionHistoryRecord[] {
  const r1 = createDemoInspectionResult();
  const r2Base = createDemoInspectionResult({
    id: 'demo-step-2',
    fileName: 'flange_housing_batch_04.stp',
    fileSizeBytes: 1_890_400,
    extension: '.stp',
    uploadedAt: '2026-11-26T14:20:00.000Z',
    uploadMode: 'mock',
    partLabel: 'Flange Housing Batch 04 (DEMO)',
  });
  const r2: InspectionResult = {
    ...r2Base,
    inspectionId: 'DEMO-INSP-002',
    jobId: 'DEMO-JOB-002',
    verdict: 'PERFECT',
    inspectedAt: '2026-11-26T14:25:00.000Z',
    features: r2Base.features.slice(0, 3).map((f) => ({
      ...f,
      status: 'OK',
      measuredMm: f.nominalMm ?? 10,
      deviationMm: 0.004,
      notes: 'DEMO DATA — Passed.',
    })),
  };

  return [
    {
      inspectionId: r1.inspectionId,
      partName: r1.partName,
      stepFileName: r1.stepReference.fileName,
      inspectedAt: r1.inspectedAt,
      verdict: r1.verdict,
      featureCount: r1.features.length,
      isDemoData: true,
      result: r1,
    },
    {
      inspectionId: r2.inspectionId,
      partName: r2.partName,
      stepFileName: r2.stepReference.fileName,
      inspectedAt: r2.inspectedAt,
      verdict: r2.verdict,
      featureCount: r2.features.length,
      isDemoData: true,
      result: r2,
    },
  ];
}
