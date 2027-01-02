"""Feature presence and positional verification: the PRIMARY result of a drawing inspection.

    MATCHED        every expected feature was found and verified in its drawing position, nothing extra was found,
                   the independent pattern checks agree, and the comparison itself is trusted (100 % positioned)
    MISMATCH       on a trusted comparison: at least one CONFIRMED defect -- a feature missing, clearly out of
                   position, grossly another size (outside the detection tolerance), an extra feature, or a hole
                   pattern clearly off against the outline. The position % and the affected feature IDs are given.
    NEEDS_REVIEW   the photo cannot decide: a feature's position is within its uncertainty of its limit, a feature
                   is out of view / not checkable, the photo's mapping is not consistent with its measurement
                   precision, or the comparison is in doubt (unreliable alignment, mirror image, ambiguous
                   identification). A possible defect is NEEDS_REVIEW, never a confirmed MISMATCH.
(Reports written before rule 2026-12-28 used PERFECT / INCONCLUSIVE for MATCHED / NEEDS_REVIEW: LEGACY_RESULT.)

It only summarises the engine's evidence (partvision/drawing_check): it does not detect anything itself.

Each expected feature is in exactly one class:
    expected = correct + misplaced + uncertain + missing + not_checked;  detected = correct + misplaced + uncertain
Extras (features in the photo that are not in the drawing) are counted separately.

Position, separately from size (diameter / radius is not the primary result):
  hole, opening  deviation = centre distance from a reference fitted WITHOUT that feature (drawing_check/datum.py:
                 outline + the other measured features, weighted by their own measurement precision), against the
                 position tolerance with the guard band of that feature's own uncertainty (judge.guard_band):
                     deviation <= tol - u        correct
                     deviation >  tol + u        misplaced
                     otherwise                   uncertain (cannot decide)
                 u = 2 x sqrt(centre precision^2 + reference prediction error^2), independent of the deviations,
                 so scatter in the deviations never makes every feature uncertain.
  contour        its translation fitted from the edge offsets along the drawn normals (off_i = n_i . t + s; s,
                 a uniform offset, is size), with the uncertainty of that translation (drawing_check/features.
                 contour_position: per-point edge uncertainty through the normals' geometry, plus the reference's).
                 Reports before rule 2026-12-28.3 used the median edge offset against the per-point uncertainty,
                 which judged a contour 0.02 mm off as "within the uncertainty of the limit" and could not see a
                 sideways shift (+d on one side, -d on the other: median ~0).
  association    a hole found further from its place than the local search reaches is associated with its drawn
                 position by a global one-to-one assignment (drawing_check/assign.py) only when unambiguous: it is
                 then misplaced (one feature), not missing + extra.
Size is used for one thing only: a feature found in place but outside the engine's detection size tolerance is a
gross size difference (a MISMATCH, listed separately from the positional counts' meaning).

Positions are not trusted just because the drawing was aligned onto the photo: two independent checks look at the
pattern as a whole (drawing_check/pattern.py): SPACING and PATTERN. MATCHED needs both OK or not applicable; a
DEVIATES is a MISMATCH; a CAN'T VERIFY keeps the result NEEDS_REVIEW.

position_pct = correct / expected x 100 (each expected feature once), given only when every expected feature was
checked and the comparison is trusted; otherwise None (never a substituted 0) and the counts are shown instead.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Mapping

from .drawing_check.judge import guard_band

log = logging.getLogger(__name__)

POSITION_RULE_VERSION = "position-check-2026-12-28.3"
MATCHED, MISMATCH, NEEDS_REVIEW = "MATCHED", "MISMATCH", "NEEDS_REVIEW"
LEGACY_RESULT = {"PERFECT": MATCHED, "INCONCLUSIVE": NEEDS_REVIEW}  # results stored before rule 2026-12-28
FEATURE_KINDS = ("hole", "opening", "contour")       # drawing features with a position
KIND_LABEL = {"hole": "holes", "opening": "openings", "contour": "cut-outs", "other": "features"}
_FOUND = ("OK", "DETECTED", "DEVIATES", "CAN'T VERIFY", "UNCERTAIN")


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _pct(n, d):
    return None if not d else round(100.0 * n / d, 1)


def _position(r: Mapping[str, Any], reg: Mapping[str, Any]) -> tuple[str, str | None, float | None]:
    """(correct | misplaced | uncertain, reason, deviation mm) of one found feature."""
    kind, note = r.get("kind"), str(r.get("note") or "")
    tol = _num(r.get("pos_tol_mm"))
    if tol is None:
        return "uncertain", "no position tolerance", None
    contour_translation = kind == "contour" and _num(r.get("position_dev_mm")) is not None
    if kind == "contour" and contour_translation:
        # the contour's translation fitted from its edge offsets, with the uncertainty of that translation
        # (drawing_check/features.contour_position)
        dev = _num(r.get("position_dev_mm"))
        u = _num(r.get("position_uncertainty_mm")) or 0.0
    elif kind == "contour":
        # reports written before rule 2026-12-28.3: median edge offset against the per-point edge uncertainty
        dev = _num(r.get("median_offset_mm"))
        u = _num(r.get("uncertainty_mm")) or _num(reg.get("uncertainty_edge_mm")) or 0.0
        if dev is None:
            return "uncertain", "its edge was not found well enough to locate it", None
    else:
        dev = _num(r.get("position_dev_mm"))
        if dev is None or "parallax" in note or "position n/a" in str(r.get("dimension_check") or ""):
            return "uncertain", "position not checkable from this photo (seen at an angle on a lower floor)", None
        u_own = _num(r.get("position_uncertainty_mm"))  # per feature (datum.py); older reports: photo-wide value
        if kind == "opening":
            u = u_own if u_own is not None else (_num(reg.get("uncertainty_edge_mm")) or 0.0)
            fit, ppm = _num(r.get("fit_std_px")), _num(reg.get("px_per_mm"))
            if fit and ppm:
                u = max(u, fit / ppm)
        else:
            u = u_own if u_own is not None else (_num(reg.get("uncertainty_hole_position_mm")) or 0.0)
        # On a recess floor (another height than the face the drawing was fitted on) the photo position carries an
        # unknown height offset; with a weak wall fit as well, it cannot decide a misplacement (a clean fit can).
        if str(r.get("id")) in (reg.get("features_inside_recess") or []) and "weak wall fit" in note \
                and guard_band(dev, tol, u) != "OK":
            return "uncertain", (f"{abs(dev):.2f} mm from its drawing position, but it lies on the recess floor and "
                                 "its wall was fitted weakly: check it on the part"), dev
    g = guard_band(dev, tol, u)
    ref = reg.get("position_reference") if isinstance(reg.get("position_reference"), dict) else {}
    if g == "OUT" and (kind != "contour" or contour_translation) and ref.get("consistent") is False:
        return "uncertain", (f"{abs(dev):.2f} mm from its drawing position (limit {tol:.2f} mm), but the photo's "
                             "mapping does not fit within its measurement precision (consistency "
                             f"{ref.get('consistency_ratio')}): possible misplacement, check it on the part"), dev
    if g == "OUT":
        how = f" ({r['association']})" if str(r.get("association") or "").startswith("assigned") else ""
        return "misplaced", f"{abs(dev):.2f} mm from its drawing position (limit {tol:.2f} mm){how}", dev
    if g == "CLOSE":
        return "uncertain", (f"{abs(dev):.2f} mm from its drawing position: within the photo's uncertainty "
                             f"(+-{u:.2f} mm) of the {tol:.2f} mm limit"), dev
    if r.get("status") == "UNCERTAIN":
        return "uncertain", "weak edge fit: the feature is not measured reliably", dev
    if kind == "hole" and "not seen open" in note:
        return "uncertain", "a round edge is there, but not an open hole (plugged or not drilled?)", dev
    if r.get("status") == "CAN'T VERIFY" and "possible misplacement" in note:
        return "uncertain", note[:200], dev
    return "correct", None, dev


def _gross_size(r: Mapping[str, Any]) -> str | None:
    """A feature found in place but far from its drawn size (outside the engine's detection size tolerance)."""
    if r.get("detected") is not False:
        return None
    if r.get("kind") == "opening":
        L, W = _num(r.get("length_dev_mm")), _num(r.get("width_dev_mm"))
        if L is not None and W is not None:
            return f"cut to another size (length {L:+.2f} mm, width {W:+.2f} mm)"
    if r.get("kind") == "hole":
        d = _num(r.get("diameter_dev_mm"))
        if d is not None:
            return f"another size (diameter {d:+.2f} mm)"
    return None


def summarise(report: Mapping[str, Any], *, trusted: bool, doubts: list[str] | None = None,
              blockers: list[str] | None = None) -> dict | None:
    """Positional summary of one drawing check (report: the engine report dict). trusted: the comparison itself
    is reliable (alignment accepted, no mirror / ambiguity). blockers: reasons that keep a clean result from
    PERFECT without casting doubt on the positions (e.g. absolute size not verified); defects still MISMATCH.
    None when there is no drawing check."""
    drawing = report.get("drawing") if isinstance(report.get("drawing"), dict) else None
    if not drawing:
        return None
    reg = drawing.get("registration") if isinstance(drawing.get("registration"), dict) else {}
    results = [r for r in (drawing.get("results") or []) if isinstance(r, dict)]
    by_kind: dict[str, dict] = {}
    defects, uncertain, not_checked, features = [], [], [], []

    for r in results:
        kind = r.get("kind")
        if kind not in FEATURE_KINDS or r.get("of_hole"):
            continue  # outline, counterbore floors (ring), chamfer circles of a hole, pattern rows
        k = by_kind.setdefault(kind, dict(expected=0, detected=0, missing=0, not_checked=0, correct=0,
                                          misplaced=0, uncertain=0, wrong_size=0, cannot_decide=0))
        k["expected"] += 1
        fid, status = str(r.get("id")), r.get("status")
        tol = _num(r.get("pos_tol_mm"))
        if status == "MISSING":
            k["missing"] += 1
            defects.append(dict(feature_id=fid, kind=kind, problem="missing",
                                detail="not found where the drawing places it"))
            features.append(dict(feature_id=fid, kind=kind, position="missing", presence="missing", deviation_mm=None,
                                 limit_mm=tol, uncertainty_mm=None, reason="not found where the drawing places it"))
            continue
        if r.get("presence") == "cannot_decide":
            # neither found nor shown absent (hole-scale structure at its place): never MISSING, never correct
            k["not_checked"] += 1
            k["cannot_decide"] += 1
            why = "presence cannot be decided from this photo: " + str(r.get("note") or "")[:200]
            not_checked.append(dict(feature_id=fid, kind=kind, reason=why))
            features.append(dict(feature_id=fid, kind=kind, position="not_checked", presence="cannot_decide",
                                 deviation_mm=None, limit_mm=tol, uncertainty_mm=None, reason=why))
            continue
        if status not in _FOUND:
            k["not_checked"] += 1
            not_checked.append(dict(feature_id=fid, kind=kind, reason=str(r.get("note") or "not measured")[:160]))
            features.append(dict(feature_id=fid, kind=kind, position="not_checked", presence=None, deviation_mm=None,
                                 limit_mm=tol, uncertainty_mm=None, reason=not_checked[-1]["reason"]))
            continue
        k["detected"] += 1
        pos, why, dev = _position(r, reg)
        k[pos] += 1
        u_f = _num(r.get("position_uncertainty_mm"))
        if kind == "contour" and u_f is None:
            u_f = _num(r.get("uncertainty_mm"))  # reports before rule 2026-12-28.3
        features.append(dict(feature_id=fid, kind=kind, position=pos, presence="found",
                             deviation_mm=None if dev is None else round(abs(dev), 3), limit_mm=tol,
                             uncertainty_mm=None if u_f is None else round(u_f, 3), reason=why))
        if pos == "misplaced":
            defects.append(dict(feature_id=fid, kind=kind, problem="misplaced", detail=why,
                                deviation_mm=None if dev is None else round(abs(dev), 3)))
        elif pos == "uncertain":
            uncertain.append(dict(feature_id=fid, kind=kind, reason=why))
        size = _gross_size(r)
        if size:
            k["wrong_size"] += 1
            defects.append(dict(feature_id=fid, kind=kind, problem="wrong_size", detail=size))

    extras = []
    for r in results:
        if r.get("status") == "UNKNOWN":
            m = r.get("measured") if isinstance(r.get("measured"), dict) else {}
            kind = "hole" if r.get("shape") == "round" else "other"
            extras.append(dict(feature_id=str(r.get("id")), kind=kind, size_mm=_num(m.get("size")),
                               at_mm=[_num(m.get("x")), _num(m.get("y"))]))
            defects.append(dict(feature_id=str(r.get("id")), kind=kind, problem="extra",
                                detail=f"{'a round' if kind == 'hole' else 'a'} feature not in the drawing"
                                       + (f", about {m['size']:.1f} mm" if _num(m.get("size")) else "")))

    surface_marks = []
    for r in results:
        if r.get("kind") == "unknown" and r.get("surface_mark"):
            m = r.get("measured") if isinstance(r.get("measured"), dict) else {}
            ev = r.get("physical_evidence") if isinstance(r.get("physical_evidence"), dict) else {}
            surface_marks.append(dict(feature_id=str(r.get("id")), size_mm=_num(m.get("size")),
                                      at_mm=[_num(m.get("x")), _num(m.get("y"))],
                                      reason="; ".join(ev.get("reasons") or []) or None))
            uncertain.append(dict(feature_id=str(r.get("id")), kind="surface_mark",
                                  reason="stands out from the surface but shows no physical wall (stain, "
                                         "discolouration?): not counted as an extra feature; check it on the part"))

    pattern = []
    for r in results:
        if r.get("kind") == "pattern":
            st = r.get("status")
            pattern.append(dict(check=str(r.get("id")), status=st, note=str(r.get("note") or "")[:240]))
            ref_ = reg.get("position_reference") if isinstance(reg.get("position_reference"), dict) else {}
            if st == "DEVIATES" and ref_.get("consistent") is False:
                uncertain.append(dict(feature_id=str(r.get("id")), kind="pattern",
                                      reason="pattern off on a photo whose mapping does not fit within its "
                                             "measurement precision: possible, not confirmed: "
                                             + str(r.get("note") or "")[:180]))
            elif st == "DEVIATES":
                what = "hole-to-hole distances" if r.get("id") == "SPACING" else "hole pattern against the outline"
                defects.append(dict(feature_id=str(r.get("id")), kind="pattern", problem="pattern",
                                    detail=f"{what}: " + str(r.get("note") or "")[:200]))
            elif st == "CAN'T VERIFY":
                uncertain.append(dict(feature_id=str(r.get("id")), kind="pattern",
                                      reason="pattern check within the photo's uncertainty: "
                                             + str(r.get("note") or "")[:200]))

    for kind, k in by_kind.items():
        complete = k["not_checked"] == 0
        k["extra"] = sum(e["kind"] == kind for e in extras)
        k["detection_pct"] = _pct(k["detected"], k["expected"]) if complete else None
        k["position_pct"] = _pct(k["correct"], k["expected"]) if complete else None
    expected = sum(k["expected"] for k in by_kind.values())
    totals = {key: sum(k[key] for k in by_kind.values())
              for key in ("expected", "detected", "missing", "not_checked", "correct", "misplaced", "uncertain",
                          "wrong_size", "cannot_decide")}
    totals["extra"] = len(extras)
    complete = totals["not_checked"] == 0
    totals["detection_pct"] = _pct(totals["detected"], expected) if complete else None
    totals["position_pct"] = _pct(totals["correct"], expected) if complete and trusted else None

    doubts = list(doubts or [])
    reasons = []
    ref = reg.get("position_reference") if isinstance(reg.get("position_reference"), dict) else {}
    if not expected:
        result = NEEDS_REVIEW
        reasons.append("the drawing has no holes, openings or cut-outs to check")
    elif defects and trusted:
        result = MISMATCH
    elif defects:
        result = NEEDS_REVIEW
        reasons.append("possible mismatch, but the comparison with the drawing is not trusted: "
                       + ("; ".join(doubts) or "the drawing alignment is not reliable"))
    elif not trusted:
        result = NEEDS_REVIEW
        reasons.append("the comparison with the drawing is not trusted: "
                       + ("; ".join(doubts) or "the drawing alignment is not reliable"))
    elif not_checked or uncertain or totals["correct"] != expected:
        result = NEEDS_REVIEW
    elif blockers:
        result = NEEDS_REVIEW
    else:
        result = MATCHED
    for b in blockers or []:
        reasons.append("not confirmed MATCHED: " + b)
    if ref.get("consistent") is False:
        reasons.append(f"the photo's mapping does not fit within its measurement precision (consistency "
                       f"{ref.get('consistency_ratio')} > {ref.get('max_consistency_ratio')}): positions beyond "
                       "their limits are reported as possible, not confirmed, misplacements")
    if trusted and not complete:
        reasons.append("no position percentage: not every expected feature could be checked")
    if not_checked:
        reasons.append(f"{len(not_checked)} feature(s) could not be checked in this photo: "
                       + ", ".join(n["feature_id"] for n in not_checked[:12]))
    if uncertain:
        reasons.append(f"{len(uncertain)} check(s) the photo cannot decide: "
                       + ", ".join(u["feature_id"] for u in uncertain[:12]))
    if result == MATCHED:
        reasons.append(f"all {expected} expected features found and verified in position; no extra features; "
                       "pattern checks agree")
    capture = capture_quality(reg, results)
    _diagnostic_log(report, reg, results, features, result, reasons)
    return {
        "rule_version": POSITION_RULE_VERSION,
        "result": result,
        "trusted_comparison": bool(trusted),
        "confirmed": bool(trusted and result != NEEDS_REVIEW),
        "affected_features": sorted({d["feature_id"] for d in defects}
                                    | {u["feature_id"] for u in uncertain} | {n["feature_id"] for n in not_checked}),
        "features": features,
        "reference": {k_: ref.get(k_) for k_ in ("model", "datums", "outlier_datums", "outline_used",
                                                 "consistency_ratio", "consistent", "coverage_k", "rule")}
        if ref else None,
        "by_kind": by_kind,
        "totals": totals,
        "defects": defects,
        "uncertain": uncertain,
        "not_checked": not_checked,
        "extras": extras,
        "surface_marks": surface_marks,
        "capture_quality": capture,
        "pattern_checks": pattern,
        "summary": defect_sentence(defects) if defects else None,
        "reasons": reasons,
        "basis": ("positions relative to the drawing (the alignment scale); with a drawing-fitted scale a part that "
                  "is uniformly too large or too small is not detected"),
    }


def _diagnostics_on() -> bool:
    if os.environ.get("PQC_POSITION_DIAGNOSTICS", "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    try:
        from .config import C
        return bool(C.get("drawing_check", {}).get("position_reference", {}).get("diagnostic_log", False))
    except Exception:  # noqa: BLE001 - diagnostics must never break a summary
        return False


def positioning_diagnostics(report: Mapping[str, Any], reg: Mapping[str, Any], results: list[Mapping[str, Any]],
                            features: list[Mapping[str, Any]], result: str, reasons: list[str]) -> dict:
    """The POSITIONING_VALIDATION record: how each position was obtained and judged (no image or file path)."""
    T = reg.get("transform_px_from_mm") if isinstance(reg.get("transform_px_from_mm"), dict) else {}
    ref = reg.get("position_reference") if isinstance(reg.get("position_reference"), dict) else {}
    by_id = {str(r.get("id")): r for r in results}
    rows = []
    for f in features:
        r = by_id.get(str(f.get("feature_id")), {})
        dev, tol, u = f.get("deviation_mm"), f.get("limit_mm"), f.get("uncertainty_mm")
        cond = None
        if isinstance(dev, (int, float)) and isinstance(tol, (int, float)) and isinstance(u, (int, float)):
            cond = (f"|dev| {dev:.3f} <= tol-u {tol - u:.3f}: correct" if dev <= tol - u else
                    f"|dev| {dev:.3f} > tol+u {tol + u:.3f}: out" if dev > tol + u else
                    f"tol-u {tol - u:.3f} < |dev| {dev:.3f} <= tol+u {tol + u:.3f}: cannot decide")
        rows.append({"id": f.get("feature_id"), "kind": f.get("kind"), "presence": f.get("presence"),
                     "expected_mm": r.get("nominal"), "measured_mm": r.get("measured"),
                     "reference": r.get("position_reference"), "deviation_mm": dev, "uncertainty_mm": u,
                     "limit_mm": tol, "condition": cond, "result": f.get("position"), "reason": f.get("reason")})
    size = report.get("image_size_wh")
    return {
        "rule": POSITION_RULE_VERSION,
        "image_size_wh": size,
        "detection_scale": report.get("detection_scale"),
        "coordinate_system": ("drawing mm (DXF x, -y: y down like the photo) -> photo px (origin top-left, y down) "
                              "by the fitted transform"),
        "transform": "homography" if "H" in T else ("similarity" if "A" in T else None),
        "px_per_mm": reg.get("px_per_mm"),
        "scale_source": reg.get("scale_source"),
        "mirror": reg.get("mirror"),
        "reference_model": ref.get("model"),
        "consistency_ratio": ref.get("consistency_ratio"),
        "consistent": ref.get("consistent"),
        "features": rows,
        "result": result,
        "reasons": reasons,
    }


def _diagnostic_log(report, reg, results, features, result, reasons) -> None:
    if not _diagnostics_on():
        return
    try:
        rec = positioning_diagnostics(report, reg, results, features, result, reasons)
        log.info("POSITIONING_VALIDATION %s", json.dumps(rec, default=str, separators=(",", ":")))
    except Exception:  # noqa: BLE001 - diagnostics must never break a summary
        log.exception("POSITIONING_VALIDATION record could not be built")


def capture_quality(reg: Mapping[str, Any], results: list[Mapping[str, Any]]) -> dict:
    """How far this photo's geometry limits the positional comparison, from what the alignment measured (no
    threshold of its own: the consistency gate is datum.py's, the scale conflict the alignment's fixed-scale check):
    the mapping model, whether the photo's mapping fits within its precision, the face-height scale conflict,
    features whose position is hidden by parallax (lower floor seen at an angle) and holes whose presence cannot be
    decided. warnings: plain sentences for the operator; [] when nothing limits the comparison."""
    T = reg.get("transform_px_from_mm") if isinstance(reg.get("transform_px_from_mm"), dict) else {}
    model = None if not T else ("homography" if "H" in T else "similarity")
    ref = reg.get("position_reference") if isinstance(reg.get("position_reference"), dict) else {}
    chk = reg.get("fixed_scale_check") if isinstance(reg.get("fixed_scale_check"), dict) else {}
    conflict = _num(chk.get("fitted_vs_fixed_pct")) if chk.get("used") == "fitted" else None
    parallax = sorted(str(r.get("id")) for r in results if r.get("kind") in FEATURE_KINDS
                      and "parallax" in str(r.get("note") or ""))
    undecided = sorted(str(r.get("id")) for r in results if r.get("presence") == "cannot_decide")
    recess = [str(x) for x in reg.get("features_inside_recess") or []]
    w = []
    if ref.get("consistent") is False:
        w.append(f"the photo's mapping does not fit within its measurement precision (consistency "
                 f"{ref.get('consistency_ratio')}): misplacements cannot be confirmed from this photo")
    if conflict is not None:
        w.append(f"the part appears {conflict:+.1f}% larger than at the capture scale: its face is above the A4 sheet "
                 "(part height not entered) or the part is not to drawing size; absolute size is not verified")
    if parallax:
        w.append(f"{', '.join(parallax)}: on a lower floor and shifted by the viewing angle (parallax): position not "
                 "checkable from this photo")
    if undecided:
        w.append(f"{', '.join(undecided)}: presence cannot be decided from this photo")
    if model == "similarity" and recess:
        w.append("a flat similarity mapping was used (the perspective fit was not accepted): features at other "
                 "heights (" + ", ".join(recess) + ") may be shifted by the viewing angle")
    return {"model": model, "consistency_ratio": ref.get("consistency_ratio"), "consistent": ref.get("consistent"),
            "scale_conflict_pct": conflict, "features_other_height": recess, "parallax_features": parallax,
            "presence_undecided": undecided, "warnings": w}


def defect_sentence(defects: list[dict]) -> str:
    """'One hole is incorrectly positioned (H7); 1 extra feature (U1).'"""
    words = {1: "One", 2: "Two", 3: "Three"}
    parts = []
    for problem, verb in (("missing", "missing"), ("misplaced", "incorrectly positioned"),
                          ("wrong_size", "a different size"), ("extra", "extra"), ("pattern", "off")):
        ds = [d for d in defects if d["problem"] == problem]
        if not ds:
            continue
        ids = ", ".join(d["feature_id"] for d in ds[:8]) + (" ..." if len(ds) > 8 else "")
        if problem == "extra":
            parts.append(f"{words.get(len(ds), len(ds))} extra feature{'s' if len(ds) > 1 else ''} not in the "
                         f"drawing ({ids})")
            continue
        if problem == "pattern":
            for d in ds:
                parts.append("Hole-to-hole distances do not match the drawing (SPACING)" if d["feature_id"] == "SPACING"
                             else f"The hole pattern is off against the outline ({d['feature_id']})")
            continue
        kinds = {d["kind"] for d in ds}
        noun = KIND_LABEL[kinds.pop()] if len(kinds) == 1 else "features"
        n = len(ds)
        noun = noun[:-1] if n == 1 and noun.endswith("s") else noun
        parts.append(f"{words.get(n, n)} {noun} {'is' if n == 1 else 'are'} {verb} ({ids})")
    return "; ".join(parts) + "."
