"""Per-feature checks of the drawing check, one function per feature kind, registered with @feature_check(kind).

Each takes (ctx, f, S): the drawing feature f and the shared FeatureState S of the check (mapping, hole results,
uncertainties, Judge, output rows). It measures the feature, judges it, draws it on the overlay and appends one
table row and one result. Add a new drawing feature kind by registering a function for it here.
"""
import math
from statistics import NormalDist
from dataclasses import dataclass, field

import numpy as np

from ..config import C
from .checks import check_contour, check_opening
from .common import CYAN, RED, STATUS_COL, _encloses, _k, _runs
from .judge import guard_band
from .report import format_tol
from .transform import Proj

FEATURE_CHECKS = {}


@dataclass
class FeatureState:
    """Shared state of one drawing check, passed to every feature check."""
    model: dict             # the drawing (drawing.load)
    sim: object             # drawing mm -> photo px mapping (transform.Sim or Proj)
    res: dict               # hole measurements by feature id (checks.check_hole), from the alignment
    mm: float               # mm per px at the fitted scale
    q: object               # outline points in the photo (px)
    off_o: object           # outline edge offsets along its normals (px)
    found_o: object         # which outline points had an edge
    band0: float            # outline edge search band (px)
    judge: object           # judge.Judge of this photo
    edge_ref_px: float = None   # the photo's sharp hole wall width (soft-wall check), None when off
    meta: dict = field(default_factory=dict)      # the drawing's part metadata (partmeta.part_meta)
    capture_ratio: float = None  # fitted / fixed px per mm when a fixed capture scale was overruled for alignment
    ref: dict = field(default_factory=dict)          # datum.compute: per-feature leave-one-out reference position
    ref_summary: dict = field(default_factory=dict)  # datum.compute: the reference's summary (consistency, model)
    rows: list = field(default_factory=list)      # table rows (report.COLUMNS), appended by the checks
    results: list = field(default_factory=list)   # result dicts, appended by the checks


def feature_check(kind):
    def deco(fn):
        FEATURE_CHECKS[kind] = fn
        return fn
    return deco


def kind_of(ctx, f, model, sim):
    """Which check applies to drawing feature f. An opening that encloses other features is a recess/step edge,
    and an opening not found as a region is checked by its edge too: both as an inner contour."""
    if f["kind"] == "hole":
        return "hole"
    if f["kind"] == "opening" and (_encloses(f, model) or check_opening(ctx, f, sim).get("status") == "MISSING"):
        return "contour"
    if f["kind"] == "opening":
        return "opening"
    return f["kind"] if f["kind"] in FEATURE_CHECKS else "other"


def _reference_position(S, fid, joint_mm, f):
    """(deviation mm, uncertainty mm, result fields) of a measured feature. With a positional reference
    (datum.compute) the deviation is from the reference fitted without this feature, and its uncertainty comes from
    the measurement precision. Without one (too few datums) the alignment residual is all there is, and it does not
    separate a deviation from the fit: the uncertainty is then at least the tolerance, so only a feature more than
    twice its tolerance away is decided (misplaced); nothing is passed as correct."""
    ref = S.ref.get(fid)
    if ref:
        return ref["dev_mm"], ref["u_mm"], dict(
            position_uncertainty_mm=round(ref["u_mm"], 4), position_reference="leave-one-out",
            alignment_residual_mm=round(joint_mm, 4), reference_datum=bool(ref["datum"]),
            reference_outlier=bool(ref["outlier"]))
    u = max(float(S.judge.unc_pos), float(f["pos_tol"]))
    return joint_mm, u, dict(position_uncertainty_mm=round(u, 4), position_reference="alignment only",
                             alignment_residual_mm=round(joint_mm, 4))


def _unconfirmed_misplacement(S, st, note, dev, u, f, size_verdict):
    """On a photo whose mapping is not consistent with the measurement precision (datum.compute consistency), a
    feature beyond its position tolerance is a POSSIBLE misplacement: CAN'T VERIFY, unless its size alone deviates."""
    rs = S.ref_summary or {}
    if rs.get("consistent", True) or guard_band(dev, f["pos_tol"], u) != "OUT":
        return st, note
    st_size, _ = size_verdict()
    if st_size == "DEVIATES":
        return st, note
    return "CAN'T VERIFY", (f"{dev:.2f} mm from its reference position (limit {f['pos_tol']:.2f} mm), but the photo's "
                            f"mapping does not fit within its measurement precision (consistency "
                            f"{rs.get('consistency_ratio')} > {rs.get('max_consistency_ratio')}): possible "
                            "misplacement, not confirmed")


_RANK = {"OK": 0, "CAN'T VERIFY": 1, "UNCERTAIN": 1, "DEVIATES": 2}


def _outline_at_capture_scale(S, found_o, otol, ko, verdict):
    """The outline's size against the capture's fixed scale, when that scale was overruled for the alignment
    (steps/drawing_check._check_fixed_scale). Positions are then compared at the drawing-fitted scale, which makes
    any uniform size error invisible; at the capture scale the part is `capture_ratio` x the fitted size. Scaling
    about the outline's centre moves each edge point by (ratio - 1) x its offset from the centre along the outward
    normal: that, plus the edge offset already measured, is the edge deviation at the capture scale. It cannot tell
    an oversized part from a face above the sheet (no part height entered): the note names both."""
    q = np.asarray(S.q, float)
    c = q.mean(0)
    t = np.roll(q, -1, 0) - np.roll(q, 1, 0)
    n = np.stack([t[:, 1], -t[:, 0]], 1) / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
    if np.mean(np.sum((q - c) * n, 1)) < 0:
        n = -n  # outward
    ratio = float(S.capture_ratio)
    sd = ((ratio - 1) * np.sum((q - c) * n, 1) + ratio * S.off_o) * S.mm
    if not found_o.any():
        return None
    st, _ = verdict(float(np.percentile(np.abs(sd[found_o]), ko["p95_percentile"])), None, dict(tol=otol, pos_tol=otol))
    med = float(np.median(sd[found_o]))
    big = "larger" if ratio > 1 else "smaller"
    return dict(status=st, ratio=round(ratio, 4), median_edge_deviation_mm=round(med, 3),
                note=f"at the capture's fixed scale the outline is {100 * abs(ratio - 1):.1f}% {big} than drawn (edge "
                     f"{med:+.2f} mm): the part is off size, or its face is above the sheet (part height not entered)")


@feature_check("outline")
def check_outline_feature(ctx, f, S):
    """The part outline: measured edge along each normal of the drawing outline (+ = part larger than drawing)."""
    model, mm, q, found_o, ko = S.model, S.mm, S.q, S.found_o, _k("outline_check")
    verdict, combine, det_pos, rows, results = S.judge.verdict, S.judge.combine, S.judge.det_pos, S.rows, S.results
    sd = S.off_o * mm
    otol = model["outline"]["tol"]
    out_bad = found_o & (np.abs(sd) > otol + C["tolerance"]["outline_guard_px"] * mm)  # edges come in 0.5 px steps
    if found_o.mean() < ko["min_visible"]:
        st_o, note_o = "UNCERTAIN", f"edge visible on only {found_o.mean():.0%} of the outline"
    else:
        st_o, note_o = verdict(float(np.percentile(np.abs(sd[found_o]), ko["p95_percentile"])), None,
                               dict(tol=otol, pos_tol=otol))
    dim_o = st_o
    cap = _outline_at_capture_scale(S, found_o, otol, ko, verdict) if S.capture_ratio else None
    if cap and _RANK.get(cap["status"], 0) > _RANK.get(dim_o, 0):
        dim_o = st_o = cap["status"]
        note_o = (note_o + "; " if note_o else "") + cap["note"]
    det_o = bool(found_o.mean() >= ko["min_visible"] and np.median(np.abs(sd[found_o])) <= max(det_pos, ko["detect_min_mm"])) \
        if found_o.any() else False
    st_o = combine(dim_o, det_o)
    sd = np.where(found_o, sd, 0.0)
    rows.append(["outline", "outline", 1, "", "", f"{np.ptp(model['outline']['pts'][:, 0]):.2f} x "
                 f"{np.ptp(model['outline']['pts'][:, 1]):.2f}", "", "", "", "", f"rms {np.sqrt(np.mean(sd ** 2)):.3f}",
                 otol, st_o, (note_o + "; " if note_o else "") + f"edge deviation {sd.max():+.3f} / {sd.min():+.3f} mm "
                 f"(+ = part larger than drawing); {out_bad.mean():.0%} of the edge outside tolerance, "
                 f"{1 - found_o.mean():.0%} not visible", dim_o, "yes" if det_o else "no"])
    results.append(dict(id="outline", status=st_o, dimension_check=dim_o, detected=det_o, rms_mm=float(np.sqrt(np.mean(sd ** 2))), max_excess_mm=float(sd.max()),
                        max_shortfall_mm=float(sd.min()), fraction_out=float(out_bad.mean()),
                        **({"at_capture_scale": {k_: v for k_, v in cap.items() if k_ != "note"}} if cap else {}),
                        **_tolerance(dict(tol=otol, pos_tol=otol, tol_source=model["outline"].get("tol_source"),
                                          pos_tol_source=model["outline"].get("tol_source")))))
    ctx.draw("polyline", z=1, points=q.tolist(), color=CYAN, width=1, closed=True)
    for a, b_ in _runs(out_bad):
        seg = q[np.arange(a, b_) % len(q)]
        if len(seg) > 1:
            ctx.draw("polyline", z=2, points=seg.tolist(), color=RED, width=3)


def _tolerance(f):
    """The tolerance a feature was judged against (mm) and where it came from (drawing.TOL_SOURCES)."""
    return dict(tol_mm=f.get("tol"), pos_tol_mm=f.get("pos_tol"), tol_source=f.get("tol_source"),
                pos_tol_source=f.get("pos_tol_source"))


def _soft_wall(r, ref_px, ls, unc_size):
    """Size uncertainty of one hole: the photo's, widened by how much wider its wall is than the photo's sharp
    walls (config drawing_check.soft_edge). Returns (uncertainty mm, note or "")."""
    w = r.get("edge_width_px")
    if ref_px is None or w is None:
        return unc_size, ""
    ks = _k("soft_edge")
    excess = w - ref_px
    if w <= ks["soft_ratio"] * ref_px or excess < ks["min_excess_px"]:
        return unc_size, ""
    extra = excess / ls  # the wall could be anywhere across the extra width: diameter uncertain by about that
    return unc_size + extra, (f"soft wall ({w:.1f} px vs {ref_px:.1f} px for sharp walls in this photo: chamfer, "
                              f"rounded edge or shadow); size uncertain by +-{unc_size + extra:.2f} mm")


def _chamfered(dd, f, meta):
    """Size deviation to judge for hole f, and a note: with a chamfer c, the visible opening may be anywhere from
    the bore to the bore + 2c (lighting), so up to 2c of oversize is no deviation. c is the part metadata's
    hole_chamfer_mm if declared, else the chamfer/counterbore circle drawn around the hole (drawing_chamfer_mm)."""
    from ..partmeta import hole_chamfer_mm
    c = hole_chamfer_mm(meta, f)
    source = "declared"
    if c <= 0 and f.get("drawing_chamfer_mm"):
        c, source = float(f["drawing_chamfer_mm"]), f"drawn ({', '.join(f.get('ring_ids') or [])})"
    if c <= 0:
        return dd, ""
    return dd - min(max(dd, 0.0), 2 * c), (f"chamfer/counterbore {c:g} mm {source}: the visible opening may be up "
                                           f"to {f['d'] + 2 * c:.2f} mm, judged against {f['d']:.2f} to "
                                           f"{f['d'] + 2 * c:.2f} mm")


@feature_check("hole")
def check_hole_feature(ctx, f, S):
    sim, res, on_recess, rows, results = S.sim, S.res, S.judge.on_recess, S.rows, S.results
    verdict, detected, combine = S.judge.verdict, S.judge.detected, S.judge.combine
    unc_pos, unc_size, det_pos, dsf = S.judge.unc_pos, S.judge.unc_size, S.judge.det_pos, S.judge.dsf
    fid = f["id"]
    r = res[fid]
    st, note = r.get("status"), r.get("note", "")
    mx = my = md = dpos = dd = ""
    det = None
    pos = {}
    if "meas_x" in r:
        ls = sim.local_scale(f["cx"], f["cy"])  # px per mm at this hole (varies under perspective)
        joint_v = math.hypot(r["meas_x"] - r["exp_x"], r["meas_y"] - r["exp_y"]) / ls
        dpos_v, u_pos_f, pos = _reference_position(S, fid, joint_v, f)
        corr, why_not = _parallax_correction(ctx, S, f, r, u_pos_f) if fid in on_recess else (None, None)
        if corr is not None:
            # a capture with its camera geometry and the measured heights: the position of this lower feature is
            # compared with where it must appear on its floor (drawing_check/parallax.py), then judged as usual
            dpos_v, u_pos_f = corr["dev_mm"], corr["u_mm"]
            pos = dict(pos, position_uncertainty_mm=round(u_pos_f, 4),
                       position_reference="parallax-corrected (capture camera geometry)",
                       parallax_correction={k: (round(v, 4) if isinstance(v, float) else v) for k, v in corr.items()})
        dd_v = 2 * r["meas_r"] / ls - f["d"]
        u_size_f, soft = _soft_wall(r, S.edge_ref_px, ls, unc_size)
        dd_j, chamfer = _chamfered(dd_v, f, S.meta)
        st, note = verdict(dpos_v, dd_j, f, u_pos=u_pos_f, u_size=u_size_f)
        st, note = _unconfirmed_misplacement(S, st, note, dpos_v, u_pos_f, f, lambda: verdict(None, dd_j, f, u_size=u_size_f))
        if soft:
            note = (note + "; " if note else "") + soft
        if chamfer:
            note = (note + "; " if note else "") + chamfer
        if r.get("outer_r"):
            note = (note + "; " if note else "") + r["note"]
        if r.get("seen") == "round edge":
            if st == "OK":  # a round edge but no open hole: never passed as the hole (plugged, undrilled, a pin)
                st = "CAN'T VERIFY"
            note = (note + "; " if note else "") + r["note"] + " (the hole is not seen open: check it is drilled)"
        if not r["quality_ok"]:
            st, note = "UNCERTAIN", "weak wall fit; " + note
        det = detected(dpos_v, dd_j, f["d"], fid)
        parallax = fid in on_recess and dpos_v > max(det_pos, dsf * f["d"])
        if corr is not None:
            parallax = False  # its view-angle shift was computed and removed above: judged like any position
            note = (note + "; " if note else "") + (
                f"on the recess floor {corr['depth_mm']:g} mm below the face: its {corr['shift_mm']:.2f} mm view-angle "
                f"shift was computed from the capture's camera geometry and removed (correction uncertainty "
                f"+-{math.hypot(corr['u_model_mm'], corr['u_depth_mm']):.2f} mm, "
                + ("calibrated lens" if corr["lens_calibrated"] else "lens NOT calibrated: assumed camera model")
                + ")")
        if parallax:
            # on the recess floor, seen at an angle: its image position is shifted by parallax, so only
            # its size can be checked from this photo
            st, note = verdict(None, dd_j, f, u_size=u_size_f)
            if soft:
                note = (note + "; " if note else "") + soft
            if chamfer:
                note = (note + "; " if note else "") + chamfer
            note = (note + "; " if note else "") + (f"on the recess/pocket floor (lower than the fitted face): "
                    f"appears {dpos_v:.1f} mm from the drawing position because the photo is taken at an angle "
                    "(parallax); position not checkable from this photo, size checked"
                    + ("" if isinstance(sim, Proj) else " (the similarity fit does not model the view angle)"))
            if why_not:
                note += f" (not corrected: {why_not})"
        mxy = sim.inverse([[r["meas_x"], r["meas_y"]]])[0]
        mx, my, md = f"{mxy[0]:.3f}", f"{mxy[1]:.3f}", f"{2 * r['meas_r'] / ls:.3f}"
        dpos, dd = f"{dpos_v:.3f}", f"{dd_v:+.3f}"
    dim = st
    st = combine(dim, det)
    if r.get("presence") == "cannot_decide":
        st = dim = "UNCERTAIN"  # neither found nor shown absent (steps/drawing_check._absence_evidence)
    par = "meas_x" in r and "parallax" in note
    if par:
        st = "DETECTED"
        dim = f"size {dim.lower()}, position n/a" if dim in ("OK", "DEVIATES", "CAN'T VERIFY") else dim
    if "meas_x" in r:
        ctx.draw("circle", z=4, x=r["meas_x"], y=r["meas_y"], r=r["meas_r"], color=STATUS_COL[st], width=2.5)
        if par:
            ctx.draw("line", z=4, points=[[r["exp_x"], r["exp_y"]], [r["meas_x"], r["meas_y"]]],
                     color=STATUS_COL[st], width=1.5)
    ctx.draw("circle", z=3, x=r["exp_x"], y=r["exp_y"], r=r["exp_r"], color=CYAN, width=1)
    pc_ = pos.get("parallax_correction") if isinstance(pos, dict) else None
    if pc_:  # where the feature must appear on its lower floor (expected position after the view-angle shift)
        ex_, ey_ = pc_["expected_px"]
        ctx.draw("line", z=3, points=[[r["exp_x"], r["exp_y"]], [ex_, ey_]], color=CYAN, width=1)
        ctx.draw("circle", z=3, x=ex_, y=ey_, r=r["exp_r"], color=CYAN, width=1)
    lab_ = f"{fid} {st if st != 'OK' else ''}".strip()
    if "meas_x" in r and "parallax" in note:
        lab_ = f"{fid} on pocket floor"
    lx_, ly_ = (r["meas_x"], r["meas_y"] - r["meas_r"]) if "meas_x" in r and "parallax" in note else \
        (r["exp_x"], r["exp_y"] - r["exp_r"])
    ctx.draw("text", z=6, x=lx_, y=ly_ - 0.025 * ctx.part["r"], text=lab_, color=STATUS_COL[st], size=12)
    rows.append([fid, "pin/boss? (round edge)" if r.get("seen") == "round edge" else "hole", f["rank"], f"{f['cx']:.3f}", f"{f['cy']:.3f}", f"{f['d']:.3f}", mx, my, md,
                 dpos, dd, format_tol(f['tol'], f['pos_tol']), st, note, dim,
                 "" if det is None else ("yes" if det else "no")])
    presence = r.get("presence") or ("found" if "meas_x" in r else ("missing" if st == "MISSING" else None))
    results.append(dict(id=fid, kind="hole", status=st, dimension_check=dim, detected=det, presence=presence,
                        **({"absence_check": r["absence_check"]} if r.get("absence_check") else {}),
                        nominal=dict(x=f["cx"], y=f["cy"], d=f["d"]),
                        measured=dict(x=float(mx), y=float(my), size=float(md)) if md else None,
                        position_dev_mm=float(dpos) if dpos else None, diameter_dev_mm=float(dd) if dd else None,
                        note=note, **pos, **_tolerance(f)))


def _parallax_correction(ctx, S, f, r, u_ref_mm):
    """(correction dict, None) for a measured feature below the face when the capture's camera geometry and both
    heights are known (drawing_check/parallax.py); else (None, why not). Off: config parallax_correction.enabled."""
    from . import parallax as px
    if not _k("parallax_correction").get("enabled", True) or "meas_x" not in r:
        return None, None
    depth = px.feature_depth_mm(S.meta, f["id"], S.judge.on_recess)
    if depth is None:
        return None, "its depth below the face is not entered (parts library feature_depth_mm)"
    calib = ctx.data.get("calibration")
    h, _src = px.face_height_mm(S.meta, calib)
    if h is None:
        return None, "the face height above the sheet is not entered (parts library height_mm or capture part height)"
    g, why = px.geometry(calib)
    if g is None:
        return None, why
    return px.correct(g, (r["exp_x"], r["exp_y"]), (r["meas_x"], r["meas_y"]), h, depth, u_ref_mm), None


def contour_position(poly_px, off_px, found, mm, sigma_pt_mm, u_ref_mm, equiv_points, coverage_k,
                     min_points=None, max_condition=None):
    """Position of an inner contour: the translation t that best explains its edge offsets along the drawn
    normals, off_i = n_i . t + s (s: a uniform offset, i.e. the contour drawn larger or smaller, which is size,
    not position). A median of the offsets cannot serve: a contour moved sideways gives +d on one side and -d on
    the other, median ~0. Returns None when the found normals do not pin t down (an open or one-sided contour).

    Uncertainty, independent of the deviation: the per-point edge uncertainty sigma_pt propagated through the
    normals' geometry, with all found points together counting as equiv_points x (found share) independent points
    (the engine's convention for the outline, refine.outline_equiv_points), at coverage_k, combined with the
    alignment's own reference uncertainty u_ref (already at coverage)."""
    from .edges import _normals
    p = np.asarray(poly_px, float)
    sel = np.asarray(found, bool)
    n_found = int(sel.sum())
    kp = _k("position_reference")
    if n_found < int(kp["contour_min_points"] if min_points is None else min_points):
        return None
    nrm = _normals(p)[sel]
    A = np.c_[nrm, np.ones(n_found)]
    y = np.asarray(off_px, float)[sel]
    M = A.T @ A
    if np.linalg.cond(M) > float(kp["contour_max_condition"] if max_condition is None else max_condition):
        return None
    sol = np.linalg.solve(M, A.T @ y)
    n_eff = max(1.0, min(float(n_found), equiv_points * n_found / float(len(p))))
    cov_px = np.linalg.inv(M)[:2, :2] * (n_found / n_eff)            # per unit point variance, px^2
    sigma_t_mm = math.sqrt(float(np.linalg.eigvalsh(cov_px).max())) * sigma_pt_mm
    t_mm = sol[:2] * mm
    u = math.hypot(coverage_k * sigma_t_mm, u_ref_mm or 0.0)
    return dict(dx_px=float(sol[0]), dy_px=float(sol[1]), dev_mm=float(math.hypot(*t_mm)),
                offset_mm=float(sol[2] * mm), u_mm=float(u), sigma_t_mm=sigma_t_mm, n_eff=n_eff)


@feature_check("contour")
def check_contour_feature(ctx, f, S):
    sim, mm, band0, ko, rows, results = S.sim, S.mm, S.band0, _k("outline_check"), S.rows, S.results
    verdict, combine, det_pos = S.judge.verdict, S.judge.combine, S.judge.det_pos
    fid = f["id"]
    # holes whose rim is near this contour (not the ones it is drawn around: those are far inside or outside)
    band_mm = band0 * mm
    poly_mm = np.asarray(f["pts"], float)
    near = [h for h in S.model["features"] if h["kind"] == "hole" and np.min(np.abs(
        np.hypot(poly_mm[:, 0] - h["cx"], poly_mm[:, 1] - h["cy"]) - h["d"] / 2)) < band_mm + h["d"]]
    r = check_contour(ctx, f, sim, band0, near)
    dev = r["off"] * mm
    fr = float(r["found"].mean())
    if fr < ko["contour_min_visible"]:
        st, note = "UNCERTAIN", f"edge visible on only {fr:.0%} of the contour"
        p_dev = None
    else:
        p_dev = float(np.percentile(np.abs(dev[r["found"]]), ko["contour_percentile"]))
        # the p-th percentile of |edge offset| of a PERFECT contour is z_p x the per-point uncertainty (|normal|
        # noise), not 1 x: the guard band for that statistic is scaled accordingly
        z = NormalDist().inv_cdf(0.5 + ko["contour_percentile"] / 200.0)
        st, note = verdict(p_dev, None, f, u_pos=z * S.judge.unc_edge)
    dim = st
    det = bool(fr >= ko["contour_min_visible"] and np.median(np.abs(dev[r["found"]]))
               <= max(det_pos, ko["detect_min_mm"])) if r["found"].any() else False
    st = combine(dim, det)
    note = (note + "; " if note else "") + (f"inner contour (recess/step edge): edge found on {fr:.0%}, "
            f"median offset {np.median(dev[r['found']]) if r['found'].any() else 0:+.2f} mm")
    ctx.draw("polyline", z=3, points=r["exp_poly"].tolist(), color=CYAN, width=1, closed=True)
    mpts = r["meas"][r["found"]]
    if len(mpts) > 2:
        for i0, i1 in _runs(r["found"]):
            seg = r["meas"][i0:i1]
            if len(seg) > 1:
                ctx.draw("polyline", z=4, points=seg.tolist(), color=STATUS_COL[st], width=2)
    ce = r["exp_poly"][int(np.argmin(r["exp_poly"][:, 1]))]
    ctx.draw("text", z=6, x=float(ce[0]), y=float(ce[1]), text=f"{fid} {st if st != 'OK' else ''}".strip(),
             color=STATUS_COL[st], size=12, dy=-10)
    rows.append([fid, f"contour ({f['shape']})", f["rank"], f"{f['cx']:.3f}", f"{f['cy']:.3f}",
                 f"{f['length']:.2f} x {f['width']:.2f}", "", "", "", "", "",
                 format_tol(f['tol'], f['pos_tol']), st, note, dim, "yes" if det else "no"])
    pos = None
    if p_dev is not None:
        rs = S.ref_summary or {}
        kp = _k("position_reference")
        pos = contour_position(r["exp_poly"], r["off"], r["found"], mm, float(S.judge.unc_edge),
                               float(rs.get("median_uncertainty_mm") or S.judge.unc_pos),
                               float(_k("refine")["outline_equiv_points"]), float(kp["coverage_k"]))
    extra = {} if pos is None else dict(
        position_dev_mm=round(pos["dev_mm"], 4), position_uncertainty_mm=round(pos["u_mm"], 4),
        position_reference="contour translation (edge offsets along its normals)",
        uniform_offset_mm=round(pos["offset_mm"], 4))
    results.append(dict(id=fid, kind="contour", status=st, dimension_check=dim, detected=det, note=note, edge_found=fr,
                        edge_dev_percentile=ko["contour_percentile"],
                        edge_dev_mm=None if p_dev is None else round(p_dev, 4),
                        median_offset_mm=round(float(np.median(dev[r["found"]])), 4) if r["found"].any() else None,
                        uncertainty_mm=round(float(S.judge.unc_edge), 4), **extra, **_tolerance(f)))


@feature_check("opening")
def check_opening_feature(ctx, f, S):
    sim, rows, results = S.sim, S.rows, S.results
    verdict, detected, combine = S.judge.verdict, S.judge.detected, S.judge.combine
    fid = f["id"]
    r = check_opening(ctx, f, sim)
    st, note = r.get("status"), r.get("note", "")
    mx = my = mL = dpos = ""
    det = None
    size_only = False
    pos = {}
    if "meas_x" in r:
        c_exp = sim(np.array([[f["cx"], f["cy"]]]))[0]
        ls = sim.local_scale(f["cx"], f["cy"])
        dpos_v, u_ref, pos = _reference_position(S, fid, math.hypot(r["meas_x"] - c_exp[0], r["meas_y"] - c_exp[1]) / ls, f)
        dL, dW = (r["meas_L"] / ls - f["length"]), (r["meas_W"] / ls - f["width"])
        # the 4-edge fit's own scatter bounds how well the size is known (a weak fit on a double edge): the guard
        # band never uses less than it, so a borderline size on a weak fit stays CAN'T VERIFY
        u_fit = float(r.get("fit_std_px") or 0.0) / ls
        # the same rectangle, centred where drawn, only cut to another size: a size deviation of THIS opening (its
        # low overlap only restates the size difference, which the size check judges with its uncertainty)
        size_only = r["method"].startswith("4-edge") and \
            dpos_v <= _k("opening_check")["size_only_max_offset"] * min(f["length"], f["width"])
        st, note = verdict(dpos_v, max(dL, dW, key=abs), f,
                           extra_bad=r["iou"] < _k("opening_check")["ok_min_iou"] and not size_only,
                           u_pos=max(u_ref, u_fit), u_size=max(S.judge.unc_edge, u_fit))
        if r["iou"] >= _k("opening_check")["ok_min_iou"] or size_only:
            st, note = _unconfirmed_misplacement(
                S, st, note, dpos_v, max(u_ref, u_fit), f,
                lambda: verdict(None, max(dL, dW, key=abs), f, u_size=max(S.judge.unc_edge, u_fit)))
        det = r["iou"] >= _k("opening_check")["detected_min_iou"] \
            and detected(dpos_v, max(dL, dW, key=abs), min(f["length"], f["width"]))
        note = (note + "; " if note else "") + f"overlap with drawing {r['iou']:.0%}; L {dL:+.2f} W {dW:+.2f} mm" \
            + f" ({r['method']})"
        mxy = sim.inverse([[r["meas_x"], r["meas_y"]]])[0]
        mx, my = f"{mxy[0]:.3f}", f"{mxy[1]:.3f}"
        mL = f"{r['meas_L'] / ls:.2f} x {r['meas_W'] / ls:.2f}"
        dpos = f"{dpos_v:.3f}"
        size_lim = max(S.judge.det_size, S.judge.dsf * min(f["length"], f["width"]))
        if r["iou"] < _k("opening_check")["detected_min_iou"] and abs(max(dL, dW, key=abs)) > size_lim \
                and not size_only:
            # what is there neither overlaps the opening enough to count as found nor has its size: not this
            # opening (a shadow or shading patch); a real opening shifted at its own size stays DEVIATES
            st, det = "MISSING", False
            note = (f"no opening at the expected place: the only region there is {mL} mm (overlap "
                    f"{r['iou']:.0%}), not the {f['length']:.2f} x {f['width']:.2f} mm opening")
            r = {k_: v for k_, v in r.items() if k_ != "meas_contour"}  # do not draw that region as the opening
            mx = my = mL = dpos = ""
    dim = st
    st = combine(dim, det)
    if "meas_contour" in r:
        ctx.draw("polyline", z=4, points=r["meas_contour"], color=STATUS_COL[st], width=2.5, closed=True)
    ctx.draw("polyline", z=3, points=r["exp_poly"].tolist(), color=CYAN, width=1, closed=True)
    ce = sim(np.array([[f["cx"], f["cy"]]]))[0]
    ctx.draw("text", z=6, x=ce[0], y=ce[1], text=f"{fid} {st if st != 'OK' else ''}".strip(),
             color=STATUS_COL[st], size=12)
    rows.append([fid, f"opening ({f['shape']})", f["rank"], f"{f['cx']:.3f}", f"{f['cy']:.3f}",
                 f"{f['length']:.2f} x {f['width']:.2f}", mx, my, mL, dpos, "",
                 format_tol(f['tol'], f['pos_tol']), st, note, dim, "" if det is None else ("yes" if det else "no")])
    extra = {}
    if mx:
        extra = dict(position_dev_mm=round(dpos_v, 4), length_dev_mm=round(dL, 4), width_dev_mm=round(dW, 4),
                     size_dev_mm=round(max(dL, dW, key=abs), 4), fit_std_px=r.get("fit_std_px"))
    results.append(dict(id=fid, kind="opening", status=st, dimension_check=dim, detected=det, note=note,
                        nominal=dict(x=f["cx"], y=f["cy"], length=f["length"], width=f["width"]),
                        measured=dict(x=float(mx), y=float(my), size=None, length=r["meas_L"] / ls,
                                      width=r["meas_W"] / ls) if mx else None,
                        size_only=bool(size_only and mx), **extra, **(pos if mx else {}), **_tolerance(f)))


@feature_check("other")
def not_measured_feature(ctx, f, S):
    """Concentric rings and anything else: listed, not measured from the photo."""
    rows, results, fid = S.rows, S.results, f["id"]
    rows.append([fid, f["kind"], "", f"{f['cx']:.3f}", f"{f['cy']:.3f}", f"{f['d']:.3f}", "", "", "", "", "",
                 "", "NOT MEASURED",
                 ring_note(f) if f["kind"] == "ring" else "visual check",
                 "", ""])
    results.append(dict(id=fid, kind=f["kind"], status="NOT MEASURED",
                        **({"of_hole": f["of_hole"], "note": ring_note(f)} if f.get("of_hole") else {})))


def ring_note(f):
    if f.get("of_hole"):
        return (f"chamfer/counterbore circle of {f['of_hole']}: not measured on its own; {f['of_hole']}'s size is "
                f"judged against the range up to this circle")
    return "concentric ring (counterbore/chamfer/boss edge)"
