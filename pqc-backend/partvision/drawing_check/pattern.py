"""Pattern-level checks of the drawing check: centre-to-centre spacing and the hole pattern against the outline.

The per-feature checks judge every hole against the alignment, and that alignment is fitted on the same holes
(they are datums of the joint fit). A hole pattern that is shifted, rotated or scaled as a whole is therefore
partly absorbed by the fit and shows only as small, similar deviations on every hole. Two checks here look at
the pattern as a whole instead:

  SPACING  every centre-to-centre distance between two measured holes, nominal vs measured (independent of
           where the alignment put the pattern). Guard band as everywhere: OK / CAN'T VERIFY / DEVIATES with the
           photo's hole-position uncertainty x sqrt(2).
  PATTERN  the hole pattern located against the OUTLINE alone: the measured outline edge (in drawing mm) is
           fitted on its own (similarity), the measured hole centres are expressed in that outline datum, and a
           similarity fit of nominal -> measured centres gives the pattern's shift, rotation and scale relative
           to the outline. Each is judged as the displacement it causes at the outermost hole.

A check the drawing itself cannot support (fewer holes on the drawing than it needs) is not applicable and is not
listed. Nothing is reported as checked when the photo cannot support it: fewer than `min_holes` positioned holes, holes on
a recess floor (parallax), or an outline that sits at another height than the holes (the outline then has its own
alignment and its position relative to the holes is unknown). A round outline has no rotational datum, so the
pattern rotation is not judged for it. Under a perspective (homography) fit on the holes, the spacing is fitted
too; that is reported with the result.
"""
import math

import numpy as np

from .common import _k
from .edges import _normals
from .judge import guard_band
from .transform import Proj, fit_similarity

_RANK = {"OK": 0, "NOT MEASURED": 1, "CAN'T VERIFY": 2, "DEVIATES": 3}
_GUARD = {"OK": "OK", "CLOSE": "CAN'T VERIFY", "OUT": "DEVIATES"}
TOL_ORDER = ("default", "request", "parts_library", "drawing_spec")  # weakest first


def _weakest(sources):
    for s in TOL_ORDER:
        if s in sources:
            return s
    return "default"


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def positioned_holes(results, recess=()):
    """Holes with a nominal and a measured centre whose position the photo supports (found, not on a recess
    floor, no parallax note). Returns dicts: id, nominal (x, y), measured (x, y), pos_tol, pos_tol_source."""
    out = []
    for r in results:
        if r.get("kind") != "hole" or r.get("status") not in ("OK", "DETECTED", "DEVIATES", "CAN'T VERIFY"):
            continue
        if r.get("id") in recess or "parallax" in str(r.get("note", "")) \
                or "position n/a" in str(r.get("dimension_check", "")):
            continue
        n, m = r.get("nominal") or {}, r.get("measured") or {}
        vals = [_num(n.get("x")), _num(n.get("y")), _num(m.get("x")), _num(m.get("y")), _num(r.get("pos_tol_mm"))]
        if None in vals:
            continue
        out.append(dict(id=r["id"], nominal=(vals[0], vals[1]), measured=(vals[2], vals[3]), pos_tol=vals[4],
                        pos_tol_source=r.get("pos_tol_source", "default")))
    return out


def spacing(holes, u_pos, max_listed=10):
    """Centre-to-centre distances of every pair of positioned holes. Returns the summary dict."""
    unc = math.sqrt(2.0) * u_pos
    pairs = []
    for i in range(len(holes)):
        for j in range(i + 1, len(holes)):
            a, b = holes[i], holes[j]
            dn = math.dist(a["nominal"], b["nominal"])
            dm = math.dist(a["measured"], b["measured"])
            tol = min(a["pos_tol"], b["pos_tol"])
            pairs.append(dict(pair=f"{a['id']}-{b['id']}", nominal_mm=round(dn, 4), measured_mm=round(dm, 4),
                              deviation_mm=round(dm - dn, 4), tol_mm=tol,
                              result=_GUARD[guard_band(dm - dn, tol, unc)]))
    counts = {k: sum(p["result"] == k for p in pairs) for k in ("OK", "CAN'T VERIFY", "DEVIATES")}
    worst = max(pairs, key=lambda p: abs(p["deviation_mm"]), default=None)
    status = max((p["result"] for p in pairs), key=_RANK.get, default="NOT MEASURED")
    flagged = sorted((p for p in pairs if p["result"] != "OK"), key=lambda p: -abs(p["deviation_mm"]))
    return dict(status=status, pairs_checked=len(pairs), counts=counts, uncertainty_mm=unc,
                worst=worst, flagged=flagged[:max_listed], flagged_total=len(flagged))


def outline_datum(dpts, normals_mm, offsets_mm):
    """The outline's own placement in the drawing frame from its edge offsets: offsets are measured only along the
    outline normals, so the fit is point-to-line (a point-to-point fit would see e.g. half of a shift of a round
    outline). Small-motion model about the outline centroid c: displacement(p) = t + theta * J(p - c) + sigma (p - c);
    least squares of n_i . displacement(p_i) = offset_i. Returns (c, t, theta, sigma, rms residual)."""
    p = np.asarray(dpts, float)
    n = np.asarray(normals_mm, float)
    o = np.asarray(offsets_mm, float)
    c = p.mean(0)
    r = p - c
    Jr = np.c_[-r[:, 1], r[:, 0]]
    A = np.c_[n[:, 0], n[:, 1], (n * Jr).sum(1), (n * r).sum(1)]
    x, *_ = np.linalg.lstsq(A, o, rcond=None)
    rms = float(np.sqrt(np.mean((A @ x - o) ** 2)))
    return c, x[:2], float(x[2]), float(x[3]), rms


def to_datum(points, c, t, theta, sigma):
    """Drawing-frame points expressed in the outline datum (inverse of p -> c + (1 + sigma) R(theta) (p - c) + t)."""
    q = np.asarray(points, float) - c - t
    ct, st = math.cos(-theta), math.sin(-theta)
    return (q @ np.array([[ct, -st], [st, ct]]).T) / (1.0 + sigma) + c


def pattern_vs_outline(holes, dpts, sim, q, off_o, found_o, u_pos, u_edge, round_outline):
    """Shift / rotation / scale of the hole pattern relative to the outline datum (see the module docstring)."""
    found_o = np.asarray(found_o, bool)
    dpts = np.asarray(dpts, float)
    if found_o.sum() < 8:
        return None, "too little of the outline edge was found to serve as a datum"
    # The measured edge points in drawing mm (joint alignment). q may be the outline's own alignment (stepped part),
    # so the offsets are taken against the drawing outline itself: o_i = n_i . (measured_i - nominal_i).
    q = np.asarray(q, float)
    meas_mm = sim.inverse(q + np.asarray(off_o, float)[:, None] * _normals(q))
    q0 = sim(dpts)
    tip = sim.inverse(q0 + _normals(q0)) - dpts
    n_mm = tip / np.maximum(np.linalg.norm(tip, axis=1, keepdims=True), 1e-12)  # outward normals in drawing mm
    off_mm = ((meas_mm - dpts) * n_mm).sum(1)
    c, t, theta_o, sigma_o, rms = outline_datum(dpts[found_o], n_mm[found_o], off_mm[found_o])
    nom = np.array([h["nominal"] for h in holes], float)
    rel = to_datum(np.array([h["measured"] for h in holes], float), c, t, theta_o, sigma_o)
    fit = fit_similarity(nom, rel, False)                                # pattern: nominal -> measured
    pc = nom.mean(0)
    r = np.linalg.norm(nom - pc, axis=1)
    r_max = float(r.max())
    if r_max <= 1e-6:
        return None, "the holes do not span a pattern"
    span_o = float(np.ptp(dpts, 0).max()) / 2.0
    k_r = r_max / max(math.sqrt(float((r ** 2).sum())), 1e-9)
    u_shift = math.sqrt(u_pos ** 2 / len(holes) + u_edge ** 2)
    u_turn = math.hypot(u_pos * k_r, u_edge * r_max / max(span_o, 1e-9))
    shift = fit(pc[None])[0] - pc
    theta = (fit.theta + math.pi) % (2 * math.pi) - math.pi
    tol = min(h["pos_tol"] for h in holes)
    comps = {
        "shift": dict(value_mm=float(np.hypot(*shift)), dx_mm=float(shift[0]), dy_mm=float(shift[1]),
                      uncertainty_mm=u_shift),
        "rotation": dict(value_mm=abs(theta) * r_max, angle_deg=math.degrees(theta), uncertainty_mm=u_turn),
        "scale": dict(value_mm=abs(fit.s - 1.0) * r_max, scale_pct=100.0 * (fit.s - 1.0), uncertainty_mm=u_turn),
    }
    for name, comp in comps.items():
        if name == "rotation" and round_outline:
            comp.update(result="NOT MEASURED", why="round outline: no rotational datum")
            continue
        comp["result"] = _GUARD[guard_band(comp["value_mm"], tol, comp["uncertainty_mm"])]
    for comp in comps.values():
        for key, value in list(comp.items()):
            if isinstance(value, float):
                comp[key] = round(value, 4)
    return dict(components=comps, outermost_hole_radius_mm=round(r_max, 3), tol_mm=tol,
                outline_datum=dict(shift_mm=[round(float(v), 4) for v in t], rotation_deg=round(math.degrees(theta_o), 4),
                                   scale_pct=round(100.0 * sigma_o, 4), edge_fit_rms_mm=round(rms, 4))), None


def _row(fid, status, note, worst_mm, tol, tol_source):
    return [fid, "pattern", "", "", "", "", "", "", "", "" if worst_mm is None else f"{worst_mm:.3f}", "",
            f"{tol}" if tol is not None else "", status, note, status, "yes" if status != "NOT MEASURED" else "no"]


def check_pattern(ctx, model, results, reg, sim, outline, recess, round_outline):
    """Add the SPACING and PATTERN results (and table rows). Returns (rows, results, summary dict)."""
    kp = _k("pattern")
    holes = positioned_holes(results, set(recess))
    u_pos, u_edge = float(reg["uncertainty_hole_position_mm"]), float(reg["uncertainty_edge_mm"])
    tol_src = _weakest({h["pos_tol_source"] for h in holes}) if holes else "default"
    tol = min((h["pos_tol"] for h in holes), default=None)
    homography = isinstance(sim, Proj)
    summary = dict(holes_used=[h["id"] for h in holes], excluded_on_recess=sorted(recess),
                   transform="homography fitted on the holes" if homography else "similarity", tol_source=tol_src)
    rows, out = [], []
    # A check the DRAWING cannot support is not applicable and is not listed (a drawing without holes has no
    # spacing or hole pattern): only a check the drawing calls for but the photo cannot make is NOT MEASURED.
    n_drawn = sum(f.get("kind") == "hole" for f in model.get("features", ()))
    summary["drawing_holes"] = n_drawn

    def add(fid, status, note, worst, extra):
        rows.append(_row(fid, status, note, worst, tol, tol_src))
        out.append(dict(id=fid, kind="pattern", status=status, dimension_check=status,
                        detected=status != "NOT MEASURED", note=note, tol_mm=tol, pos_tol_mm=tol,
                        tol_source=tol_src, pos_tol_source=tol_src, **extra))

    # --- spacing
    if n_drawn < 2:
        summary["spacing"] = dict(applicable=False, why=f"the drawing has {n_drawn} hole(s)")
    elif len(holes) >= 2:
        sp = spacing(holes, u_pos, kp["max_listed_pairs"])
        w = sp["worst"]
        n_cv = sp["counts"]["CAN'T VERIFY"]
        note = (f"{sp['pairs_checked']} centre distances: {sp['counts']['OK']} OK, {n_cv} "
                f"can't verify, {sp['counts']['DEVIATES']} out (+-{sp['uncertainty_mm']:.2f} mm); worst {w['pair']} "
                f"{w['deviation_mm']:+.3f} mm")
        if homography:
            note += "; the perspective fit on the holes absorbs part of any spacing error"
        add("SPACING", sp["status"], note, abs(w["deviation_mm"]), dict(spacing=sp))
        summary["spacing"] = sp
    else:
        add("SPACING", "NOT MEASURED", f"needs at least 2 positioned holes ({len(holes)} found)", None, {})

    # --- pattern against the outline datum
    why = None
    # The engine aligned the outline on its own (it does not fit one flat mapping with the holes): either the
    # outline is at another height (stepped part, close camera) or the hole pattern really is displaced against
    # it. The photo cannot tell which, so the pattern is measured and shown, but never judged better than CAN'T
    # VERIFY (a NEEDS_REVIEW, never a confirmed defect or a pass).
    own_outline = reg.get("outline_alignment", "").startswith("own")
    if n_drawn < kp["min_holes"]:
        summary["pattern"] = dict(checked=False, applicable=False, why=f"the drawing has {n_drawn} hole(s)")
        return rows, out, summary
    if len(holes) < kp["min_holes"]:
        why = f"needs at least {kp['min_holes']} positioned holes ({len(holes)} found)"
    pat = None
    if why is None:
        pat, why = pattern_vs_outline(holes, outline["dpts"], sim, outline["q"], outline["off_o"],
                                      outline["found_o"], u_pos, u_edge, round_outline)
    if pat is None:
        add("PATTERN", "NOT MEASURED", f"hole pattern vs outline not checked: {why}", None, {})
        summary["pattern"] = dict(checked=False, why=why)
    else:
        judged = {k: v for k, v in pat["components"].items() if v["result"] != "NOT MEASURED"}
        status = max((v["result"] for v in judged.values()), key=_RANK.get, default="NOT MEASURED")
        if own_outline and status in ("OK", "DEVIATES"):
            status = "CAN'T VERIFY"
        pat["outline_own_alignment"] = own_outline
        c = pat["components"]
        note = (("NOT CONFIRMABLE (outline and holes do not fit one flat mapping: another height, or a displaced "
                 "pattern) " if own_outline else "") + f"hole pattern vs outline: shift {c['shift']['value_mm']:.3f} mm, rotation "
                f"{c['rotation']['angle_deg']:+.3f} deg ({c['rotation']['value_mm']:.3f} mm at the outermost hole"
                + (", not judged: round outline" if round_outline else "") + f"), scale {c['scale']['scale_pct']:+.3f}% "
                f"({c['scale']['value_mm']:.3f} mm)")
        worst = max((v["value_mm"] for v in judged.values()), default=None)
        add("PATTERN", status, note, worst, dict(pattern=pat))
        summary["pattern"] = dict(checked=True, **pat)
    return rows, out, summary
