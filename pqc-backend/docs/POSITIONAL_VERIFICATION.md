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

## 7. Regression: real tablet capture (2026-12-23)

Photo: `tablet_capture_2026-12-23.png`, the stored rectified A4 capture of the Circular part taken with the tablet
(Samsung SM-X400) through the app. Drawing: `circular_top.dxf`, which has 22 features: 20 holes (H1 is the 29 mm
bore), W1 (the recess contour with three R5 notches) and RING1 (a d58 ring, listed but not measured), so 21 are
checked for position. Regression tests: `tests/test_fixed_scale_conflict.py`.

**Reported failure.**
- Result: MIRRORED, 43.7°, 21% of the holes on target, 11 MISSING, 6 UNKNOWN, and "two alignments fit almost
  equally well".
- Root cause:
  - The backend passes the capture's mm/px as a fixed scale (`qc.resolve_scale`, then `engine_options["mm_per_px"]`;
    `drawing_load` sets `fixed_scale`). That scale is only valid on the plane of the A4 sheet.
  - The flange face lies above the sheet, so it looks 7.2% larger: 4.699 px/mm fitted against 4.385 px/mm fixed.
    The capture recorded `part_height_mm = 0`.
  - At the fixed scale, `find_alignment` allows hole pairs only ±3% (`hole_pairs.fixed_scale_tol`), so no correct
    alignment exists. The best of the wrong ones was reported.

**Fixes.** All are in existing modules; no second pipeline.

| Module | Change |
|---|---|
| `steps/drawing_check.py` `_check_fixed_scale` | With a fixed scale, the drawing is also aligned at its own scale. That alignment is used for positions only when the two scales differ by more than `fixed_scale_tol` and it scores at least `candidates.fixed_scale_conflict_gain` (0.10) higher, and only if it is not ambiguous itself. Result: a "Scale conflict" warning and `registration.fixed_scale_check` |
| `drawing_check/features.py` `_outline_at_capture_scale` | The outline is still judged at the fixed scale: each edge point moves by (ratio − 1) × its distance from the centre along the normal. A uniformly oversized part therefore stays DEVIATES, with a note naming both possible causes |
| `qc.py` | `finish_scale` records `scale_conflict` and marks the scale as not validated. `evaluate` adds "absolute size not verified", so the verdict is NEEDS_REVIEW at best, and passes it to the positional summary as a blocker |
| `positional.py` | A blocker keeps a clean result from being PERFECT (INCONCLUSIVE instead); defects are still MISMATCH. A feature on the recess floor whose wall was fitted weakly is "cannot decide" when its guard band is not OK |
| `drawing_check/unknown.py` | A blob centred on the edge of an enclosing opening (the R5 recess notch) counts as explained by that opening, not as UNKNOWN |
| `steps/holes.py` surface source | A through-hole seen at an angle shows its lit wall and looks grey, not black. Such a region used to be rejected; it now counts only if it measures as a clean circular wall (`weak_core_wall_fit`). Stains and shadows do not |

**Before → after on the real photo**

| | Before | After |
|---|---|---|
| Alignment | mirrored, 43.7° | as drawn, 197.1° |
| Holes on target | 21% | 93% |
| Outline overlap | 83% | 99% |
| Hole centre error (rms) | — | 0.19 px |
| Feature statuses | 9 detected; 11 MISSING, 6 UNKNOWN, 3 DEVIATES | 22 of 22 detected (12 OK, 10 DETECTED); 0 MISSING, 0 UNKNOWN |
| Drawing-free hole finder (no drawing) | 14 of 20 holes | 20 of 20, nothing extra |
| Outline at capture scale | — | DEVIATES, +3.7 mm (7.2%) |
| QC verdict | — | NEEDS_REVIEW |
| Positional result | — | INCONCLUSIVE: 21/21 found, 18 correct, 3 cannot decide (W1, H17, H20), 0 missing, 0 misplaced, 0 extra |

**H17 is not resolved.** It is about 2 mm from its drawing position in this photo:
- it sits on the recess floor and its wall was fitted weakly;
- the offset does not point the way parallax would shift it.

It is reported as "cannot decide" and needs to be checked on the part. It may be a real defect.

**Defective copies of the same photo** (edited images, same capture scale):

| Copy | QC verdict | Positional result |
|---|---|---|
| H9 erased | REJECT | MISMATCH: H9 missing |
| H10 moved 2 mm | NEEDS_REVIEW | MISMATCH: H10 misplaced (and SPACING) |
| An extra hole | NEEDS_REVIEW | MISMATCH: 1 extra |

**Synthetic, fixed scale 0.25 mm/px:**
- part at the capture scale → the fixed scale is kept, PERFECT;
- +3% → positions checked at the fitted scale, outline DEVIATES (+1.58 mm);
- +7.2% → NEEDS_REVIEW, INCONCLUSIVE, outline DEVIATES;
- +7.2% with H7 missing → MISMATCH, H7.

**Effect of the hole-finder change on the other real photos.** Same finder with the rule off and on, all 23 real
photos:
- one feature was added on one photo (stored twice: 12.19.48 and 9.04.00 (4)). It is a real bolt hole with a grey
  interior;
- no other photo changed, and no feature was lost.

**Limitations**
- **Part height.** The capture records `part_height_mm = 0`. Until the operator enters it (or the scale is taken on
  the face itself), a raised face and an oversized part look the same in one photo. The result is then
  NEEDS_REVIEW, never PASS or PERFECT.
- **Defect samples.** The defective samples are edited copies of a real photo, or synthetic renders. They are not
  physically defective parts.
- **Positional accuracy.** Not validated against a measured reference.
- **Drawing-free hole finder.** On the WhatsApp photo 12.19.48 it still misses several holes on the left rim, and it
  still takes one reflection on the recess floor for a hole. Both existed before this change.

## 8. Positional comparison as the primary result (rule position-check-2026-12-28.1)

Result words: **MATCHED / MISMATCH / NEEDS_REVIEW** (earlier sections say PERFECT / INCONCLUSIVE; reports stored under
the older rule are mapped on read — `PositionCheck.legacy_result` keeps the stored word, nothing stored is rewritten).

### 8.1 Root cause of "zero correct" (inspection 2ec3560f, photo6.jpeg vs circular_rear.dxf, a good part)

`drawing_check/outline.py` set the photo-wide hole position uncertainty from the hole deviations themselves:
`u = sqrt(1² + (1.2 · median|meas − exp|)²) · mm/px` = 0.5006 mm, ≥ the 0.5 mm tolerance. `judge.guard_band` calls a
deviation OK only when `dev ≤ tol − u`, so no hole could be correct. The deviations were also measured against an
alignment fitted on the same holes (`align.refine`), so a hole's own error was partly absorbed by the fit.

### 8.2 Positional reference and uncertainty (`drawing_check/datum.py`)

* **Datums:** the part outline (edge samples as point-to-line constraints, worth `refine.outline_equiv_points`
  points; left out when the outline is at another height) + the other measured hole centres with a clean wall fit
  + plain-opening centres. Recess-floor features and round edges found only by searching are not datums.
* **Model:** the alignment's own (similarity — rotation, translation, scale, held when fixed — or a homography for an
  angled photo); mirror kept from the alignment (a mirrored alignment is a comparison doubt: never confirmed).
* **Leave-one-out:** for each feature the reference is refitted *without it* (weighted Gauss-Newton, weights =
  1/own measurement variance, never the residuals). Datums whose leave-one-out deviation is an outlier
  (> max(2 px, 3 × median)) are excluded from every reference fit.
* **Uncertainty (per feature, independent of the deviations):**
  `u = 2 · sqrt(σ_centre² + σ_ref²) / (px per mm)` — σ_centre = wall-fit scatter · sqrt(2/rays), floor 0.25 px;
  σ_ref = prediction error of the reference at that feature, propagated from the datums' precision through the fit
  covariance (large when few datums or a poorly constrained homography).
* **Acceptance rule (unchanged guard band, unchanged tolerance):** correct if `dev ≤ tol − u`; misplaced if
  `dev > tol + u`; otherwise uncertain.
* **Consistency gate:** median(|dev|/σ) of the datums ÷ 1.177 (its value for 2-D normal errors). Above 3 the photo's
  mapping does not fit within its measurement precision (unmodelled perspective / lens distortion / warped face):
  features within tolerance stay *correct*, a feature beyond tolerance is a *possible* misplacement (uncertain,
  NEEDS_REVIEW), never a confirmed one. SPACING / PATTERN and associated features use the median u scaled by
  max(1, consistency ratio) (Birge ratio), since they have no leave-one-out reference of their own.
* `hole_centre_rms_px` is kept as a diagnostic only.

### 8.3 Matching (`drawing_check/assign.py`)

Global one-to-one assignment (Hungarian) of drawing holes to detections (guided measurements + round extras):
one detection cannot be two features (the weaker claim becomes MISSING); a MISSING hole and an unexplained hole of
its size are one **misplaced** feature only when the detection's size is within the detection size tolerance, it
lies within half the distance to the nearest drawn neighbour, and no other admissible pairing costs < 1.5× as
much — otherwise it stays missing + extra (ambiguous, noted).

### 8.4 Counts and percentage

Each expected feature is in exactly one class: `expected = correct + misplaced + uncertain + missing + not_checked`;
extras are counted separately. `position_pct = correct / expected × 100`, given only when every expected feature was
checked and the comparison is trusted; otherwise null (shown as "not calculable", never 0). `features[]` lists every
expected feature with its class, deviation, limit and uncertainty; `affected_features` the IDs that are not correct.

### 8.5 Before / after on the real photos (drawing-fitted scale; photo-level only)

Guard-band class of each hole centre (OK / CLOSE / OUT), old rule vs new rule, same photo and alignment
(scratch measurement, not a test fixture):

| photo | old rule | new rule (per-feature u) | final positional result |
|---|---|---|---|
| photo6 / circular_rear (2ec3560f) | 0 OK, 5 CLOSE (u = 0.501 mm every hole) | 2 OK, 2 CLOSE, 1 OUT (H4 0.63 mm; u 0.10–0.12 mm) | NEEDS_REVIEW: 2 correct, 3 uncertain — consistency 6.0, so H4 is a possible, not confirmed, misplacement |
| photo7 / circular_top | 19 OK, 1 CLOSE | 20 OK | 20/21 correct; H17 uncertain (round edge, not seen open) |
| tablet capture | 18 OK, 1 CLOSE, 1 OUT | 19 OK, 1 OUT (H17) | 19/21; H17 recess floor + weak wall fit → uncertain; W1 edge uncertain |
| WhatsApp 12.06.37 | 16 OK, 3 CLOSE, 1 OUT | 18 OK, 1 CLOSE, 1 OUT (H17) | 19/21 correct; H17 not checkable (parallax); MISMATCH on SPACING H19–H20 −0.79 mm (also out under the old rule) — check on the part |
| photo3 / box_front (H1–H3, W1) | 0 OK, 4 CLOSE | 2 OK, 2 CLOSE | 1/4 correct (H1 not seen open), 3 uncertain |

Tests: `tests/test_position_reference.py` (photo6 regression; photo7 good part, one / three misplaced, missing,
extra, rotated + tilted, mirrored, degraded; assignment and percentage semantics).
No claim of real-world accuracy: that needs parts measured independently.

## 9. Presence needs evidence both ways (rule position-check-2026-12-28.2, Phase 2.8)

Trigger: two tablet auto-captures of a good Circular part (pqc_run inspections ac8adaa8, 6d901d51) were REJECT /
MISMATCH because H17 (4 mm through-hole on the boss, inside the recess) was reported MISSING although it is visible,
and one (ac8adaa8) because a rust stain was reported as an extra feature (U1, "surface feature", ~3 mm).

### 9.1 Root causes (measured on the stored source images; offline reproduction identical to the stored results)
- **H17, ac8adaa8.** The recess re-search ran (reach 4.5 radii). At the expected place the photo shows a dark wall
  crescent (aspect 1.94, compactness 0.27: rejected by design as a hole spot) beside a lit disc about the hole's size
  (inside 60 / around 63 gray: no contrast, so no light spot either). check_hole found no spot and its round-edge
  test is centred on the expected point only, so it said MISSING ("no round hole within 1.25 diameters") -- a
  MISSING without evidence of absence: a clean circle of the hole's size is there, 0.94 radii from the expected place
  (traced on 85 % of 120 rays, scatter 0.42 px).
- **H17, 6d901d51.** The final mapping is a similarity (the perspective fit was not accepted); the recess re-search
  ran only for a homography (`isinstance(sim, Proj)`), so H17 was searched with the face reach (2.5 radii) and the
  parallax rule did not apply either. A clean circle of its size lies 2.08 radii away.
- **Stain U1, ac8adaa8.** It came from `unknown.surface_anomalies` (gradient energy above the face's median): a rust
  patch is textured, compact and solid, which is all that detector requires. It has no wall: its boundary is not
  round (radial scatter 0.16 radii vs 0.01-0.03 for the photo's holes) and its edge is soft (5.0 px vs 3.2 px).

### 9.2 Rules
- **Recess re-search in every fit mode** (steps/drawing_check.py); the parallax rule (position not checkable for a
  recess feature found beyond the detection distance) applies to a similarity fit too.
- **MISSING needs evidence of absence for a feature at another height** (`_absence_evidence`,
  `checks.round_edge_near`, config `drawing_check.absence_check`). For a hole inside a recess that check_hole could
  not measure, the place within 4.5 radii is searched for a clean round edge of the hole's size: traced on >= 80 % of
  120 rays, round (hole_check scatter limit), 0.75-1.25 x its radius, a real edge, not at another drawing hole's
  place, and not along a drawn contour (outline, recess, openings: at most 25 % of its rim). Found -> status
  UNCERTAIN, `presence: "cannot_decide"` (never MISSING, never correct). Not found -> MISSING, `presence: "missing"`,
  note "no round edge of its size ... (evidence of absence)". Such an edge does not show that the hole is there (a
  pin or plug has one too): it shows that this photo cannot confirm absence.
  A **face-level** hole keeps check_hole's rule (no open hole at its place is MISSING): on WhatsApp 9.04.00 AM (1)
  (labelled defective) H1 shows a closed, lit round top with a chamfer rim -- a plugged / undrilled hole, evidence of
  absence of the opening. Applying the round-edge test there turned that REJECT into NEEDS_REVIEW (intermediate run,
  superseded), and on Gemini kgzj H2 an arc of the outline passed as an edge; hence the height restriction and the
  drawn-contour exclusion. Interior brightness does not separate a lit opening from a closed top (H17 6d901d51 +17
  gray above its face, the plugged H1 +9), so it is not used.
  Calibration: 0 of 53 plain-face control points on the three captures gave such a circle; erased holes (inpainted
  H18 on the recess floor, H5 on the face) stay MISSING; a synthetic part without H17 stays MISSING.
- **An extra needs geometric evidence** (`_surface_marks`, `unknown.physical_evidence`, config
  `unknown_features.physical_evidence`). Only "surface feature" blobs are tested -- hole-finder spots (dark, round,
  enclosed) and fitted rims already are geometric evidence. A blob counts as an extra only with a wall traced on
  >= 90 % of the rays, radial scatter <= 0.05 radii and an edge no wider than 1.3 x the photo's sharp wall width
  (25th percentile of its holes). Measured on 196 real holes of 13 photos: width ratio median 1.09, p90 1.51;
  scatter p95 0.076 radii -- the loose bounds overlap the stain, hence the strict bar for blobs only. Otherwise it is
  a surface mark M# (status UNCERTAIN, `surface_mark: true`, `physical_evidence`): listed, never an extra, never a
  defect; the result is NEEDS_REVIEW, not MATCHED.
- **Capture quality** (`positional.capture_quality`, no threshold of its own): mapping model, consistency (datum.py
  gate), fitted-vs-capture scale conflict, features at another height, parallax features, undecided holes, and
  operator warnings.

### 9.3 Camera angle and the 6.5-7.5 % scale conflict
- The captures are nearly square to the sheet (tilt at capture 0.5-1.5 deg): the sheet tilt is not what moves H17.
  H17 lies on a lower floor, about 45 mm off the part centre; with a pinhole camera a feature at depth d below the
  fitted face and x off the optical axis shifts by about x*d/Z even in a perfectly square view. A homography fitted
  to the face cannot remove that (it maps one plane); a similarity cannot model the view at all. What decides
  whether positions are trustworthy is measured per photo: the leave-one-out consistency gate (ratio > 3: no
  misplacement confirmed) and the parallax rule for recess features. No universal "acceptable angle" was set: three
  captures of one part do not support one.
- Scale conflict source: the capture scale is the A4 sheet's plane; the flange face is above it (part height not
  entered: `part_height_mm` 0) and looks larger by Z/(Z-h). Test on the three captures: the rectification runs at
  native resolution, so the sheet's mm/px is proportional to the camera distance Z; a constant height predicts
  (1 - fixed/fitted) x sheet mm/px constant: 0.01447, 0.01544, 0.01521 (+-3 %), and the farthest capture (70cd5710)
  has the smallest conflict (6.5 % vs 7.3 / 7.5 %). A uniformly oversized part would give the same percentage at
  every distance. Implied h/Z = 0.061-0.069. Neither Z nor h was recorded, so the height cannot be computed from the
  data: it needs the part's face height measured (calipers) and entered at capture, or a lens calibration (the
  distance is estimated with an assumed 75 deg field of view). The engine does not fit the conflict away silently:
  positions are checked at the drawing's own scale, absolute size is reported "not verified" and QC cannot PASS.

### 9.4 Before / after (offline dataset runs, `partvision.dataset`; no API, no database)
See `dataset_results/run_*_before_*` and `run_*_final_*` (positional.csv, positional_overview.json, results.json,
summary.txt, annotated images in data/). Changes on the real photos and captures:

| image | before | after |
|---|---|---|
| tablet ac8adaa8 (good part) | REJECT / MISMATCH: H17 missing, U1 extra (stain) | NEEDS_REVIEW: H17 presence undecided, M1 surface mark |
| tablet 6d901d51 (good part) | REJECT / MISMATCH: H17 missing | NEEDS_REVIEW: H17 presence undecided |
| every other input image | -- | unchanged (Gemini 1pwv: blob U4 11.7 mm -> surface mark M1, AI-generated) |

Not shown by these runs: real-world accuracy. No part was measured independently; one good Circular part under one
lighting setup was photographed; the photos labelled defective are WhatsApp copies. The dataset runner applies the
CLI scale rules (an image's calibration sidecar is not imposed as a fixed scale), so it does not reproduce the API's
fixed-scale conflict check; the regression tests (`tests/test_presence_evidence.py`) use the API path.

### 9.5 API fields (frontend)
`verdict.position_check` (rule `position-check-2026-12-28.2`; older inspections omit the new fields):
- `features[].presence`: `found` (measured) | `missing` (searched: no open hole at a face hole's place, or no round
  edge of its size near a recess hole: evidence of absence) | `cannot_decide` (not measurable, not shown absent;
  position `not_checked`) | null (not searched / older rule).
- `totals.cannot_decide` (and per kind): counted within `not_checked`, never in `missing`; any > 0 means NEEDS_REVIEW
  and no percentage.
- `extras[]`: confirmed extra features (geometric evidence) -> MISMATCH when the comparison is trusted. QC still
  says NEEDS_REVIEW for an unexpected feature (qc.py rule).
- `surface_marks[]`: `{feature_id: "M#", size_mm, at_mm, reason}` -- stands out, no wall: not an extra, listed in
  `uncertain` (kind `surface_mark`).
- `capture_quality`: `{model, consistency_ratio, consistent, scale_conflict_pct, features_other_height,
  parallax_features, presence_undecided, warnings[]}`; `warnings` are the capture-quality warning to show.
- NEEDS_REVIEW reasons stay in `reasons[]`; position confidence per feature in `features[].uncertainty_mm`.
The result page labels a `cannot_decide` feature "Presence undecided", lists surface marks as "Surface mark (not
counted as an extra feature)" and shows the capture warnings under "Photo limits this comparison".
