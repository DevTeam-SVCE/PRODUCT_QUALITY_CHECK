# PRODUCT QUALITY CHECK — Frontend

**Inspect. Measure. Validate Quality.**

Standalone frontend prototype for industrial part-quality inspection of machined and sheet-metal components. Operators upload a 3D STEP/STP reference model, capture or select a photograph of the physical part, and review dynamic feature measurements, tolerances, deviations, and annotated overlays in one workspace.

## Scope & Backend Status

- This repository is an independent **frontend-only** application.
- No Python backend, database, server route, or authentication service is connected in this build.
- Mock service adapters (`src/data/providers/inspectionProvider.ts`) and clearly labelled `DEMO DATA` fixtures (`src/mocks/demoInspectionData.ts`) are isolated from UI components so the integration developer can plug in the real inspection backend.
- Existing read-only backend repository: <https://github.com/DevTeam-SVCE/PRODUCT_QUALITY_CHECK>

## Key Frontend Features

- **Public Website (`/`)**:
  - 5-link horizontal header (`Home`, `Features`, `How It Works`, `Technology`, `About`) plus discreet `Login` link.
  - Hero with single primary `Start Inspection` action and interactive 3D showcase model.
  - Single representative 3D circular machined flange model derived from the repository geometry reference (19 peripheral rim through-holes, 3 internal pocket holes, central bore, and outer rim notch constructed with genuine extruded mesh cutouts), reused across Hero, GSAP ScrollTrigger Exploded View, STEP Model Alignment, and Feature Scanning demonstrations.
  - Hover/tap/keyboard `ExpandableParagraph` disclosures.
- **Minimal Workspace & 4-Item Bottom Taskbar (`/app`)**:
  - Persistent bottom navigation: `Dashboard`, `New Inspection` (centered & prioritized), `History & Reports`, `Settings`.
  - Clean empty-state dashboard without fabricated metrics or demo tables.
- **Sequential New Inspection Workflow (`/app/inspect`)**:
  - **Stage 1 (`Upload STEP Model`)**: Accepts `.step` and `.stp` only; rejects `.dxf` and unsupported formats; transitions to Stage 2 only after upload acceptance.
  - **Stage 2 (`Capture Part Image`)**: Separate spacious viewport with browser camera capture (with permission-denied, insecure-context, and camera-unavailable fallbacks), JPG/JPEG/PNG file upload, and interactive preview zoom (`100%–250%`).
  - **Stage 3 (`Inspection Processing & Results`)**: Typed handoff shell with optional `DEMO DATA` preview rendering variable backend feature lists, icon + text statuses (`OK`, `DETECTED`, `DEVIATES`, `MISSING`, `NOT MEASURED`, plus `UNKNOWN`/extra backend statuses), guard-band `"Can't verify"` flags, interactive image markers, print-friendly layout, and CSV/JSON export.
- **Unified History & Reports (`/app/history`)**:
  - Combined `History`, `Analysis`, and `Reports` tabs with empty default state, search/verdict/date filters, deviation chart (rendered only when numeric measurements exist), print-friendly view, and CSV/JSON exports.
- **Multilingual UI (`/app/settings`)**:
  - Complete translation support for **English**, **Kannada (`ಕನ್ನಡ`)**, and **Hindi (`हिन्दी`)**.

## Technology Stack

- React 19, TypeScript, Vite, Tailwind CSS v4
- React Router (`react-router-dom`)
- Three.js (procedural PBR metallic showcase with `RoomEnvironment` and `ExtrudeGeometry` cutouts)
- GSAP & ScrollTrigger
- Recharts
- Lucide React

## Local Setup & Commands

```bash
npm install
npm run dev       # Starts Vite dev server on http://localhost:3000
npm run lint      # TypeScript type-check (tsc --noEmit)
npm run build     # Production bundle to dist/
npx --yes tsx --test src/utils/inspectionValidation.test.ts
```

## Notes & Limitations

- The 3D showcase model uses illustrative axial thicknesses and exploded-view mating layers where 2D reference photographs do not expose hidden internal depths; it is not a dimensionally verified CAD model.
- See `BACKEND_INTEGRATION_NOTES.md` for typed integration contracts and pending STEP/STP backend compatibility confirmation.
