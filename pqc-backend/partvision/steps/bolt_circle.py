"""Round holes on a common circle about the origin (bolt circle). Applies when the outline step found a round part.

Hole sizes are relative to the typical hole radius, positions to the part radius; settings in config
analysis.bolt_circle. The step runs these stages in order, each a function of its own sharing one _Bolt state:

    _coarse_pass        broad Hough search: the bolt-circle radius and the typical hole size
    _fine_pass          Hough sweep over param2 with the hole size known
    _candidates         union of the sweep, with core / surface levels and the holes' polarity
    _validate           hole-like candidates measured (holefit.measure_round_hole): on the circle, off it, rejected
    _number             angular order and numbering, weak-fit warnings
    _hole_types         ringed / small / large / standard, relative to this part's typical hole
    _param2_table       how many final holes each param2 found (sensitivity)
    _census             independent count of round hole-coloured blobs near the circle (no Hough)
    _circle_and_tilt    fitted bolt circle, tilt from its ellipse and the bore's
    _spacing            pitch to the next hole, big gaps
    _outputs            tables, overlay, legend, console summary
"""
import math
from dataclasses import dataclass

import cv2
import numpy as np

from ..core import angle_deg, fit_circle, odd
from ..holefit import measure_round_hole
from ..config import C as CFG
from ..registry import step
from .outline import is_round

GREEN, BLUE, WHITE, RED, YEL, CYAN = ((40, 220, 40), (40, 170, 255), (255, 255, 255), (255, 70, 70), (255, 240, 40),
                                      (60, 230, 230))


@dataclass
class _Bolt:
    """State shared by the stages of one bolt-circle search (filled in as the stages run)."""
    k: dict
    sN: float
    bx: float
    by: float
    oR: float
    bore: dict
    rR: float
    g5: object
    gN5: object
    band: float
    nmin: int
    dom: float = None           # bolt-circle radius (px)
    r_med0: float = None        # typical hole radius from the coarse pass
    P1: int = None
    P2S: list = None
    P2_BASE: int = None
    runs: dict = None           # Hough circles per param2
    RMIN: float = None
    RMAX: float = None
    core_med: float = None
    contrast_med: float = None
    hole_pol: float = None
    holes: list = None
    off_circle: list = None
    rejected: list = None
    uniform: bool = None
    numbering: str = None
    r_med: float = None
    d_med: float = None
    types: dict = None
    tbl: list = None
    census: list = None
    matched: int = None
    bcx: float = None
    bcy: float = None
    bcR: float = None
    Rs: object = None
    spacing: list = None
    typ: float = None


def _hough(s, p2, rmin, rmax, mind, param1=100):
    k, sN = s.k, s.sN
    c = cv2.HoughCircles(s.gN5, cv2.HOUGH_GRADIENT, k["hough_dp"], mind * sN, param1=param1, param2=p2,
                         minRadius=max(2, int(rmin * sN)), maxRadius=max(3, int(math.ceil(rmax * sN))))
    return np.zeros((0, 3)) if c is None else c[0] / sN


def _dominant_radius(s, cands):
    k, bx, by, oR, bore, nmin = s.k, s.bx, s.by, s.oR, s.bore, s.nmin
    rad = np.hypot(cands[:, 0] - bx, cands[:, 1] - by)
    lo, hi = k["radius_range_frac"][0] * oR, k["radius_range_frac"][1] * oR
    if bore:
        lo = max(lo, k["min_bore_radii"] * bore["r"])
    sel = (rad > lo) & (rad < hi)
    if sel.sum() < nmin:
        return None, rad
    bw = max(k["histogram_bin_min_px"], k["histogram_bin_frac"] * oR)
    hist, ed = np.histogram(rad[sel], bins=np.arange(lo, hi + bw, bw))
    kb = int(hist.argmax())
    near = sel & (rad >= ed[kb] - bw) & (rad < ed[kb + 1] + bw)
    return float(np.median(rad[near])), rad


def _coarse_pass(ctx, s):
    """Broad radius range, only to learn the bolt-circle radius and the hole size. False when none is found."""
    k, oR, band, nmin = s.k, s.oR, s.band, s.nmin
    rmin0, rmax0 = k["coarse_radius_frac"][0] * oR, k["coarse_radius_frac"][1] * oR
    dom = None
    for P1 in k["hough_param1"]:
        for p2c in k["coarse_param2"]:
            c0 = _hough(s, p2c, rmin0, rmax0, k["min_dist_radii"] * rmin0, P1)
            dom, rad0 = _dominant_radius(s, c0) if len(c0) else (None, None)
            if dom:
                inb = np.abs(rad0 - dom) / dom <= band
                if inb.sum() >= nmin:
                    break
                dom = None
        if dom:
            break
    if not dom:
        ctx.warn(f"No bolt circle found: fewer than {nmin} hole-like circles share a radius about the centre.")
        return False
    r_med0 = float(np.median(c0[inb, 2]))
    ctx.data["coarse_pass"] = dict(radius_range=[round(rmin0, 1), round(rmax0, 1)], param1=P1, param2=p2c,
                                   dominant_R=dom, typical_hole_r=r_med0)
    s.dom, s.r_med0, s.P1 = dom, r_med0, P1
    return True


def _fine_pass(ctx, s):
    """Radius range from the typical hole, param2 sweep."""
    k, sN, r_med0, P1 = s.k, s.sN, s.r_med0, s.P1
    W = ctx.W
    RMIN = max(k["min_radius_px_normalised"] / sN, k["fine_radius_radii"][0] * r_med0)
    RMAX, MIND = k["fine_radius_radii"][1] * r_med0, k["min_dist_radii"] * r_med0
    f2 = max(1.0, r_med0 * sN / k["param2_ref_radius_px"])  # accumulator votes grow with the (normalised) hole circumference
    P2S = sorted(set(int(round(v * f2)) for v in k["fine_param2"]))
    P2_BASE = int(round(k["fine_param2_base"] * f2))
    ctx.data["hole_search"] = dict(radius_range=[round(RMIN, 1), round(RMAX, 1)], minDist=round(MIND, 1), param1=P1,
                                   param2_values=P2S, param2_base=P2_BASE,
                                   prescribed_width_scaled_range=[round(6 * W / 1200), round(16 * W / 1200)])
    runs = {p2: _hough(s, p2, RMIN, RMAX, MIND, P1) for p2 in P2S}
    dom2, _ = _dominant_radius(s, runs[P2_BASE]) if len(runs[P2_BASE]) else (None, None)
    s.dom = dom2 or s.dom
    ctx.data["dominant_radius_hough"] = s.dom
    s.RMIN, s.RMAX, s.P2S, s.P2_BASE, s.runs = RMIN, RMAX, P2S, P2_BASE, runs


def _candidates(ctx, s):
    """Union over the sweep, strongest param2 first, with each candidate's levels; the holes' polarity."""
    k, bx, by, dom, r_med0, P2S, P2_BASE, runs = s.k, s.bx, s.by, s.dom, s.r_med0, s.P2S, s.P2_BASE, s.runs
    pool = []
    for p2 in sorted(P2S, reverse=True):
        for x, y, r in runs[p2]:
            if all(math.hypot(x - q["x"], y - q["y"]) >= k["dedupe_radii"] * r_med0 for q in pool):
                pool.append(dict(x=float(x), y=float(y), r=float(r), max_param2=p2))
    for q in pool:
        q["R"] = float(math.hypot(q["x"] - bx, q["y"] - by))
        q["ang"] = angle_deg(q["x"], q["y"], bx, by)
        q["dev_pct"] = (q["R"] - dom) / dom * 100
        q["in_band"] = abs(q["dev_pct"]) <= k["band_pct"]
        q["core"] = ctx.disc_stat(q["x"], q["y"], 0, max(2, k["core_radii"] * r_med0))
        q["surface"] = ctx.disc_stat(q["x"], q["y"], k["surface_ring_radii"][0] * r_med0, k["surface_ring_radii"][1] * r_med0)
    ref = [q for q in pool if q["in_band"] and q["max_param2"] >= P2_BASE] or [q for q in pool if q["in_band"]]
    core_med = float(np.median([q["core"] for q in ref]))
    contrast_med = float(np.median([q["surface"] - q["core"] for q in ref]))  # >0: holes darker than surface
    hole_pol = -1.0 if contrast_med > 0 else 1.0
    C = abs(contrast_med)
    ctx.data["hole_levels"] = dict(core_median=core_med, surface_minus_core_median=contrast_med,
                                   holes_are="darker than surface" if hole_pol < 0 else "brighter than surface")
    if C < CFG["image"]["min_contrast"]:
        ctx.warn(f"Holes differ from the surface by only {C:.0f} gray levels: hole validation is unreliable.")
    for q in pool:
        local = (q["core"] - q["surface"]) * hole_pol
        q["hole_like"] = bool(abs(q["core"] - core_med) <= k["core_tolerance"] * C and local >= k["min_local_contrast"] * C)
    s.core_med, s.contrast_med, s.hole_pol = core_med, contrast_med, hole_pol
    return pool


def _validate(ctx, s, pool):
    """Measure every hole-like candidate: on the bolt circle, off it (a clean round hole), or rejected with a
    reason. False when too few holes are on the circle."""
    k, r_med0, hole_pol, core_med, g5, nmin = s.k, s.r_med0, s.hole_pol, s.core_med, s.g5, s.nmin
    holes, off_circle, rejected = [], [], []
    for q in pool:
        if q["hole_like"]:
            m = measure_round_hole(ctx, q["x"], q["y"], r_med0, hole_pol, g5)
            if m is None:
                q["reason"] = "hole-coloured core but no closed wall could be traced"
                rejected.append(q)
                continue
            m["max_param2"] = q["max_param2"]
            if any(math.hypot(m["x"] - o["x"], m["y"] - o["y"]) < k["same_hole_radii"] * r_med0 for o in holes + off_circle):
                continue  # two seeds converged on the same hole
            if q["in_band"]:
                holes.append(m)
            elif m["quality_ok"] and k["off_circle_size_ratio"][0] <= m["r"] / r_med0 <= k["off_circle_size_ratio"][1]:
                off_circle.append(m)
            else:
                q["reason"] = ("off bolt circle by %.1f%% and outline not round (wall fit %.2f px, %d/%d rays): "
                               "likely a pocket, shadow or recess" % (q["dev_pct"], m["fit_std"], m["rays"], m["of"]))
                rejected.append(q)
        else:
            why = []
            if not q["in_band"]:
                why.append("off bolt circle by %.1f%% (limit %g%%)" % (q["dev_pct"], k["band_pct"]))
            why.append("core gray %.0f vs typical hole core %.0f, local surface %.0f: not hole-like (surface mark/edge)"
                       % (q["core"], core_med, q["surface"]))
            q["reason"] = "; ".join(why)
            rejected.append(q)
    s.holes, s.off_circle, s.rejected = holes, off_circle, rejected
    if len(holes) < nmin:
        ctx.warn(f"Only {len(holes)} validated holes on the bolt circle; no pattern measured.")
        return False
    return True


def _number(ctx, s):
    """Angular order and numbering of the holes; warnings for weak fits."""
    k, bx, by, P2_BASE, holes, off_circle = s.k, s.bx, s.by, s.P2_BASE, s.holes, s.off_circle
    for h in holes + off_circle:
        h["R"] = float(math.hypot(h["x"] - bx, h["y"] - by))
        h["ang"] = angle_deg(h["x"], h["y"], bx, by)
    holes.sort(key=lambda h: h["ang"])
    angs = np.array([h["ang"] for h in holes])
    gaps = (np.roll(angs, -1) - angs) % 360
    uniform = gaps.max() - gaps.min() < k["uniform_pitch_deg"]
    if uniform:
        st = int(np.argmin([min(abs(a - 270), 360 - abs(a - 270)) for a in angs]))
        numbering = "pitch is uniform, so hole 1 is the hole nearest 12 o'clock"
    else:
        st = int(np.argmax(gaps))
        numbering = "hole 1 is the hole just before the largest angular gap"
    ctx.data["numbering"] = numbering
    holes = holes[st:] + holes[:st]
    for i, h in enumerate(holes, 1):
        h["n"] = i
        if not h["quality_ok"]:
            ctx.warn(f"Hole {i}: weak wall fit (scatter {h['fit_std']:.2f} px, {h['rays']}/{h['of']} rays"
                     + (f", blob diameter {h['blob_d']:.1f} vs {h['d']:.1f}" if h["blob_d"] else "") + ").")
        if h["max_param2"] < P2_BASE:
            ctx.warn(f"Hole {i} was only found at the permissive param2={h['max_param2']}; check it on the image.")
    off_circle.sort(key=lambda h: (h["R"], h["ang"]))
    for i, h in enumerate(off_circle, 1):
        h["n"] = "A%d" % i
    if off_circle:
        ctx.warn(f"{len(off_circle)} hole-like feature(s) off the main bolt circle (A1...): verify them on the image.")
    s.holes, s.uniform, s.numbering = holes, uniform, numbering


def _hole_types(ctx, s):
    """Hole types, relative to this part's own typical hole."""
    k, holes = s.k, s.holes
    r_med = float(np.median([h["r"] for h in holes]))
    d_med = 2 * r_med
    for h in holes:
        if h["ring_dip"] > k["ring_min_dip"] * max(h["local_contrast"], 1) \
                and h["ring_dip_at_r"] < h["r"] + k["ring_max_offset_radii"] * r_med \
                and h["ring_outer_r"]:
            h["type"] = "ringed"
            h["ring_d"] = 2 * h["ring_outer_r"]
        elif h["d"] < k["size_class"][0] * d_med:
            h["type"] = "small"
        elif h["d"] > k["size_class"][1] * d_med:
            h["type"] = "large"
        else:
            h["type"] = "standard"
    types = {}
    for h in holes:
        types.setdefault(h["type"], []).append(h["n"])
    ctx.data["hole_types"] = types
    if r_med < k["min_reliable_radius_px"]:  # real pixels: below this the groove/ring signal is only 1-2 px wide
        ctx.warn(f"Holes are only about {2 * r_med:.0f} px across: hole types (ringed/small/large) and diameters "
                 "are unreliable.")
    groups = {}
    for t, ns in types.items():
        if t != "standard" and len(ns) >= 2:
            a = sorted(holes[n - 1]["ang"] for n in ns)
            sp = [round((a[(i + 1) % len(a)] - a[i]) % 360, 2) for i in range(len(a))]
            groups[t] = dict(holes=ns, spacing_deg=sp, equally_spaced=bool(max(abs(v - 360 / len(a)) for v in sp) < k["uniform_pitch_deg"]))
    ctx.data["type_group_spacing"] = groups
    s.r_med, s.d_med, s.types = r_med, d_med, types


def _param2_table(ctx, s):
    """param2 sensitivity, deduplicated against the final holes."""
    k, bx, by, dom, band, r_med, holes, rejected = s.k, s.bx, s.by, s.dom, s.band, s.r_med, s.holes, s.rejected
    fx = np.array([[h["x"], h["y"]] for h in holes])
    tbl = []
    for p2 in s.P2S:
        c = s.runs[p2]
        rr = np.hypot(c[:, 0] - bx, c[:, 1] - by) if len(c) else np.zeros(0)
        inb = np.abs(rr - dom) / dom <= band
        dmin = np.array([np.hypot(*(fx - c[i, :2]).T).min() for i in range(len(c))]) if len(c) else np.zeros(0)
        near = dmin < k["dedupe_radii"] * r_med
        uniq = {int(np.hypot(*(fx - c[i, :2]).T).argmin()) for i in np.where(near)[0]}
        tbl.append(dict(param2=p2, raw=int(len(c)), within_3pct=int(inb.sum()), distinct_final_holes=len(uniq),
                        within_3pct_but_rejected=int((inb & ~near).sum())))
    ctx.data["param2_table"] = tbl
    ctx.data["rejected_candidates"] = [{k: q[k] for k in ("x", "y", "r", "R", "ang", "dev_pct", "core", "surface",
                                                          "max_param2", "reason")} for q in rejected]
    s.tbl = tbl


def _census(ctx, s):
    """Independent census: hole-coloured round blobs near the bolt circle, no Hough involved."""
    k, bx, by, dom, r_med, holes = s.k, s.bx, s.by, s.dom, s.r_med, s.holes
    fx = np.array([[h["x"], h["y"]] for h in holes])
    thr = s.core_med + k["census_level"] * s.contrast_med
    b = (((s.g5.astype(np.float32) - thr) * s.hole_pol) > 0).astype(np.uint8)
    n, lab, st, ce = cv2.connectedComponentsWithStats(b)
    census = []
    amin, amax = (v * math.pi * r_med ** 2 for v in k["census_area_ratio"])
    for i in range(1, n):
        rr = float(math.hypot(ce[i, 0] - bx, ce[i, 1] - by))
        if abs(rr - dom) < k["census_band_radii"] * r_med and amin < st[i, 4] < amax:
            x_, y_, w_, h_ = st[i, :4]
            cc, _ = cv2.findContours((lab[y_:y_ + h_, x_:x_ + w_] == i).astype(np.uint8), cv2.RETR_EXTERNAL,
                                     cv2.CHAIN_APPROX_NONE)
            c_ = max(cc, key=cv2.contourArea)
            circ = 4 * math.pi * cv2.contourArea(c_) / max(cv2.arcLength(c_, True) ** 2, 1)
            if circ >= k["census_min_circularity"]:
                census.append(dict(x=float(ce[i, 0]), y=float(ce[i, 1]), area=int(st[i, 4]), R=rr, circularity=circ,
                                   matches_hole=bool(np.hypot(*(fx - ce[i, :2]).T).min() < k["same_hole_radii"] * r_med)))
    matched = sum(c["matches_hole"] for c in census)
    ctx.data["blob_census"] = dict(count=len(census), matched=matched, threshold=thr, items=census)
    if len(census) != len(holes) or matched != len(holes):
        ctx.warn(f"Independent blob count disagrees: {len(census)} round blobs near the bolt circle "
                 f"({matched} match the {len(holes)} holes). Check the annotated image for missed or extra holes.")
    s.census, s.matched = census, matched


def _circle_and_tilt(ctx, s):
    """Fitted bolt circle; tilt from its ellipse and the bore's."""
    k, bx, by, oR, bore, dom, holes = s.k, s.bx, s.by, s.oR, s.bore, s.dom, s.holes
    xy = np.array([[h["x"], h["y"]] for h in holes], np.float32)
    bcx, bcy, bcR, bcstd, _, _ = fit_circle(xy, iters=1)
    Rs = np.array([h["R"] for h in holes])
    ctx.data["bolt_circle"] = dict(mean_R=float(Rs.mean()), std_R=float(Rs.std()), min_R=float(Rs.min()),
                                   max_R=float(Rs.max()), fit_x=bcx, fit_y=bcy, fit_R=bcR, fit_d=2 * bcR,
                                   fit_std=bcstd, offset_from_origin=float(math.hypot(bcx - bx, bcy - by)))
    tilt = {}
    if len(holes) >= 5:
        el = cv2.fitEllipse(xy)
        axr = min(el[1]) / max(el[1])
        tilt.update(bolt_axis_ratio=float(axr), bolt_tilt_deg=float(math.degrees(math.acos(min(axr, 1)))))
    if bore and bore["ellipse"]:
        bax = min(bore["ellipse"][1]) / max(bore["ellipse"][1])
        tilt.update(bore_axis_ratio=float(bax), bore_tilt_deg=float(math.degrees(math.acos(min(bax, 1)))))
    ctx.data["tilt"] = tilt
    if tilt.get("bolt_tilt_deg", 0) > k["max_tilt_deg"]:
        ctx.warn(f"The bolt circle looks elliptical (axis ratio {tilt['bolt_axis_ratio']:.3f}, about "
                 f"{tilt['bolt_tilt_deg']:.0f} deg of tilt): angles, pitches and ratios are distorted, and short or "
                 "shallow notches may be tilt artefacts. Retake top-down.")
    if Rs.std() > k["max_radius_scatter_frac"] * dom:
        ctx.warn(f"Hole distances from the centre vary by {Rs.std():.1f} px (std): tilt, an off-centre bore, "
                 "or a wrong hole.")
    if bore and ctx.data["bolt_circle"]["offset_from_origin"] > k["max_centre_offset_frac"] * oR:
        ctx.warn(f"Bolt-circle centre is {ctx.data['bolt_circle']['offset_from_origin']:.1f} px from the bore centre.")
    s.bcx, s.bcy, s.bcR, s.Rs = bcx, bcy, bcR, Rs


def _spacing(ctx, s):
    """Pitch and distance to the next hole; big gaps."""
    k, holes = s.k, s.holes
    spacing = []
    for i, h in enumerate(holes):
        nx = holes[(i + 1) % len(holes)]
        spacing.append(dict(a=h["n"], b=nx["n"], pitch=float((nx["ang"] - h["ang"]) % 360),
                            dist=float(math.hypot(nx["x"] - h["x"], nx["y"] - h["y"]))))
    pitches = np.array([p["pitch"] for p in spacing])
    typ = float(np.median(pitches))
    for p in spacing:
        p["big"] = bool(p["pitch"] > k["big_gap_ratio"] * typ)
    ctx.data["pitch"] = dict(median=typ, big_gap_threshold=k["big_gap_ratio"] * typ, min=float(pitches.min()),
                             max=float(pitches.max()), uniform=bool(s.uniform),
                             big_gaps=[(p["a"], p["b"]) for p in spacing if p["big"]])
    ctx.data["holes"] = holes
    ctx.data["off_circle_holes"] = s.off_circle
    ctx.data["spacing"] = spacing
    ctx.dims["bolt"] = 2 * s.bcR
    ctx.dims["hole"] = s.d_med
    s.spacing, s.typ = spacing, typ


def _outputs(ctx, s):
    """Tables, overlay, legend and console summary."""
    k, holes, off_circle, rejected, spacing, typ = s.k, s.holes, s.off_circle, s.rejected, s.spacing, s.typ
    bcx, bcy, bcR, r_med, rR, numbering = s.bcx, s.bcy, s.bcR, s.r_med, s.rR, s.numbering
    rows = []
    for h in holes + off_circle:
        rows.append([h["n"], "bolt circle" if h in holes else "off circle", f'{h["ang"]:.2f}', f'{h["R"]:.2f}',
                     f'{h["d"]:.2f}', f'{h["x"]:.2f}', f'{h["y"]:.2f}', h.get("type", ""),
                     f'{h["ring_d"]:.2f}' if "ring_d" in h else ""])
    ctx.table("per-hole table; angles clockwise on screen about the %s; group off circle = not on the bolt circle"
              % ctx.origin[2],
              ["hole", "group", "angle_deg", "radius_from_centre_px", "diameter_px", "x_px", "y_px", "type",
               "ring_outer_diameter_px"], rows,
              length_cols=["radius_from_centre_px", "diameter_px", "ring_outer_diameter_px"])
    ctx.table("neighbour-spacing table; big_gap means pitch > %g x median pitch (%.2f deg)" % (k["big_gap_ratio"], k["big_gap_ratio"] * typ),
              ["from_hole", "to_hole", "pitch_deg", "centre_distance_px", "big_gap"],
              [[p["a"], p["b"], f'{p["pitch"]:.2f}', f'{p["dist"]:.2f}', "yes" if p["big"] else "no"] for p in spacing],
              length_cols=["centre_distance_px"])
    ctx.feature("bolt circle", f"{2 * bcR:.2f}", note=f"{len(holes)} holes")

    ctx.draw("circle", z=0, x=bcx, y=bcy, r=bcR, color=BLUE, width=1)
    for h in holes:
        ctx.draw("circle", z=4, x=h["x"], y=h["y"], r=h["r"] + 0.3 * r_med, color=GREEN, width=2.5)
        x, y = ctx.polar(h["R"] - (h["r"] + 0.055 * rR), h["ang"])
        ctx.draw("text", z=6, x=x, y=y, text=str(h["n"]), color=YEL, size=13)
    for h in off_circle:
        ctx.draw("circle", z=4, x=h["x"], y=h["y"], r=h["r"] + 0.3 * r_med, color=CYAN, width=2.5)
        x, y = ctx.polar(h["R"] - (h["r"] + 0.055 * rR), h["ang"])
        ctx.draw("text", z=6, x=x, y=y, text=h["n"], color=CYAN, size=13)
    for p, h in zip(spacing, holes):
        x, y = ctx.polar(rR * (1.15 if p["big"] else 1.103), h["ang"] + p["pitch"] / 2)
        ctx.draw("text", z=6, x=x, y=y, text=f'{p["pitch"]:.0f}', color=RED if p["big"] else WHITE,
                 size=16 if p["big"] else 14)
    for q in rejected:
        ctx.draw("circle", z=9, debug=True, x=q["x"], y=q["y"], r=q["r"], color=(255, 0, 0), width=1)
    ctx.add_legend("holes", f"Green + number = hole ({len(holes)} on bolt circle; {numbering})", GREEN, order=10)
    ctx.add_legend("pitch", f"Outer figures = angle to next hole in degrees (red = big gap, > {k['big_gap_ratio']:g} x median pitch)",
                   (255, 110, 90), order=30)
    if off_circle:
        ctx.add_legend("off", "Cyan + A# = hole-like feature off the bolt circle (verify)", CYAN, order=40)
    ctx.add_legend("info", "Blue ring = bolt circle.", BLUE, order=91)

    ctx.say(f"hole search radius {s.RMIN:.1f}-{s.RMAX:.1f} px (typical r {s.r_med0:.1f}), param2 sweep {s.P2S}")
    for t in s.tbl:
        ctx.say("  param2 %3d: raw %3d, within band %3d, distinct holes %3d, in-band rejected %d" % (
            t["param2"], t["raw"], t["within_3pct"], t["distinct_final_holes"], t["within_3pct_but_rejected"]))
    ctx.say(f"holes on bolt circle: {len(holes)}  (blob census {len(s.census)}, matched {s.matched})  off-circle: "
            f"{len(off_circle)}  rejected candidates: {len(rejected)}")
    ctx.say(f"bolt circle d={2 * bcR:.2f} px, hole R std {s.Rs.std():.2f} px; types {s.types}")
    for h in holes + off_circle:
        ctx.say("%3s %-8s ang=%6.2f R=%7.2f d=%6.2f (%7.1f,%7.1f) fit=%.2f rays=%d/%d blob_d=%s%s" % (
            h["n"], h.get("type", "-"), h["ang"], h["R"], h["d"], h["x"], h["y"], h["fit_std"], h["rays"], h["of"],
            "%.1f" % h["blob_d"] if h["blob_d"] else "-", " ring_d=%.1f" % h["ring_d"] if "ring_d" in h else ""))
    for p in spacing:
        ctx.say("%2d->%2d pitch=%6.2f dist=%7.1f %s" % (p["a"], p["b"], p["pitch"], p["dist"], "BIG" if p["big"] else ""))


@step("bolt_circle", needs=("part", "outline"), when=is_round)
def bolt_circle(ctx):
    """Hough sweep -> dominant radius -> validate (hole-dark core, round wall) -> refine, type, pitch."""
    k = CFG["analysis"]["bolt_circle"]
    sN = ctx.sN
    s = _Bolt(k=k, sN=sN, bx=ctx.origin[0], by=ctx.origin[1], oR=ctx.part["r"],
              bore=ctx.results.get("bore", {}).get("bore"),
              rR=ctx.results.get("round_rim", {}).get("r", ctx.part["r"]),
              g5=cv2.GaussianBlur(ctx.gray, (odd(max(k["blur_min_px"], k["blur_px"] / sN)),) * 2, 0),
              gN5=cv2.GaussianBlur(ctx.gN, (odd(k["blur_px"]),) * 2, 0),
              band=k["band_pct"] / 100, nmin=k["min_holes"])
    if not _coarse_pass(ctx, s):
        return dict(ok=False)
    _fine_pass(ctx, s)
    pool = _candidates(ctx, s)
    if not _validate(ctx, s, pool):
        return dict(ok=False)
    for stage in (_number, _hole_types, _param2_table, _census, _circle_and_tilt, _spacing, _outputs):
        stage(ctx, s)
    return dict(ok=True, holes=s.holes, off_circle=s.off_circle, dom=s.dom, r_med=s.r_med, r_med0=s.r_med0,
                bcx=s.bcx, bcy=s.bcy, bcR=s.bcR)
