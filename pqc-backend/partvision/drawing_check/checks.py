"""Measurement of single drawing features at their expected place in the photo.

  check_hole(ctx, f, sim, g5)       round hole (or pin/boss seen as a round edge)
  check_opening(ctx, f, sim)        window / slot through the part
  check_contour(ctx, f, sim, band)  inner contour (recess or step edge) along its normals

Each returns a dict with the expected geometry (exp_*) and, when found, the measured one (meas_*), or a status
with a note. They are used both while aligning the drawing (as evidence) and for the final verdicts.
"""
import math

import cv2
import numpy as np

from ..config import C
from ..core import odd
from ..holefit import measure_round_hole, rect_edge_fit, rect_scale_scan
from .common import _k, _resample
from .edges import _normals, edge_offsets


def _surrounded(ctx, x, y, rq, dark=True, margin=None):
    """Fraction of 8 sectors of the ring around a spot that differ from its core in the hole sense (lighter
    around a dark hole, darker around a light one). A hole is enclosed on all sides; a shadow patch is not."""
    k = _k("surround")
    margin = k["margin_gray"] if margin is None else margin
    r0, r1 = k["ring_radii"]
    m = int(math.ceil(r1 * rq)) + 1
    x0, y0 = int(max(x - m, 0)), int(max(y - m, 0))
    x1, y1 = int(min(x + m + 1, ctx.W)), int(min(y + m + 1, ctx.H))
    patch = ctx.gray[y0:y1, x0:x1].astype(np.float32)
    yy, xx = np.ogrid[y0:y1, x0:x1]
    d = np.hypot(xx - x, yy - y)
    core = float(np.mean(patch[d < max(k["core_min_px"], k["core_radii"] * rq)]))
    ang = np.degrees(np.arctan2(yy - y, xx - x)) % 360
    ring = (d >= r0 * rq) & (d < r1 * rq)
    hits = 0
    step = 360 // k["sectors"]
    for a in range(0, 360, step):
        sel = patch[ring & (ang >= a) & (ang < a + step)]
        if sel.size and ((np.median(sel) > core + margin) if dark else (np.median(sel) < core - margin)):
            hits += 1
    return hits / float(k["sectors"])


def _hole_candidates(ctx, c, r, reach):
    """Compact round spots of about hole size (r) within `reach` px of c, nearest first. Dark spots (blind or
    shadowed holes) and light spots (background seen through) both count; crescent-shaped shadows of pocket
    walls and irregular marks do not."""
    k = _k("hole_search")
    m = int(reach + k["window_margin_radii"] * r) + 2
    x0, y0 = int(max(c[0] - m, 0)), int(max(c[1] - m, 0))
    x1, y1 = int(min(c[0] + m, ctx.W)), int(min(c[1] + m, ctx.H))
    g = cv2.GaussianBlur(ctx.gray[y0:y1, x0:x1], (3, 3), 0)
    if g.size == 0 or min(g.shape) < k["min_window_px"]:
        return []
    kw = odd(min(min(g.shape) - 1 if min(g.shape) % 2 == 0 else min(g.shape),
                 max(k["median_window_min_px"], k["median_window_radii"] * r)))
    med = cv2.medianBlur(g, max(3, kw)).astype(np.float32)
    out = []
    for dark, D in ((True, med - g.astype(np.float32)), (False, g.astype(np.float32) - med)):
        peak = float(np.percentile(D, k["peak_percentile"]))
        if peak < C["image"]["min_contrast"]:
            continue
        b = (D > max(float(C["image"]["min_contrast"]), k["peak_frac"] * peak)).astype(np.uint8)
        n, lab, st, ce = cv2.connectedComponentsWithStats(b)
        for i in range(1, n):
            a = st[i, 4]
            req = math.sqrt(a / math.pi)
            w, h = st[i, 2], st[i, 3]
            if not k["size_ratio"][0] * r <= req <= k["size_ratio"][1] * r or max(w, h) > k["max_aspect"] * min(w, h):
                continue
            if a < k["min_compact"] * math.pi * (max(w, h) / 2) ** 2:
                continue  # not compact: crescent shadow, streak or irregular mark
            cx, cy = ce[i, 0] + x0, ce[i, 1] + y0
            d = math.hypot(cx - c[0], cy - c[1])
            if d <= reach and _surrounded(ctx, cx, cy, req, dark=dark) >= k["min_surrounded"]:
                out.append((d, cx, cy, req))
    # Threshold sweep for low-contrast holes (e.g. inside a shadowed pocket): stepping up from the darkest
    # level, a hole shows up as a small compact disc before the surrounding shadow joins it.
    gf = g.astype(np.float32)
    lo_, hi_ = float(np.percentile(gf, k["sweep_percentiles"][0])), float(np.percentile(gf, k["sweep_percentiles"][1]))
    seen = []
    for T in np.arange(lo_ + k["sweep_step_gray"], hi_, k["sweep_step_gray"]):
        n, lab, st, ce = cv2.connectedComponentsWithStats((gf < T).astype(np.uint8))
        for i in range(1, n):
            a = st[i, 4]
            req = math.sqrt(a / math.pi)
            w, h = st[i, 2], st[i, 3]
            if not k["sweep_size_ratio"][0] * r <= req <= k["sweep_size_ratio"][1] * r \
                    or max(w, h) > k["sweep_max_aspect"] * min(w, h) or \
                    a < k["sweep_min_compact"] * math.pi * (max(w, h) / 2) ** 2:
                continue
            cx, cy = ce[i, 0] + x0, ce[i, 1] + y0
            d = math.hypot(cx - c[0], cy - c[1])
            if d <= reach and all(math.hypot(cx - q[1], cy - q[2]) > k["same_spot_radii"] * r for q in out + seen) and \
                    _surrounded(ctx, cx, cy, req, dark=True) >= k["min_surrounded"]:
                seen.append((d, cx, cy, req))
    out += seen
    out.sort()
    return out


def _check_bore(ctx, c, r, k, out):
    """Large hole / bore: the inside wall can show in the photo, so take the strongest edge near the expected
    radius (same method as the bore step) instead of tracing the dark core outward."""
    fe = ctx.ray_edge_fit(c[0], c[1], k["bore_edge_search"][0] * r, k["bore_edge_search"][1] * r,
                          n=k["bore_rays"], floor=max(k["bore_floor_px"], k["bore_floor_radii"] * r))
    ok = fe["rays"] >= k["bore_min_ray_frac"] * k["bore_rays"] \
        and fe["std"] <= max(k["bore_max_scatter_px"], k["bore_max_scatter_radii"] * r)  # inner wall adds scatter
    core0 = ctx.disc_stat(c[0], c[1], 0, k["bore_core_radii"] * r)
    sur0 = ctx.disc_stat(c[0], c[1], k["bore_surround_radii"][0] * r, k["bore_surround_radii"][1] * r)
    if not ok and abs(core0 - sur0) < C["image"]["min_contrast"]:
        out.update(status="MISSING", note=f"no edge and no contrast at the expected place "
                                          f"({abs(core0 - sur0):.0f} gray levels)")
        return out
    out.update(meas_x=fe["x"], meas_y=fe["y"], meas_r=fe["r"], fit_std=fe["std"], fit_rays=fe.get("rays"), quality_ok=bool(ok))
    if k.get("bore_inner_check", False):
        inner = _bore_narrowed(ctx, fe, k)
        if inner is not None:
            out.update(meas_x=inner["x"], meas_y=inner["y"], meas_r=inner["r"], fit_std=inner["std"], quality_ok=True,
                       outer_r=fe["r"], note=f"bore narrowed: the open hole is {inner['r'] / fe['r']:.0%} of the bore "
                                             "edge's diameter (a smaller round opening inside the drawn bore)")
    return out


def _bore_narrowed(ctx, fe, k):
    """A clean, concentric round edge well inside the fitted bore edge (with a real gray step or gradient across
    it): the bore's open hole is narrower than drawn. None when the inside of the bore shows no such edge."""
    r = fe["r"]
    s0, s1 = k["bore_inner_search"]
    n = k["bore_rays"]
    fi = ctx.ray_edge_fit(fe["x"], fe["y"], s0 * r, s1 * r, n=n, floor=max(k["bore_floor_px"], k["bore_floor_radii"] * r))
    if not (np.isfinite(fi["r"]) and s0 * r <= fi["r"] <= s1 * r):
        return None
    if fi["rays"] < k["bore_inner_min_ray_frac"] * n:
        return None
    if fi["std"] > max(k["bore_inner_max_scatter_px"], k["bore_inner_max_scatter_radii"] * fi["r"]):
        return None
    if math.hypot(fi["x"] - fe["x"], fi["y"] - fe["y"]) > k["bore_inner_max_offset_radii"] * r:
        return None
    if not _real_round_edge(ctx, fi["x"], fi["y"], fi["r"], k):
        return None
    # Between the two edges: a narrowed bore shows its floor / the part face (about as bright as the face around
    # the bore); an open bore seen in perspective shows its own wall there, in shadow, and its far end as the
    # smaller circle. Only the first is a narrowed hole.
    band = ctx.disc_stat(fe["x"], fe["y"], fi["r"] + 0.25 * (r - fi["r"]), fi["r"] + 0.75 * (r - fi["r"]))
    face = ctx.disc_stat(fe["x"], fe["y"], k["bore_surround_radii"][0] * r, k["bore_surround_radii"][1] * r)
    if not (np.isfinite(band) and np.isfinite(face)) or face - band > k["bore_inner_wall_dark_gray"]:
        return None
    return fi


def _real_round_edge(ctx, x, y, r, k):
    """Is the fitted circle a real edge? A pin/boss/spot-face edge has either a gray-level step across it or a
    clear radial gradient along it; a filled-in or smeared spot leaves a ring with neither."""
    ci, (co0, co1) = k["edge_check_inside_radii"], k["edge_check_around_radii"]
    step = abs(ctx.disc_stat(x, y, ci[0] * r, ci[1] * r) - ctx.disc_stat(x, y, co0 * r, co1 * r))
    if step >= k["edge_min_step_gray"]:
        return True
    th = np.linspace(0, 2 * np.pi, 90, endpoint=False)
    xs = (x + r * np.cos(th)).astype(np.float32)[None]
    ys = (y + r * np.sin(th)).astype(np.float32)[None]
    m = int(math.ceil(r)) + 4
    xa, ya = int(max(x - m, 0)), int(max(y - m, 0))
    patch = ctx.gs[ya:int(min(y + m + 1, ctx.H)), xa:int(min(x + m + 1, ctx.W))].astype(np.float32)
    if patch.size == 0:
        return False
    gx = cv2.Sobel(patch, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(patch, cv2.CV_32F, 0, 1)
    gxv = cv2.remap(gx, xs - xa, ys - ya, cv2.INTER_LINEAR)[0]
    gyv = cv2.remap(gy, xs - xa, ys - ya, cv2.INTER_LINEAR)[0]
    radial = np.abs(gxv * np.cos(th) + gyv * np.sin(th))
    return float(np.median(radial)) >= k["edge_min_gradient"]


def _round_edge(ctx, c_exp, r, k, out, not_dark_inside=False):
    """No dark hole: is there a round edge of about the right size (pin, boss, plug, spot face)? With
    not_dark_inside, only when the inside of that edge is not darker than just outside it (a pin's top, not a
    hole's dark interior). Updates out and returns True when found."""
    e0, e1 = k["edge_search"]
    fe = ctx.ray_edge_fit(c_exp[0], c_exp[1], e0 * r, e1 * r, n=k["edge_rays"], floor=k["edge_floor_px"])
    if fe["rays"] >= k["edge_min_ray_frac"] * k["edge_rays"] \
            and fe["std"] <= max(k["edge_max_scatter_px"], (k["pin_max_scatter_radii"] if not_dark_inside
                                                            else k["edge_max_scatter_radii"]) * r) and \
            math.hypot(fe["x"] - c_exp[0], fe["y"] - c_exp[1]) <= k["edge_max_offset_radii"] * r \
            and e0 <= fe["r"] / r <= e1:
        if not _real_round_edge(ctx, fe["x"], fe["y"], fe["r"], k):
            return False  # a soft, contrast-free ring (a smear or a filled-in spot), not a pin/boss edge
        if not_dark_inside:
            pi, (po0, po1) = k["pin_inside_radii"], k["pin_around_radii"]
            inside = ctx.disc_stat(fe["x"], fe["y"], 0, pi * fe["r"])
            around = ctx.disc_stat(fe["x"], fe["y"], po0 * fe["r"], po1 * fe["r"])
            if inside < around - C["image"]["min_contrast"]:
                return False  # dark inside: a hole (its counterbore edge), not a pin
        out.update(meas_x=fe["x"], meas_y=fe["y"], meas_r=fe["r"], fit_std=fe["std"], quality_ok=True,
                   seen="round edge", note="round edge found but not a dark hole: pin, boss, plug or spot face")
        return True
    return False


def _ranked_spots(ctx, c_exp, r, reach_k, exclude, k, ks):
    """Hole-shaped spots near the expected place, best first: the nearest compact round spots of about this size
    within reach_k radii, without the places of other drawing holes. Searched further (a hole on a recess floor,
    shifted by parallax), a spot shifted toward the image centre (principal point) is preferred."""
    cands = _hole_candidates(ctx, c_exp, r, reach_k * r)
    cands = [q for q in cands if all(math.hypot(q[1] - ex, q[2] - ey) > ks["exclude_radii"] * er
                                     for ex, ey, er in exclude)]
    sh = k["shift_radii"]
    if reach_k > ks["reach_radii"] and len(cands) > 1:
        # A feature lower than the fitted face (recess floor) is further from the camera, so it appears
        # shifted toward the image centre (principal point). Prefer the spot whose shift points that way.
        toc = np.array([ctx.W / 2 - c_exp[0], ctx.H / 2 - c_exp[1]])
        toc /= max(np.linalg.norm(toc), 1e-9)

        def off_axis(q):
            v = np.array([q[1] - c_exp[0], q[2] - c_exp[1]])
            n = np.linalg.norm(v)
            return 0.0 if n <= sh * r else math.degrees(math.acos(float(np.clip(v @ toc / n, -1, 1))))
        cands.sort(key=lambda q: (off_axis(q) > ks["off_axis_deg"], off_axis(q) if q[0] > sh * r else 0.0, q[0]))
    return cands


def _measure_spot(ctx, spot, r, k, g5, rings, out):
    """Measure the hole at a found spot. Returns (done, c, core, surround): done when out holds a result (a traced
    wall, or the spot itself when it is shifted but its wall too faint to trace); otherwise the caller continues
    from the spot (c) with its core and surround levels."""
    d0, cx_, cy_, _ = spot
    core_r, (s0_, s1_) = rings
    sh = k["shift_radii"]
    lo_s, hi_s = k["measured_size_ratio"]
    c = np.array([cx_, cy_])
    core = ctx.disc_stat(c[0], c[1], 0, core_r)
    sur = ctx.disc_stat(c[0], c[1], s0_ * r, s1_ * r)
    h = measure_round_hole(ctx, c[0], c[1], r, -1.0 if core < sur else 1.0, g5)
    if h is not None and lo_s <= h["r"] / r <= hi_s \
            and math.hypot(h["x"] - c[0], h["y"] - c[1]) <= k["max_recentre_radii"] * r:
        out.update(meas_x=h["x"], meas_y=h["y"], meas_r=h["r"], fit_std=h["fit_std"], fit_rays=h.get("rays"), quality_ok=h["quality_ok"])
        if d0 > sh * r:
            out["note"] = f"hole found {d0 / r * 0.5:.1f} diameters from the drawing position"
        return True, c, core, sur
    if d0 > sh * r:
        # a round, enclosed spot but its wall is too faint to trace (e.g. deep in a shadowed pocket):
        # report the spot itself rather than whatever is at the expected place
        out.update(meas_x=float(cx_), meas_y=float(cy_), meas_r=float(spot[3]), fit_std=float("nan"),
                   quality_ok=False, note="hole located from its dark spot (wall too faint to trace precisely)")
        return True, c, core, sur
    return False, c, core, sur


def _strongest_nearby(ctx, c, r, k, rings):
    """The most hole-like place (largest core vs surround contrast) on a grid within one radius of c:
    (contrast, dx, dy, core, surround)."""
    core_r, (s0_, s1_) = rings
    best = None
    for dx in np.linspace(-r, r, k["grid_steps"]):
        for dy in np.linspace(-r, r, k["grid_steps"]):
            cc = ctx.disc_stat(c[0] + dx, c[1] + dy, 0, core_r)
            ss = ctx.disc_stat(c[0] + dx, c[1] + dy, s0_ * r, s1_ * r)
            if best is None or abs(cc - ss) > best[0]:
                best = (abs(cc - ss), dx, dy, cc, ss)
    return best


def check_hole(ctx, f, sim, g5, reach_k=None, exclude=()):
    """Measure drawing hole f where the alignment `sim` puts it. In order:
      1. outside the photo / too small to measure / a bore (large: _check_bore)
      2. a hole-shaped spot nearby (_ranked_spots): if it is shifted and a clean round edge sits exactly at the
         expected place, that edge wins (a pin in the hole; the spot is its shadow); else measure the spot
      3. no contrast at the expected place: a round edge (pin, boss) or MISSING; or the strongest hole-like
         place within one radius
      4. trace the wall at the place found (measure_round_hole); a round edge or MISSING when it is no hole
    Returns exp_* (expected) and, when found, meas_* (measured), or a status with a note."""
    k, ks = _k("hole_check"), _k("hole_search")
    reach_k = ks["reach_radii"] if reach_k is None else reach_k
    c = sim(np.array([[f["cx"], f["cy"]]]))[0]
    r = f["d"] / 2 * sim.local_scale(f["cx"], f["cy"])
    out = dict(exp_x=c[0], exp_y=c[1], exp_r=r)
    if not (np.all(np.isfinite(c)) and np.isfinite(r)) or not (0 <= c[0] < ctx.W and 0 <= c[1] < ctx.H):
        out.update(status="MISSING", note="the drawing puts this feature outside the photo")
        return out
    if r < C["image"]["min_hole_radius_px"]:
        out.update(status="CAN'T VERIFY", note=f"only {2 * r:.1f} px across in the photo")
        return out
    if r >= C["image"]["big_hole_radius_px"]:
        return _check_bore(ctx, c, r, k, out)
    rings = (max(k["core_min_px"], k["core_radii"] * r), k["surround_radii"])
    core_r, (s0_, s1_) = rings
    core = ctx.disc_stat(c[0], c[1], 0, core_r)
    sur = ctx.disc_stat(c[0], c[1], s0_ * r, s1_ * r)
    searched = abs(core - sur) < C["image"]["min_contrast"]
    sh = k["shift_radii"]
    lo_s, hi_s = k["measured_size_ratio"]
    c_exp = c.copy()

    cands = _ranked_spots(ctx, c_exp, r, reach_k, exclude, k, ks)
    if cands and cands[0][0] > sh * r and k["prefer_centred_round_edge"] and \
            _round_edge(ctx, c_exp, r, k, out, not_dark_inside=True):
        # nothing hole-dark at the expected place, but a clean round edge of the right size exactly there (a pin
        # pressed into the hole, a boss): better evidence than a dark spot beside it, usually the pin's own shadow
        return out
    if cands and (searched or cands[0][0] > sh * r):
        done, c, core, sur = _measure_spot(ctx, cands[0], r, k, g5, rings, out)
        if done:
            return out
    if searched and not cands:
        if _round_edge(ctx, c_exp, r, k, out):
            return out
        out.update(status="MISSING", note=f"no round hole within 1.25 diameters of the expected place "
                                          f"({abs(core - sur):.0f} gray levels contrast there)")
        return out
    if searched:
        # the hole may be shifted: look for the strongest hole-like spot within one diameter
        best = _strongest_nearby(ctx, c, r, k, rings)
        if best[0] < C["image"]["min_contrast"]:
            if _round_edge(ctx, c_exp, r, k, out):
                return out
            out.update(status="MISSING", note=f"no hole contrast at the expected place ({abs(core - sur):.0f} gray levels)")
            return out
        c = c + [best[1], best[2]]
        core, sur = best[3], best[4]
    pol = -1.0 if core < sur else 1.0
    h = measure_round_hole(ctx, c[0], c[1], r, pol, g5)
    bad = h is None or not lo_s <= h["r"] / r <= hi_s
    if searched and (bad or not h["quality_ok"]):
        if _round_edge(ctx, c_exp, r, k, out):
            return out
        out.update(status="MISSING", note="no hole at the expected place; the nearest "
                                          "mark within one diameter is not a round hole")
        return out
    if not cands and not bad and not h["quality_ok"] and k["reject_unsupported_weak_wall"]:
        # contrast at the expected place but no hole-shaped spot anywhere near it, and the wall trace is weak:
        # shading or a highlight band across the face, not a hole (an open hole shows as a compact spot)
        if _round_edge(ctx, c_exp, r, k, out):
            return out
        out.update(status="MISSING", note="no hole at the expected place: only shading there (no hole-shaped "
                                          "spot nearby and no clean round wall)")
        return out
    if bad:
        if _round_edge(ctx, c_exp, r, k, out):
            return out
        out.update(status="MISSING", note="only an irregular mark at the expected place, no round hole or round edge")
        return out
    out.update(meas_x=h["x"], meas_y=h["y"], meas_r=h["r"], fit_std=h["fit_std"], fit_rays=h.get("rays"), quality_ok=h["quality_ok"])
    return out


def round_edge_near(ctx, c, r, reach_k, exclude=(), drawn_edges=None):
    """Evidence against MISSING: is there a clean round edge of the hole's size near the expected place of a hole
    that check_hole could not measure? A MISSING needs evidence of absence (a plain surface there); a hole whose
    interior is lit (the background seen through it, light reflected off its far wall) shows no dark spot, and seen
    at an angle its wall appears only as a crescent -- but its rim still traces as a clean circle. Circles are
    searched on a grid of start points within reach_k radii; one counts when its wall is traced on most rays, it
    is round (scatter), of the hole's size, a real edge (_real_round_edge), not at another drawing hole's place and
    not along a drawn edge (drawn_edges: uint8 mask of the drawing's outline / opening / recess contours in the
    photo; a recess corner's fillet or the outline traces as a clean arc too).
    A pin, plug or boss top also has such an edge: this shows that the photo cannot confirm absence, not that the
    hole is there. Returns dict(x, y, r_radii, distance_radii, rays_frac, scatter_px) of the nearest, or None.
    Settings: config drawing_check.absence_check."""
    k, kh = _k("absence_check"), _k("hole_check")
    n = k["rays"]
    best = None
    steps = np.arange(-reach_k, reach_k + 1e-9, k["grid_radii"])
    for dx in steps:
        for dy in steps:
            if math.hypot(dx, dy) > reach_k:
                continue
            sx, sy = c[0] + dx * r, c[1] + dy * r
            if not (0 <= sx < ctx.W and 0 <= sy < ctx.H):
                continue
            fe = ctx.ray_edge_fit(sx, sy, k["radius_range"][0] * r, k["radius_range"][1] * r, n=n,
                                  floor=kh["edge_floor_px"])
            if fe["rays"] < k["min_ray_frac"] * n or not k["radius_range"][0] <= fe["r"] / r <= k["radius_range"][1] \
                    or math.hypot(fe["x"] - sx, fe["y"] - sy) > k["max_shift_radii"] * r \
                    or fe["std"] > max(kh["edge_max_scatter_px"], kh["edge_max_scatter_radii"] * r):
                continue
            d = math.hypot(fe["x"] - c[0], fe["y"] - c[1])
            if d > reach_k * r or (best is not None and d >= best["distance_radii"] * r):
                continue
            if any(math.hypot(fe["x"] - ex, fe["y"] - ey) <= er + fe["r"] for ex, ey, er in exclude):
                continue  # another drawing hole (or overlapping it)
            if drawn_edges is not None:
                th = np.linspace(0, 2 * np.pi, 72, endpoint=False)
                xs = np.clip(np.round(fe["x"] + fe["r"] * np.cos(th)).astype(int), 0, drawn_edges.shape[1] - 1)
                ys = np.clip(np.round(fe["y"] + fe["r"] * np.sin(th)).astype(int), 0, drawn_edges.shape[0] - 1)
                if float((drawn_edges[ys, xs] > 0).mean()) > k["max_rim_on_drawn_edge"]:
                    continue  # its rim runs along a drawn contour: that contour, not a hole
            if not _real_round_edge(ctx, fe["x"], fe["y"], fe["r"], kh):
                continue
            best = dict(x=round(float(fe["x"]), 1), y=round(float(fe["y"]), 1), r_radii=round(fe["r"] / r, 2),
                        distance_radii=round(d / r, 2), rays_frac=round(fe["rays"] / n, 2),
                        scatter_px=round(float(fe["std"]), 2))
    return best


def check_opening(ctx, f, sim):
    poly = sim(f["pts"])
    x, y, w, h = cv2.boundingRect(poly.astype(np.float32).reshape(-1, 1, 2))
    k = _k("opening_check")
    size = max(w, h)
    m = int(k["window_margin_frac"] * size) + k["window_margin_px"]
    xa, ya, xb, yb = max(x - m, 0), max(y - m, 0), min(x + w + m, ctx.W), min(y + h + m, ctx.H)
    exp = np.zeros((yb - ya, xb - xa), np.uint8)
    cv2.fillPoly(exp, [(poly - [xa, ya]).astype(np.int32)], 1)
    out = dict(exp_poly=poly)
    if min(w, h) < k["min_px"]:
        out.update(status="CAN'T VERIFY", note=f"only {min(w, h)} px wide in the photo")
        return out
    if f.get("shape") == "rectangular" and C["matching"]["opening_rect_fit"]:
        # its four edges, from the expected rectangle (as the drawing-free analysis measures a window): robust to a
        # backdrop that is shaded or partly lit, which breaks a brightness segmentation of the inside
        rect = cv2.minAreaRect(poly.astype(np.float32).reshape(-1, 1, 2))
        seeds = [(rect, 1.0)]
        ks = C["analysis"]["rect_scan"]
        scan = rect_scale_scan(ctx, rect)
        if scan and scan[1] >= ks["min_contrast"] and abs(scan[0] - 1) > ks["use_beyond"]:
            # the strongest concentric rectangle is clearly not the drawn size (a window cut smaller/larger):
            # fit the four edges there first, so its real size is measured instead of reported as missing
            seeds.insert(0, ((rect[0], (rect[1][0] * scan[0], rect[1][1] * scan[0]), rect[2]), scan[0]))
        r = None
        for seed, seed_scale in seeds:
            r = rect_edge_fit(ctx, seed)
            if r and not r["ok"] and seed_scale != 1.0:
                # an off-centre seed puts one side near the end of its search band: fit again from the first fit
                r = rect_edge_fit(ctx, cv2.minAreaRect(np.array(r["corners"], np.float32).reshape(-1, 1, 2)))
            if r and not r["ok"] and seed_scale != 1.0 and r["std"] <= ks["weak_max_scatter_px"] \
                    and r["rays"] >= C["analysis"]["rect_fit"]["min_point_frac"] * r["of"]:
                r = dict(r, ok=True, weak=True)  # double edge (face + wall in perspective): flagged, not dropped
            if r and r["ok"]:
                break
        if r and r["ok"]:
            out["size_scan"] = dict(scale=round(seed_scale, 3), contrast=round(scan[1], 2)) if scan else None
            fit = np.zeros_like(exp)
            corners = np.array(r["corners"])
            cv2.fillPoly(fit, [(corners - [xa, ya]).astype(np.int32)], 1)
            iou = float((fit & exp).sum() / max((fit | exp).sum(), 1))
            out.update(meas_x=r["x"], meas_y=r["y"], meas_L=r["length"], meas_W=r["width"], iou=iou,
                       meas_contour=corners.tolist(), fit_std_px=r["std"],
                       method="4-edge line fit" + (f" (weak: edge scatter {r['std']:.1f} px)" if r.get("weak") else ""))
            return out
    g = ctx.gray[ya:yb, xa:xb].astype(np.float32)
    kb = max(1, int(k["band_frac"] * min(w, h)))
    inner = cv2.erode(exp, np.ones((2 * kb + 1,) * 2, np.uint8))
    ring = cv2.dilate(exp, np.ones((4 * kb + 1,) * 2, np.uint8)) - cv2.dilate(exp, np.ones((2 * kb + 1,) * 2, np.uint8))
    if inner.sum() < k["min_samples"] or ring.sum() < k["min_samples"]:
        out.update(status="CAN'T VERIFY", note="too small to sample")
        return out
    gi, go = float(np.median(g[inner > 0])), float(np.median(g[ring > 0]))
    if abs(gi - go) < C["image"]["min_contrast"]:
        out.update(status="MISSING", note=f"no contrast between inside and around ({abs(gi - go):.0f} gray levels)")
        return out
    b = (((g - (gi + go) / 2) * (1 if gi > go else -1)) > 0).astype(np.uint8)
    n, lab, st, ce = cv2.connectedComponentsWithStats(b)
    if n < 2:
        out.update(status="MISSING", note="nothing segmented")
        return out
    ov = [(int(((lab == i) & (exp > 0)).sum()), i) for i in range(1, n)]
    _, i = max(ov)
    meas = (lab == i).astype(np.uint8)
    iou = float((meas & exp).sum() / max((meas | exp).sum(), 1))
    cc, _ = cv2.findContours(meas, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cc, key=cv2.contourArea)
    (_, _), (rw, rh), _ = cv2.minAreaRect(c)
    out.update(meas_x=float(ce[i, 0] + xa), meas_y=float(ce[i, 1] + ya), meas_L=max(rw, rh), meas_W=min(rw, rh),
               iou=iou, meas_contour=(c[:, 0, :] + [xa, ya]).tolist(), method="brightness region")
    return out


def check_contour(ctx, f, sim, band, holes=()):
    """Edge-based check of an inner contour (recess/step/opening edge) along its normals. holes: drawing holes
    (mm) whose rims lie within the search band; their edges are not taken for the contour's edge."""
    ke = _k("edges")
    poly = sim(_resample(f["pts"], ke["contour_samples"]))
    avoid = []
    for h in holes:
        (x, y), = sim(np.array([[h["cx"], h["cy"]]]))
        avoid.append((x, y, h["d"] / 2 * sim.local_scale(h["cx"], h["cy"])))
    off, st = edge_offsets(ctx, poly, band, None, avoid=avoid)
    found = st >= max(ke["contour_strong_min"], ke["strong_frac"] * float(np.median(st)))
    return dict(exp_poly=poly, off=off, found=found, meas=(poly + off[:, None] * _normals(poly)))
