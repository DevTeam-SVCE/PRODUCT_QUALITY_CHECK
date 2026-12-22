# PartVision / PQC — Development, Integration and Validation Improvement: Engineering Report

Date: 2026-12-22. Base: commit `dae3334` (devteam `main`). All changes below are **uncommitted** in the working
tree. Validation details are in [VALIDATION_REPORT.md](VALIDATION_REPORT.md).

## 1. Scope inspected

- **Engine** (`partvision/`):
  - `drawing_check/{align,checks,features,common}.py`, `holefit.py`, `qc.py`, `config.py`, `dataset.py`,
    `report_contract.py`, `steps/drawing_check.py`, `matching.py`, `refframe.py`;
  - `tests/` (including `synth.py`).
- **Backend** (`backend/partvision_backend/`):
  - `api/v1/*`, `db/models.py`, `settings.py`, `processing_service.py`, `capture_sessions.py`, `storage.py`;
  - `alembic/versions/0001–0004`; `backend/tests/`.
- **Frontend** (`PQC_FRONTEND/src/`):
  - `api/pqcApi.ts`, `pages/{auth,inspection,history}`, `components/{inspection,results,layout}`, `utils/`,
    `i18n/translations.ts`, `e2e/`.

## 2. Bugs found and fixed

| # | Area | Bug | Fix | Test |
|---|---|---|---|---|
| 1 | Alignment | With a fixed (capture) scale, homography hole hypotheses were skipped (`if fixed_scale: continue`), so the outline-only start could lock onto a **mirrored** pose (5 of 6 rotations in the repro) | The homography start is converted to a fixed-scale similarity fit on its hole correspondences | `tests/test_fixed_scale_alignment.py` (fails on the old code, passes now) |
| 2 | Window detection | A reduced square window (low-contrast interior) was reported **MISSING**, and then also as an UNKNOWN extra feature | `holefit.rect_scale_scan` (concentric-rectangle edge scan). The rescaled seed is used first; re-seed from the fit; weak fits are accepted with their scatter. `size_only` result: DEVIATES with L×W deviations, not MISSING + extra | `tests/test_square_window_synthetic.py` |
| 3 | Measurement | Openings had no size measurement in the API (x/y/size only) | `length`, `width`, `length_dev_mm`, `width_dev_mm`, `size_dev_mm` through the engine contract, API schema (None-dropping serializer) and UI (L×W column) | window tests, `InspectionResultsView.test.tsx` |
| 4 | Guard band | A perfect low-resolution contour was flagged DEVIATES: the guard band ignored that the measure is a percentile | Guard band = z(p) × edge uncertainty (z = 1.645 for p90); `uncertainty_mm` reported | engine suite |
| 5 | Uncertainty | A weak window fit was judged with the edge uncertainty only | `u = max(unc_edge, fit_std_px / px_per_mm)` | window tests |
| 6 | Test renderer | `tests/synth.py` drew every shape about 1 px (0.25 mm) too large (anti-aliasing), biasing the synthetic tests | Mitred inward inset of 0.5 px | window tests (good window within 0.3 mm) |
| 7 | Measurement honesty | Results did not say whether the mm values were calibrated or estimated | `qc.measurement_basis`: kind, `accuracy_validated: false`, statement, image-noise uncertainty, exclusions; shown in the UI | `backend/tests/test_measurement_basis.py`, UI test |
| 8 | DXF errors | An engine rejection (for example a DXF without a closed outline) returned a generic message | The engine's reason is appended, paths redacted, 300 characters | `test_inspection_submission.py`, `test_processing_service.py` (real child process) |
| 9 | DXF upload UI | The frontend could not send a specific DXF (only STEP or the library) | `DrawingFilePanel` (DXF/JSON, size and type checks, conflict with STEP / photo-only explained) | `DrawingFilePanel.test.tsx`, `inspectionValidation.test.ts`, browser run |
| 10 | Authentication | Login and sign-up pages were mock-only (any input "succeeded"); there was no backend auth | See section 3 | `backend/tests/test_authentication.py` (11), `src/api/auth.test.ts` (7), browser run |
| 11 | Camera UI | The DEMO sample flange was labelled `source: 'camera'`; tested camera helpers were dead code | `source: 'demo_sample'`; the panel uses `openCameraStream` / `classifyCameraError` | `cameraAccess.test.ts` |
| 12 | Copy | The UI said "max 25 MB" (backend limit 20 MB); password-reset text promised e-mails that are never sent | Corrected in en / kn / hi | — |
| 13 | Dataset | Window defects had no vocabulary | `wrong_size_opening`, `missing_opening` evidence | dataset run |

Verdict safety was reviewed against `qc.py`. These rules hold and are covered by tests:
- PASS needs approved tolerances, a validated capture scale, reliable alignment and no doubts;
- unknown or empty results give NEEDS_REVIEW;
- MISSING rejects only on a trusted comparison.

## 3. Authentication (Phase 1D)

There is one system, and nothing was duplicated. The existing `users` table is extended.

- **Migration `0005_user_authentication`** (additive):
  - `users.password_hash` (nullable) and `users.is_active` (default true);
  - a new table `auth_sessions`;
  - its downgrade drops exactly these.
- **Passwords:** scrypt (stdlib). **Tokens:** random bearer tokens, stored only as SHA-256.
- **Sessions:** expire after 12 h. Lockout after 5 failures for 15 min. Constant-time dummy hash for unknown
  e-mails.
- **Endpoints:**
  - `GET /api/v1/auth/config`;
  - `POST /auth/register`: the first account is always allowed; later ones only with
    `PQC_AUTH_ALLOW_REGISTRATION`;
  - `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`.
- **Protected routers:** inspections, history, capture and library, via `require_user`. The inspection owner is
  recorded in `inspections.user_id`.
- **`PQC_AUTH_REQUIRED` defaults to false**, so existing clients keep working. Even then, a bad token is always
  401.
- **Decision for the operator:** set `PQC_AUTH_REQUIRED=true` in `.env` (not changed by this work) and apply
  migration 0005 to the live database (`alembic upgrade head`; it adds columns and a table and touches no
  existing rows). The live DB is still at 0004.
- **Frontend:**
  - real login and sign-up;
  - token in `sessionStorage`;
  - a `RequireAuth` guard (redirects only when the backend requires auth);
  - sign-out in the shell;
  - authenticated file and image downloads (`AuthedFile`);
  - a 401 clears the session.

## 4. Refactoring (Phase 1E)

API paths, schemas and the database were not changed by the refactor. The OpenAPI snapshot is regenerated and
`gen:api:check` passes.

| File | Before | After | Extracted to |
|---|---|---|---|
| `api/v1/inspections.py` | 855 lines | 462 | `upload_validation.py` (281: streaming, size, signature and image checks), `inspection_persistence.py` (238: transactions, artifacts) |
| `PartCapturePanel.tsx` | 1162 | 888 | `useReferenceFrameCapture.ts` (capture-session loop), `frameOverlay.ts` (pure drawing and mapping, tested), `cameraAccess.openCameraStream` |
| `NewInspectionPage.tsx` | 609 | 546 (after also adding the DXF-file feature) | `StepModulePanel.tsx`, `DrawingFilePanel.tsx` |

`inspections.py` re-exports the moved names, so existing imports and test patch points still work.

## 5. Tests

| Suite | Command | Before | After |
|---|---|---|---|
| Engine | `.venv/bin/python -m pytest -q tests` | 125 passed, 1 skipped | **138 passed, 1 skipped** (+3 fixed-scale alignment, +4 window, +6 validation metrics) |
| Backend + PostgreSQL | `PQC_TEST_DATABASE_URL=<pqc_run_test> .venv/bin/python -m pytest -q backend/tests` | 174 passed, 6 skipped (PostgreSQL not configured) | **201 passed, 0 skipped** (+11 auth, +7 measurement basis, +1 engine-reason, +1 DXF child process, +1 migration 0005) |
| Frontend unit | `npm test` | 32 | **47 passed, 0 failed** |
| Type check | `npx tsc --noEmit` | pass | pass |
| API types | `npm run gen:api:check` | — | up to date |
| Build | `vite build` | — | builds (an existing chunk-size warning remains) |
| Frontend e2e (real backend) | `VITE_INSPECTION_API_BASE_URL=http://127.0.0.1:8002 npm run test:e2e` | — | **5 passed** |

- The skipped engine test is the existing optional one (an environment-dependent skip).
- Test expectations changed (none weakened):
  - the table inventory now includes `auth_sessions`, and the migration head is 0005;
  - two UI header regexes now say "Ø or L×W";
  - the tilted fixed-scale floor is OK ≥ 6, set with a comment after the renderer fix; mirror and DEVIATES are
    still asserted absent.
- PostgreSQL tests ran on the test database `pqc_run_test` only. Before and after the run the live database
  `pqc_run` had 51 inspections at revision 0004; it was neither written nor migrated.

## 6. Integration status (Phase 2)

Browser runs used headless Chrome with the real Vite frontend (:3002) against a disposable backend (:8002) on
`pqc_run_test`. The scripts are in the session scratchpad.

| Link | Status | Evidence |
|---|---|---|
| Camera → browser preview | **Simulated only** (Chrome fake device playing a `.y4m`) | live 1280×720 and 1920×1080 video in `<video>` |
| Browser → backend capture session → auto-capture (A4 frame) | **Simulated only** | rectified 569×810 capture, scale `capture_calibration`, 0.362 mm/px |
| Upload (photo file, DXF file) → API | Verified (browser) | wrong file type explained; `box_rear.dxf` used, W1 shown with L×W |
| API → engine → PostgreSQL → result view | Verified (browser) | verdict, measurement basis, scale, 25-row feature table, annotated image |
| History | Verified (browser) | the new inspection is the top row with verdict and counts |
| Auth-required mode | Verified (browser) | redirect to /login, sign-up, inspect with token, images loaded with the token, sign-out clears the session, wrong password explained |
| Physical camera | **Not tested** | — |

## 7. Validation (Phase 3) — summary

Unique real images (n = 11); there is no held-out set, and all images were seen during development:
- identification 11/11;
- **false PASS 0**, false REJECT 0;
- defects: recall 1.00 on 3 positives, precision 0.25 because of spurious findings on good parts.

Measurement accuracy is **not verified**: there is no independent reference measurement. The procedure is
in VALIDATION_REPORT.md §6.

## 8. Remaining blockers

1. **No physical validation.** No CMM-measured reference parts, so no mm accuracy figure. Not testable in
   software.
2. **No physical camera test** of the capture pipeline.
3. **No approved tolerances**, so the system cannot PASS any part.
4. **Small, leaked evaluation set.** 11 unique real images, all used in development; no non-library part.
5. **False findings on good parts.** The box_rear window measures +0.7–0.95 mm, plus spurious hole findings
   on circular parts. Safe (they lead to NEEDS_REVIEW) but they cost precision.
6. **Auth off by default.** Turning it on is an operator decision (section 3). Migration 0005 is not applied
   to the live DB.
7. **Uncommitted work.** `inputs/` (user photos and manifest) is untracked; whether to commit it is undecided.

## 9. Estimates (updated)

| Area | Before | Now | Justification |
|---|---|---|---|
| Development | ~80 % | **~92 %** | Alignment mirror bug, window detection and sizing, guard band, measurement basis, DXF upload path, real authentication and the module splits are implemented and tested. Missing: approved-tolerance workflow, false-finding reduction on real photos. |
| Integration | ~85 % | **~92 %** | Every software link is verified in a real browser against a real backend and PostgreSQL, including auth mode. The camera links are verified only in simulation, and no physical camera was used, so 95 % is not claimed. |
| Validation | ~15 % | **~35 %** | Reproducible dataset → metrics pipeline (tested), confusion matrices, per-defect P/R/F1, verdict-safety table, leakage stated, measurement procedure written. Not 50 %: there is no independent measurement and no held-out set, and the defect evidence rests on 3 positives. These need physical work, not code. |

These are engineering judgements against the brief's targets (95 / 95 / 50). Development and integration are
close to target. The validation gap can only be closed by measured reference parts and a new held-out image
set.
