# Backend Integration Notes — PRODUCT QUALITY CHECK Frontend

This document defines the typed integration boundary between the standalone `PRODUCT_QUALITY_CHECK` frontend and the separate Python inspection backend (`https://github.com/DevTeam-SVCE/PRODUCT_QUALITY_CHECK`).

## 1. Critical Compatibility Question: STEP/STP vs Legacy DXF Pipeline

The existing Python backend repository documentation (`PIPELINE_FLOW.md`, `benchmark_truth.json`, `analyse_flange.py`) references a **2D DXF drawing** pipeline (`dxf_files/*.dxf`).

Per the updated frontend specification:
- All DXF and 2D engineering drawing upload paths have been **removed** from the frontend.
- Stage 1 strictly enforces `.step` and `.stp` 3D reference files (`validateStepFile` in `src/utils/inspectionValidation.ts`).
- **Action required before integration:** The backend integration developer must confirm whether the Python inspection backend supports `.step`/`.stp` ingestion directly (or via an upstream STEP-to-feature/projection converter service) and define the REST/job contract before replacing `MockInspectionProvider`.

## 2. Replaceable Provider Boundary

All UI pages interact solely with the `InspectionDataProvider` interface in `src/data/providers/inspectionProvider.ts` (never calling `fetch` or hardcoding endpoint URLs in React components).

To connect the real backend:
1. Create `src/data/adapters/backendInspectionProvider.ts` implementing `InspectionDataProvider`.
2. Configure the base API URL via Vite environment variable (e.g., `VITE_INSPECTION_API_BASE_URL`) outside UI components.
3. Swap the exported `inspectionProvider` instance in `src/data/providers/inspectionProvider.ts`.

## 3. Expected Contracts & Data Shapes (`src/types/inspection.ts`)

### A. Stage 1 — STEP/STP Reference Upload
- **Input:** `File` (`.step` or `.stp`, validated client-side up to `100 MB`), optional `AbortSignal`.
- **Expected Response:** `ApiResult<StepReferenceFile>`
  - On success (`ok: true`, `data: StepReferenceFile` with `uploadMode: 'backend'`): UI displays `"STEP model uploaded successfully. You can now capture the part image."` and transitions to Stage 2 while preserving `StepReferenceFile`.
  - On failure (`ok: false`, `errorCode`): UI remains on Stage 1 and surfaces validation/upload error or cancellation recovery.

### B. Stage 2 — Physical Part Image Handoff
- **Input:** `PartImageFile` (`image/jpeg` or `image/png`, captured via browser `getUserMedia` or selected from device). Handles `denied`, `unavailable`, `insecure_context`, and `error` camera states with non-blocking file upload fallback plus preview zoom controls (`100%–250%`).
- **Output passed to Stage 3:** Both `StepReferenceFile` and `PartImageFile`.

### C. Stage 3 — Inspection Job & Processing State
- **Input:** `(stepRef: StepReferenceFile, partImage: PartImageFile)`
- **Expected Response:** `ApiResult<InspectionJob>`
  - `state`: `'processing' | 'completed' | 'partial' | 'error'`
  - Optional `progressPercent` (UI shows indeterminate indicator unless numeric progress is explicitly returned by the backend).

### D. Dynamic Inspection Results (`InspectionResult`)
The results view (`src/components/results/InspectionResultsView.tsx`) renders dynamically for **any** number of features without hardcoded feature counts or percentages:
- `verdict`: `'PERFECT' | 'NOT CONFIRMED' | 'MISMATCH'` (omitted/not calculated client-side if absent).
- `tolerance`: Optional `ToleranceConfig` (`default_mm`, `detect_position_mm`, `detect_size_mm`). Helper `computeDefaultDetectionTolerances` encodes `max(1.0, nominal/2)` and `max(1.5, nominal/2)`.
- `features`: Array of `InspectionFeatureResult`:
  - `status`: `'OK' | 'DETECTED' | 'DEVIATES' | 'MISSING' | 'NOT MEASURED' | 'UNKNOWN'` (plus any extra backend status string, preserved in counts and badge fallbacks).
  - `nominalMm`, `measuredMm`, `deviationMm`, `dimensionalToleranceMm`, `detectionToleranceMm`, `measurementUncertaintyMm`, `guardBandCantVerify` (absent numeric fields render as `—`; features within guard-band uncertainty show `"Can't verify (guard-band)"`).
  - `position`: Optional `{ x, y, radius, unit: 'percent' | 'px' }`. When `unit === 'percent'`, clicking a table row highlights the marker on the annotated image.
- `annotatedImages`: Array of `InspectionAnnotatedImage` (`annotated`, `original`, `alignment_overlay`).
- `warnings`: Optional `string[]` rendered in a warning banner when present.
- `guardBandNote` / `softWallNote`: Rendered only when provided by the backend result object.

### E. History & Reports (`InspectionHistoryRecord[]`)
- `listHistoryRecords()` returns stored `InspectionHistoryRecord[]` (empty array by default when no records exist).
- CSV, JSON, and print-friendly (`window.print()` with `@media print` CSS rules) report actions are generated directly from `InspectionResult` via `buildInspectionCsvReport` or can be wired to backend report endpoints via `InspectionReport`.
