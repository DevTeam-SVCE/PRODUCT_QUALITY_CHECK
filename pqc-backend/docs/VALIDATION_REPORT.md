# PartVision / PQC — Validation Report

Date: 2026-12-22. Engine and backend at the working tree on top of commit `dae3334`, with the uncommitted
changes listed in [ENGINEERING_REPORT.md](ENGINEERING_REPORT.md).

**Summary.** Identification, verdict safety and defect detection are measured on a small labelled image set,
and all of it was available while the engine was tuned. **Dimensional (mm) accuracy has not been validated**:
no part has been measured independently. No result in this report supports a ±0.5 mm accuracy claim.

## 1. Dataset

| | |
|---|---|
| Folder | `pqc-backend/inputs/` (read-only for the runner; SHA-256 of each image checked before and after processing) |
| Labels | `inputs/manifest.csv`: model, face (expected drawing), source, expected verdict, expected defects, notes |
| Images | 20: 15 real (4 `real_photo`, 11 `whatsapp`), 5 AI-generated |
| Unique real images | 11. Four files are byte-identical copies: `10.21.12 = photo5`, `11.44.16 (1) = 11.44.16`, `11.44.17 = photo6`, `9.04.00 (4) = 12.19.48` |
| Good real parts (unique) | 7, labelled `none` |
| Defective real parts (unique) | 4: centre bore reduced; all holes reduced; square window reduced; one with the defect not specified |
| Library drawings | `box_front.dxf`, `box_rear.dxf`, `circular_rear.dxf`, `circular_top.dxf` |

**Leakage (dev/eval overlap).** Every image was available during development: thresholds and fixes
(window scale scan, guard band, alignment) were checked against them. There is **no held-out set**, so the
numbers show agreement on known images, not expected performance on new parts. Before any production claim,
collect a new set (section 6).

**Labels.** The user supplied the labels. The "face" of several circular photos comes from a visual check.
The defect magnitudes are not measured (for example, "bore reduced" has no size).

## 2. Reproducing the results

```bash
cd pqc-backend
.venv/bin/python -m partvision.dataset inputs --out dataset_results              # inspect + compare with labels
.venv/bin/python -m partvision.validation dataset_results/results.json --out dataset_results
# -> dataset_results/{results.json,results.csv,summary.txt,validation_metrics.json,validation_metrics.md}
```

The outputs of the 2026-12-22 run are copied to [validation/](validation/):
`dataset_summary_2026-12-22.txt` and `validation_metrics_2026-12-22.md`. `partvision/validation.py` computes
only counts and ratios of those counts. Its rules are tested in `tests/test_validation_metrics.py`.

## 3. Identification (unique real images, n = 11)

| expected \ predicted | box_front | box_rear | circular_rear | circular_top |
|---|---|---|---|---|
| box_front | **2** | 0 | 0 | 0 |
| box_rear | 0 | **2** | 0 | 0 |
| circular_rear | 0 | 0 | **2** | 0 |
| circular_top | 0 | 0 | 0 | **5** |

- Drawing (face) identification: 11/11. Product model (square vs circular): 11/11.
- Not covered: there is no image of a part outside the library (`model = unknown`), so the "must not identify
  a foreign part" behaviour has no real-image evidence. The five AI images were each matched to a library
  drawing; they are unlabelled and say nothing about accuracy.

## 4. Defects (unique real images with a labelled defect field, n = 10)

| defect | TP | FP | FN | precision | recall | F1 |
|---|---|---|---|---|---|---|
| wrong_size_hole | 2 | 2 | 0 | 0.50 | 1.00 | 0.67 |
| wrong_size_opening | 1 | 1 | 0 | 0.50 | 1.00 | 0.67 |
| missing_hole | 0 | 1 | 0 | 0.00 | n/a | n/a |
| extra_hole | 0 | 2 | 0 | 0.00 | n/a | n/a |
| misplaced_hole | 0 | 2 | 0 | 0.00 | n/a | n/a |
| wrong_pattern | 0 | 1 | 0 | 0.00 | n/a | n/a |
| **all (micro)** | 3 | 9 | 0 | 0.25 | 1.00 | 0.40 |

Left out: `9.04.00 AM (1)`, which is defective but its defect is not named.

What this means:
- Both named defect types were found (recall 1.00, on only 3 positives).
- **Precision is low.** Good parts collect findings that are not real defects, for example the box_rear window
  measures 0.7–0.95 mm oversize on two good photos. Section 5 shows these send the part to NEEDS_REVIEW, not
  REJECT.
- With 3 positive examples, these rates have very wide uncertainty. They are not a performance estimate.

## 5. Verdicts (unique real images, n = 11)

| truth \ verdict | PASS | NEEDS_REVIEW | REJECT |
|---|---|---|---|
| good (7) | 0 | 7 | 0 |
| defective (4) | 0 | 2 | 2 |

- **False PASS: 0.** No defective part passed. This is the safety requirement.
- False REJECT: 0.
- Defective parts automatically rejected: 2 of 4 (bore reduced; the unnamed defect). Escalated to a human: 2
  ("all holes reduced" and "window reduced"). Both carry the correct finding, but it is not confirmed
  automatically.
- Good parts passed: 0. **No image can PASS today**: none has a validated capture calibration and no tolerance
  is approved, so the QC rules hold every inspection at NEEDS_REVIEW or below. This is by design (`qc.py`), not
  a detection result.

AI-generated images (5): 3 NEEDS_REVIEW, 2 REJECT. They are not used for any rate.

## 6. Measurement validation — NOT VERIFIED

There is no independently measured reference, so **no millimetre accuracy figure exists**. What the system
reports instead:

- Every result states its measurement basis (`scale.measurement_basis`):
  - `calibrated_measurement`, `image_estimate` or `pixels_only`;
  - `accuracy_validated: false`;
  - the image-noise uncertainty for edges, hole size and hole position, and what that uncertainty excludes
    (lens distortion, perspective / part height, calibration and scale error).
- With `drawing_fit` scale (every upload without an A4 capture), sizes are relative to the drawing. A part that
  is uniformly too large or too small cannot be detected.
- Synthetic renders (`tests/synth.py`, 4 px/mm, anti-aliasing bias removed) measure a good window within
  0.3 mm. That is evidence for the algorithm on ideal images only, not for real parts.

Procedure required before any accuracy claim:
1. **Reference parts.** At least 3 parts per product model, measured on a CMM or with calibrated gauges: every
   hole diameter and position, the window length and width, and the outline. Record the instrument and its
   uncertainty.
2. **Capture calibration.**
   - Lens calibration (`calibrate_camera.py`) for the production camera.
   - Every capture through the A4 reference frame (`capture_calibration` scale).
   - Check the frame against a certified scale bar; record the error.
3. **Repeatability.** Each reference part photographed 10 times, re-placed between shots, by 2 operators.
   Report the mean and standard deviation per feature.
4. **Bias and accuracy.** measured − reference, per feature type. Report the mean bias and the 95 % interval.
   Only if the interval is inside ±0.5 mm (and the gauge R&R is acceptable) may 0.5 mm be stated, and only for
   the validated camera, distance and lighting.
5. **Defect set.** A new, held-out set of parts with known, measured defects (oversize / undersize holes,
   missing holes, moved holes, wrong window) plus good parts and at least one non-library part. Run sections
   3–5 on it with `--held-out`.
6. **Approve tolerances** per drawing feature. Until then the verdict cannot be PASS.

## 7. Camera evidence

- **Simulated only.** Chrome's fake capture device played `.y4m` videos (a real part photo; a synthetic A4
  scene) through the real frontend, against a disposable backend and test database. The capture pipeline
  worked end to end: getUserMedia → backend capture session → auto-capture → rectified image →
  inspection → history.
- **No physical camera has been tested in this work.** Physical capture accuracy, focus, lighting and frame
  detection on a real camera remain unverified.

## 8. Known limitations seen in this run

- On two good photos (the same file twice) the box_rear window over-measures by 0.7–0.95 mm. The cause is not
  established; it could be part, lighting or edge model. It is reported as DEVIATES, giving NEEDS_REVIEW, and
  needs a physical measurement to resolve.
- Spurious extra / misplaced / pattern findings on good circular photos. They lower precision, not safety.
- A synthetic A4 scene with no recess floor hides hole H17 (inside recess W1): MISSING, then REJECT. That is
  correct for that image, but the scene is unrealistic. Real recess floors are visible.
