"""Checking a photo against its drawing, as five pipeline steps (the "drawing" pipeline). The work is done by the
partvision.drawing_check package; each step here only passes results along:

  drawing_load      load the drawing (--drawing DXF/JSON/STEP)
  drawing_align     align the drawing to the photo (outline search, hole pairs, refine, perspective)
  drawing_outline   measure the outline edge under that alignment; the photo's uncertainties
  drawing_features  measure and judge every drawing feature (one registered check per feature kind)
  drawing_report    table, counts, console summary, warnings, legend
"""
import math

import cv2
import numpy as np

from .. import drawing as dwg
from ..config import C
from ..core import odd
from ..drawing_check.align import find_alignment
from ..drawing_check import datum
from ..drawing_check.checks import check_hole, check_opening
from ..drawing_check.common import _encloses, _k, _plain_openings
from ..drawing_check.features import FEATURE_CHECKS, FeatureState, kind_of
from ..drawing_check.judge import Judge
from ..drawing_check.outline import fit_outline
from ..partmeta import part_meta
from ..drawing_check.report import report
from ..drawing_check.transform import Proj
from ..drawing_check.unknown import find_unknown
from ..drawing_check.common import RED, STATUS_COL
from ..holefit import edge_width
from ..registry import run, step

DRAWING_STEPS = ["drawing_load", "drawing_align", "drawing_outline", "drawing_features", "drawing_unknown",
                 "drawing_pattern", "drawing_report"]


@step("drawing_load", needs=("part",))
def drawing_load(ctx):
    """Load the drawing (--drawing DXF/JSON/STEP): outline, holes, openings and their tolerances."""
    path = ctx.opt_get("drawing")
    if not path:
        raise SystemExit("the drawing check needs --drawing FILE.dxf, FILE.json, FILE.step or FILE.stp")
    # tol / pos_tol given by the caller apply where the drawing states no tolerance; each feature records where its
    # tolerance came from (tol_source: drawing_spec / request / default, see drawing.TOL_SOURCES)
    tol = ctx.opt_get("tol") or None
    pos_tol = ctx.opt_get("pos_tol") or None
    model, notes, info = dwg.load(path, None if tol is None else float(tol),
                                  None if pos_tol is None else float(pos_tol),
                                  default_source="request")
    if pos_tol is None and C["tolerance"]["position_mm"] is not None:
        for f in model["features"]:
            if f.get("pos_tol_source") == "default":
                f["pos_tol"], f["pos_tol_source"] = float(C["tolerance"]["position_mm"]), "default"
    # parts library: tolerances approved for this part in its sidecar replace the unstated (default) ones
    approved = dwg.apply_library_tolerances(model, part_meta(path))
    if approved:
        notes.append(f"Tolerances of {approved} feature(s) come from the parts library (approved for this part).")
    for n in notes:
        ctx.note(n)
    fixed = ctx.opt_get("mm_per_px")
    return dict(path=path, model=model, info=info, fixed=fixed, fixed_scale=1.0 / float(fixed) if fixed else None,
                g5=cv2.GaussianBlur(ctx.gray, (odd(max(3, 5 / ctx.sN)),) * 2, 0),
                holes=[f for f in model["features"] if f["kind"] == "hole"],
                sign=1.0 if ctx.part["polarity"].startswith("dark") else -1.0)


@step("drawing_align", needs=("drawing_load",))
def drawing_align(ctx):
    """Align the drawing to the photo: the best of all starting alignments, refined."""
    D = ctx.results["drawing_load"]
    model, fixed = D["model"], D["fixed"]
    sim, reg, res, dpts = find_alignment(ctx, model, D["fixed_scale"], D["g5"], D["sign"])
    if D["fixed_scale"]:
        sim, reg, res, dpts, fixed = _check_fixed_scale(ctx, model, D, (sim, reg, res, dpts))
        if not fixed:  # the photo-only measurements (dims_px -> mm) follow the scale the drawing check used
            ctx.data["mm_per_px"], ctx.data["scale_from"] = 1.0 / sim.s, "fitted to the drawing (fixed scale conflict)"
    s = sim.s  # px per mm
    mm = 1.0 / s
    ctx.mm = mm
    if isinstance(sim, Proj):
        reg["transform_px_from_mm"] = dict(H=sim.H.tolist(), usage="homography: [u,v,w] = H @ [x_mm, y_mm, 1], "
                                           "x_px = u/w, y_px = v/w  (drawing y down)")
        ctx.note("The photo was taken at an angle: the drawing was mapped with a perspective (homography) fit "
                 "on the measured holes instead of a flat rotation + scale.")
    else:
        reg["transform_px_from_mm"] = dict(A=sim.A.tolist(), t=sim.t.tolist(),
                                           usage="x_px = A @ [x_mm, y_mm] + t  (drawing y down)")
    reg.update(px_per_mm=s, mm_per_px=mm, angle_deg=math.degrees(sim.theta) % 360, mirror=sim.mirror,
               scale_source="fixed (--mm-per-px)" if fixed else (
                   "fitted to the drawing (the fixed scale did not fit)" if D["fixed"] else "fitted to the drawing"))
    ctx.data["drawing"] = dict(file=D["path"], info=D["info"], registration=reg,
                               outline_size_mm=[float(np.ptp(model["outline"]["pts"][:, 0])),
                                                float(np.ptp(model["outline"]["pts"][:, 1]))])
    return dict(sim=sim, reg=reg, res=res, dpts=dpts, fixed=fixed)


def _score(reg):
    return float(reg["candidates"][0]["score"]) if reg.get("candidates") else 0.0


def _check_fixed_scale(ctx, model, D, at_fixed):
    """A fixed scale (a capture's mm/px) is valid on the reference sheet's plane. The part's face lies above it
    (Z/(Z-h) larger) or the part is not to drawing size: at the fixed scale no alignment then fits, and the best of
    the wrong ones can be mirrored or rotated (seen on a real capture: +7.2 %, mirrored at 43.7 deg, 21 % of the
    holes on target). So the drawing is also aligned at its own scale. That alignment is used, for positions
    relative to the drawing, only when the scales differ by more than hole_pairs.fixed_scale_tol and it fits
    clearly better (candidates.fixed_scale_conflict_gain). The outline is still judged at the fixed scale
    (features._outline_at_capture_scale: a uniformly oversized part stays DEVIATES), the warning names both possible
    causes, and registration.fixed_scale_check.used = "fitted" makes the QC verdict NEEDS_REVIEW at best."""
    sim_f, reg_f, res_f, dpts_f = at_fixed
    n_warn = len(ctx.warnings)
    sim_d, reg_d, res_d, dpts_d = find_alignment(ctx, model, None, D["g5"], D["sign"])
    fitted_warnings = ctx.warnings[n_warn:]
    del ctx.warnings[n_warn:]
    ratio = sim_d.s / D["fixed_scale"]
    tol = float(_k("hole_pairs")["fixed_scale_tol"])
    gain = float(_k("candidates")["fixed_scale_conflict_gain"])
    s_fix, s_fit = _score(reg_f), _score(reg_d)
    use_fitted = (abs(ratio - 1) > tol and s_fit >= s_fix + gain and not reg_d.get("alignment_ambiguous")
                  )
    check = dict(fixed_px_per_mm=round(D["fixed_scale"], 4), fitted_px_per_mm=round(sim_d.s, 4),
                 fitted_vs_fixed_pct=round(100 * (ratio - 1), 2), fixed_score=round(s_fix, 3),
                 fitted_score=round(s_fit, 3), fixed_mirror=sim_f.mirror, fitted_mirror=sim_d.mirror,
                 fixed_angle_deg=round(math.degrees(sim_f.theta) % 360, 2),
                 fitted_angle_deg=round(math.degrees(sim_d.theta) % 360, 2),
                 used="fitted" if use_fitted else "fixed")
    if not use_fitted:
        reg_f["fixed_scale_check"] = check
        if abs(ratio - 1) > tol:
            ctx.note(f"The drawing fits {100 * (ratio - 1):+.1f}% off the fixed scale, but not clearly better than "
                     "at the fixed scale: the fixed scale was kept.")
        return sim_f, reg_f, res_f, dpts_f, D["fixed"]
    # warnings of the rejected fixed-scale alignment (e.g. "two alignments fit almost equally well") belong to it
    reg_d["fixed_scale_check"] = check
    reg_d["fixed_scale_candidates"] = reg_f.get("candidates")
    for w in [w for w in ctx.warnings if w.startswith("Two different alignments fit almost equally well")]:
        ctx.warnings.remove(w)
    ctx.warnings.extend(fitted_warnings)
    big = "larger" if ratio > 1 else "smaller"
    ctx.warn(f"Scale conflict: at the capture's fixed scale ({1 / D['fixed_scale']:.4f} mm/px, valid on the A4 "
             f"sheet) the part is {100 * abs(ratio - 1):.1f}% {big} than the drawing, and the drawing does not fit "
             f"(best fit {100 * float(reg_f.get('hole_agreement') or 0):.0f}% of holes on target"
             f"{', mirrored' if sim_f.mirror else ''}). Either the measured face is above the sheet (enter the "
             f"part height when capturing) or the part is not to drawing size. Feature positions were checked "
             f"against the drawing at its own fitted scale ({1 / sim_d.s:.4f} mm/px); the outline size is judged "
             "at the capture scale, and which of the two causes applies is NOT decided by this photo.")
    return sim_d, reg_d, res_d, dpts_d, None


@step("drawing_outline", needs=("drawing_align",))
def drawing_outline(ctx):
    """Measure the part outline under the alignment, and the photo's measurement uncertainties."""
    D, A = ctx.results["drawing_load"], ctx.results["drawing_align"]
    return fit_outline(ctx, D["model"], A["sim"], A["dpts"], A["res"], A["reg"], A["fixed"], D["sign"])


@step("drawing_features", needs=("drawing_outline",))
def drawing_features(ctx):
    """Measure and judge the outline and every drawing feature, each by the check registered for its kind."""
    D, A, O = ctx.results["drawing_load"], ctx.results["drawing_align"], ctx.results["drawing_outline"]
    model, sim, res, reg, holes = D["model"], A["sim"], A["res"], A["reg"], D["holes"]
    det_pos = float(ctx.opt_get("detect_pos_tol") or C["tolerance"]["detect_position_mm"])
    det_size = float(ctx.opt_get("detect_size_tol") or C["tolerance"]["detect_size_mm"])
    dsf = _k("detection")["size_frac"]
    reg.update(detection_tolerance=dict(position_mm=f"max({det_pos}, {dsf:g} x nominal size)",
                                        size_mm=f"max({det_size}, {dsf:g} x nominal size)"))

    # Features inside a recess contour sit at a different height from the face the drawing was fitted on;
    # in an angled photo they shift sideways (parallax), so allow them a larger detection distance.
    recess = [g for g in model["features"] if g["kind"] == "opening" and _encloses(g, model)]
    on_recess = set()
    for g in recess:
        poly = g["pts"].astype(np.float32).reshape(-1, 1, 2)
        for f_ in model["features"]:
            if f_ is not g and f_["kind"] == "hole" and cv2.pointPolygonTest(poly, (float(f_["cx"]), float(f_["cy"])), False) > 0:
                on_recess.add(f_["id"])
    reg["features_inside_recess"] = sorted(on_recess)
    others = {g["id"]: (*sim(np.array([[g["cx"], g["cy"]]]))[0], g["d"] / 2 * sim.local_scale(g["cx"], g["cy"]))
              for g in holes}
    # in every fit mode: a similarity fit maps the face as flat as a homography does, and a recess floor seen at an
    # angle is shifted by parallax under either (a similarity fit only cannot model the angle)
    if on_recess:
        for g in holes:
            if g["id"] in on_recess and g["d"] / 2 * sim.local_scale(g["cx"], g["cy"]) \
                    < _k("hole_check")["recess_max_radius_px"]:
                ex = [v for k_, v in others.items() if k_ != g["id"] and k_ not in on_recess]
                res[g["id"]] = check_hole(ctx, g, sim, D["g5"], reach_k=_k("hole_check")["recess_reach_radii"],
                                          exclude=ex)

    _absence_evidence(ctx, model, sim, holes, res, others, on_recess, reg)
    edge_ref = _wall_widths(ctx, holes, res)
    # positional reference: each feature against a fit without it, with an uncertainty independent of the
    # deviations (drawing_check/datum.py); the photo-wide value (median) serves SPACING / PATTERN
    openings = {g["id"]: check_opening(ctx, g, sim) for g in _plain_openings(model)}
    ref, ref_summary = datum.compute(ctx, model, sim, res, dict(O, dpts=A["dpts"]), reg,
                                     D["fixed_scale"] if A["fixed"] else None, openings)
    reg["position_reference"] = ref_summary
    # photo-wide value (SPACING / PATTERN, a hole associated from outside its search reach): the median feature
    # uncertainty, scaled up by the observed consistency (Birge ratio) when the datums scatter more than their
    # precision predicts -- these checks have no leave-one-out reference of their own to absorb model error
    unc_pos = float(ref_summary.get("median_uncertainty_mm") or O["unc_pos"])
    unc_pos *= max(1.0, float(ref_summary.get("consistency_ratio") or 1.0))
    reg["uncertainty_hole_position_mm"] = unc_pos
    judge = Judge(O["unc_edge"], unc_pos, O["unc_size"], det_pos, det_size, on_recess)
    S = FeatureState(model=model, sim=sim, res=res, mm=1.0 / sim.s, q=O["q"], off_o=O["off_o"],
                     found_o=O["found_o"], band0=O["band0"], judge=judge, edge_ref_px=edge_ref,
                     meta=part_meta(ctx.opt_get("drawing")), capture_ratio=_capture_ratio(reg),
                     ref=ref, ref_summary=ref_summary)
    FEATURE_CHECKS["outline"](ctx, model["outline"], S)
    for f in model["features"]:
        FEATURE_CHECKS[kind_of(ctx, f, model, sim)](ctx, f, S)
    return dict(rows=S.rows, results=S.results, judge=judge)


def _capture_ratio(reg):
    """fitted / fixed px per mm when the fixed capture scale was overruled for the alignment, else None."""
    chk = reg.get("fixed_scale_check") or {}
    if chk.get("used") != "fitted":
        return None
    return float(chk["fitted_px_per_mm"]) / float(chk["fixed_px_per_mm"])


def _absence_evidence(ctx, model, sim, holes, res, others, on_recess, reg):
    """A hole check that found nothing measurable says MISSING; for a hole at another height than the face the
    drawing was fitted on (inside a recess: features_inside_recess) that needs more: seen at an angle, such a hole
    is shifted (parallax) and its opening can be hidden by its own wall or lit from behind. When the searched place
    holds a clean round edge of the hole's size (checks.round_edge_near; not another hole, not a drawn contour),
    the hole is neither found nor shown absent: presence cannot be decided (status UNCERTAIN, presence
    "cannot_decide"); a plain place stays MISSING (evidence of absence). A face-level hole keeps the rule of
    check_hole: no open hole at its place is MISSING (a closed, lit round top there is a plug or an undrilled boss,
    not evidence of a hole; 2026-12-28, WhatsApp 9.04.00 AM (1) H1). Holes outside the photo stay MISSING."""
    from ..drawing_check.checks import round_edge_near
    kh, ka = _k("hole_check"), _k("absence_check")
    edges = None
    undecided = []
    for g in holes:
        r = res.get(g["id"]) or {}
        if r.get("status") != "MISSING" or "meas_x" in r or "outside the photo" in str(r.get("note") or "") \
                or g["id"] not in on_recess:
            if r.get("status") == "MISSING":
                r.setdefault("presence", "missing")
            continue
        if edges is None:
            edges = _drawn_edges(ctx, model, sim, r["exp_r"], ka["drawn_edge_px"])
        reach = kh["recess_reach_radii"]
        ex = [v for k_, v in others.items() if k_ != g["id"]]
        found = round_edge_near(ctx, (r["exp_x"], r["exp_y"]), r["exp_r"], reach, exclude=ex, drawn_edges=edges)
        if found is None:
            r["presence"] = "missing"
            r["note"] = str(r.get("note") or "") + (f"; no round edge of its size within {reach:g} radii (evidence of "
                                                    "absence)")
            continue
        r.update(status="UNCERTAIN", presence="cannot_decide", absence_check=found,
                 note=(f"not found as a measurable hole ({r.get('note')}), but the place is not plain: a clean round "
                       f"edge of its size ({found['r_radii']:g} x its radius, traced on {found['rays_frac']:.0%} of "
                       f"the rays) {found['distance_radii']:g} radii from the expected centre, with no dark interior "
                       "(an open hole lit from behind or seen at an angle, or a pin / plug): presence cannot be "
                       "decided from this photo; check it on the part"))
        undecided.append(g["id"])
    if undecided:
        reg["presence_undecided"] = undecided
        ctx.warn(f"{', '.join(undecided)}: not measurable in this photo, but not shown absent either (a round "
                 "edge of its size near the expected place): presence cannot be decided; check on the part or retake the "
                 "photo more square to the face")


def _drawn_edges(ctx, model, sim, r_px, width):
    """uint8 mask of the drawing's outline and opening / recess / contour polylines mapped into the photo."""
    w = max(1, int(round(max(width[0], width[1] * r_px))))
    m = np.zeros((ctx.H, ctx.W), np.uint8)
    polys = [model["outline"]["pts"]] + [f["pts"] for f in model["features"]
                                         if f.get("kind") in ("opening", "contour") and f.get("pts") is not None]
    for pts in polys:
        q = np.round(sim(np.asarray(pts, float))).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(m, [q], True, 255, 2 * w + 1)
    return m


def _wall_widths(ctx, holes, res):
    """Wall width (holefit.edge_width) of every hole measured by its traced wall, stored as res[id]["edge_width_px"];
    returns the photo's reference (sharp) wall width in px, or None when the soft-edge check is off."""
    ks = _k("soft_edge")
    if not ks["enabled"]:
        return None
    widths = []
    for g in holes:
        r = res.get(g["id"], {})
        if "meas_x" not in r or r.get("seen") == "round edge" or r["meas_r"] >= C["image"]["big_hole_radius_px"] \
                or not np.isfinite(r.get("fit_std", np.nan)):
            continue  # pins/bosses, bores (strongest-edge fit) and spots without a traced wall
        w = edge_width(ctx, r["meas_x"], r["meas_y"], r["meas_r"])
        if w is not None:
            r["edge_width_px"] = w
            widths.append(w)
    if len(widths) >= ks["min_holes"]:
        return float(np.percentile(widths, ks["reference_percentile"]))
    return float(ks["default_reference_px"])


@step("drawing_unknown", needs=("drawing_features",))
def drawing_unknown(ctx):
    """Features in the photo that are not in the drawing (drawing_check/unknown.py): one UNKNOWN row each, a red
    border on the image."""
    D, A, F = ctx.results["drawing_load"], ctx.results["drawing_align"], ctx.results["drawing_features"]
    missing = {r["id"] for r in F["results"] if r.get("status") == "MISSING"}
    not_itself = {r["id"] for r in F["results"] if r.get("status") == "DEVIATES" and r.get("kind") in ("opening", "contour")
                  and not r.get("size_only")}  # a window cut to another size still explains its own place
    found = find_unknown(ctx, D["model"], A["sim"], A["res"], missing, not_itself)
    found, marks = _surface_marks(ctx, A, found)
    found = _assign_one_to_one(ctx, D, A, F, found)
    for u in found:
        F["rows"].append([u["id"], "not in drawing", "", "", "", "", f"{u['mm'][0]:.3f}", f"{u['mm'][1]:.3f}",
                          f"{u['size_mm']:.3f}", "", "", "", "UNKNOWN", u["note"], "UNKNOWN", "no"])
        F["results"].append(dict(id=u["id"], kind="unknown", status="UNKNOWN", dimension_check="UNKNOWN",
                                 detected=False, measured=dict(x=u["mm"][0], y=u["mm"][1], size=u["size_mm"]),
                                 shape=u["shape"], note=u["note"],
                                 **({"physical_evidence": u["evidence"]} if u.get("evidence") else {})))
        pts = u["contour"].tolist()
        if u["shape"] == "round":  # its fitted circle (the region found can be ragged: threads, chamfer)
            ctx.draw("circle", z=5, x=u["x"], y=u["y"], r=u["r_px"], color=RED, width=3)
        elif len(pts) >= 3:
            ctx.draw("polyline", z=5, points=pts, color=RED, width=3, closed=True)
        else:
            ctx.draw("circle", z=5, x=u["x"], y=u["y"], r=0.5 * u["size_mm"] * A["sim"].s, color=RED, width=3)
        ctx.draw("text", z=7, x=u["x"], y=u["y"], text=f"{u['id']} UNKNOWN", color=RED, size=13, dy=-14)
    for u in marks:
        why = "; ".join(u["evidence"]["reasons"])
        note = (f"possible extra feature, about {u['size_mm']:.1f} mm, at ({u['mm'][0]:.1f}, {u['mm'][1]:.1f}) mm: it "
                f"stands out from the surface, but {why}: a stain, discolouration or mark is not counted as an extra "
                "feature; check it on the part")
        F["rows"].append([u["id"], "surface mark?", "", "", "", "", f"{u['mm'][0]:.3f}", f"{u['mm'][1]:.3f}",
                          f"{u['size_mm']:.3f}", "", "", "", "UNCERTAIN", note, "UNCERTAIN", "no"])
        F["results"].append(dict(id=u["id"], kind="unknown", status="UNCERTAIN", dimension_check="UNCERTAIN",
                                 detected=False, measured=dict(x=u["mm"][0], y=u["mm"][1], size=u["size_mm"]),
                                 shape=u["shape"], surface_mark=True, physical_evidence=u["evidence"], note=note))
        ctx.draw("circle", z=5, x=u["x"], y=u["y"], r=u["r_px"], color=STATUS_COL["UNCERTAIN"], width=2)
        ctx.draw("text", z=7, x=u["x"], y=u["y"], text=f"{u['id']} mark?", color=STATUS_COL["UNCERTAIN"], size=12, dy=-14)
    if marks:
        ctx.warn(f"{len(marks)} surface mark(s) ({', '.join(u['id'] for u in marks)}) stand out from the surface but "
                 "show no physical wall (stain, discolouration?): not counted as extra features; check on the part")
    if found:
        ctx.add_legend("unknown", f"Red border + U# = UNKNOWN: {len(found)} feature(s) in the photo that are not in "
                       "the drawing", RED, order=12)
        ctx.warn(f"{len(found)} feature(s) in the photo are not in the drawing (UNKNOWN: "
                 f"{', '.join(u['id'] for u in found)}): an extra hole or opening, or a different part.")
    return dict(unknown=found)


def _surface_marks(ctx, A, found):
    """Split the unexplained regions into extras with geometric evidence of a physical feature and surface marks
    (unknown.physical_evidence): colour or texture alone is no extra. Only gradient-energy blobs ("surface feature")
    are tested: hole-finder spots (dark, round, enclosed) and fitted rims already are geometric evidence, and a slot
    or irregular cut-out has no circular wall to trace. Marks are numbered M1, M2, ... Returns (extras, marks)."""
    from ..drawing_check.unknown import physical_evidence
    widths = [r["edge_width_px"] for r in A["res"].values() if isinstance(r, dict) and r.get("edge_width_px")]
    ref = float(np.percentile(widths, _k("soft_edge")["reference_percentile"])) if len(widths) >= 3 else None
    extras, marks = [], []
    for u in found:
        if u.get("shape") == "surface feature":  # hole-finder spots and fitted rings have geometric evidence
            ev = physical_evidence(ctx, u, ref)
            u["evidence"] = ev
            if not ev["confirmed"]:
                marks.append(dict(u, id=f"M{len(marks) + 1}"))
                continue
        extras.append(u)
    for i, u in enumerate(extras, 1):
        u["id"] = f"U{i}"
    return extras, marks


def _assign_one_to_one(ctx, D, A, F, found):
    """Global one-to-one assignment of drawing holes to detected holes (drawing_check/assign.py): a hole measured on
    another hole's spot loses it (MISSING); a MISSING hole and an unexplained hole of its size that can only be it
    become one MISPLACED feature. Returns the extras that remain, renumbered."""
    from ..drawing_check import assign as asg
    from ..drawing_check.judge import guard_band
    det_size = float(ctx.opt_get("detect_size_tol") or C["tolerance"]["detect_size_mm"])
    out = asg.assign(D["model"], F["results"], found, det_size, _k("detection")["size_frac"])
    by_id = {r["id"]: r for r in F["results"]}
    judge, rs = F["judge"], A["reg"].get("position_reference") or {}
    for hid, taker in out["lost"]:
        by_id[hid].update(status="MISSING", dimension_check="MISSING", detected=False, measured=None, presence="missing",
                          position_dev_mm=None, diameter_dev_mm=None, association="lost to " + taker,
                          note=f"measured on the same hole as {taker} (one hole cannot be two features); no hole of "
                               "its own was found")
    used = set()
    for hid, u, dist in out["misplaced"]:
        r = by_id[hid]
        g = guard_band(dist, r["pos_tol_mm"], judge.unc_pos)
        st = "DEVIATES" if g == "OUT" else "CAN'T VERIFY"
        note = (f"found {dist:.2f} mm from its drawing position: the only unexplained hole of its size that can be "
                f"this feature ({u['id']}, {u['size_mm']:.2f} mm; one-to-one assignment)")
        if st == "DEVIATES" and not rs.get("consistent", True):
            st = "CAN'T VERIFY"
            note += "; the photo's mapping is not consistent with its measurement precision: not confirmed"
        r.update(status=st, dimension_check=st, detected=False,
                 measured=dict(x=u["mm"][0], y=u["mm"][1], size=u["size_mm"]), position_dev_mm=round(dist, 4),
                 diameter_dev_mm=None, position_uncertainty_mm=round(float(judge.unc_pos), 4),
                 position_reference="alignment (feature not in the fit)", association="assigned " + u["id"],
                 note=note)
        used.add(id(u))
        e = A["sim"](np.array([[r["nominal"]["x"], r["nominal"]["y"]]]))[0]
        ctx.draw("line", z=5, points=[[float(e[0]), float(e[1])], [u["x"], u["y"]]], color=RED, width=2)
        ctx.draw("circle", z=5, x=u["x"], y=u["y"], r=u["r_px"], color=RED, width=3)
        ctx.draw("text", z=7, x=u["x"], y=u["y"], text=f"{hid} MISPLACED", color=RED, size=13, dy=-14)
    for hid, uids in out["ambiguous"]:
        r = by_id[hid]
        r["note"] = (r.get("note") or "") + (f"; an unexplained hole of matching size is nearby ({', '.join(uids)}), "
                                              "but another pairing fits nearly as well: not associated (ambiguous)")
    rows = {row[0]: row for row in F["rows"]}
    for hid in [h for h, _ in out["lost"]] + [h for h, _, _ in out["misplaced"]] + [h for h, _ in out["ambiguous"]]:
        r, row = by_id[hid], rows.get(hid)
        if row is not None:
            row[12], row[13], row[14] = r["status"], r["note"], r["dimension_check"]
    rest = [u for u in found if id(u) not in used]
    for i, u in enumerate(rest, 1):
        u["id"] = f"U{i}"
    A["reg"]["assignment"] = dict(method="one-to-one (Hungarian, gated by size and half the neighbour spacing)",
                                  misplaced=[h for h, _, _ in out["misplaced"]], lost=[h for h, _ in out["lost"]],
                                  ambiguous=[h for h, _ in out["ambiguous"]])
    return rest


@step("drawing_pattern", needs=("drawing_features",))
def drawing_pattern(ctx):
    """Pattern-level checks (drawing_check/pattern.py): SPACING (centre-to-centre distances) and PATTERN (the hole
    pattern located against the outline datum). They catch what the per-hole checks cannot: a pattern shifted,
    rotated or scaled as a whole is partly absorbed by the alignment, which is fitted on the same holes."""
    if not _k("pattern")["enabled"]:
        return dict(summary=None)
    from ..drawing_check.pattern import check_pattern
    from ..matching import is_round
    D, A, O, F = (ctx.results[n] for n in DRAWING_STEPS[:4])
    reg = A["reg"]
    rows, results, summary = check_pattern(
        ctx, D["model"], F["results"], reg, A["sim"], dict(O, dpts=A["dpts"]), reg.get("features_inside_recess", ()),
        is_round(D["model"]))
    F["rows"] += rows
    F["results"] += results
    ctx.data["drawing"]["pattern"] = summary
    return dict(summary=summary)


@step("drawing_report", needs=("drawing_features",))
def drawing_report(ctx):
    """Table, counts, console summary, warnings and legend of the drawing check."""
    D, A, O, F = (ctx.results[n] for n in DRAWING_STEPS[:4])  # drawing_unknown appended its rows to F
    report(ctx, D["path"], D["model"], A["sim"], A["reg"], F["rows"], F["results"], O["q"], O, F["judge"], A["fixed"])
    return dict(sim=A["sim"], model=D["model"], results=F["results"])


@step("drawing_match", needs=("part",))
def drawing_match(ctx):
    """The whole drawing check (all drawing_* steps), for --steps lists written before it was split."""
    run(ctx, DRAWING_STEPS)
    return ctx.results["drawing_report"]
