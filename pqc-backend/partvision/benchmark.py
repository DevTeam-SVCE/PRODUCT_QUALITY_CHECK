"""Accuracy benchmark on real photos: does the pipeline find what is wrong with a part?

Real defective parts are rare, so the defects are made in the photos themselves, the same way on every photo:

  extra hole      a dark round hole is painted on the part's face where the drawing has nothing (sizes in
                  config benchmark.extra_hole_mm), with the photo's own hole colour and edge blur.
                  Found when the drawing check reports an UNKNOWN feature at that place.
  missing hole    one drawing hole is painted over with the surrounding surface (cv2.inpaint).
                  Found when the drawing check reports that hole MISSING (or not detected).
  unknown part    the photo is matched against every drawing except its own. Found when the matcher reports
                  UNKNOWN PART instead of taking another drawing.
  correct part    the photo is matched against all drawings. Right when it picks its own drawing.

Also counted: UNKNOWN features on the unmodified photo (false alarms) and new UNKNOWN features that a painted
defect brings elsewhere. The truth (which drawing each photo shows) is a JSON file {photo: drawing}.

    python3 -m partvision.benchmark benchmark_truth.json [--out folder] [--jobs N] [--quick]

Writes OUT/benchmark.json and prints a table. Settings: config benchmark. Nothing here is specific to a photo
or a drawing: every placement is random (seeded) inside the drawing outline, away from the drawing's features.
"""
import argparse
import json
import math
import multiprocessing
import os
import sys
import tempfile

import cv2
import numpy as np

from . import api
from .config import C


def _kb():
    return C["benchmark"]


# ----------------------------------------------------------------------------------------- photo + drawing

def _clean(photo, drawing):
    """Drawing check of the unmodified photo: (report, its context)."""
    rep = api.inspect(photo, drawing)
    return rep, rep.ctx


def _unknowns(ctx):
    return (ctx.results.get("drawing_unknown") or {}).get("unknown", [])


def _status(rep):
    return {r["id"]: r.get("status") for r in rep.data["drawing"]["results"]}


def _hole_look(ctx, res, model):
    """Colour (BGR) of the photo's hole cores and the blur (Gaussian sigma, px) of their walls, from the drawing
    holes measured in this photo."""
    from .holefit import edge_width
    cols, widths = [], []
    feats = {f["id"]: f for f in model["features"]}
    for fid, r in res.items():
        f = feats.get(fid)
        if not f or f["kind"] != "hole" or "meas_x" not in r or not r.get("quality_ok"):
            continue
        x, y, rr = r["meas_x"], r["meas_y"], r["meas_r"]
        m = np.zeros(ctx.img.shape[:2], np.uint8)
        cv2.circle(m, (int(round(x)), int(round(y))), max(1, int(0.4 * rr)), 255, -1)
        cols.append(np.median(ctx.img[m > 0], 0))
        w = edge_width(ctx, x, y, rr)
        if w:
            widths.append(w)
    col = np.median(cols, 0) if cols else np.array([20.0, 20.0, 20.0])
    sigma = float(np.median(widths)) / 2.56 if widths else 1.0  # 10-90 % width of a Gaussian edge = 2.56 sigma
    return col, max(0.5, sigma)


def _free_places(ctx, model, sim, d_mm, n, rng):
    """n places (drawing mm) on the part's face for a d_mm hole: inside the outline and the photo's part mask,
    clear of every drawing feature and of anything dark in the photo."""
    kb = _kb()
    clear = kb["clearance_mm"]
    outline = np.asarray(model["outline"]["pts"], np.float32).reshape(-1, 1, 2)
    lo, hi = model["outline"]["pts"].min(0), model["outline"]["pts"].max(0)
    face = cv2.erode((ctx.part["mask_outer"] > 0).astype(np.uint8), np.ones((5, 5), np.uint8))
    g = ctx.gs
    surf = float(np.median(g[face > 0]))
    out = []
    for _ in range(kb["placement_tries"]):
        if len(out) >= n:
            break
        mx, my = rng.uniform(lo, hi)
        if cv2.pointPolygonTest(outline, (float(mx), float(my)), True) < 0.5 * d_mm + clear:
            continue
        ok = True
        for f in model["features"]:
            if f["kind"] in ("hole", "ring"):
                gap = math.hypot(mx - f["cx"], my - f["cy"])
                if f["kind"] == "hole" and gap < 0.5 * f["d"] + 0.5 * d_mm + clear:
                    ok = False
                elif f["kind"] == "ring" and abs(gap - 0.5 * f["d"]) < 0.5 * d_mm + clear:
                    ok = False  # do not straddle a step edge
            elif f.get("pts") is not None:
                poly = np.asarray(f["pts"], np.float32).reshape(-1, 1, 2)
                if abs(cv2.pointPolygonTest(poly, (float(mx), float(my)), True)) < 0.5 * d_mm + clear:
                    ok = False  # on or next to an opening's / contour's edge
                elif f["kind"] == "opening" and cv2.pointPolygonTest(poly, (float(mx), float(my)), False) > 0:
                    ok = False  # inside an opening: there is no material there
            if not ok:
                break
        if not ok or any(math.hypot(mx - a, my - b) < d_mm + 2 * clear for a, b in out):
            continue
        x, y = sim(np.array([[mx, my]]))[0]
        R = 0.5 * d_mm * sim.local_scale(mx, my)
        R2 = int(R + clear * sim.s)
        xi, yi = int(round(x)), int(round(y))
        if not (R2 <= xi < ctx.W - R2 and R2 <= yi < ctx.H - R2) or not face[yi, xi]:
            continue
        win = face[yi - R2:yi + R2 + 1, xi - R2:xi + R2 + 1]
        gw = g[yi - R2:yi + R2 + 1, xi - R2:xi + R2 + 1]
        if win.mean() < 0.999 or np.percentile(gw, 5) < surf - kb["dark_margin"] * max(surf, 1.0):
            continue  # off the face, or already something dark there
        out.append((float(mx), float(my)))
    return out


def _paint_hole(img, x, y, r, col, sigma):
    a = np.zeros(img.shape[:2], np.float32)
    cv2.circle(a, (int(round(x * 8)), int(round(y * 8))), int(round(r * 8)), 1.0, -1, cv2.LINE_AA, 3)
    a = cv2.GaussianBlur(a, (0, 0), sigma)[..., None]
    return (img * (1 - a) + col[None, None, :] * a).clip(0, 255).astype(np.uint8)


def _erase_hole(img, x, y, r):
    m = np.zeros(img.shape[:2], np.uint8)
    cv2.circle(m, (int(round(x)), int(round(y))), int(math.ceil(_kb()["erase_radii"] * r)), 255, -1)
    return cv2.inpaint(img, m, max(3, int(r)), cv2.INPAINT_TELEA)


def _write_temp(img, photo, tag, tmp):
    p = os.path.join(tmp, f"{os.path.splitext(os.path.basename(photo))[0]}__{tag}.png")
    cv2.imwrite(p, img)
    return p


# ----------------------------------------------------------------------------------------- trials

def _trial(job):
    """One modified photo through the drawing check. job: dict(kind, photo, drawing, path, ...)."""
    cv2.setNumThreads(1)
    rep = api.inspect(job["path"], job["drawing"])
    ctx = rep.ctx
    unk = _unknowns(ctx)
    out = dict(kind=job["kind"], photo=job["photo"], tag=job["tag"])
    if job["kind"] == "extra hole":
        x, y, r = job["px"]
        hit = [u for u in unk if math.hypot(u["x"] - x, u["y"] - y) <= max(r, _kb()["hit_min_mm"] * job["s"])]
        out.update(size_mm=job["size_mm"], found=bool(hit), other_unknown=len(unk) - len(hit) - job["clean_unknown"],
                   reported=hit[0]["size_mm"] if hit else None)
    else:
        row = next((x for x in rep.data["drawing"]["results"] if x["id"] == job["feature"]), {})
        st = row.get("status")
        out.update(feature=job["feature"], size_mm=job["size_mm"], status=st,
                   found=st == "MISSING", not_passed=row.get("dimension_check") != "OK",
                   other_unknown=len(unk) - job["clean_unknown"])
    try:
        os.remove(job["path"])
    except OSError:
        pass
    return out


def _part_trial(job):
    """Matching against a set of drawings: the drawing chosen (None = UNKNOWN PART)."""
    cv2.setNumThreads(1)
    from . import matching
    from .batch import load_drawings
    models = load_drawings(job["drawings"], None, log=lambda *a: None)
    m = matching.match(job["photo"], models, log=lambda *a: None)
    return dict(kind=job["kind"], photo=job["photo"], truth=job["truth"],
                chosen=m.winner.drawing if m.winner else None,
                reason="; ".join(matching.rejections(m.best)) if m.best and not m.winner else m.reason)


def plan(truth, tmp, quick=False, log=print):
    """Every trial job for the photos in truth {photo: drawing}, and the clean-run facts per photo."""
    kb = _kb()
    rng = np.random.default_rng(kb["seed"])
    jobs, clean = [], {}
    sizes = kb["extra_hole_mm"][:2] if quick else kb["extra_hole_mm"]
    per = 1 if quick else kb["places_per_size"]
    drawings = sorted(set(truth.values()))
    for photo, drawing in truth.items():
        rep, ctx = _clean(photo, drawing)
        D, A = ctx.results["drawing_load"], ctx.results["drawing_align"]
        model, sim, res = D["model"], A["sim"], A["res"]
        st = _status(rep)
        n_unk = len(_unknowns(ctx))
        clean[photo] = dict(drawing=drawing, unknown=n_unk, missing=[k for k, v in st.items() if v == "MISSING"])
        col, sigma = _hole_look(ctx, res, model)
        log(f"   {os.path.basename(photo)}: {n_unk} UNKNOWN on the clean photo, hole colour {col.round().tolist()}, "
            f"edge blur {sigma:.1f} px")
        img = ctx.img
        for d_mm in sizes:
            for mx, my in _free_places(ctx, model, sim, d_mm, per, rng):
                x, y = sim(np.array([[mx, my]]))[0]
                r = 0.5 * d_mm * sim.local_scale(mx, my)
                tag = f"extra_{d_mm:g}mm_{mx:.0f}_{my:.0f}"
                path = _write_temp(_paint_hole(img.astype(np.float32), x, y, r, col, sigma), photo, tag, tmp)
                jobs.append(dict(kind="extra hole", photo=photo, drawing=drawing, path=path, tag=tag, size_mm=d_mm,
                                 px=(x, y, r), s=sim.s, clean_unknown=n_unk))
        holes = [f for f in model["features"] if f["kind"] == "hole" and st.get(f["id"]) not in ("MISSING", None)
                 and "meas_x" in res.get(f["id"], {})
                 and 2 * res[f["id"]]["meas_r"] < C["image"]["big_hole_radius_px"] * 2]
        for f in rng.permutation(holes)[:1 if quick else kb["removed_holes"]]:
            r = res[f["id"]]
            tag = f"missing_{f['id']}"
            path = _write_temp(_erase_hole(img, r["meas_x"], r["meas_y"], r["meas_r"]), photo, tag, tmp)
            jobs.append(dict(kind="missing hole", photo=photo, drawing=drawing, path=path, tag=tag, feature=f["id"],
                             size_mm=f["d"], clean_unknown=n_unk))
    part_jobs = []
    for photo, drawing in truth.items():
        part_jobs.append(dict(kind="correct part", photo=photo, truth=drawing, drawings=drawings))
        others = [d for d in drawings if d != drawing]
        if others:
            part_jobs.append(dict(kind="unknown part", photo=photo, truth=None, drawings=others))
    return jobs, part_jobs, clean


def summarise(results, clean):
    """Rates per defect kind (and per extra-hole size)."""
    def rate(rs):
        return dict(found=sum(r["found"] for r in rs), of=len(rs))
    s = {}
    ex = [r for r in results if r["kind"] == "extra hole"]
    s["extra hole"] = rate(ex)
    s["extra hole by size"] = {f"{d:g} mm": rate([r for r in ex if r["size_mm"] == d])
                               for d in sorted({r["size_mm"] for r in ex})}
    mh = [r for r in results if r["kind"] == "missing hole"]
    s["missing hole"] = rate(mh)
    s["missing hole not passed"] = dict(found=sum(r["not_passed"] for r in mh), of=len(mh))
    for k in ("unknown part", "correct part"):
        rs = [r for r in results if r["kind"] == k]
        s[k] = dict(found=sum(r["chosen"] == r["truth"] for r in rs), of=len(rs))
    s["false UNKNOWN on clean photos"] = sum(c["unknown"] for c in clean.values())
    s["new UNKNOWN elsewhere from a painted defect"] = sum(max(0, r.get("other_unknown", 0)) for r in results
                                                          if r["kind"] in ("extra hole", "missing hole"))
    return s


def report_lines(results, summary):
    L = []
    for r in results:
        if r["kind"] in ("extra hole", "missing hole") and not r["found"]:
            what = f"{r['size_mm']:g} mm extra hole" if r["kind"] == "extra hole" else \
                f"erased {r['feature']} ({r['size_mm']:g} mm): reported {r['status']}"
            L.append(f"   missed: {os.path.basename(r['photo'])}  {what}  [{r['tag']}]")
        elif r["kind"] in ("unknown part", "correct part") and r["chosen"] != r["truth"]:
            L.append(f"   wrong:  {os.path.basename(r['photo'])}  {r['kind']}: chose "
                     f"{os.path.basename(r['chosen']) if r['chosen'] else 'UNKNOWN PART'} ({r['reason'] or ''})")
    L.append("")
    for k in ("extra hole", "missing hole", "missing hole not passed", "unknown part", "correct part"):
        v = summary[k]
        L.append(f"   {k:<24} {v['found']:>3} / {v['of']:<3} {100 * v['found'] / max(v['of'], 1):5.1f} %")
    for k, v in summary["extra hole by size"].items():
        L.append(f"      extra hole {k:<8} {v['found']:>3} / {v['of']:<3} {100 * v['found'] / max(v['of'], 1):5.1f} %")
    L.append(f"   false UNKNOWN on the clean photos: {summary['false UNKNOWN on clean photos']}")
    L.append(f"   new UNKNOWN elsewhere caused by a painted defect: "
             f"{summary['new UNKNOWN elsewhere from a painted defect']}")
    return L


def run(truth, out=None, jobs=None, quick=False, log=print):
    """Run the benchmark for truth {photo: drawing}. Returns (results, summary)."""
    from . import config as _cfg
    _cfg.load()
    prev = cv2.getNumThreads()
    cv2.setNumThreads(1)  # forked workers deadlock on a thread pool the parent already started
    try:
        return _run(truth, out, jobs, quick, log)
    finally:
        cv2.setNumThreads(prev)


def _run(truth, out, jobs, quick, log):
    with tempfile.TemporaryDirectory() as tmp:
        log("planning (clean run of every photo):")
        tjobs, pjobs, clean = plan(truth, tmp, quick, log)
        log(f"{len(tjobs)} modified photos, {len(pjobs)} matching runs")
        jobs = jobs or os.cpu_count() or 1
        if jobs > 1:
            with multiprocessing.get_context("fork").Pool(jobs) as pool:
                results = pool.map(_trial, tjobs, chunksize=1) + pool.map(_part_trial, pjobs, chunksize=1)
        else:
            results = [_trial(j) for j in tjobs] + [_part_trial(j) for j in pjobs]
    summary = summarise(results, clean)
    for line in report_lines(results, summary):
        log(line)
    if out:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "benchmark.json"), "w") as f:
            json.dump(dict(summary=summary, clean=clean, results=results), f, indent=1, default=float)
    return results, summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("truth", help="JSON {photo: drawing} of real photos and the drawing each shows")
    ap.add_argument("--out", help="folder for benchmark.json")
    ap.add_argument("--jobs", type=int, help="parallel runs (default: CPU cores)")
    ap.add_argument("--quick", action="store_true", help="fewer sizes and places (a smoke test)")
    a = ap.parse_args(argv)
    with open(a.truth) as f:
        truth = json.load(f)
    base = os.path.dirname(os.path.abspath(a.truth))
    truth = {os.path.join(base, p) if not os.path.isabs(p) else p: os.path.join(base, d) if not os.path.isabs(d) else d
             for p, d in truth.items()}
    run(truth, a.out, a.jobs, a.quick)
    return 0


if __name__ == "__main__":
    sys.exit(main())
