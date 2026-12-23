# Feature detection and positional verification

Date: 2026-12-23. Covers the "Feature detection & positional verification workflow" request: Flow A (existing
product), Flow B (new product from STEP), automatic identification and the simplified result.

## 1. Audit: what existed before this change

Every item was traced to the code path an inspection actually runs, not only to the presence of a module.

| Step | Module(s) | State before |
|---|---|---|
| Camera / upload → backend | `PartCapturePanel`, `useReferenceFrameCapture`, `POST /api/v1/inspections`, capture sessions | Connected (browser-verified, camera simulated) |
| Product identification | `partvision/matching.py` (shape screen → full check of candidates → acceptance rule → ambiguity margin), `drawing_library.identify_drawing` (child process) | Connected; 11/11 on real photos; ambiguity flagged |
| DXF parsing, expected features | `partvision/drawing.py` | Connected. **Bug found:** a plain rectangular plate was taken for a drawing border frame (§5) |
| STEP → DXF → library (Flow B) | `step_to_dxf.py` (Open CASCADE HLR), `drawing_library.step_views_child_entry` / `choose_views`, `POST /api/v1/library/parts`, `StepModulePanel` | Connected; photos are then matched against the new drawings |
| Feature detection and matching | `drawing_check/checks.py` (holes, openings, contours), `unknown.py` (extra features) | Connected |
| Alignment | `drawing_check/align.py`: robust joint fit (outline edge + hole datums, outlier datums dropped), homography on holes | Connected |
| Independent position checks | `drawing_check/pattern.py`: SPACING (centre distances), PATTERN (hole pattern vs outline alone) | Connected |
| QC verdict | `partvision/qc.py` (PASS / REJECT / NEEDS_REVIEW) | Connected |
| Storage / display | `inspections.verdict_details` (JSONB), feature rows; `InspectionResultsView` | Connected; detailed table was the primary view |

**Missing or partial:**
- A position-only judgment. The engine's feature status combines position and size.
- Per-feature-type counts and percentages, and a PERFECT / MISMATCH result.
- Choosing a product from the parts library: no API field existed, and `listLibraryParts` was never called by
  the frontend.
- Settling an ambiguous identification: it was shown as a warning only.
- A simple result display.

## 2. What was added

| Responsibility | Where | Change |
|---|---|---|
| Positional verification | `partvision/positional.py` (new) | Summarises the engine's evidence per feature type: expected / detected / missing / not checkable / correctly positioned / incorrectly positioned / undecidable / grossly wrong size / extra; percentages; PERFECT / MISMATCH / INCONCLUSIVE; defect sentence |
| QC verdict generation | `partvision/qc.py` | `evaluate()` adds `position_check` (same trust rule). The QC verdict itself is unchanged |
| Product selection | `InspectionOptions.library_drawing`, `inspection_service.select_drawing(chosen_drawing=…)`, submission route | Compare with a chosen library drawing; no identification; recorded as `identification.method = user_selected`. Errors: `LIBRARY_DRAWING_NOT_FOUND`, `INVALID_OPTIONS` (with an uploaded drawing or profile `inspect`) |
| API schema | `PositionCheck`, `PositionCounts`, … in `api/v1/schemas.py`; `QCVerdict.position_check` | OpenAPI and frontend types regenerated |
| DXF geometry extraction | `partvision/drawing.py` `build_raster` | Border-frame heuristic fixed (§5) |
| Result presentation | `PositionalSummary.tsx` (new), `InspectionResultsView.tsx` | The positional result is shown first; QC rules and measurements are collapsed under "Technical details" (open for older inspections without a summary) |
| Product selector / clarification | `ProductSelector.tsx` (new), `NewInspectionPage.tsx`, `InspectionResultsView` | "Identify automatically (recommended)" or a library product. On an ambiguous result: "Inspect as …" buttons re-run the same photo with the chosen drawing |

There is no second pipeline: Flow A and Flow B both run the same engine, `qc.evaluate` and the same summary.

**Database.** No migration. `position_check` is part of the verdict stored in the existing
`inspections.verdict_details` JSONB column, and it is returned on read. Inspections stored earlier have no
`position_check` and show the previous detailed view. New products stay file-based in the parts-library folder
(`NAME__VIEW.dxf`, a provenance sidecar and `NAME.step`), as before. Their identity is the file name, and the
inspection records the drawing it used as its `SOURCE_DRAWING` file.

## 3. Positional verification rules

**Position.** It is judged on its own, without the feature's size:
- **Holes and openings.** The centre distance from the drawing position is compared with the position tolerance,
  using the guard band of the photo's position uncertainty (`judge.guard_band`):
  - clearly inside → correctly positioned;
  - clearly outside → incorrectly positioned;
  - in between → cannot decide.
- **Cut-outs (contours).** The median offset of the edge is used: a shifted cut-out moves its whole edge.

**Not trusted just because the drawing was aligned.**
- The joint fit drops outlier datums, so a single moved hole remains a deviation. In the synthetic test, a hole
  moved 1.5 mm is reported as 1.27 mm and named.
- SPACING (every centre-to-centre distance) and PATTERN (the hole pattern against the outline alone) catch a
  pattern shifted, rotated or scaled as a whole, which a joint fit would partly absorb. Example: every hole moved
  0.9 mm gives MISMATCH.
- PERFECT needs both checks to be OK or not applicable. A DEVIATES is a MISMATCH; a CAN'T VERIFY keeps the result
  INCONCLUSIVE.

**Size.** It is used for one thing only. A feature found in place but outside the engine's detection size
tolerance is a gross size difference, which is a MISMATCH (example: the window cut much smaller). Detailed
dimensions stay in the technical details.

**Result.**
- **PERFECT:** every expected feature found, every one verified in position, nothing extra, pattern checks agree,
  trusted comparison.
- **MISMATCH:** on a trusted comparison, any missing, misplaced, grossly wrong-size or extra feature, or a pattern
  DEVIATES.
- **INCONCLUSIVE:** anything the photo cannot decide, and any comparison in doubt (unreliable alignment, mirror
  image, ambiguous identification), even when defects are seen. Such a case is reported as "possible mismatch",
  never as PERFECT or MISMATCH.

INCONCLUSIVE was added to the requested PERFECT / MISMATCH on purpose: without it, PERFECT would sometimes be
claimed without evidence.

**Percentages.** Detected / expected and correctly positioned / expected, given only when every expected feature
was checkable. Otherwise the display shows "not calculable" and the counts.

## 4. Results on the available evidence

**Synthetic renders** (0.25 mm/px, ideal edges; `tests/test_positional.py`, `backend/tests/test_new_product_flow.py`):

| Case | Result |
|---|---|
| Circular, clean (capture scale and drawing-fitted scale) | PERFECT 21/21 |
| Circular, H5 moved 1.5 mm | MISMATCH, H5 incorrectly positioned |
| Circular, H7 missing | MISMATCH, H7 missing |
| Circular, extra 4 mm hole | MISMATCH, 1 extra |
| Circular, mirrored part | INCONCLUSIVE (not trusted) |
| Square box_front, clean / H1 moved 2 mm / H2 missing | PERFECT / MISMATCH H1 / MISMATCH H2 |
| New STEP product (5 holes), registered via the API, identified among 5 drawings | PERFECT; one hole moved 2 mm → MISMATCH naming it |

**Real photos** (the 20-image labelled set; all were seen during development):
- **No good part was reported as MISMATCH.**
- All three photos labelled defective were reported as MISMATCH, but only one for its labelled reason:
  - `9.04.00 (3)`, labelled "window cut smaller" → MISMATCH: W1 a different size (and its centre shifted). This
    matches the label.
  - `9.04.00 (1)`, labelled defective without naming the defect → MISMATCH: H1 missing. Whether that is the real
    defect is not known.
  - `9.04.00`, labelled "centre bore reduced" → MISMATCH from other findings (H17 missing, H8 misplaced, 2
    extra), not from the bore size, which is a dimensional check outside this summary.
- "All holes reduced" (`9.04.00 (2)`) → INCONCLUSIVE: the holes are in position, and the size change stays within
  the detection size tolerance.
- **No real photo is PERFECT.** On these photos the position uncertainty is ±0.29–0.50 mm, while the default
  position tolerance is ±0.5 mm (`default_experimental`). Holes 0.1–0.6 mm from their drawing position are
  therefore "cannot decide" (photo7: 19 of 21 verified, 2 undecidable, so INCONCLUSIVE).

To get decisive results on real parts, one of these is needed:
- sharper / closer captures (the A4 capture at higher resolution); or
- an approved position tolerance per product that is wider than the photo uncertainty (parts-library sidecar
  `position_tolerance_mm`).

That choice is the product owner's. The software does not widen the default.

**Identification efficiency** (unchanged): the shape screen rules out drawings with a clearly different outline.
A Circular photo is fully compared with the 2 Circular drawings only (photo7: 37 s), and a Square photo with the
2 Square drawings (photo5: 6 s).

## 5. STEP → DXF conversion and the parser fix

**Approach (existing):**
- Open CASCADE hidden-line removal projects the solid along the six axes (±X, ±Y, ±Z).
- Each view's visible edges are written as DXF (circles kept as circles, lines and arcs polygonised at 0.01 mm).
  Units are normalised to mm.
- A view is registered only if it has holes or openings. Mirror duplicates (the opposite face) and faces already
  in the library are skipped.
- Every hole diameter and centre-to-centre distance of the STEP model is preserved (checked to 0.01 mm in the
  Flow B test).

**Limitations:**
- Depth is lost. Blind holes, pockets and through-holes all appear as circles or contours, and countersinks and
  counterbores as concentric rings.
- Hidden features are not drawn.
- Only axis-aligned views are generated: a face that is not perpendicular to an axis has no inspectable view.
- The DXF is an internal projection, not a feature-semantic drawing. There are no tolerances unless a sidecar
  approves them.

**Bug fixed.**
- What happened: a STEP-generated drawing of a plain rectangular plate was parsed as a 6 mm "outline" with one
  hole. The 80 × 50 mm plate had been erased as a title-block border frame (large, rectangular, mostly empty).
- Effect: registration accepted it, so the new product could not have been inspected correctly.
- Fix: a rectangle is removed as a frame only if a region that still holds every circle, and is clearly larger
  than those circles, remains inside it.
- Test: `tests/test_drawing_frame.py` covers plates with 1, 2 and 5 holes (all fail on the old code) and a real
  border frame, which is still removed.

## 6. Not verified

- **Physical camera.** Not tested: browser runs used uploaded files or Chrome's simulated camera.
- **Positional accuracy on real parts.** No part with independently measured hole positions has been inspected,
  so neither "correctly positioned" nor the percentages are validated against a physical reference.
- **Real photos of a STEP-registered product.** None exist; Flow B is verified on synthetic renders only.
- **Real-photo evidence for a part outside the library.** None.
