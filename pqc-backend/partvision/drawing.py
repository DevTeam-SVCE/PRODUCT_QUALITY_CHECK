"""Read a drawing (DXF, STEP projection, or JSON spec) into expected features, in mm.

Coordinates are converted to screen convention (y down) so a top view looks the same as a photo of
that face. Annotation is ignored: dimensions, text, hatches, centre/hidden lines, title-block frames.

Feature model (all mm, y down):
  outline  : dict(pts=(N,2) polygon, area, round=bool)
  features : list of dict(id, kind, rank, prominent, tol, pos_tol, ...)
             kind 'hole'    -> cx, cy, d
             kind 'opening' -> pts polygon, shape (round/slot/rectangular/irregular), length, width
             kind 'ring'    -> cx, cy, d  (concentric with a hole: counterbore/chamfer; not measured)
             kind 'visual'  -> cx, cy, d  (listed only; from a spec with "check": "visual")
"""
import json
import math
import os

import cv2
import numpy as np

from .config import C

UNIT_MM = {0: None, 1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 8: 0.0254, 9: 0.0254 * 1e-3, 13: 1e-3, 14: 0.1}


def _shape_of(pts):
    c = pts.astype(np.float32).reshape(-1, 1, 2)
    area = abs(cv2.contourArea(c))
    perim = cv2.arcLength(c, True)
    circ = 4 * math.pi * area / max(perim ** 2, 1e-12)
    (_, _), (w, h), _ = cv2.minAreaRect(c)
    L, Wd = max(w, h), min(w, h)
    solidity = area / max(cv2.contourArea(cv2.convexHull(c)), 1e-12)
    k = C["drawing"]["shapes"]
    if circ >= k["round_min_circularity"]:
        shape = "round"
    elif L / max(Wd, 1e-9) >= k["slot_min_aspect"] and solidity >= k["slot_min_solidity"]:
        shape = "slot"
    elif area / max(w * h, 1e-12) >= k["rect_min_fill"]:
        shape = "rectangular"
    else:
        shape = "irregular"
    return shape, area, L, Wd


def _centroid(pts):
    M = cv2.moments(pts.astype(np.float32).reshape(-1, 1, 2))
    return (M["m10"] / M["m00"], M["m01"] / M["m00"]) if M["m00"] else tuple(pts.mean(0))


def _inside(poly, x, y):
    return cv2.pointPolygonTest(poly.astype(np.float32).reshape(-1, 1, 2), (float(x), float(y)), False) > 0


def _chain(segs, tol):
    """Join open polylines end-to-end into closed loops. Returns loops, leftover open chains."""
    segs = [np.asarray(s, float) for s in segs if len(s) >= 2]
    used = [False] * len(segs)
    loops, open_ = [], []
    for i, s in enumerate(segs):
        if used[i]:
            continue
        used[i] = True
        chain = s.copy()
        if np.linalg.norm(chain[0] - chain[-1]) <= tol and len(chain) > 2:
            loops.append(chain[:-1])
            continue
        grew = True
        while grew:
            grew = False
            for j, t in enumerate(segs):
                if used[j]:
                    continue
                if np.linalg.norm(t[0] - chain[-1]) <= tol:
                    chain = np.vstack([chain, t[1:]])
                elif np.linalg.norm(t[-1] - chain[-1]) <= tol:
                    chain = np.vstack([chain, t[::-1][1:]])
                elif np.linalg.norm(t[-1] - chain[0]) <= tol:
                    chain = np.vstack([t[:-1], chain])
                elif np.linalg.norm(t[0] - chain[0]) <= tol:
                    chain = np.vstack([t[::-1][:-1], chain])
                else:
                    continue
                used[j] = grew = True
                if np.linalg.norm(chain[0] - chain[-1]) <= tol:
                    break
            if np.linalg.norm(chain[0] - chain[-1]) <= tol and len(chain) > 3:
                loops.append(chain[:-1])
                chain = None
                break
        if chain is not None:
            open_.append(chain)
    return loops, open_


def load_dxf(path, notes):
    import ezdxf
    from ezdxf import path as ezpath

    doc = ezdxf.readfile(path)
    units = int(doc.header.get("$INSUNITS", 0))
    k = UNIT_MM.get(units) or float(C["drawing"]["default_units_mm"])
    if units == 0:
        notes.append(f"The DXF has no unit setting ($INSUNITS = 0); assuming {k} mm per unit "
                     "(config drawing.default_units_mm).")

    def ltype(e):
        lt = (e.dxf.get("linetype", "BYLAYER") or "BYLAYER").upper()
        if lt in ("BYLAYER", "BYBLOCK"):
            try:
                lt = doc.layers.get(e.dxf.layer).dxf.linetype.upper()
            except Exception:
                lt = "CONTINUOUS"
        return lt

    def walk(entities, depth=0):
        for e in entities:
            if e.dxftype() == "INSERT" and depth < C["drawing"]["max_block_depth"]:
                yield from walk(e.virtual_entities(), depth + 1)
            else:
                yield e

    circles, segs, skipped = [], [], {}
    for e in walk(doc.modelspace()):
        t = e.dxftype()
        layer = (e.dxf.get("layer", "0") or "0").upper()
        why = None
        if t in C["drawing"]["skip_entity_types"]:
            why = t.lower()
        elif any(w in layer for w in C["drawing"]["skip_layer_words"]):
            why = f"layer {layer}"
        elif any(w in ltype(e) for w in C["drawing"]["skip_linetype_words"]):
            why = f"linetype {ltype(e)}"
        if why:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        if t == "CIRCLE":
            c = e.dxf.center
            circles.append((c.x * k, -c.y * k, e.dxf.radius * k, layer))
            continue
        try:
            p = ezpath.make_path(e)
        except Exception:
            skipped[f"unsupported {t}"] = skipped.get(f"unsupported {t}", 0) + 1
            continue
        pts = np.array([(v.x * k, -v.y * k) for v in p.flattening(distance=C["drawing"]["flatten_mm"])], float)
        if len(pts) >= 2:
            segs.append(pts)
    return circles, segs, skipped, dict(units=units, mm_per_unit=k)


def _rect_like_frame(loop, others, circles):
    """An axis-aligned rectangle enclosing another big loop that holds all circles: a drawing border."""
    shape, area, L, Wd = _shape_of(loop)
    if shape != "rectangular":
        return False
    for o in others:
        if o is loop:
            continue
        a = abs(cv2.contourArea(o.astype(np.float32).reshape(-1, 1, 2)))
        if a > C["drawing"]["frame_min_inner_frac"] * area and all(_inside(loop, *p) for p in o[::max(1, len(o) // 20)]):
            return True
    return False


def build(circles, loops, open_, notes, default_tol, default_pos_tol):
    """Pick the outline (the closed loop holding the most circles) and classify everything inside it."""
    cands = [("loop", l) for l in loops]
    for (x, y, r, _) in circles:
        th = np.linspace(0, 2 * np.pi, 360, endpoint=False)
        cands.append(("circle", np.c_[x + r * np.cos(th), y + r * np.sin(th)]))
    if not cands:
        raise SystemExit("No closed outline found in the drawing (lines do not join into a loop).")

    def score(c):
        poly = c[1]
        n_in = sum(1 for (x, y, r, _) in circles if _inside(poly, x, y)
                   and 2 * r < C["drawing"]["max_hole_frac"] * np.ptp(poly, 0).max())
        return (n_in, abs(cv2.contourArea(poly.astype(np.float32).reshape(-1, 1, 2))))

    frames = [l for l in loops if _rect_like_frame(l, loops, circles)]
    if frames:
        notes.append(f"{len(frames)} rectangular frame(s) around the drawing were treated as borders and ignored.")
        loops = [l for l in loops if not any(l is f for f in frames)]
        cands = [c for c in cands if not (c[0] == "loop" and any(c[1] is f for f in frames))]
    kind, outline = max(cands, key=score)
    oarea = abs(cv2.contourArea(outline.astype(np.float32).reshape(-1, 1, 2)))
    osize = float(np.ptp(outline, 0).max())
    n_views = sum(1 for l in loops if l is not outline and not _inside(outline, *_centroid(l))
                  and abs(cv2.contourArea(l.astype(np.float32).reshape(-1, 1, 2))) > C["drawing"]["other_view_frac"] * oarea)
    if n_views:
        notes.append(f"{n_views} other closed shape(s) outside the chosen outline (other views?) were ignored.")

    feats = []
    inner_circles = [c for c in circles if _inside(outline, c[0], c[1]) and 2 * c[2] < C["drawing"]["max_hole_frac"] * osize]
    # concentric groups: smallest = hole, larger = ring (counterbore / chamfer / boss edge)
    groups = []
    for c in sorted(inner_circles, key=lambda c: c[2]):
        for g in groups:
            if math.hypot(c[0] - g[0][0], c[1] - g[0][1]) <= C["drawing"]["concentric_frac"] * osize + 1e-3:
                g.append(c)
                break
        else:
            groups.append([c])
    for g in groups:
        x, y, r, layer = g[0]
        feats.append(dict(kind="hole", cx=x, cy=y, d=2 * r, size=2 * r, layer=layer))
        for (_, _, r2, l2) in g[1:]:
            feats.append(dict(kind="ring", cx=x, cy=y, d=2 * r2, size=2 * r2, layer=l2, of_hole=len(feats)))
    for l in loops:
        if l is outline:
            continue
        cx, cy = _centroid(l)
        if not all(_inside(outline, *p) for p in l[::max(1, len(l) // 40)]):
            continue  # must lie completely inside the part outline
        shape, area, L, Wd = _shape_of(l)
        if shape == "round":  # a hole drawn as arcs
            r = math.sqrt(area / math.pi)
            feats.append(dict(kind="hole", cx=cx, cy=cy, d=2 * r, size=2 * r, layer="loop"))
        else:
            feats.append(dict(kind="opening", pts=l, cx=cx, cy=cy, shape=shape, length=L, width=Wd,
                              size=2 * math.sqrt(area / math.pi), area=area))
    if open_:
        notes.append(f"{len(open_)} open line chain(s) did not close into shapes (edges, bend lines or steps "
                     "seen in this view); they are not checked.")
    return _finish(outline, kind == "circle", feats, default_tol, default_pos_tol)


def link_hole_rings(feats):
    """Rings drawn just around a hole (chamfer, countersink, counterbore, thread circle; config drawing.hole_ring_*):
    the hole gets drawing_chamfer_mm = (largest such ring d - hole d) / 2 and ring_ids; each ring gets of_hole."""
    k = C["drawing"]
    rings = [g for g in feats if g["kind"] == "ring" and g.get("d")]
    for h in (g for g in feats if g["kind"] == "hole"):
        limit = h["d"] + max(float(k["hole_ring_max_extra_mm"]), float(k["hole_ring_max_extra_frac"]) * h["d"])
        own = [g for g in rings if math.hypot(g["cx"] - h["cx"], g["cy"] - h["cy"]) <= float(k["hole_ring_concentric_mm"])
               and h["d"] < g["d"] <= limit and not g.get("of_hole")]
        if own:
            h["drawing_chamfer_mm"] = round((max(g["d"] for g in own) - h["d"]) / 2, 4)
            h["ring_ids"] = [g["id"] for g in sorted(own, key=lambda g: g["d"])]
            for g in own:
                g["of_hole"] = h["id"]
    return feats


def _finish(outline, is_round, feats, default_tol, default_pos_tol):
    oarea = abs(cv2.contourArea(outline.astype(np.float32).reshape(-1, 1, 2)))
    osize = float(np.ptp(outline, 0).max())
    # prominence: bigger features first; 'prominent' = at least 3% of the part size
    order = sorted([f for f in feats if f["kind"] in ("hole", "opening")], key=lambda f: -f["size"])
    counters = {"hole": 0, "opening": 0, "ring": 0, "visual": 0}
    for rank, f in enumerate(order, 2):
        f["rank"] = rank
    for f in feats:
        f.setdefault("rank", None)
        f["prominent"] = bool(f["kind"] in ("hole", "opening") and f["size"] >= C["drawing"]["prominent_fraction"] * osize)
        f.setdefault("tol", default_tol)
        f.setdefault("pos_tol", default_pos_tol)
    for f in sorted(feats, key=lambda f: (f["rank"] or 999)):
        counters[f["kind"]] += 1
        f.setdefault("id", {"hole": "H", "opening": "W", "ring": "RING", "visual": "V"}[f["kind"]] + str(counters[f["kind"]]))
    link_hole_rings(feats)
    return dict(outline=dict(pts=np.asarray(outline, float), area=oarea, size=osize, round=is_round, rank=1,
                             tol=default_tol), features=sorted(feats, key=lambda f: (f["rank"] or 999)))


def load_spec(path, default_tol, default_pos_tol, notes, sources=("default", "default")):
    """JSON spec (mm, y down like the drawing as you read it on paper):
    {"outline": {"type": "rect", "length": 90, "width": 56}   or {"type": "circle", "d": 110}
                 or {"type": "polygon", "points": [[x, y], ...]},
     "tolerance": 0.2, "position_tolerance": 0.2,
     "holes": [{"id": "H1", "x": 10, "y": 10, "d": 5, "tol": 0.1, "pos_tol": 0.15}],
     "openings": [{"id": "W1", "type": "rect", "x": 40, "y": 28, "length": 25, "width": 25, "angle": 0},
                  {"id": "S1", "type": "slot", "x": 20, "y": 40, "length": 12, "width": 4, "angle": 90},
                  {"id": "P1", "type": "polygon", "points": [[...], ...]}],
     "visual": [{"id": "pin", "x": 80, "y": 10, "d": 6}]}"""
    s = json.load(open(path))
    tol = float(s.get("tolerance", default_tol))
    ptol = float(s.get("position_tolerance", s.get("tolerance", default_pos_tol)))
    # tolerance sources: stated in this spec ("drawing_spec") or the caller's default (sources)
    tol_src = "drawing_spec" if "tolerance" in s else sources[0]
    ptol_src = "drawing_spec" if ("position_tolerance" in s or "tolerance" in s) else sources[1]

    def src(item, key, fallback):
        return "drawing_spec" if key in item else fallback
    o = s["outline"]
    if o["type"] == "rect":
        L, Wd = float(o["length"]), float(o["width"])
        outline = np.array([[0, 0], [L, 0], [L, Wd], [0, Wd]], float)
    elif o["type"] == "circle":
        r = float(o["d"]) / 2
        th = np.linspace(0, 2 * np.pi, 360, endpoint=False)
        outline = np.c_[r + r * np.cos(th), r + r * np.sin(th)]
    else:
        outline = np.array(o["points"], float)
    feats = []
    for h in s.get("holes", []):
        feats.append(dict(kind="hole", id=h.get("id"), cx=float(h["x"]), cy=float(h["y"]), d=float(h["d"]),
                          size=float(h["d"]), tol=float(h.get("tol", tol)), pos_tol=float(h.get("pos_tol", ptol)),
                          tol_source=src(h, "tol", tol_src), pos_tol_source=src(h, "pos_tol", ptol_src)))
        if h.get("id") is None:
            feats[-1].pop("id")
    for w in s.get("openings", []):
        if w["type"] == "polygon":
            pts = np.array(w["points"], float)
        else:
            L, Wd, a = float(w["length"]), float(w["width"]), math.radians(float(w.get("angle", 0)))
            if w["type"] == "slot":
                r = Wd / 2
                th1 = np.linspace(-np.pi / 2, np.pi / 2, 30)
                half = np.r_[np.c_[(L / 2 - r) + r * np.cos(th1), r * np.sin(th1)],
                             np.c_[-(L / 2 - r) - r * np.cos(th1), -r * np.sin(th1)]]
                pts = half
            else:
                pts = np.array([[-L / 2, -Wd / 2], [L / 2, -Wd / 2], [L / 2, Wd / 2], [-L / 2, Wd / 2]], float)
            R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
            pts = pts @ R.T + [float(w["x"]), float(w["y"])]
        shape, area, L_, W_ = _shape_of(pts)
        f = dict(kind="opening", pts=pts, cx=_centroid(pts)[0], cy=_centroid(pts)[1], shape=shape, length=L_,
                 width=W_, size=2 * math.sqrt(area / math.pi), area=area, tol=float(w.get("tol", tol)),
                 pos_tol=float(w.get("pos_tol", ptol)), tol_source=src(w, "tol", tol_src),
                 pos_tol_source=src(w, "pos_tol", ptol_src))
        if w.get("id"):
            f["id"] = w["id"]
        feats.append(f)
    for v in s.get("visual", []):
        feats.append(dict(kind="visual", id=v.get("id", "V"), cx=float(v["x"]), cy=float(v["y"]),
                          d=float(v.get("d", 0)), size=float(v.get("d", 0))))
    model = _finish(outline, o["type"] == "circle", feats, tol, ptol)
    model["outline"]["tol_source"] = tol_src
    return model


def build_raster(circles, segs, notes, default_tol, default_pos_tol, outline_is_part=False):
    """Topology from a fine raster of the line work: robust to T-junctions, tiny gaps and holes drawn as arcs.
    Outline = outer boundary of the view holding the most holes. Inner features = regions enclosed entirely
    inside it (regions that touch the outline are just the body split by step/edge lines)."""
    pts_all = [s for s in segs] + [np.array([[x - r, y - r], [x + r, y + r]]) for x, y, r, _ in circles]
    if not pts_all:
        raise SystemExit("The drawing has no geometry after removing annotation.")
    allp = np.vstack(pts_all)
    lo, hi = allp.min(0), allp.max(0)
    ext = float((hi - lo).max())
    k = min(float(C["drawing"]["raster_max_px_per_mm"]), float(C["drawing"]["raster_max_px"]) / max(ext, 1e-9))
    kd = C["drawing"]["raster"]
    pad = kd["pad_px"]
    Wc, Hc = int((hi[0] - lo[0]) * k) + 2 * pad, int((hi[1] - lo[1]) * k) + 2 * pad

    def to_px(p):
        return np.round((np.asarray(p) - lo) * k * 16 + pad * 16).astype(np.int32)

    def to_mm(c):
        return (np.asarray(c, float) - pad) / k + lo

    lines = np.zeros((Hc, Wc), np.uint8)
    for sg in segs:
        cv2.polylines(lines, [to_px(sg).reshape(-1, 1, 2)], False, 255, 1, cv2.LINE_8, shift=4)
    for x, y, r, _ in circles:
        cv2.circle(lines, tuple(to_px([x, y])), int(round(r * k * 16)), 255, 1, cv2.LINE_8, shift=4)
    lines = cv2.morphologyEx(lines, cv2.MORPH_CLOSE, np.ones((kd["close_px"],) * 2, np.uint8))  # seal sub-0.1 mm gaps
    circ_px = [to_px([x, y]) / 16 for x, y, r, _ in circles]

    def n_inside(c):
        return sum(cv2.pointPolygonTest(c, (float(q[0]), float(q[1])), False) > 0 for q in circ_px)

    def regions(work):
        filled = work.copy()
        ff = np.zeros((Hc + 2, Wc + 2), np.uint8)
        cv2.floodFill(filled, ff, (0, 0), 128)
        solid_ = (filled != 128).astype(np.uint8)  # everything enclosed by line work, plus the lines
        comps_, _ = cv2.findContours(solid_, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        comps_ = [c for c in comps_ if cv2.contourArea(c) > kd["min_region_px"]]
        best_ = max(comps_, key=lambda c: (n_inside(c), cv2.contourArea(c))) if comps_ else None
        return solid_, comps_, best_

    n_frames = 0
    while True:
        solid, comps, best = regions(lines)
        if not comps:
            raise SystemExit("No closed outline found in the drawing.")
        # a rectangular border around everything: erase it and look again
        ap = cv2.approxPolyDP(best, kd["frame_corner_approx_frac"] * cv2.arcLength(best, True), True)
        x_, y_, w_, h_ = cv2.boundingRect(best)
        if not outline_is_part and len(ap) == 4 and cv2.contourArea(best) > kd["frame_min_fill"] * w_ * h_ \
                and n_frames < kd["max_frames"]:
            inner = cv2.erode(solid, np.ones((5, 5), np.uint8))
            free = ((inner > 0) & (lines == 0)).astype(np.uint8)
            n, lab, st, _ = cv2.connectedComponentsWithStats(free, connectivity=4)
            if n > 1 and st[1:, 4].max() > kd["frame_min_empty"] * w_ * h_:  # mostly empty inside: a frame?
                trial = lines.copy()
                cv2.drawContours(trial, [best], -1, 0, 5)
                _, comps_t, best_t = regions(trial)
                # a border frame encloses the part, whose own outline still holds every circle the frame held and
                # is much larger than those circles; a plain plate with a few holes (mostly empty too) falls apart
                # into its holes (the best region is then a hole disc itself): keep the plate as the outline
                held = [r for (x, y, r, _), q in zip(circles, circ_px)
                        if best_t is not None and cv2.pointPolygonTest(best_t, (float(q[0]), float(q[1])), False) > 0]
                discs = sum(math.pi * (r * k) ** 2 for r in held)
                if best_t is not None and n_inside(best_t) >= n_inside(best) \
                        and cv2.contourArea(best_t) > 4.0 * max(discs, 1.0):
                    lines = trial
                    n_frames += 1
                    continue
        break
    if n_frames:
        notes.append(f"{n_frames} rectangular border frame(s) around the drawing were ignored.")
    others = [c for c in comps if c is not best and cv2.contourArea(c) > kd["other_view_frac"] * cv2.contourArea(best)]
    if others:
        notes.append(f"{len(others)} other view(s)/shape(s) outside the chosen outline were ignored.")
    outline = to_mm(best[:, 0, :])
    comp_mask = np.zeros_like(lines)
    cv2.drawContours(comp_mask, [best], -1, 1, -1)
    band = comp_mask - cv2.erode(comp_mask, np.ones((kd["outline_band_px"],) * 2, np.uint8))
    free = ((comp_mask > 0) & (lines == 0)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(free, connectivity=4)
    faces, n_body = [], 0
    for i in range(1, n):
        if st[i, 4] < kd["min_face_px"]:
            continue
        x_, y_, w_, h_ = st[i, :4]
        f = (lab[y_:y_ + h_, x_:x_ + w_] == i).astype(np.uint8)
        fd = cv2.dilate(np.pad(f, 2), np.ones((5, 5), np.uint8))
        if (fd & np.pad(band[y_:y_ + h_, x_:x_ + w_], 2)).any():
            n_body += 1
            continue
        cc, _ = cv2.findContours(cv2.dilate(np.pad(f, 2), np.ones((3, 3), np.uint8)), cv2.RETR_EXTERNAL,
                                 cv2.CHAIN_APPROX_NONE)
        c = max(cc, key=cv2.contourArea)[:, 0, :] + [x_ - 2, y_ - 2]
        faces.append(to_mm(c))
    if n_body > 1:
        notes.append(f"The part body is split by internal edge/step lines into {n_body} regions; those edges are "
                     "not checked.")
    # round loops -> circles; merge with CIRCLE entities
    rounds, contours = [], []
    from .core import fit_circle
    for fpts in faces:
        # traced loops have staircase edges, so judge roundness by circle-fit residual, not circularity
        cx, cy, r, std, used, _ = fit_circle(fpts, iters=3, floor=kd["circle_floor_px"] / k)
        if used >= kd["circle_min_inliers"] * len(fpts) and std <= max(kd["circle_max_scatter_px"] / k,
                                                                        kd["circle_max_scatter_frac"] * r):
            rounds.append((cx, cy, r, "arcs"))
        else:
            contours.append(fpts)
    oc = outline.astype(np.float32).reshape(-1, 1, 2)
    allc = [c for c in circles if cv2.pointPolygonTest(oc, (float(c[0]), float(c[1])), False) > 0
            and 2 * c[2] < C["drawing"]["max_hole_frac"] * ext]
    for r_ in rounds:
        if not any(math.hypot(r_[0] - c[0], r_[1] - c[1]) < kd["same_circle_mm"]
                   and abs(r_[2] - c[2]) < kd["same_radius_mm"] for c in allc):
            allc.append(r_)
    feats = []
    groups = []
    for c in sorted(allc, key=lambda c: c[2]):
        for g in groups:
            if math.hypot(c[0] - g[0][0], c[1] - g[0][1]) <= max(kd["concentric_min_mm"], C["drawing"]["concentric_frac"] * ext):
                g.append(c)
                break
        else:
            groups.append([c])
    for g in groups:
        x, y, r, layer = g[0]
        feats.append(dict(kind="hole", cx=x, cy=y, d=2 * r, size=2 * r, layer=layer))
        for (_, _, r2, l2) in g[1:]:
            if r2 - g[0][2] > kd["ring_min_step_mm"]:
                feats.append(dict(kind="ring", cx=x, cy=y, d=2 * r2, size=2 * r2, layer=l2))
    for l in contours:
        cx, cy = _centroid(l)
        shape, area, L, Wd = _shape_of(l)
        feats.append(dict(kind="opening", pts=l, cx=cx, cy=cy, shape=shape, length=L, width=Wd,
                          size=2 * math.sqrt(area / math.pi), area=area))
    return _finish(outline, False, feats, default_tol, default_pos_tol)


# Where a feature's tolerance came from (reported per feature as tol_source / pos_tol_source):
#   "drawing_spec" - stated in the drawing file itself (JSON spec: per feature or its global "tolerance")
#   "parts_library" - approved for this part in its parts-library sidecar (NAME.part.json next to the drawing:
#                    "tolerance_mm", "position_tolerance_mm", "feature_tolerances"; see apply_library_tolerances)
#   "request"      - the caller's default tolerance (command line --tol / api tol=..., the HTTP API's tol / pos_tol)
#   "default"      - config tolerance.default_mm: nobody stated a tolerance for this feature
TOL_SOURCES = ("drawing_spec", "parts_library", "request", "default")


def _library_value(value, key):
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise SystemExit(f"parts-library sidecar: {key} must be a number of mm")
    if not (v > 0 and v < 1000):
        raise SystemExit(f"parts-library sidecar: {key} must be > 0 and < 1000 mm")
    return v


def apply_library_tolerances(model, meta):
    """Tolerances an engineer approved for this part, from its parts-library sidecar (partmeta.part_meta):

        {"tolerance_mm": 0.3, "position_tolerance_mm": 0.4,
         "feature_tolerances": {"H1": {"tol": 0.1, "pos_tol": 0.2}, "outline": {"tol": 0.5}}}

    They replace only tolerances nobody stated ("default" source): a tolerance in the drawing itself wins, and so
    does one the caller passed explicitly (an engineer override, which is not an approval). A feature the sidecar
    does not cover keeps the default. Returns the number of features (incl. the outline) given a library tolerance."""
    if not meta:
        return 0
    per = meta.get("feature_tolerances") or {}
    if not isinstance(per, dict):
        raise SystemExit("parts-library sidecar: feature_tolerances must be an object {feature id: {tol, pos_tol}}")
    base = {k: _library_value(meta[k], k) for k in ("tolerance_mm", "position_tolerance_mm") if meta.get(k) is not None}
    if "position_tolerance_mm" not in base and "tolerance_mm" in base:
        base["position_tolerance_mm"] = base["tolerance_mm"]
    count = 0

    def apply(item, fid, has_pos):
        nonlocal count
        own = per.get(fid) or {}
        if not isinstance(own, dict):
            raise SystemExit(f"parts-library sidecar: feature_tolerances.{fid} must be an object")
        tol = own.get("tol", base.get("tolerance_mm"))
        pos = own.get("pos_tol", base.get("position_tolerance_mm"))
        changed = False
        if tol is not None and item.get("tol_source") == "default":
            item["tol"], item["tol_source"] = _library_value(tol, f"{fid}.tol"), "parts_library"
            changed = True
        if has_pos and pos is not None and item.get("pos_tol_source") == "default":
            item["pos_tol"], item["pos_tol_source"] = _library_value(pos, f"{fid}.pos_tol"), "parts_library"
            changed = True
        count += changed

    for f in model["features"]:
        apply(f, f["id"], True)
    apply(model["outline"], "outline", False)
    return count


def _tag_sources(model, tol_src, pos_src):
    """Mark features (and the outline) whose tolerance the drawing did not state with the default's source."""
    for f in model["features"]:
        f.setdefault("tol_source", tol_src)
        f.setdefault("pos_tol_source", pos_src)
    model["outline"].setdefault("tol_source", tol_src)
    return model


def load(path, default_tol=None, default_pos_tol=None, default_source="request"):
    """-> (model, notes, info). default_tol / default_pos_tol apply to features whose tolerance the drawing does
    not state; None = config tolerance.default_mm. Every feature carries tol_source / pos_tol_source (TOL_SOURCES)."""
    notes = []
    tol_src = default_source if default_tol is not None else "default"
    if default_tol is None:
        default_tol = float(C["tolerance"]["default_mm"])
    ptol = default_pos_tol if default_pos_tol is not None else default_tol
    pos_src = default_source if default_pos_tol is not None else tol_src
    path_text = os.fspath(path)
    if path_text.lower().endswith(".json"):
        model = load_spec(path, default_tol, ptol, notes, sources=(tol_src, pos_src))
        return _tag_sources(model, tol_src, pos_src), notes, dict(source="json spec")
    source_ext = os.path.splitext(path_text)[1].lower()
    conversion = None
    parser_path = path_text
    if source_ext in (".step", ".stp"):
        from .step_to_dxf import convert_step_to_dxf

        settings = C.get("step_conversion", {})
        conversion = convert_step_to_dxf(
            path_text,
            view_direction=settings.get("view_direction", (0.0, 0.0, 1.0)),
            view_up=settings.get("view_up", (0.0, 1.0, 0.0)),
            deflection_mm=settings.get("linear_deflection_mm", 0.01),
        )
        parser_path = conversion.dxf_path
    circles, segs, skipped, info = load_dxf(parser_path, notes)
    if skipped:
        notes.append("Ignored in the drawing: " + ", ".join(f"{v} x {k}" for k, v in sorted(skipped.items())))
    model = _tag_sources(build_raster(circles, segs, notes, default_tol, ptol, outline_is_part=conversion is not None),
                         tol_src, pos_src)
    if conversion is None:
        info.update(source="dxf", skipped=skipped)
    else:
        info.update(
            source="step",
            source_path=path_text,
            generated_dxf=conversion.dxf_path,
            source_length_units=list(conversion.source_length_units),
            step_conversion=dict(
                cache_key=conversion.cache_key,
                cache_hit=conversion.cache_hit,
                view_direction=list(conversion.view_direction),
                view_up=list(conversion.view_up),
                projected_edge_count=conversion.projected_edge_count,
            ),
            skipped=skipped,
        )
        notes.append(
            f"STEP model projected to visible 2D edges in millimetres "
            f"(units: {', '.join(conversion.source_length_units)}; "
            f"view direction: {conversion.view_direction})."
        )
    return model, notes, info


def render_preview(model, path, title="", caption=True):
    """The drawing with the features that will be checked, ranked by prominence."""
    from PIL import Image, ImageDraw, ImageFont
    pts = model["outline"]["pts"]
    lo, hi = pts.min(0), pts.max(0)
    size = 1000
    pad = 70
    k = (size - 2 * pad) / max(np.ptp(pts, 0).max(), 1e-9)
    Wd = int(np.ptp(pts[:, 0]) * k + 2 * pad)
    top = 90 if caption else 10
    Hd = int(np.ptp(pts[:, 1]) * k + 2 * pad) + top
    im = Image.new("RGB", (Wd, Hd), (250, 250, 247))
    dr = ImageDraw.Draw(im)

    def P(x, y):
        return ((x - lo[0]) * k + pad, (y - lo[1]) * k + pad + top)

    def font(sz):
        for n in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"):
            try:
                return ImageFont.truetype(n, sz)
            except OSError:
                pass
        return ImageFont.load_default()

    dr.line([P(*p) for p in pts] + [P(*pts[0])], fill=(20, 20, 20), width=3)
    MAJ, MIN, RING = (220, 40, 40), (120, 120, 120), (60, 120, 220)
    for f in model["features"]:
        col = RING if f["kind"] == "ring" else (MAJ if f["prominent"] else MIN)
        if f["kind"] in ("hole", "ring", "visual"):
            x, y = P(f["cx"], f["cy"])
            r = f["d"] / 2 * k
            dr.ellipse([x - r, y - r, x + r, y + r], outline=col, width=3 if f["kind"] != "ring" else 1)
        else:
            dr.line([P(*p) for p in f["pts"]] + [P(*f["pts"][0])], fill=col, width=3)
        if f["kind"] != "ring":
            x, y = P(f["cx"], f["cy"])
            lab = f"{f['id']}" + (f" #{f['rank']}" if f["rank"] else "")
            dr.text((x, y - f["size"] / 2 * k - 12), lab, fill=col, font=font(15), anchor="mm")
    n_major = sum(f["prominent"] for f in model["features"])
    lines = [f"{title}  outline {np.ptp(pts[:, 0]):.2f} x {np.ptp(pts[:, 1]):.2f} mm (rank #1)",
             f"red = prominent features ({n_major}), grey = minor, blue = concentric rings (counterbore/chamfer, "
             "not measured); #n = prominence rank"]
    for i, s in enumerate(lines if caption else []):
        dr.text((12, 14 + i * 26), s, fill=(30, 30, 30), font=font(15))
    if path:
        im.save(path)
    return im


def load_library(paths, tol=None, log=print):
    """{path: model} for every drawing that loads; the others are reported (log) and skipped. Used by the CLI batch
    and the backend's drawing identification alike."""
    models = {}
    for d in paths:
        try:
            m, _notes, _ = load(d, tol)
            models[d] = m
            log(f"drawing {d}: {np.ptp(m['outline']['pts'][:, 0]):.1f} x {np.ptp(m['outline']['pts'][:, 1]):.1f} mm, "
                f"{sum(f['kind'] == 'hole' for f in m['features'])} holes, "
                f"{sum(f['kind'] == 'opening' for f in m['features'])} openings")
        except SystemExit as e:
            log(f"drawing {d}: SKIPPED ({e})")
    return models
