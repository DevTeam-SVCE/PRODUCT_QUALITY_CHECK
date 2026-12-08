"""Overall QC verdict, tolerance sources and scale sources: the backend is the only authority for these.

Verdicts (Inspection.result_status):
    PASS            every required feature verified within an approved tolerance, on reliable drawing alignment,
                    with an independently calibrated and validated scale
    REJECT          at least one required feature is a reliably confirmed MISSING or DEVIATES
    NEEDS_REVIEW    anything in between: weak alignment, uncertain measurements, missing/unapproved tolerance,
                    a scale that is not independently calibrated, unexpected features, ...
    DETECTION_ONLY  photo-only inspection: no engineering drawing / dimensional reference

The engine's feature statuses are evidence, never a verdict on their own: DETECTED (present, dimension not
verified) never counts towards PASS. Inspections stored before this rule existed keep result_status NULL
("not evaluated"); nothing is back-filled.

Phase 0 has no parts library yet, so every feature of the submitted drawing is treated as required.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

RULE_VERSION = "qc-verdict-2026-12-08.1"  # .1 -> 12-08: chamfer circles judged with their hole

PASS = "PASS"
REJECT = "REJECT"
NEEDS_REVIEW = "NEEDS_REVIEW"
DETECTION_ONLY = "DETECTION_ONLY"
VERDICTS = (PASS, REJECT, NEEDS_REVIEW, DETECTION_ONLY)
NOT_EVALUATED = "NOT_EVALUATED"  # query value for inspections without a stored verdict

# --- tolerance sources ---------------------------------------------------------------------------------------
# Normalised names (API + DB). Only the approved ones can support PASS or a confirmed DEVIATES.
TOL_DRAWING_SPEC = "drawing_specification"   # stated in the submitted drawing file itself
TOL_PARTS_LIBRARY = "parts_library"          # approved in the parts-library sidecar of a library drawing
TOL_ENGINEER_OVERRIDE = "engineer_override"  # the API's tol / pos_tol options: explicit, but NOT an approval
TOL_DEFAULT = "default_experimental"         # engine default (config tolerance.default_mm): nobody stated one
APPROVED_TOLERANCE_SOURCES = frozenset({TOL_DRAWING_SPEC, TOL_PARTS_LIBRARY})

_ENGINE_TOL_SOURCES = {"drawing_spec": TOL_DRAWING_SPEC, "parts_library": TOL_PARTS_LIBRARY, "request": TOL_ENGINEER_OVERRIDE, "default": TOL_DEFAULT}

# --- scale sources -------------------------------------------------------------------------------------------
SCALE_CAPTURE = "capture_calibration"   # A4 reference-frame capture, verified against the uploaded image
SCALE_MANUAL = "manual_entry"           # mm_per_px / known_mm typed or edited by a person
SCALE_DRAWING_FIT = "drawing_fit"       # fitted by aligning the drawing onto the photo (not independent)
SCALE_NONE = "none"                     # no scale: image measurements are in pixels
SCALE_SOURCES = (SCALE_CAPTURE, SCALE_MANUAL, SCALE_DRAWING_FIT, SCALE_NONE)

# --- per-feature QC status -----------------------------------------------------------------------------------
F_VERIFIED = "VERIFIED"                  # OK within an approved tolerance
F_CONFIRMED_DEFECT = "CONFIRMED_DEFECT"  # reliably confirmed MISSING / DEVIATES
F_NOT_CONFIGURED = "NOT_CONFIGURED"      # no approved tolerance for this feature
F_NEEDS_REVIEW = "NEEDS_REVIEW"          # evidence insufficient / uncertain
F_UNEXPECTED = "UNEXPECTED_FEATURE"      # found on the part, not in the drawing


def tolerance_source(engine_source: str | None) -> str:
    """Engine tol_source -> normalised name. Unknown / missing (e.g. engine output before tolerance tagging)
    counts as default_experimental: never as approved."""
    return _ENGINE_TOL_SOURCES.get(engine_source or "", TOL_DEFAULT)


def feature_tolerance_source(result: Mapping[str, Any]) -> str:
    """The weaker of the size and position tolerance sources of one engine result."""
    sources = [tolerance_source(result.get("tol_source"))]
    if "pos_tol_source" in result:
        sources.append(tolerance_source(result.get("pos_tol_source")))
    for weakest in (TOL_DEFAULT, TOL_ENGINEER_OVERRIDE, TOL_PARTS_LIBRARY, TOL_DRAWING_SPEC):
        if weakest in sources:
            return weakest
    return TOL_DEFAULT


def _finite(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(value) else None


# --- scale ---------------------------------------------------------------------------------------------------

def resolve_scale(options: Mapping[str, Any], has_drawing: bool, capture: Mapping[str, Any] | None,
                  capture_reference: Mapping[str, Any] | None) -> tuple[float | None, dict]:
    """Decide the scale source before the engine runs.

    capture: verified capture evidence (CaptureEvidence.as_dict()) whose rectified image is byte-identical to the
    uploaded image, or None. capture_reference: what the client claimed (ids + why it could not be verified).
    Returns (mm_per_px to give the engine or None, scale dict without the engine's result yet)."""
    requested = _finite(options.get("mm_per_px"))
    issues: list[str] = []
    info: dict[str, Any] = {"capture": None, "issues": issues}
    if capture_reference and capture is None:
        issues.append("capture reference could not be verified: " + str(capture_reference.get("reason")))
        info["capture"] = {"verified": False, **{k: capture_reference.get(k) for k in ("session_id", "capture_id")}}
    if capture is not None:
        cap_scale = float(capture["mm_per_px"])
        info["capture"] = {"verified": True, **dict(capture)}
        if requested is None or math.isclose(requested, cap_scale, rel_tol=1e-9, abs_tol=0.0):
            validated = bool(capture.get("lens_calibrated")) and not capture.get("manual") \
                and not capture.get("failing_checks_at_capture")
            if not capture.get("lens_calibrated"):
                issues.append("lens not calibrated: assumed camera model, no distortion correction")
            if capture.get("manual"):
                issues.append("manual capture: the automatic capture checks did not all pass")
            if capture.get("failing_checks_at_capture"):
                issues.append("checks failing at capture: " + ", ".join(capture["failing_checks_at_capture"]))
            info.update(source=SCALE_CAPTURE, mm_per_px=cap_scale, independent=True, validated=validated)
            return cap_scale, info
        issues.append(f"mm_per_px {requested:g} differs from the capture calibration {cap_scale:g}: "
                      "treated as a manual entry")
    if requested is not None:
        info.update(source=SCALE_MANUAL, mm_per_px=requested, independent=False, validated=False)
        issues.append("manually entered mm_per_px")
        return requested, info
    if options.get("known_mm"):
        info.update(source=SCALE_MANUAL, mm_per_px=None, independent=False, validated=False)
        issues.append("scale from manually entered known dimensions (known_mm)")
        return None, info
    if has_drawing:
        info.update(source=SCALE_DRAWING_FIT, mm_per_px=None, independent=False, validated=False)
        issues.append("scale fitted from the drawing itself: a uniformly oversized or undersized part would fit")
        return None, info
    info.update(source=SCALE_NONE, mm_per_px=None, independent=False, validated=False)
    return None, info


def finish_scale(scale: dict, report: Mapping[str, Any]) -> dict:
    """Add what the engine actually used: effective mm/px, the engine's own scale description and units."""
    scale = dict(scale)
    drawing = report.get("drawing") if isinstance(report.get("drawing"), dict) else None
    reg = drawing.get("registration") if drawing and isinstance(drawing.get("registration"), dict) else {}
    engine_mm = _finite(report.get("mm_per_px"))
    px_per_mm = _finite(reg.get("px_per_mm"))
    if scale.get("mm_per_px") is None:
        if scale["source"] == SCALE_DRAWING_FIT and px_per_mm:
            scale["mm_per_px"] = 1.0 / px_per_mm
        elif engine_mm is not None:
            scale["mm_per_px"] = engine_mm
    scale["engine_scale_from"] = report.get("scale_from") if isinstance(report.get("scale_from"), str) else None
    if drawing is not None:
        scale["drawing_alignment_px_per_mm"] = px_per_mm
    # units of what the API returns for this inspection
    scale["units"] = {
        "feature_results": "mm (drawing coordinates)" if drawing is not None else None,
        "image_dims": "px",
        "image_dims_mm_available": scale["source"] != SCALE_NONE and scale.get("mm_per_px") is not None,
    }
    return scale


# --- alignment -----------------------------------------------------------------------------------------------

def alignment_from_report(report: Mapping[str, Any]) -> dict:
    a = report.get("alignment_assessment")
    if not isinstance(a, dict) or not a.get("evaluated"):
        reason = (a or {}).get("error") if isinstance(a, dict) else None
        return {"evaluated": False, "reliable": False,
                "reason": "drawing alignment was not assessed" + (f" ({reason})" if reason else "")}
    return dict(a)


# --- verdict -------------------------------------------------------------------------------------------------

def _feature(result: Mapping[str, Any], *, alignment_ok: bool, scale: Mapping[str, Any]) -> dict:
    fid = str(result.get("id") or result.get("feature_id") or "?")
    status = str(result.get("status") or "")
    dim = str(result.get("dimension_check") or "")
    tol_src = feature_tolerance_source(result)
    approved = tol_src in APPROVED_TOLERANCE_SOURCES
    out = {"feature_id": fid, "status": status, "dimension_check": dim or None, "tolerance_source": tol_src}

    def done(qc, reason):
        out.update(qc_status=qc, reason=reason)
        return out

    if status == "UNKNOWN":
        return done(F_UNEXPECTED, "feature on the part that the drawing does not have")
    if status == "MISSING" and dim == "MISSING":
        if not alignment_ok:
            return done(F_NEEDS_REVIEW, "reported missing, but the drawing alignment is not reliable")
        return done(F_CONFIRMED_DEFECT, "missing: no edge or contrast where the drawing places it")
    if dim == "DEVIATES" and status in ("DEVIATES", "DETECTED"):
        if not approved:
            return done(F_NOT_CONFIGURED if tol_src == TOL_DEFAULT else F_NEEDS_REVIEW,
                        f"outside a tolerance that is not approved ({tol_src})")
        if not alignment_ok:
            return done(F_NEEDS_REVIEW, "outside tolerance, but the drawing alignment is not reliable")
        if scale.get("source") in (SCALE_MANUAL, SCALE_NONE):
            return done(F_NEEDS_REVIEW, f"outside tolerance, but the scale is {scale.get('source')}")
        if scale.get("source") == SCALE_CAPTURE and not scale.get("validated"):
            return done(F_NEEDS_REVIEW, "outside tolerance, but the capture calibration is not validated")
        if scale.get("source") == SCALE_DRAWING_FIT and fid == "outline":
            return done(F_NEEDS_REVIEW, "outline size deviates, but the scale was fitted to that outline")
        return done(F_CONFIRMED_DEFECT, "outside the approved tolerance beyond the photo uncertainty")
    if status == "OK" and dim == "OK":
        if not approved:
            return done(F_NOT_CONFIGURED if tol_src == TOL_DEFAULT else F_NEEDS_REVIEW,
                        f"within a tolerance that is not approved ({tol_src})")
        return done(F_VERIFIED, "within the approved tolerance")
    reasons = {
        "DETECTED": "present, but its dimension is not verified",
        "NOT MEASURED": "not measurable from the photo (visual check)",
        "CAN'T VERIFY": "within the photo uncertainty of the tolerance limit",
        "UNCERTAIN": "too little of the edge is visible to judge",
        "DEVIATES": "reported deviating, but the dimension check is not conclusive",
        "MISSING": "reported missing, but the dimension check is not conclusive",
    }
    return done(F_NEEDS_REVIEW, reasons.get(status, f"engine status {status or 'none'}") +
                (f" (dimension check: {dim})" if dim and status not in ("NOT MEASURED",) else ""))


def evaluate(report: Mapping[str, Any], *, has_drawing: bool, scale: Mapping[str, Any]) -> dict:
    """The overall QC verdict of one completed inspection, with its reasons and per-feature evaluation."""
    base = {"rule_version": RULE_VERSION, "required_features": "all drawing features (no parts library yet)"}
    if not has_drawing:
        return {**base, "verdict": DETECTION_ONLY, "features": [], "alignment": None,
                "reasons": ["photo-only inspection: no engineering drawing or dimensional reference"]}
    drawing = report.get("drawing") if isinstance(report.get("drawing"), dict) else {}
    results = [r for r in (drawing.get("results") or []) if isinstance(r, dict)]
    alignment = alignment_from_report(report)
    alignment_ok = bool(alignment.get("reliable"))
    features = [_feature(r, alignment_ok=alignment_ok, scale=scale) for r in results]
    # A chamfer/counterbore circle drawn around a hole (engine result "of_hole") is not measurable on its own: the
    # hole's size is judged against the range up to that circle, so the circle shares the hole's evidence.
    by_id = {f["feature_id"]: f for f in features}
    for r, f in zip(results, features):
        parent = by_id.get(str(r.get("of_hole") or ""))
        if parent is not None and f["status"] == "NOT MEASURED":
            if parent["qc_status"] == F_VERIFIED:
                f.update(qc_status=F_VERIFIED, reason=f"chamfer/counterbore circle of {parent['feature_id']}, "
                                                      f"verified with it")
            else:
                f.update(qc_status=F_NEEDS_REVIEW, reason=f"chamfer/counterbore circle of {parent['feature_id']}, "
                                                          f"judged with it ({parent['qc_status']})")
    counts: dict[str, int] = {}
    for f in features:
        counts[f["qc_status"]] = counts.get(f["qc_status"], 0) + 1
    reasons: list[str] = []
    defects = [f for f in features if f["qc_status"] == F_CONFIRMED_DEFECT]
    if not results:
        verdict = NEEDS_REVIEW
        reasons.append("the drawing check produced no feature results")
    elif defects:
        verdict = REJECT
        reasons += [f"{f['feature_id']}: {f['reason']}" for f in defects]
    else:
        verdict = PASS
        if not alignment_ok:
            verdict = NEEDS_REVIEW
            reasons.append("drawing alignment not reliable: " + "; ".join(
                alignment.get("failed_criteria") or [alignment.get("reason") or "not assessed"]))
        if not (scale.get("source") == SCALE_CAPTURE and scale.get("validated")):
            verdict = NEEDS_REVIEW
            reasons.append(f"scale not independently calibrated and validated (source: {scale.get('source')}"
                           + (f"; {'; '.join(scale.get('issues') or [])}" if scale.get("issues") else "") + ")")
        pending = [f for f in features if f["qc_status"] != F_VERIFIED]
        if pending:
            verdict = NEEDS_REVIEW
            for status in (F_NOT_CONFIGURED, F_UNEXPECTED, F_NEEDS_REVIEW):
                ids = [f["feature_id"] for f in pending if f["qc_status"] == status]
                if ids:
                    reasons.append(f"{len(ids)} feature(s) {status}: {', '.join(ids[:12])}"
                                   + (" ..." if len(ids) > 12 else ""))
        if verdict == PASS:
            reasons.append(f"all {len(features)} drawing features verified within approved tolerances")
    return {**base, "verdict": verdict, "reasons": reasons, "feature_counts": counts,
            "alignment": alignment, "features": features}
