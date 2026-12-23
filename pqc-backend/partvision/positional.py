"""Feature presence and positional verification: the summary an operator reads first.

    PERFECT        every expected feature was found, every one is verified in its drawing position, nothing extra
                   was found, the independent pattern checks agree, and the comparison itself is trusted
    MISMATCH       on a trusted comparison: at least one feature missing, clearly out of position, clearly cut to
                   another size, an extra feature, or a hole pattern that is clearly off against the outline
    INCONCLUSIVE   the photo cannot decide: a feature's position is within the photo's uncertainty of its limit,
                   a feature is out of view / not checkable, the comparison is in doubt (unreliable alignment,
                   mirror image, ambiguous identification), ... A possible mismatch on an untrusted comparison is
                   INCONCLUSIVE too, never MISMATCH or PERFECT.

It only summarises the engine's evidence (partvision/drawing_check): it does not detect anything itself.

Position is judged on its own, separately from the feature's size (the engine's feature status mixes the two):
  hole, opening  centre distance from the drawing position (position_dev_mm) against the position tolerance,
                 with the guard band of the photo's position uncertainty (judge.guard_band):
                 clearly inside -> correct, clearly outside -> misplaced, in between -> uncertain
  contour        the median offset of its edge from the drawn edge (a shifted cut-out moves its whole edge)
Size is used for one thing only: a feature found in place but outside the engine's detection size tolerance
(`detected` false on a measured feature: e.g. a window cut much smaller) is a gross size difference, a MISMATCH.

Positions are not trusted just because the drawing was aligned onto the photo. The alignment is a robust joint fit
(outlier datums dropped: a single moved hole stays visible as a deviation), and two independent checks look at the
pattern as a whole (drawing_check/pattern.py): SPACING (every centre-to-centre distance, independent of where the
alignment put the pattern) and PATTERN (the hole pattern located against the outline alone). A pattern shifted,
rotated or scaled as a whole, which a joint fit would partly absorb, shows there. PERFECT needs both to be OK or
not applicable; a DEVIATES is a MISMATCH; a CAN'T VERIFY keeps the result INCONCLUSIVE.

Percentages are given only where they are a plain count over all expected features: detection % = detected /
expected and position % = verified correct / expected, and only when every expected feature was checked (none
out of view); otherwise they are None and the counts are shown instead.
"""
from __future__ import annotations

from typing import Any, Mapping

from .drawing_check.judge import guard_band

POSITION_RULE_VERSION = "position-check-2026-12-23.1"
PERFECT, MISMATCH, INCONCLUSIVE = "PERFECT", "MISMATCH", "INCONCLUSIVE"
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
    if kind == "contour":
        dev = _num(r.get("median_offset_mm"))
        u = _num(r.get("uncertainty_mm")) or _num(reg.get("uncertainty_edge_mm")) or 0.0
        if dev is None:
            return "uncertain", "its edge was not found well enough to locate it", None
    else:
        dev = _num(r.get("position_dev_mm"))
        if dev is None or "parallax" in note or "position n/a" in str(r.get("dimension_check") or ""):
            return "uncertain", "position not checkable from this photo (seen at an angle on a lower floor)", None
        if kind == "opening":
            u = _num(reg.get("uncertainty_edge_mm")) or 0.0
            fit, ppm = _num(r.get("fit_std_px")), _num(reg.get("px_per_mm"))
            if fit and ppm:
                u = max(u, fit / ppm)
        else:
            u = _num(reg.get("uncertainty_hole_position_mm")) or 0.0
    g = guard_band(dev, tol, u)
    if g == "OUT":
        return "misplaced", f"{abs(dev):.2f} mm from its drawing position (limit {tol:.2f} mm)", dev
    if g == "CLOSE":
        return "uncertain", (f"{abs(dev):.2f} mm from its drawing position: within the photo's uncertainty "
                             f"(+-{u:.2f} mm) of the {tol:.2f} mm limit"), dev
    if r.get("status") == "UNCERTAIN":
        return "uncertain", "weak edge fit: the feature is not measured reliably", dev
    if kind == "hole" and "not seen open" in note:
        return "uncertain", "a round edge is there, but not an open hole (plugged or not drilled?)", dev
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


def summarise(report: Mapping[str, Any], *, trusted: bool, doubts: list[str] | None = None) -> dict | None:
    """Positional summary of one drawing check (report: the engine report dict). trusted: the comparison itself
    is reliable (alignment accepted, no mirror / ambiguity). None when there is no drawing check."""
    drawing = report.get("drawing") if isinstance(report.get("drawing"), dict) else None
    if not drawing:
        return None
    reg = drawing.get("registration") if isinstance(drawing.get("registration"), dict) else {}
    results = [r for r in (drawing.get("results") or []) if isinstance(r, dict)]
    by_kind: dict[str, dict] = {}
    defects, uncertain, not_checked = [], [], []

    for r in results:
        kind = r.get("kind")
        if kind not in FEATURE_KINDS or r.get("of_hole"):
            continue  # outline, counterbore floors (ring), chamfer circles of a hole, pattern rows
        k = by_kind.setdefault(kind, dict(expected=0, detected=0, missing=0, not_checked=0, correct=0,
                                          misplaced=0, uncertain=0, wrong_size=0))
        k["expected"] += 1
        fid, status = str(r.get("id")), r.get("status")
        if status == "MISSING":
            k["missing"] += 1
            defects.append(dict(feature_id=fid, kind=kind, problem="missing",
                                detail="not found where the drawing places it"))
            continue
        if status not in _FOUND:
            k["not_checked"] += 1
            not_checked.append(dict(feature_id=fid, kind=kind, reason=str(r.get("note") or "not measured")[:160]))
            continue
        k["detected"] += 1
        pos, why, dev = _position(r, reg)
        k[pos] += 1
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

    pattern = []
    for r in results:
        if r.get("kind") == "pattern":
            st = r.get("status")
            pattern.append(dict(check=str(r.get("id")), status=st, note=str(r.get("note") or "")[:240]))
            if st == "DEVIATES":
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
                          "wrong_size")}
    totals["extra"] = len(extras)
    complete = totals["not_checked"] == 0
    totals["detection_pct"] = _pct(totals["detected"], expected) if complete else None
    totals["position_pct"] = _pct(totals["correct"], expected) if complete else None

    doubts = list(doubts or [])
    reasons = []
    if not expected:
        result = INCONCLUSIVE
        reasons.append("the drawing has no holes, openings or cut-outs to check")
    elif defects and trusted:
        result = MISMATCH
    elif defects:
        result = INCONCLUSIVE
        reasons.append("possible mismatch, but the comparison with the drawing is not trusted: "
                       + ("; ".join(doubts) or "the drawing alignment is not reliable"))
    elif not trusted:
        result = INCONCLUSIVE
        reasons.append("the comparison with the drawing is not trusted: "
                       + ("; ".join(doubts) or "the drawing alignment is not reliable"))
    elif not_checked or uncertain or totals["correct"] != expected:
        result = INCONCLUSIVE
    else:
        result = PERFECT
    if not_checked:
        reasons.append(f"{len(not_checked)} feature(s) could not be checked in this photo: "
                       + ", ".join(n["feature_id"] for n in not_checked[:12]))
    if uncertain:
        reasons.append(f"{len(uncertain)} check(s) the photo cannot decide: "
                       + ", ".join(u["feature_id"] for u in uncertain[:12]))
    if result == PERFECT:
        reasons.append(f"all {expected} expected features found and verified in position; no extra features; "
                       "pattern checks agree")
    return {
        "rule_version": POSITION_RULE_VERSION,
        "result": result,
        "trusted_comparison": bool(trusted),
        "by_kind": by_kind,
        "totals": totals,
        "defects": defects,
        "uncertain": uncertain,
        "not_checked": not_checked,
        "extras": extras,
        "pattern_checks": pattern,
        "summary": defect_sentence(defects) if defects else None,
        "reasons": reasons,
        "basis": ("positions relative to the drawing (the alignment scale); with a drawing-fitted scale a part that "
                  "is uniformly too large or too small is not detected"),
    }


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
