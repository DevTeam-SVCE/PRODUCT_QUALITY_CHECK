"""Batch inspection: every photo in a folder, matched automatically to the right drawing.

This module is the folder/file layer: find the photos and drawings, run the photos in parallel, write each
photo's files and the summary. Deciding which drawing a photo shows is partvision/matching.py; call run() from
Python (the live camera does) or main() with command-line arguments (inspect_all.py).

For each photo:
  1. Quick screen: compare the part's silhouette with every drawing's outline (Hu-moment shape distance:
     independent of position, rotation, scale and mirroring). Keep the best few.
  2. Full check against each remaining candidate (the normal drawing pipeline).
  3. Pick the candidate with the best match score (outline overlap, holes on target, hole coverage,
     features detected; weights in config matching.weights). Below matching.min_match_score the photo
     is reported as having no matching drawing.
  4. Keep the winner's image and data; also run the drawing-free analysis (the one 'inspect' pipeline, told
     whether the part is round from the matched drawing's outline).

Nothing here knows any file names: drop a new DXF/JSON into the drawings folder and new photos into the
photos folder, and they are picked up. A pairs file can force a pairing when needed.
"""
import argparse
import contextlib
import glob
import io
import json
import os
import re
import shutil
import sys

import cv2
import numpy as np

from . import api
from . import config
from . import config as _cfg_mod  # run() has a parameter named config
from . import drawing as dwg
from . import matching
from .config import C
# the matching functions live in partvision/matching.py; these names stay importable from here
from .matching import hole_coverage, is_round as _is_round, match_score, photo_holes  # noqa: F401


def _stem(path):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(os.path.basename(path))[0]).strip("_")


def _find(folders, exts, exclude_dirs=()):
    out = []
    for d in folders:
        if os.path.isfile(d):
            out.append(d)
            continue
        for f in sorted(glob.glob(os.path.join(d, "*"))):
            if os.path.isfile(f) and os.path.splitext(f)[1].lower() in exts and \
                    not any(os.path.abspath(f).startswith(os.path.abspath(x) + os.sep) for x in exclude_dirs):
                out.append(f)
    return out


_WORKER = {}


def _run_photo(photo):
    """One photo, with its printed log captured (worker processes inherit _WORKER by fork)."""
    entries, buf = [], io.StringIO()
    with contextlib.redirect_stdout(buf), config.use(_WORKER["config"]):
        _WORKER["fn"](photo, entries)
    return buf.getvalue(), entries


def main(argv=None):
    """Command line (inspect_all.py): parse the arguments and run()."""
    args = _parser().parse_args(argv)
    run(args.photos, args.drawings, args.out, tol=args.tol, config=config.make(args.config), pairs=args.pairs,
        keep=args.keep, jobs=args.jobs)
    return 0


def _parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photos", nargs="+", default=["."], help="folders (or files) with photos (default: .)")
    ap.add_argument("--drawings", nargs="+", default=["dxf_files"],
                    help="folders (or files) with DXF drawings / JSON specs (default: dxf_files)")
    ap.add_argument("--out", default="output", help="output folder (default: output)")
    ap.add_argument("--pairs", default=None, help="optional JSON {photo_file_name: drawing_path} forcing pairings")
    ap.add_argument("--config", default=None, help="JSON file overriding settings in partvision/config.py")
    ap.add_argument("--tol", type=float, default=None, help="tolerance in mm (default: config)")
    ap.add_argument("--keep", action="store_true", help="keep the existing output folder instead of clearing it")
    ap.add_argument("--jobs", type=int, default=None,
                    help="photos checked in parallel (default: number of CPU cores; 1 = one at a time)")
    return ap


def load_drawings(paths, tol, log=print):
    """{path: model} for every drawing that loads (partvision.drawing.load_library)."""
    return dwg.load_library(paths, tol, log=log)


_COLOUR = {"OK": "32", "DETECTED": "33", "DEVIATES": "31", "MISSING": "35", "UNKNOWN": "1;31",
           "CAN'T VERIFY": "33", "UNCERTAIN": "33", "NOT MEASURED": "90"}


def _paint(text, status, colour):
    return f"\033[{_COLOUR.get(status, '0')}m{text}\033[0m" if colour and status in _COLOUR else text


def alignment(rep):
    """How well the drawing lines up with the photo: outline overlap and share of drawing holes on target
    (None without holes in the drawing)."""
    reg = rep["drawing"]["registration"]
    n_holes = sum(1 for r in rep["drawing"]["results"] if r.get("kind") == "hole")
    return dict(outline_overlap=float(reg.get("coarse_iou", 0)),
                holes_on_target=float(reg.get("hole_agreement", 0)) if n_holes else None)


def _alignment_text(a):
    return (f"ALIGNMENT: outline {a['outline_overlap']:.0%} overlap, holes "
            + (f"{a['holes_on_target']:.0%} on target" if a["holes_on_target"] is not None else "n/a (none in drawing)"))


def print_features(report, colour=False):
    """Every drawing feature of a drawing check with its nominal and measured size and its result, then the UNKNOWN
    ones (in the photo, not in the drawing)."""
    from .verify import rows_from_report
    rows = rows_from_report(report)
    print(f"   {'feature':<9}{'kind':<24}{'status':<14}{'nominal':>15}{'measured':>15}{'pos dev':>9}{'size dev':>10}  note")
    for r in rows:
        if r["status"] == "UNKNOWN":
            continue
        note = str(r["note"]).split(";")[0][:60]
        print("   " + _paint(f"{r['feature']:<9}{str(r['kind'])[:23]:<24}{r['status']:<14}"
                            f"{str(r['nominal_size'] or '-')[:14]:>15}{str(r['measured_size'] or '-')[:14]:>15}"
                            f"{(r['position_dev_mm'] or '-'):>9}{(r['size_dev_mm'] or '-'):>10}", r["status"], colour)
              + f"  {note}")
    unk = [r for r in rows if r["status"] == "UNKNOWN"]
    for r in unk:
        print("   " + _paint(f"{r['feature']:<9}{'UNKNOWN (not in DXF)':<24}{'UNKNOWN':<14}{'-':>15}"
                            f"{r['measured_size']:>15}", "UNKNOWN", colour)
              + f"{'':>19}  at ({float(r['measured_x']):.1f}, {float(r['measured_y']):.1f}) mm, red border in the image")
    print("   " + (_paint(f"UNKNOWN features (not in the DXF): {len(unk)} - {', '.join(r['feature'] for r in unk)}",
                          "UNKNOWN", colour) if unk else "no features outside the drawing (nothing UNKNOWN)"))


def _print_unknown_part(rep, colour=False):
    """No drawing matches: the part is UNKNOWN; list what the drawing-free analysis found on it."""
    items = rep.ctx.results.get("holes", {}).get("items", [])
    mm = rep.ctx.mm
    unit, k = ("mm", mm) if mm else ("px", 1.0)
    print("   " + _paint("UNKNOWN PART: not in any DXF. Every feature found on it is UNKNOWN:", "UNKNOWN", colour))
    for h in items:
        print("   " + _paint(f"{h['n']:<9}{h['shape'] + ' (unknown)':<26}{'UNKNOWN':<14}", "UNKNOWN", colour)
              + f"  {max(h['d'], h.get('length') or 0) * k:.2f} {unit}")
    if not items:
        print("   (no holes or openings found)")


def cli_scale(photo, rep):
    """Scale source of a CLI inspection, decided by the same rules as the API (partvision.qc.resolve_scale): the
    capture calibration sidecar next to the photo (IMAGE_STEM.calib.json) if there is one, else drawing_fit."""
    from . import qc
    calib = api.load_calibration(photo)
    capture = None
    if calib:
        cap, cam = calib.get("capture") or {}, calib.get("camera") or {}
        capture = {"mm_per_px": float(calib["mm_per_px"]), "lens_calibrated": bool(cam.get("intrinsics_file")),
                   "manual": bool(cap.get("manual")), "failing_checks_at_capture": list(cap.get("failing_checks_at_capture")
                                                                                     or []),
                   "source": "local calibration sidecar"}
    _, info = qc.resolve_scale({}, True, capture, None)
    if capture is not None:
        info["issues"].append("calibration read from the local sidecar file (not hash-verified as in the API)")
    return qc.finish_scale(info, rep)


def qc_verdict(m, w):
    """The QC verdict (partvision.qc.evaluate: the rules of the API) of a matched photo; also stored in its report."""
    from . import qc
    rejected = matching.rejections(w)
    w.report.ctx.data["alignment_assessment"] = {
        "evaluated": True, "reliable": not rejected, "score": float(w.score), "failed_criteria": rejected,
        "criteria": {"rule": "partvision.matching acceptance (matching benchmark)"}}
    runner = m.runner_up
    ident = {"status": m.status, "name": os.path.basename(w.drawing), "score": round(float(w.score), 4),
             "margin": None if m.margin is None else round(float(m.margin), 4),
             "runner_up": None if runner is None else {"drawing": os.path.basename(runner.drawing),
                                                       "score": round(float(runner.score), 4)}}
    if m.forced:
        ident["status"] = "forced"
    from .products import product_of
    ident["product_model"] = product_of(w.drawing)
    rep = w.report.ctx.data
    scale = cli_scale(m.photo, rep)
    v = qc.evaluate(rep, has_drawing=True, scale=scale, identification=ident)
    rep["qc_verdict"] = {k: v.get(k) for k in qc.PUBLIC_VERDICT_KEYS if k in v}
    rep["qc_scale"] = scale
    w.report._data = None  # the report dict is rebuilt from ctx.data when written
    return v


def write_result(m, out, data, cfg, stem, colour=False):
    """Write one photo's files from its matching.Match and return its summary entry."""
    image = os.path.join(out, stem + ".png")
    if m.reason == "no part":
        print("   FAILED: no part found in the photo")
        return dict(photo=m.photo, drawing=None, score=0.0, qc_verdict="FAILED", error="no part found in the photo")
    if m.winner is None:
        if m.reason == "no candidate":  # every candidate failed (or was ruled out by size)
            print("   NO MATCHING DRAWING: UNKNOWN PART. Writing the drawing-free analysis instead.")
            entry = dict(photo=m.photo, drawing=None, score=0.0, image=image)
        else:
            b = m.best
            print(f"   NO MATCHING DRAWING: UNKNOWN PART (closest: {os.path.basename(b.drawing)}: "
                  f"{'; '.join(matching.rejections(b))}). Writing the drawing-free analysis instead.")
            entry = dict(photo=m.photo, drawing=None, best=b.drawing, score=round(b.score, 3), score_parts=b.parts,
                         image=image)
        entry["qc_verdict"] = "DETECTION_ONLY"
        rep = api.inspect(m.photo, config=cfg)
        rep.write(out, name=f"{stem}_analysis", out_image=image, data_dir=data)
        _print_unknown_part(rep, colour)
        entry["unknown_part"] = True
        return entry
    w = m.winner
    verdict = qc_verdict(m, w)
    w.report.write(out, name=f"{stem}_drawing_check", out_image=image, data_dir=data)
    for c in m.candidates:  # free the losers' images and contexts
        if c is not w:
            c.report = None
    api.inspect(m.photo, config=cfg, shape="round" if w.round else "other").write(
        out, name=f"{stem}_analysis", image=False, data_dir=data)
    dd = w.data["drawing"]
    counts = ", ".join(f"{v} {k}" for k, v in dd["status_counts"].items())
    margin = m.margin
    print(f"   -> {os.path.basename(w.drawing)} (score {w.score:.2f}" + (f", next best {margin:+.2f} behind" if margin
          is not None else "") + f"): detected {dd['detected']['found']}/{dd['detected']['checked']}; {counts}")
    al = alignment(w.data)
    print("   " + _alignment_text(al))
    print(f"   QC VERDICT: {verdict['verdict']}" + (f" (identification {m.status})" if m.status != "identified" else ""))
    for r in verdict["reasons"][:6]:
        print(f"      - {r}")
    if C["output"]["terminal_features"]:
        print_features(w.report, colour)
    return dict(photo=m.photo, drawing=w.drawing, score=round(w.score, 3), score_parts=w.parts,
                margin_to_next=None if margin is None else round(margin, 3),
                detected=dd["detected"], status_counts=dd["status_counts"], image=image, alignment=al,
                unknown_features=[r["id"] for r in dd["results"] if r.get("status") == "UNKNOWN"],
                identification=m.status, qc_verdict=verdict["verdict"], qc_reasons=verdict["reasons"],
                qc_feature_counts=verdict.get("feature_counts"))


def run(photos, drawings, out, *, tol=None, config=None, pairs=None, keep=False, jobs=None):
    """Match every photo to its drawing and write the results to `out` (images) and `out`/data. photos and
    drawings: folders or files. pairs: optional JSON file {photo_file_name: drawing_path}. config: as for
    api.inspect(). Returns the summary list (also written to out/summary.json)."""
    cfg = api._as_config(config)
    # Many small OpenCV calls per photo: its thread pool costs far more than it saves, and the batch
    # already runs one process per photo. Restored afterwards for a caller such as the live camera.
    prev = cv2.getNumThreads()
    cv2.setNumThreads(1)
    try:
        with _cfg_mod.use(cfg):
            return _run(photos, drawings, out, tol, cfg, pairs, keep, jobs)
    finally:
        cv2.setNumThreads(prev)


def _run(photos, drawings, out, tol, cfg, pairs, keep, jobs):
    tol = tol if tol is not None else C["tolerance"]["default_mm"]
    data = os.path.join(out, "data")
    if not keep and os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(data, exist_ok=True)

    from .partmeta import is_meta_file
    dpaths = [d for d in _find(drawings, set(C["matching"]["drawing_extensions"])) if not is_meta_file(d)]
    found = _find(photos, set(C["matching"]["photo_extensions"]), exclude_dirs=[out] + list(drawings))
    if not dpaths:
        raise SystemExit(f"no drawings found in {drawings}")
    if not found:
        raise SystemExit(f"no photos found in {photos}")
    photos = found
    forced = json.load(open(pairs)) if pairs else {}
    colour = sys.stdout.isatty() and not os.environ.get("NO_COLOR")  # decided here: workers print into a buffer
    models = load_drawings(dpaths, tol)

    def one(photo, summary):
        stem = _stem(photo)
        print(f"\n== {photo}")
        fd = forced.get(os.path.basename(photo))
        if fd:
            print(f"   pairing forced by {pairs}: {fd}")
        try:
            m = matching.match(photo, models, config=cfg, tol=tol, forced_drawing=fd)
            summary.append(write_result(m, out, data, cfg, stem, colour))
        except Exception as exc:  # noqa: BLE001 - one bad photo must not stop the batch: it is reported FAILED
            print(f"   FAILED: {type(exc).__name__}: {exc}")
            summary.append(dict(photo=photo, drawing=None, score=0.0, qc_verdict="FAILED",
                                error=f"{type(exc).__name__}: {exc}"[:300]))

    # Photos are independent: check them in parallel, one process each, and print each photo's log in order.
    jobs = max(1, min(jobs or os.cpu_count() or 1, len(photos)))
    _WORKER["fn"], _WORKER["config"] = one, cfg
    summary = []
    if jobs == 1:
        for photo in photos:
            log, entries = _run_photo(photo)
            print(log, end="")
            summary += entries
    else:
        import multiprocessing
        with multiprocessing.get_context("fork").Pool(jobs) as pool:
            for log, entries in pool.imap(_run_photo, photos):
                print(log, end="", flush=True)
                summary += entries
    if C["verification"]["enabled"]:  # per-photo verdict, positions and centre distances (partvision/verify.py)
        from . import verify
        summary, vlines = verify.verify_folder(out, summary)
    with open(os.path.join(out, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)
    w = max([28] + [len(os.path.basename(s_["photo"])) + 1 for s_ in summary])
    print(f"\n{'photo':<{w}} {'drawing':<22} {'QC verdict':<15} score  align(outline/holes)  detected  unknown  result")
    for s_ in summary:
        name = os.path.basename(s_["photo"])
        if s_.get("drawing"):
            al = s_.get("alignment") or {}
            hol = "n/a" if al.get("holes_on_target") is None else f"{al['holes_on_target']:.0%}"
            unk = s_.get("unknown_features") or []
            print(f"{name:<{w}} {os.path.basename(s_['drawing']):<22} {s_.get('qc_verdict', '-'):<15} {s_['score']:.2f}   "
                  f"{al.get('outline_overlap', 0):>4.0%} / {hol:<4}           "
                  f"{s_['detected']['found']:>2}/{s_['detected']['checked']:<4}   "
                  + _paint(f"{len(unk):>3}", "UNKNOWN" if unk else "", colour) + "      "
                  + ", ".join(f"{v} {k}" for k, v in s_["status_counts"].items()))
        else:
            print(f"{name:<{w}} " + _paint(f"{'UNKNOWN PART (no DXF)':<22}", "UNKNOWN", colour)
                  + f" {s_.get('qc_verdict', 'DETECTION_ONLY'):<15} {s_['score']:.2f}")
    if C["verification"]["enabled"]:
        print("\nDRAWING CONSISTENCY (informative; the QC verdict above decides. Details: "
              + os.path.join(out, C["verification"]["folder"], "verdict.txt") + ")")
        print("\n".join(vlines[-len(summary) - 1:]))
    print(f"\nimages: {out}/<photo>.png   data: {data}/   summary: {out}/summary.json")
    return summary


if __name__ == "__main__":
    sys.exit(main())
