"""Features in the photo that the drawing does not have: UNKNOWN.

Every hole and opening the drawing-free finder sees on the part (partvision/photofeatures.py) is mapped into the
aligned drawing. It is explained, and not reported, when it is
  - at a drawing hole (centre within max(detection tolerance, half the two sizes)), on a concentric ring's
    edge, or the size of a ring at its centre (a counterbore seen as a whole),
  - inside a plain drawing opening, or about the size of an enclosing one (a recess / step edge), or centred on
    an enclosing opening's edge (a notch drawn in the recess wall),
  - at a place where a drawing feature was measured (a hole shifted by parallax), or
  - outside the drawing outline (background, shadow).
What is left is UNKNOWN: on the part, but not in the drawing (an extra hole, a slot that should not be there).
A drawing feature reported MISSING explains nothing (it is not there), and neither does an opening or contour
that DEVIATES (what is at its place is not that opening, e.g. a round hole where a square window should be).

Besides the hole finder, surface_anomalies() finds anything else on the part's face that stands out from its plain
surface (local edge energy far above the face's typical level, compact): a counterbore whose floor is as bright as
the surface, a pin, a boss, an engraving. Only from anomaly.min_size_mm up: smaller ones are dirt, glints, rust.
Settings: config drawing_check.unknown_features. Image evidence only; the drawing decides only what is expected.
"""
import math

import cv2
import numpy as np

from ..config import C
from .common import _encloses, _k


def _explained(f_mm, size_mm, xy_px, model, res, det_mm, px_per_mm, ku, missing=(), not_itself=()):
    mx, my = f_mm
    outline = np.asarray(model["outline"]["pts"], np.float32).reshape(-1, 1, 2)
    if cv2.pointPolygonTest(outline, (float(mx), float(my)), True) < ku["inside_outline_mm"]:
        return "outside the drawing outline"
    for f in model["features"]:
        if f["id"] in missing or f["id"] in not_itself:
            continue  # not there, or what is there is not this feature: explains nothing
        if f["kind"] == "hole":
            if math.hypot(mx - f["cx"], my - f["cy"]) <= max(det_mm, 0.5 * f["d"] + 0.5 * size_mm):
                return f"at {f['id']}"
        elif f["kind"] == "ring":
            # a concentric ring (counterbore, recess or step edge) explains its own edge, or a feature of about its
            # size at its centre, but not everything inside it: a hole on a recess floor is still a hole
            gap = math.hypot(mx - f["cx"], my - f["cy"])
            lo, hi = ku["enclosing_size_ratio"]
            if abs(gap - 0.5 * f["d"]) <= max(det_mm, 0.5 * size_mm) or \
                    (gap <= max(det_mm, 0.25 * f["d"]) and lo <= size_mm / max(f["d"], 1e-9) <= hi):
                return f"at {f['id']}"
        elif f["kind"] == "opening" and f.get("pts") is not None:
            poly = np.asarray(f["pts"], np.float32).reshape(-1, 1, 2)
            dist = cv2.pointPolygonTest(poly, (float(mx), float(my)), True)
            if dist > -det_mm:
                lo, hi = ku["enclosing_size_ratio"]
                if not _encloses(f, model) or lo <= size_mm / max(f["size"], 1e-9) <= hi:
                    return f"inside {f['id']}"
            # an enclosing opening (a recess) explains its own edge, like a ring: a notch or scallop drawn in the
            # recess wall shows as a blob centred on that edge. A hole on the recess floor is still a hole.
            if _encloses(f, model) and abs(dist) <= max(det_mm, 0.5 * size_mm):
                return f"on the edge of {f['id']}"
    for fid, r in res.items():
        if fid in missing:
            continue
        if "meas_x" in r and math.hypot(xy_px[0] - r["meas_x"], xy_px[1] - r["meas_y"]) <= \
                max(r["meas_r"], det_mm * px_per_mm):
            return f"at measured {fid}"
    return None


def _ring(ys, xs, ka):
    """(cx, cy, r) when pixels lie about one radius from their centre, spread around most of it: the rim of a round
    feature, even when broken into arcs. None otherwise (a scratch, an arc, a blob)."""
    if len(xs) < 20:
        return None
    cx, cy = float(xs.mean()), float(ys.mean())
    rr = np.hypot(xs - cx, ys - cy)
    r = float(np.median(rr))
    if r < 1 or float(np.std(rr)) > ka["ring_max_radial_scatter"] * r:
        return None
    bins = np.unique((np.degrees(np.arctan2(ys - cy, xs - cx)) % 360 // 10).astype(int))
    return (cx, cy, r) if len(bins) / 36.0 >= ka["ring_min_coverage"] else None


def surface_anomalies(ctx):
    """Compact regions on the part's face that stand out from its plain surface: local gradient energy above the
    face's median by anomaly.mad_k robust deviations. [dict(x, y, d (px), contour (px))]. Settings:
    config drawing_check.unknown_features.anomaly."""
    from ..core import odd
    ka = _k("unknown_features")["anomaly"]
    sN, NR = ctx.sN, ctx.NORM_R
    g = ctx.gN.astype(np.float32)
    face = cv2.resize(ctx.part["mask_outer"], (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST)
    face = cv2.erode(face, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(ka["outline_margin_frac"] * NR),) * 2))
    if not face.any():
        return []
    b = cv2.GaussianBlur(g, (3, 3), 0)
    energy = cv2.blur(np.hypot(cv2.Sobel(b, cv2.CV_32F, 1, 0), cv2.Sobel(b, cv2.CV_32F, 0, 1)),
                      (odd(ka["window_frac"] * NR),) * 2)
    v = energy[face > 0]
    med = float(np.median(v))
    thr = med + ka["mad_k"] * 1.4826 * (float(np.median(np.abs(v - med))) + 1e-6)
    strong = ((energy > thr) & (face > 0)).astype(np.uint8)
    # a large round feature's rim breaks into arcs: close small gaps and fill what they enclose, so a ring is judged
    # as the disc it bounds (a scratch encloses nothing and stays thin)
    strong = cv2.morphologyEx(strong, cv2.MORPH_CLOSE, cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (odd(ka["close_frac"] * NR),) * 2))
    ff = np.pad(strong, 1).copy()
    cv2.floodFill(ff, None, (0, 0), 1)
    strong = (strong | (1 - ff[1:-1, 1:-1])) & (face > 0)
    n, lab, st, ce = cv2.connectedComponentsWithStats(strong.astype(np.uint8))
    out = []
    # rims broken into arcs: group the larger components by the ring they lie on
    big = [i for i in range(1, n) if st[i, 4] >= ka["ring_min_arc_px"]]
    used = set()
    for i in big:
        if i in used:
            continue
        x0, y0, w0, h0 = st[i, :4]
        grp = [j for j in big if j not in used and abs(ce[j, 0] - ce[i, 0]) < 2 * max(w0, h0) + ka["radius_frac"][1] * NR
               and abs(ce[j, 1] - ce[i, 1]) < 2 * max(w0, h0) + ka["radius_frac"][1] * NR]
        ys, xs = np.nonzero(np.isin(lab, grp))
        rg = _ring(ys.astype(float), xs.astype(float), ka)
        if rg and ka["radius_frac"][0] * NR <= rg[2] <= ka["ring_max_radius_frac"] * NR:
            used.update(grp)
            poly = cv2.ellipse2Poly((int(round(rg[0] / sN)), int(round(rg[1] / sN))), (int(round(rg[2] / sN)),) * 2,
                                    0, 0, 360, 5)
            out.append(dict(x=rg[0] / sN, y=rg[1] / sN, d=2 * rg[2] / sN, contour=poly, ring=True))
    for i in range(1, n):
        if i in used:
            continue
        req = math.sqrt(st[i, 4] / math.pi)
        if not ka["radius_frac"][0] * NR <= req <= ka["radius_frac"][1] * NR:
            continue
        cc, _ = cv2.findContours((lab == i).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        c = max(cc, key=cv2.contourArea)
        (_, _), (rw, rh), _ = cv2.minAreaRect(c)
        if max(rw, rh) > ka["max_aspect"] * max(min(rw, rh), 1) or \
                cv2.contourArea(c) < ka["min_solidity"] * max(cv2.contourArea(cv2.convexHull(c)), 1):
            continue  # long or ragged: a scratch, machining mark or edge line
        out.append(dict(x=float(ce[i, 0] / sN), y=float(ce[i, 1] / sN), d=2 * req / sN,
                        contour=(c[:, 0, :] / sN).astype(np.int32)))
    return out


def physical_evidence(ctx, u, ref_width_px=None):
    """Geometric evidence that an unexplained round region is a physical feature (a hole, counterbore, boss) and
    not a stain, discolouration or texture patch: a wall traced as a circle all the way round (enough rays, small
    radial scatter) with an edge about as sharp as the photo's own hole walls. Colour or texture alone is no
    evidence. Returns dict(confirmed, rays_frac, scatter_radii, edge_width_px, reasons). Settings:
    config drawing_check.unknown_features.physical_evidence."""
    from ..holefit import edge_width
    k = _k("unknown_features")["physical_evidence"]
    r = max(float(u["r_px"]), 1.0)
    fe = ctx.ray_edge_fit(u["x"], u["y"], k["search_radii"][0] * r, k["search_radii"][1] * r, n=k["rays"],
                          floor=k["edge_floor_px"])
    frac = fe["rays"] / k["rays"]
    scat = fe["std"] / max(fe["r"], 1e-6) if fe["rays"] else None
    w = edge_width(ctx, fe["x"], fe["y"], fe["r"]) if frac >= k["min_ray_frac"] else None
    ref = ref_width_px if ref_width_px else k["default_reference_px"]
    reasons = []
    if frac < k["min_ray_frac"]:
        reasons.append(f"no wall traced round it ({fe['rays']}/{k['rays']} rays)")
    elif scat > k["max_scatter_radii"]:
        reasons.append(f"its boundary is not round (radial scatter {scat:.2f} radii > {k['max_scatter_radii']:g})")
    if w is not None and w > k["max_width_ratio"] * ref:
        reasons.append(f"its edge is soft ({w:.1f} px wide; the photo's hole walls {ref:.1f} px)")
    return dict(confirmed=not reasons, rays_frac=round(frac, 2), scatter_radii=None if scat is None else round(scat, 3),
                edge_width_px=None if w is None else round(w, 1), reference_width_px=round(ref, 1), reasons=reasons)


def find_unknown(ctx, model, sim, res, missing=(), not_itself=()):
    """Photo features the drawing does not explain: [dict(id, shape, x, y (px), size_mm, mm=(x, y) in the drawing,
    contour (px), note)], numbered U1, U2, ... missing: ids of drawing features reported MISSING; not_itself: ids
of openings / contours that DEVIATES (their place holds something else)."""
    from ..photofeatures import photo_features
    ku = _k("unknown_features")
    if not ku["enabled"]:
        return []
    det_mm = float(ctx.opt_get("detect_pos_tol") or C["tolerance"]["detect_position_mm"])
    s = sim.s
    pf = photo_features(ctx.path, ctx.opt_get("segmentation"), ku["sources"])
    out = []
    for h, c in zip(pf["items"], pf["contours"]):
        size_mm = max(h["d"], h.get("length") or 0.0) / s
        if size_mm < ku["min_size_mm"]:
            continue
        m = sim.inverse([[h["x"], h["y"]]])[0]
        if _explained(m, size_mm, (h["x"], h["y"]), model, res, det_mm, s, ku, missing, not_itself):
            continue
        out.append(dict(id=f"U{len(out) + 1}", shape=h["shape"], x=float(h["x"]), y=float(h["y"]), r_px=0.5 * float(h["d"]),
                        size_mm=float(size_mm), mm=(float(m[0]), float(m[1])), contour=np.asarray(c).reshape(-1, 2),
                        note=f"{h['shape']} feature, {size_mm:.2f} mm, at ({m[0]:.1f}, {m[1]:.1f}) mm in drawing "
                             "coordinates: not in the drawing"))
    ka = ku["anomaly"]
    if ka["enabled"]:
        for a in surface_anomalies(ctx):
            size_mm = a["d"] / s
            if size_mm < ka["min_size_mm"] or any(math.hypot(a["x"] - u["x"], a["y"] - u["y"])
                                                   <= max(u["r_px"], 0.5 * a["d"]) for u in out):
                continue  # dirt / glint size, or a feature already reported by the hole finder
            m = sim.inverse([[a["x"], a["y"]]])[0]
            if _explained(m, size_mm, (a["x"], a["y"]), model, res, det_mm, s, ku, missing, not_itself):
                continue
            out.append(dict(id=f"U{len(out) + 1}", shape="round" if a.get("ring") else "surface feature",
                            x=a["x"], y=a["y"], r_px=0.5 * a["d"],
                            size_mm=float(size_mm), mm=(float(m[0]), float(m[1])), contour=a["contour"],
                            note=f"surface feature (stands out from the plain surface: counterbore, pin, boss, mark), "
                                 f"about {size_mm:.1f} mm, at ({m[0]:.1f}, {m[1]:.1f}) mm in drawing coordinates: "
                                 "not in the drawing"))
    return out
