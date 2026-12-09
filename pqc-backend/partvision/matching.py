"""Which drawing does a photo show? Matching one photo against a set of loaded drawings, independent of files.

    from partvision import matching
    m = matching.match("photo.jpg", models, tol=0.5)        # models: {drawing_path: drawing.load(...)[0]}
    m.winner.drawing, m.winner.score, m.winner.report      # or m.winner is None and m.reason says why

Steps, each a function of its own:
  1. screen()          - silhouette vs every drawing outline (Hu-moment shape distance), best first
  2. evaluate()        - the full drawing check (api.inspect) against one candidate, scored
  3. pick()            - best score, the calibrated-size tie-break, and the acceptance thresholds
  4. ambiguity         - two acceptable drawings within matching.ambiguity_margin: Match.status "ambiguous"

The score is pluggable: SCORERS holds named scoring functions (@scorer("name")) and config matching.scorer
chooses one. A scorer takes (report_dict, coverage) and returns (score in [0, 1], parts dict).
"""
import argparse
import math
import os
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import api
from . import drawing as dwg
from .config import C


# ----------------------------------------------------------------------------------------- photo evidence

def silhouette(photo):
    """The part's outline, by the same segmentation as the 'part' step (partvision/segment.py)."""
    from . import segment
    g = cv2.imread(photo, cv2.IMREAD_GRAYSCALE)
    if g is None:
        return None, 0
    cand, _, _ = segment.segment(g)
    return (cand["contour"], cand["area"]) if cand else (None, 0)


def outline_contour(model):
    """The drawing outline as an integer contour (scaled to ~1000 units) for cv2.matchShapes."""
    pts = model["outline"]["pts"]
    k = 1000.0 / max(float(np.ptp(pts, 0).max()), 1e-9)
    return ((pts - pts.min(0)) * k).astype(np.int32).reshape(-1, 1, 2)


def is_round(model):
    """Whether a drawing shows a round part: near-circular hull and square bounding box (a notch does not
    change either much)."""
    pts = model["outline"]["pts"].astype(np.float32).reshape(-1, 1, 2)
    hull = cv2.contourArea(cv2.convexHull(pts))
    (_, _), (w, h), _ = cv2.minAreaRect(pts)
    k = C["matching"]["round_drawing"]
    return 4 * math.pi * hull / max(cv2.arcLength(cv2.convexHull(pts), True) ** 2, 1e-9) > k["min_hull_circularity"] \
        and min(w, h) / max(w, h) > k["min_aspect"]


_PHOTO_HOLES = {}


def photo_holes(photo):
    """Holes the photo shows on its part (independent of any drawing), cached per photo. The method is config
    matching.hole_count.method:
      features - the analysis pipeline's own hole finder (step 'holes', run as for a part that is not round):
                 only features it measured as clean circles, smaller than matching.big_hole_frac x the part's
                 longest side (the same rule that separates holes from bores in the drawing)
      blobs    - round, enclosed dark spots on the silhouette (the earlier, quicker screen)
    Sizes are relative to the part's area-equivalent radius, which a shadow merged into the silhouette inflates
    much less than the enclosing circle."""
    if photo in _PHOTO_HOLES:
        return _PHOTO_HOLES[photo]
    from .core import Context
    from .registry import run
    hc = C["matching"]["hole_count"]
    if hc["method"] == "features":
        from .photofeatures import photo_features
        pf = photo_features(photo)
        dmax = C["matching"]["big_hole_frac"] * pf["L"]
        pts = [(h["x"], h["y"]) for h in pf["items"]
               if h["shape"] == "round" and h["fit"] and h["d"] < dmax]
        _PHOTO_HOLES[photo] = pts
        return pts
    from .drawing_check.align import _blobs
    from .drawing_check.checks import _surrounded
    ctx = Context(photo, argparse.Namespace())
    run(ctx, ["part"])
    req = math.sqrt(ctx.part["area"] / math.pi)
    bx, by, bw, bh = ctx.part["bbox"]
    B = _blobs(ctx, hc["min_radius"] * req, hc["max_radius"] * req, (bx, by, bx + bw, by + bh), hc["window"] * req)
    # a hole lies inside the material: its centre at least `edge_clearance` radii from the outline (a notch in
    # the outline or a shadow corner is a dark round-ish spot too, but not enclosed)
    clear = cv2.distanceTransform((ctx.part["mask_outer"] > 0).astype(np.uint8), cv2.DIST_L2, 5)
    pts = [(float(x), float(y)) for x, y, r, _, dark in B
           if clear[int(y), int(x)] >= hc["edge_clearance"] * r
           and _surrounded(ctx, x, y, r, dark=bool(dark)) >= hc["surrounded"]]
    _PHOTO_HOLES[photo] = pts
    return pts


def hole_coverage(photo, rep, model):
    """Share of the photo's holes that the aligned drawing explains: explained / max(photo holes, drawing
    holes). A drawing that explains only a subset (e.g. the other face of the part) or none scores low.
    Returns (coverage, photo holes counted, explained)."""
    from .drawing_check.common import _encloses
    from .drawing_check.transform import Proj
    size = model["outline"]["size"]
    km = C["matching"]
    small = [f for f in model["features"] if f["kind"] == "hole" and f["d"] < km["big_hole_frac"] * size]
    big = [f for f in model["features"] if f["kind"] == "hole" and f["d"] >= km["big_hole_frac"] * size]
    T = rep["drawing"]["registration"]["transform_px_from_mm"]
    if "H" in T:
        inv = Proj(np.array(T["H"]), np.array(dwg._centroid(model["outline"]["pts"]))).inverse
    else:
        A, t = np.array(T["A"]), np.array(T["t"])
        inv = lambda p: (np.asarray(p, float) - t) @ np.linalg.inv(A).T
    openings = [(np.asarray(f["pts"], np.float32).reshape(-1, 1, 2), km["opening_margin_frac"] * f["size"])
                for f in model["features"] if f["kind"] == "opening" and f.get("pts") is not None
                and not _encloses(f, model)]  # plain openings only; a recess edge encloses real holes
    counted, explained = 0, 0
    for x, y in photo_holes(photo):
        mx, my = inv([[x, y]])[0]
        if any(math.hypot(mx - f["cx"], my - f["cy"]) < km["inside_big_hole_diameters"] * f["d"] for f in big):
            continue  # inside the bore or another large hole: not a hole of its own
        if any(cv2.pointPolygonTest(poly, (float(mx), float(my)), True) > -m for poly, m in openings):
            continue  # inside (or on the edge of) an opening: its corners and walls are not holes
        counted += 1
        if any(math.hypot(mx - f["cx"], my - f["cy"]) < max(km["hole_explained_diameters"] * f["d"], km["hole_explained_min_mm"])
               for f in small):
            explained += 1
    if not small and counted == 0:
        return 1.0, counted, explained
    # a pseudo-count keeps one stray spot (scratch, reflection) from zeroing a drawing with few or no holes
    k = float(km["coverage_prior"])
    return (explained + k) / (max(counted, len(small), 1) + k), counted, explained


# ----------------------------------------------------------------------------------------- scoring

SCORERS = {}


def scorer(name):
    """Register a match scorer: fn(report_dict, coverage) -> (score in [0, 1], parts dict of floats).
    coverage is hole_coverage()'s (coverage, counted, explained). Select it with config matching.scorer."""
    def deco(fn):
        SCORERS[name] = fn
        return fn
    return deco


@scorer("weighted")
def weighted_score(rep, coverage_info):
    """Weighted mean of outline overlap, holes on target, hole coverage and share of features detected
    (config matching.weights). A drawing without holes moves the hole-agreement weight to hole coverage."""
    d = rep["drawing"]
    reg = d["registration"]
    w = C["matching"]["weights"]
    n_dwg = sum(1 for r in d["results"] if r.get("kind") == "hole")
    det = d.get("detected", {})
    detected = det.get("found", 0) / max(det.get("checked", 1), 1)
    parts = dict(outline_overlap=float(reg.get("coarse_iou", 0)), hole_agreement=float(reg.get("hole_agreement", 0)),
                 hole_coverage=float(coverage_info[0]), detected=float(detected))
    if n_dwg == 0:  # no holes in the drawing: the evidence is whether the photo has none either
        tw = dict(w, hole_coverage=w["hole_coverage"] + w["hole_agreement"], hole_agreement=0.0)
    else:
        tw = w
    total = sum(tw.values())
    return sum(tw[k] * parts[k] for k in parts) / total, parts


def match_score(rep, coverage_info):
    """The score of the configured scorer (config matching.scorer)."""
    name = C["matching"]["scorer"]
    if name not in SCORERS:
        raise SystemExit(f"config matching.scorer: unknown scorer '{name}'. Known: {', '.join(sorted(SCORERS))}")
    return SCORERS[name](rep, coverage_info)


# ----------------------------------------------------------------------------------------- matching

@dataclass
class Candidate:
    """One drawing fully checked against the photo."""
    drawing: str
    score: float
    parts: dict
    report: object          # api.Report of the drawing check
    round: bool

    @property
    def data(self):
        return self.report.data


@dataclass
class Match:
    """Result of match(): the accepted candidate (or None and why), every scored candidate best first."""
    photo: str
    winner: Candidate = None
    candidates: list = field(default_factory=list)
    best: Candidate = None              # best scored candidate, accepted or not
    reason: str = None                  # None, "no part", "no candidate", "below threshold"
    forced: bool = False
    skipped: list = field(default_factory=list)   # drawings the shape screen ruled out (not fully checked)

    @property
    def margin(self):
        """Score lead of the winner over the next best candidate (None with one candidate)."""
        if self.winner is None or len(self.candidates) < 2:
            return None
        return self.winner.score - self.candidates[1].score

    @property
    def runner_up(self):
        """The next best candidate after the winner (None with one candidate)."""
        return self.candidates[1] if self.winner is not None and len(self.candidates) >= 2 else None

    @property
    def ambiguous(self):
        """Two acceptable drawings score within matching.ambiguity_margin of each other: the photo does not
        decide between them (e.g. the front and the rear face of a part that look alike in this photo)."""
        r = self.runner_up
        return bool(r is not None and not self.forced and accepted(r)
                    and self.margin < float(C["matching"]["ambiguity_margin"]))

    @property
    def status(self):
        """identified / ambiguous / not_identified."""
        if self.winner is None:
            return "not_identified"
        return "ambiguous" if self.ambiguous else "identified"


def prune(shape_d):
    """Drawings the shape screen rules out: only when the best outline is a clear match (distance at most
    screen_prune.max_best_distance), drawings whose distance is both min_ratio x and min_gap above the best one.
    Returns the set of ruled-out drawings."""
    k = C["matching"]["screen_prune"]
    if not k["enabled"] or not shape_d:
        return set()
    best = min(shape_d.values())
    if best > k["max_best_distance"]:
        return set()
    limit = max(k["min_ratio"] * best, best + k["min_gap"])
    return {d for d, v in shape_d.items() if v > limit}


def screen(photo, models, log=print, *, with_skipped=False):
    """Drawings worth a full check, best shape match first; None when the photo shows no part.
    with_skipped: return (candidates, ruled-out drawings) instead."""
    sil, _ = silhouette(photo)
    if sil is None:
        return None
    shape_d = {d: cv2.matchShapes(sil, outline_contour(m), cv2.CONTOURS_MATCH_I2, 0) for d, m in models.items()}
    ranked = sorted(shape_d, key=shape_d.get)
    ruled_out = prune(shape_d)
    kept = [d for d in ranked if d not in ruled_out]
    if len(kept) <= int(C["matching"]["check_all_up_to"]):
        cands = kept  # few drawings: check them all; the screen only orders them
    else:
        cands = kept[:max(1, int(C["matching"]["full_check_candidates"]))]
    skipped = [d for d in ranked if d not in cands]
    log("   shape screen: " + ", ".join(f"{os.path.basename(d)} {shape_d[d]:.3f}" for d in ranked)
        + f"  -> full check: {', '.join(os.path.basename(c) for c in cands)}"
        + (f"  (outline clearly different: {', '.join(os.path.basename(d) for d in ranked if d in ruled_out)})"
           if ruled_out else ""))
    return (cands, skipped) if with_skipped else cands


def evaluate(photo, drawing, model, *, config=None, tol=None, forced=False, log=print):
    """Full drawing check of one candidate, scored. None if the check failed or the calibrated size rules
    the drawing out (matching.size_gate = "reject", unless the pairing is forced)."""
    rnd = is_round(model) if model is not None else False
    try:
        report = api.inspect(photo, drawing, config=config, tol=tol)
        rep = report.data
    except SystemExit as e:
        log(f"   {os.path.basename(drawing)}: check failed ({e})")
        return None
    cov = hole_coverage(photo, rep, model) if model is not None else (0.0, 0, 0)
    sc, parts = match_score(rep, cov)
    parts["photo_holes_on_part"], parts["explained_by_drawing"] = cov[1], cov[2]
    size = (rep.get("calibration") or {}).get("scale_check")
    if size is not None:  # calibrated capture: a physically impossible size rules this drawing out
        parts["calibrated_size"] = f"{size['deviation_pct']:+.1f}%"
        if C["matching"].get("size_gate") == "reject" and not size["plausible"] and not forced:
            log(f"   {os.path.basename(drawing):<24} ruled out: part looks {size['deviation_pct']:+.1f}% vs this "
                "drawing (A4 frame calibration), more than any part height explains")
            return None
    log(f"   {os.path.basename(drawing):<24} score {sc:.2f}  " +
        ", ".join(f"{k.replace('_', ' ')} {v:.0%}" for k, v in parts.items() if isinstance(v, float))
        + (f", calibrated size {parts['calibrated_size']}" if "calibrated_size" in parts else "")
        + f"  (photo holes on part {cov[1]}, explained {cov[2]})")
    return Candidate(drawing, sc, parts, report, rnd)


def size_tiebreak(cands, log=print):
    """Geometry ranks the drawings; the capture's calibrated size (if any) only breaks near-ties, e.g. two drawings
    of the same shape at different sizes. cands: Candidates, best first."""
    tie = float(C["matching"]["size_tiebreak_score"])

    def size_dev(c):
        chk = (c.data.get("calibration") or {}).get("scale_check")
        if chk is None:
            return None
        return (0 if chk["plausible"] else 1, abs(chk["deviation_pct"]))

    near = [c for c in cands if cands[0].score - c.score <= tie]
    if len(near) < 2 or any(size_dev(c) is None for c in near):
        return cands
    best = min(near, key=size_dev)
    others = ", ".join(os.path.basename(c.drawing) for c in near if c is not best)
    log(f"   size tie-break: {os.path.basename(best.drawing)} chosen over {others} "
        f"(geometry scores within {tie:g}; its calibrated size fits best)")
    return [best] + [c for c in cands if c is not best]


def rejections(c):
    """Why the best candidate is not good enough: [] when accepted. A drawing must score at least
    matching.min_match_score, find at least min_detected_fraction of its own features, and explain at least
    min_hole_coverage of the holes on the part. The last keeps a part that is not in any drawing from being
    taken for a drawing of a similar outline (two round flanges): such a drawing finds its own few holes, but
    leaves most of the part's holes unexplained."""
    k = C["matching"]
    why = []
    if c.score < k["min_match_score"]:
        why.append(f"score {c.score:.2f} < {k['min_match_score']}")
    if c.parts["detected"] < k["min_detected_fraction"]:
        why.append(f"{c.parts['detected']:.0%} of its features found < {k['min_detected_fraction']:.0%}")
    if c.parts["hole_coverage"] < k["min_hole_coverage"]:
        why.append(f"explains {c.parts.get('explained_by_drawing', 0)} of the {c.parts.get('photo_holes_on_part', 0)} "
                   f"holes on the part ({c.parts['hole_coverage']:.0%} < {k['min_hole_coverage']:.0%})")
    return why


def accepted(c):
    """Whether the best candidate is good enough (see rejections())."""
    return not rejections(c)


def assess_alignment(photo, rep, model):
    """Is this drawing reliably aligned onto this photo? The matching acceptance rule (rejections()) applied to
    one finished drawing check (rep: its report dict, model: the drawing model). Returns a JSON-safe dict."""
    from types import SimpleNamespace
    coverage = hole_coverage(photo, rep, model)
    score, parts = match_score(rep, coverage)
    parts = {k: float(v) for k, v in parts.items()}
    cand = SimpleNamespace(score=float(score), parts={**parts, "photo_holes_on_part": int(coverage[1]),
                                                      "explained_by_drawing": int(coverage[2])})
    failed = rejections(cand)
    k = C["matching"]
    return {"evaluated": True, "reliable": not failed, "score": float(score), "parts": parts,
            "photo_holes_on_part": int(coverage[1]), "explained_by_drawing": int(coverage[2]),
            "failed_criteria": failed,
            "criteria": {"rule": "partvision.matching acceptance (matching benchmark)",
                         "min_match_score": k["min_match_score"], "min_detected_fraction": k["min_detected_fraction"],
                         "min_hole_coverage": k["min_hole_coverage"]}}


def match(photo, models, *, config=None, tol=None, forced_drawing=None, log=print):
    """Match one photo against the loaded drawings {path: model}. forced_drawing: check only that drawing and
    accept it whatever its score. Returns a Match."""
    skipped = []
    if forced_drawing:
        cands = [forced_drawing]
    else:
        screened = screen(photo, models, log, with_skipped=True)
        if screened is None:
            log("   no part found in the photo; skipped")
            return Match(photo, reason="no part")
        cands, skipped = screened

    def run(drawings):
        return [c for c in (evaluate(photo, d, models.get(d), config=config, tol=tol, forced=bool(forced_drawing),
                                     log=log) for d in drawings) if c is not None]

    scored = run(cands)
    if skipped and not any(accepted(c) for c in scored):
        # nothing acceptable among the screened drawings: check the ruled-out ones too before giving up
        log("   no screened drawing accepted: checking the drawings the shape screen ruled out")
        scored += run(skipped)
        skipped = []
    if not scored:
        return Match(photo, reason="no candidate", forced=bool(forced_drawing), skipped=skipped)
    scored.sort(key=lambda c: -c.score)
    scored = size_tiebreak(scored, log)
    m = Match(photo, candidates=scored, best=scored[0], forced=bool(forced_drawing), skipped=skipped)
    if accepted(scored[0]) or forced_drawing:
        m.winner = scored[0]
        if m.ambiguous:
            log(f"   AMBIGUOUS: {os.path.basename(m.winner.drawing)} {m.winner.score:.2f} vs "
                f"{os.path.basename(m.runner_up.drawing)} {m.runner_up.score:.2f} (margin {m.margin:.3f} < "
                f"{C['matching']['ambiguity_margin']})")
    else:
        m.reason = "below threshold"
    return m
