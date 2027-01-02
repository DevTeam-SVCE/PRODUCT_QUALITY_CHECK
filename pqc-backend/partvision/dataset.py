"""Dataset run: inspect every image of a labelled folder (e.g. "Input Images") and compare with what was expected.

    python3 -m partvision.dataset "Input Images" --out dataset_results            # all images, labels from the manifest
    python3 -m partvision.dataset "Input Images" --out dataset_results --template # only write a manifest template

The input folder is READ ONLY: nothing is written, moved, renamed or re-encoded there, and every image's SHA-256
is checked before and after it is processed (a change aborts the run). Results go to --out, which must not be
inside the input folder.

Each image is identified against the library drawings (dxf_files/), inspected against the identified drawing,
and judged by the same QC rules as the web API (partvision/qc.py). Scale: an image's capture calibration sidecar
(IMAGE_STEM.calib.json) if present, else drawing_fit (as an upload without a capture in the API).

Labels (what each image is expected to show) come from a manifest in the input folder, manifest.csv or
manifest.json, one entry per image (path relative to the input folder):

    file,model,face,source,expected_verdict,expected_defects,notes
    good/IMG_001.jpg,square,box_front.dxf,real_photo,,none,
    whatsapp/IMG-2026.jpg,circular,,whatsapp,,missing_hole;extra_hole,two defects
    gemini/c1.png,circular,,synthetic,,misplaced_hole,

    model             square | circular | unknown (a part that is neither: it must NOT be identified)
    face              optional: the expected library drawing (file name)
    source            real_photo | whatsapp | synthetic | ai_generated | other  (real vs synthetic is reported
                      separately: a synthetic image never proves real-world accuracy)
    expected_verdict  optional: PASS | REJECT | NEEDS_REVIEW | DETECTION_ONLY
    expected_defects  ;-separated: none, missing_hole, extra_hole, misplaced_hole, wrong_size_hole,
                      wrong_size_opening (window / slot cut to another size), missing_opening,
                      wrong_pattern, mirrored, wrong_part

Without a manifest the labels are guessed from folder and file names (tokens such as square/box, circular/circle/
round, real/whatsapp/synthetic/gemini/generated, good/ok, missing, extra, misplaced/moved/shifted,
oversize/undersize/wrong_size, pattern, mirror); every guessed label is marked label_source "names" in the
results. --template writes such guesses to OUT/manifest_template.csv to be checked, corrected and copied into the
input folder as manifest.csv.

Outputs: OUT/results.json (everything), OUT/results.csv (one row per image), OUT/summary.txt (rates per source
kind and per expected defect), OUT/data/ (per image: annotated image, report JSON, measurements CSV).
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import time

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp")
UNSUPPORTED_EXTENSIONS = (".heic", ".heif", ".gif", ".raw", ".cr2", ".nef", ".dng")
MODELS = ("square", "circular", "unknown")
SOURCES = ("real_photo", "whatsapp", "synthetic", "ai_generated", "other")
SYNTHETIC_SOURCES = ("synthetic", "ai_generated")
DEFECTS = ("none", "missing_hole", "extra_hole", "misplaced_hole", "wrong_size_hole", "wrong_size_opening",
           "missing_opening", "wrong_pattern", "mirrored", "wrong_part")
VERDICTS = ("PASS", "REJECT", "NEEDS_REVIEW", "DETECTION_ONLY")
MANIFEST_COLUMNS = ["file", "model", "face", "source", "expected_verdict", "expected_defects", "notes"]

_NAME_TOKENS = {
    "model": {"square": "square", "box": "square", "rect": "square", "rectangular": "square",
              "circular": "circular", "circle": "circular", "round": "circular", "flange": "circular",
              "unknown": "unknown", "other_part": "unknown"},
    "source": {"real": "real_photo", "photo": "real_photo", "whatsapp": "whatsapp", "wa": "whatsapp",
               "synthetic": "synthetic", "synth": "synthetic", "gemini": "ai_generated", "generated": "ai_generated",
               "ai": "ai_generated"},
    "defect": {"good": "none", "ok": "none", "correct": "none", "missing": "missing_hole", "extra": "extra_hole",
               "additional": "extra_hole", "misplaced": "misplaced_hole", "moved": "misplaced_hole",
               "shifted": "misplaced_hole", "oversize": "wrong_size_hole", "oversized": "wrong_size_hole",
               "undersize": "wrong_size_hole", "undersized": "wrong_size_hole", "wrong_size": "wrong_size_hole",
               "pattern": "wrong_pattern", "mirror": "mirrored", "mirrored": "mirrored", "wrong_part": "wrong_part"},
}


# ----------------------------------------------------------------------------------------- input

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_images(root):
    """(images, unsupported): relative paths, sorted. Hidden files and the manifest are ignored."""
    images, unsupported = [], []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if name.startswith("."):
                continue
            rel = os.path.relpath(os.path.join(folder, name), root)
            ext = os.path.splitext(name)[1].lower()
            if ext in IMAGE_EXTENSIONS:
                images.append(rel)
            elif ext in UNSUPPORTED_EXTENSIONS:
                unsupported.append(rel)
    return images, unsupported


def _tokens(rel):
    import re
    return [t for t in re.split(r"[^a-z0-9]+", rel.lower().replace("wrong_size", "wrongsize")
                                .replace("wrong size", "wrongsize")) if t]


def guess_labels(rel):
    """Labels from folder and file names (see the module docstring); fields not recognised stay empty."""
    toks = _tokens(rel)
    toks = ["wrong_size" if t == "wrongsize" else t for t in toks]
    out = {"file": rel, "model": "", "face": "", "source": "", "expected_verdict": "", "expected_defects": "",
           "notes": "", "label_source": "names"}
    for t in toks:
        if not out["model"] and t in _NAME_TOKENS["model"]:
            out["model"] = _NAME_TOKENS["model"][t]
        if not out["source"] and t in _NAME_TOKENS["source"]:
            out["source"] = _NAME_TOKENS["source"][t]
    defects = []
    for t in toks:
        d = _NAME_TOKENS["defect"].get(t)
        if d and d not in defects:
            defects.append(d)
    if len(defects) > 1 and "none" in defects:
        defects.remove("none")
    out["expected_defects"] = ";".join(defects)
    return out


def _validate_entry(e, where):
    problems = []
    if e.get("model") and e["model"] not in MODELS:
        problems.append(f"{where}: model '{e['model']}' is not one of {', '.join(MODELS)}")
    if e.get("source") and e["source"] not in SOURCES:
        problems.append(f"{where}: source '{e['source']}' is not one of {', '.join(SOURCES)}")
    if e.get("expected_verdict") and e["expected_verdict"] not in VERDICTS:
        problems.append(f"{where}: expected_verdict '{e['expected_verdict']}' is not one of {', '.join(VERDICTS)}")
    for d in split_defects(e.get("expected_defects")):
        if d not in DEFECTS:
            problems.append(f"{where}: expected defect '{d}' is not one of {', '.join(DEFECTS)}")
    return problems


def split_defects(value):
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value or "").replace(",", ";").split(";") if v.strip()]


def load_manifest(root):
    """{relative file: labels} from manifest.csv / manifest.json in the input folder ({} if none), and problems."""
    entries, problems = {}, []
    path_csv, path_json = os.path.join(root, "manifest.csv"), os.path.join(root, "manifest.json")
    rows = []
    if os.path.isfile(path_csv):
        with open(path_csv, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        src = "manifest.csv"
    elif os.path.isfile(path_json):
        with open(path_json, encoding="utf-8") as f:
            data = json.load(f)
        rows = data.get("images", data) if isinstance(data, dict) else data
        if not isinstance(rows, list):
            return {}, ["manifest.json: expected a list of entries or {\"images\": [...]}"]
        src = "manifest.json"
    else:
        return {}, []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or not str(row.get("file") or "").strip():
            problems.append(f"{src} entry {i + 1}: no 'file'")
            continue
        rel = os.path.normpath(str(row["file"]).strip())
        e = {k: str(row.get(k) or "").strip() if k != "expected_defects" else row.get(k) for k in MANIFEST_COLUMNS}
        e["file"], e["label_source"] = rel, src
        e["expected_defects"] = ";".join(split_defects(row.get("expected_defects")))
        problems += _validate_entry(e, f"{src} entry {i + 1} ({rel})")
        entries[rel] = e
    return entries, problems


# ----------------------------------------------------------------------------------------- evaluation

def evidence(rep, ident):
    """What the inspection found, in the vocabulary of expected_defects."""
    found = set()
    d = (rep or {}).get("drawing") or {}
    res = d.get("results") or []
    reg = d.get("registration") or {}
    for r in res:
        kind, status, dim = r.get("kind"), r.get("status"), r.get("dimension_check")
        if kind == "hole" and status == "MISSING":
            found.add("missing_hole")
        if status == "UNKNOWN":
            found.add("extra_hole")
        if kind == "hole" and dim == "DEVIATES":
            pos, size = r.get("position_dev_mm"), r.get("diameter_dev_mm")
            if isinstance(pos, (int, float)) and pos > (r.get("pos_tol_mm") or 0):
                found.add("misplaced_hole")
            if isinstance(size, (int, float)) and abs(size) > (r.get("tol_mm") or 0):
                found.add("wrong_size_hole")
        if kind == "opening" and dim == "DEVIATES":
            size = r.get("size_dev_mm")
            if isinstance(size, (int, float)) and abs(size) > (r.get("tol_mm") or 0):
                found.add("wrong_size_opening")
        if kind in ("opening", "contour") and status == "MISSING":
            found.add("missing_opening")
        if r.get("id") == "SPACING" and status == "DEVIATES":
            found.add("misplaced_hole")
        if r.get("id") == "PATTERN" and status in ("DEVIATES", "CAN'T VERIFY"):
            comps = (r.get("pattern") or {}).get("components") or {}
            tol = r.get("pos_tol_mm") or 0
            if any(isinstance(c.get("value_mm"), (int, float)) and c["value_mm"] > tol and c.get("result") != "NOT MEASURED"
                   for c in comps.values()):
                found.add("wrong_pattern")
    if reg.get("mirror") is True:
        found.add("mirrored")
    if ident.get("status") == "not_identified":
        found.add("wrong_part")
    return found


def compare(labels, outcome):
    """Per-image comparison with the labels; None for what was not labelled."""
    expected = set(split_defects(labels.get("expected_defects")))
    found = set(outcome.get("evidence") or [])
    model = labels.get("model")
    got_model = (outcome.get("product_model") or {}).get("model")
    cmp = {"model_correct": None, "face_correct": None, "verdict_correct": None, "defects": {}}
    if model in ("square", "circular"):
        cmp["model_correct"] = got_model == model
    elif model == "unknown":
        cmp["model_correct"] = outcome.get("identification") == "not_identified"
    if labels.get("face"):
        cmp["face_correct"] = (outcome.get("drawing") or "").lower() == labels["face"].lower()
    if labels.get("expected_verdict"):
        cmp["verdict_correct"] = outcome.get("verdict") == labels["expected_verdict"]
    for d in expected - {"none"}:
        cmp["defects"][d] = d in found
    if "none" in expected:
        cmp["clean_as_expected"] = not (found - {"wrong_part"}) and outcome.get("identification") != "not_identified"
    cmp["unexpected_findings"] = sorted(found - expected - {"none"}) if expected else None
    return cmp


def inspect_one(root, rel, labels, models, data_dir):
    """Identify, inspect and judge one image. Never raises: failures are returned as verdict FAILED."""
    from . import api, matching, qc
    from .batch import cli_scale
    from .products import product_of
    photo = os.path.join(root, rel)
    t0 = time.monotonic()
    before = sha256(photo)
    out = {"file": rel, "sha256": before, "labels": labels, "image": image_record(photo)}
    try:
        m = matching.match(photo, models, log=lambda *a, **k: None)
        runner = m.runner_up
        ident = {"status": m.status, "name": os.path.basename(m.winner.drawing) if m.winner else None,
                 "score": round(float(m.winner.score), 4) if m.winner else (round(float(m.best.score), 4) if m.best
                                                                                 else None),
                 "margin": None if m.margin is None else round(float(m.margin), 4),
                 "runner_up": None if runner is None else {"drawing": os.path.basename(runner.drawing),
                                                           "score": round(float(runner.score), 4)},
                 "reason": m.reason,
                 "candidates": [{"drawing": os.path.basename(c.drawing), "score": round(float(c.score), 4)}
                                for c in m.candidates]}
        ident["product_model"] = product_of(ident["name"]) if ident["name"] else None
        stem = os.path.splitext(rel.replace(os.sep, "__"))[0]
        written = {}
        if m.winner is None:
            rep = api.inspect(photo)
            written = rep.write(data_dir, name=stem + "_analysis")
            verdict = qc.evaluate(rep.data, has_drawing=False, scale={"source": "none"})
            report = rep.data
        else:
            from .batch import qc_verdict
            verdict = qc_verdict(m, m.winner)
            written = m.winner.report.write(data_dir, name=stem + "_drawing_check")
            report = m.winner.report.data
        out.update(identification=ident["status"], drawing=ident["name"], product_model=ident["product_model"],
                   identification_detail=ident, verdict=verdict["verdict"], reasons=verdict["reasons"],
                   feature_counts=verdict.get("feature_counts"),
                   status_counts=((report.get("drawing") or {}).get("status_counts")),
                   comparison_doubts=verdict.get("comparison_doubts"),
                   scale_source=(report.get("qc_scale") or {}).get("source") if m.winner else "none",
                   evidence=sorted(evidence(report, ident)),
                   position=position_record(verdict.get("position_check")),
                   capture=capture_record(report),
                   warnings=list(report.get("warnings") or []),
                   outputs={k: os.path.relpath(v, os.path.dirname(data_dir)) for k, v in (written or {}).items() if v})
    except Exception as exc:  # noqa: BLE001 - one bad image must not stop the run
        out.update(identification=None, verdict="FAILED", error=f"{type(exc).__name__}: {exc}"[:300], evidence=[])
    after = sha256(photo)
    if after != before:
        raise SystemExit(f"{rel}: the input image changed while it was processed (SHA-256 differs): stopped")
    out["seconds"] = round(time.monotonic() - t0, 2)
    out["comparison"] = compare(labels, out)
    return out


def image_record(photo):
    """Size on disk and pixel dimensions of an input image (read only), as the inspection sees it: EXIF orientation
    applied, like core.Context's cv2.imread (IMREAD_UNCHANGED would ignore it and swap a rotated photo's sides)."""
    import cv2
    im = cv2.imread(photo, cv2.IMREAD_COLOR)
    return {"bytes": os.path.getsize(photo), "width": None if im is None else int(im.shape[1]),
            "height": None if im is None else int(im.shape[0])}


def position_record(pc):
    """The positional result (partvision/positional.py) of one image: counts, percentage and the affected features."""
    if not isinstance(pc, dict):
        return None
    t = pc.get("totals") or {}
    feats = pc.get("features") or []
    return {"result": pc.get("result"), "trusted": pc.get("trusted_comparison"), "confirmed": pc.get("confirmed"),
            **{k: t.get(k) for k in ("expected", "detected", "correct", "misplaced", "missing", "extra", "uncertain",
                                      "not_checked", "wrong_size", "cannot_decide", "position_pct",
                                      "detection_pct")},
            "presence": t.get("presence"),
            "affected": [{k: f.get(k) for k in ("feature_id", "kind", "position", "presence", "deviation_mm",
                                                 "limit_mm", "uncertainty_mm", "reason")}
                         for f in feats if f.get("position") != "correct"],
            "extras": pc.get("extras") or [], "surface_marks": pc.get("surface_marks") or [],
            "pattern_checks": [{"check": p.get("check"), "status": p.get("status")} for p in pc.get("pattern_checks") or []],
            "reference": pc.get("reference"), "capture_quality": pc.get("capture_quality"),
            "reasons": pc.get("reasons") or []}


def capture_record(rep):
    """How the photo was mapped onto the drawing: model, mirror, consistency, scale conflict, capture geometry."""
    reg = ((rep or {}).get("drawing") or {}).get("registration") or {}
    T = reg.get("transform_px_from_mm") or {}
    chk = reg.get("fixed_scale_check") or {}
    pr = reg.get("position_reference") or {}
    return {"model": None if not T else ("homography" if "H" in T else "similarity"), "mirror": reg.get("mirror"),
            "alignment_ambiguous": reg.get("alignment_ambiguous"), "hole_agreement": reg.get("hole_agreement"),
            "px_per_mm": reg.get("px_per_mm"), "outline_alignment": reg.get("outline_alignment"),
            "consistency_ratio": pr.get("consistency_ratio"), "consistent": pr.get("consistent"),
            "scale_conflict_pct": chk.get("fitted_vs_fixed_pct") if chk.get("used") == "fitted" else None,
            "geometry": reg.get("capture_geometry")}


POSITIONAL_COLUMNS = ["file", "width", "height", "bytes", "sha256", "drawing", "product_model", "qc_verdict",
                      "position_result", "expected", "detected", "correct", "misplaced", "missing", "extra",
                      "uncertain", "cannot_decide", "not_checked", "position_pct", "surface_marks", "alignment_model",
                      "consistency_ratio", "scale_conflict_pct", "affected_features", "warnings", "annotated_image",
                      "report_json"]


def write_positional_csv(path, results):
    """One row per image: the positional counts (cannot_decide: holes neither found nor shown absent, a part of
    not_checked), the mapping and the affected features."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(POSITIONAL_COLUMNS)
        for r in results:
            p, cap, im = r.get("position") or {}, r.get("capture") or {}, r.get("image") or {}
            aff = p.get("affected") or []
            cd = p.get("cannot_decide")
            if cd is None and p:
                cd = sum(a.get("presence") == "cannot_decide" for a in aff)
            w.writerow([r["file"], im.get("width"), im.get("height"), im.get("bytes"), r["sha256"], r.get("drawing"),
                        (r.get("product_model") or {}).get("model"), r.get("verdict"), p.get("result"),
                        p.get("expected"), p.get("detected"), p.get("correct"), p.get("misplaced"), p.get("missing"),
                        p.get("extra"), p.get("uncertain"), cd, p.get("not_checked"), p.get("position_pct"),
                        ";".join(m.get("feature_id") or "" for m in p.get("surface_marks") or []),
                        cap.get("model"), cap.get("consistency_ratio"), cap.get("scale_conflict_pct"),
                        "; ".join(f"{a['feature_id']}={a['position']}"
                                  + ("/cannot_decide" if a.get("presence") == "cannot_decide" else "") for a in aff),
                        " | ".join(r.get("warnings") or []), (r.get("outputs") or {}).get("image"),
                        (r.get("outputs") or {}).get("json")])


def positional_overview(results):
    """Aggregate of the positional results: failures, feature kinds most often missed, candidate false findings on
    parts labelled defect-free, images whose geometry or positioning is unreliable."""
    ok = [r for r in results if r.get("verdict") != "FAILED"]
    missed, false_missing, false_extra, false_misplaced, geometry, unreliable = {}, [], [], [], [], []
    for r in ok:
        pos = r.get("position") or {}
        clean = "none" in split_defects((r.get("labels") or {}).get("expected_defects"))
        for f in pos.get("affected") or []:
            if f.get("position") == "missing":
                missed[f.get("kind")] = missed.get(f.get("kind"), 0) + 1
                if clean:
                    false_missing.append((r["file"], f["feature_id"]))
            if f.get("position") == "misplaced" and clean:
                false_misplaced.append((r["file"], f["feature_id"], f.get("deviation_mm")))
        if clean:
            false_extra += [(r["file"], e.get("feature_id"), e.get("size_mm")) for e in pos.get("extras") or []]
        cap = r.get("capture") or {}
        flags = [w for w in r.get("warnings") or [] if any(t in w.lower() for t in (
            "angle", "perspective", "parallax", "glare", "reflection", "light", "shadow", "blur", "different heights",
            "one flat mapping", "scale conflict"))]
        if flags or (cap.get("geometry") or {}).get("assessment") not in (None, "good"):
            geometry.append({"file": r["file"], "model": cap.get("model"),
                             "assessment": (cap.get("geometry") or {}).get("assessment"), "warnings": flags})
        if pos and (pos.get("trusted") is False or cap.get("consistent") is False):
            unreliable.append({"file": r["file"], "trusted": pos.get("trusted"), "consistent": cap.get("consistent"),
                               "consistency_ratio": cap.get("consistency_ratio")})
    by_sha = {}
    for r in results:
        by_sha.setdefault(r.get("sha256"), []).append(r["file"])
    return {"images": len(results), "processed": len(ok), "failed": len(results) - len(ok),
            "duplicates": [v for v in by_sha.values() if len(v) > 1],
            "positional_results": {k: sum((r.get("position") or {}).get("result") == k for r in ok)
                                   for k in ("MATCHED", "MISMATCH", "NEEDS_REVIEW")},
            "missed_feature_kinds": missed, "false_missing_candidates": false_missing,
            "false_extra_candidates": false_extra, "false_misplaced_candidates": false_misplaced,
            "geometry_or_lighting_affected": geometry, "unreliable_positioning": unreliable}


# ----------------------------------------------------------------------------------------- summary

def _rate(values):
    vals = [v for v in values if v is not None]
    return None if not vals else {"correct": sum(bool(v) for v in vals), "of": len(vals)}


def summarise(results):
    """Rates per source kind (real vs synthetic kept apart) and per expected defect."""
    groups = {}
    for r in results:
        src = r["labels"].get("source") or "unlabelled"
        kind = "synthetic" if src in SYNTHETIC_SOURCES else ("unlabelled" if src == "unlabelled" else "real")
        groups.setdefault(kind, []).append(r)
    out = {}
    for kind, rs in sorted(groups.items()):
        c = [r["comparison"] for r in rs]
        per_defect = {}
        for d in DEFECTS[1:]:
            hits = [x["defects"][d] for x in c if d in x["defects"]]
            if hits:
                per_defect[d] = {"found": sum(hits), "of": len(hits)}
        verdicts = {}
        for r in rs:
            verdicts[r.get("verdict")] = verdicts.get(r.get("verdict"), 0) + 1
        out[kind] = {
            "images": len(rs), "verdicts": verdicts,
            "model_identification": _rate([x["model_correct"] for x in c]),
            "face_selection": _rate([x["face_correct"] for x in c]),
            "expected_verdict": _rate([x["verdict_correct"] for x in c]),
            "clean_parts_without_findings": _rate([x.get("clean_as_expected") for x in c]),
            "defects_found": per_defect,
            "failed": sum(r.get("verdict") == "FAILED" for r in rs),
        }
    return out


DISCLAIMER = [
    "These are agreement rates with the labels of this dataset, not measured accuracy.",
    "Synthetic and AI-generated images are reported separately: they never prove real-world accuracy.",
    "Dimensional accuracy needs parts measured independently (CMM / calibrated gauges); no such values are used here.",
    "Unless an image has a validated capture calibration, its scale is fitted from the drawing (drawing_fit): a part",
    "that is uniformly too large or too small cannot be detected, and no inspection can PASS.",
]


def summary_text(summary, results, unsupported, problems):
    L = ["PartVision dataset run", ""] + [f"  {d}" for d in DISCLAIMER] + [""]
    for kind, s in summary.items():
        L.append(f"[{kind}] {s['images']} images; verdicts: " + ", ".join(f"{k} {v}" for k, v in s["verdicts"].items()))
        for key in ("model_identification", "face_selection", "expected_verdict", "clean_parts_without_findings"):
            if s[key]:
                L.append(f"   {key.replace('_', ' ')}: {s[key]['correct']}/{s[key]['of']}")
        for d, v in s["defects_found"].items():
            L.append(f"   {d.replace('_', ' ')} found: {v['found']}/{v['of']}")
        if s["failed"]:
            L.append(f"   FAILED: {s['failed']}")
    L.append("")
    w = max([20] + [len(r["file"]) + 1 for r in results])
    L.append(f"{'image':<{w}} {'source':<12} {'identified':<20} {'verdict':<15} findings")
    for r in results:
        L.append(f"{r['file']:<{w}} {(r['labels'].get('source') or '-'):<12} {(r.get('drawing') or r.get('identification') or '-'):<20} "
                 f"{r.get('verdict') or '-':<15} {', '.join(r.get('evidence') or []) or '-'}")
    if unsupported:
        L += ["", "not processed (unsupported format; convert to JPEG/PNG to include them): " + ", ".join(unsupported)]
    if problems:
        L += ["", "manifest problems:"] + [f"   {p}" for p in problems]
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------------------- run

def run(root, out, *, drawings=None, template=False, log=print):
    """Process the dataset folder `root` into `out`. Returns the results dict (None when there is no input)."""
    root, out = os.path.abspath(root), os.path.abspath(out)
    if not os.path.isdir(root):
        log(f"No dataset folder at {root}: nothing to do. Put the images there (see python3 -m partvision.dataset -h).")
        return None
    if out == root or out.startswith(root + os.sep):
        raise SystemExit("--out must not be inside the input folder (the input folder is never written to)")
    images, unsupported = find_images(root)
    manifest, problems = load_manifest(root)
    labels = {rel: manifest.get(os.path.normpath(rel)) or guess_labels(rel) for rel in images}
    problems += [f"manifest entry {f} matches no image" for f in manifest if f not in labels]
    os.makedirs(out, exist_ok=True)
    if template or not manifest:
        with open(os.path.join(out, "manifest_template.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=MANIFEST_COLUMNS, extrasaction="ignore")
            w.writeheader()
            for rel in images:
                w.writerow(labels[rel])
        log(f"manifest template ({len(images)} images, labels guessed from names): "
            f"{os.path.join(out, 'manifest_template.csv')}")
    if template:
        return {"images": images, "unsupported": unsupported, "problems": problems}
    if not images:
        log(f"No supported images in {root} (supported: {', '.join(IMAGE_EXTENSIONS)}).")
    from .drawing import load_library
    from .partmeta import is_meta_file
    lib = drawings or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dxf_files")
    paths = sorted(os.path.join(lib, f) for f in os.listdir(lib)
                   if f.lower().endswith((".dxf", ".json")) and not is_meta_file(os.path.join(lib, f)))
    models = load_library(paths, None, log=lambda *a, **k: None)
    data_dir = os.path.join(out, "data")
    os.makedirs(data_dir, exist_ok=True)
    results = []
    for i, rel in enumerate(images, 1):
        r = inspect_one(root, rel, labels[rel], models, data_dir)
        results.append(r)
        log(f"[{i}/{len(images)}] {rel}: {r.get('drawing') or r.get('identification')} -> {r['verdict']}"
            + (f"  ({', '.join(r['evidence'])})" if r.get("evidence") else ""))
    summary = summarise(results)
    doc = {"input_folder": root, "drawings": [os.path.basename(p) for p in models], "disclaimer": DISCLAIMER,
           "summary": summary, "results": results, "unsupported": unsupported, "manifest_problems": problems}
    with open(os.path.join(out, "results.json"), "w") as f:
        json.dump(doc, f, indent=1, default=str)
    with open(os.path.join(out, "results.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "sha256", "source", "expected_model", "expected_face", "expected_verdict",
                    "expected_defects", "label_source", "identification", "drawing", "product_model", "verdict",
                    "findings", "model_correct", "face_correct", "verdict_correct", "error"])
        for r in results:
            lb, c = r["labels"], r["comparison"]
            w.writerow([r["file"], r["sha256"], lb.get("source"), lb.get("model"), lb.get("face"),
                        lb.get("expected_verdict"), lb.get("expected_defects"), lb.get("label_source"),
                        r.get("identification"), r.get("drawing"), (r.get("product_model") or {}).get("model"),
                        r.get("verdict"), ";".join(r.get("evidence") or []), c.get("model_correct"),
                        c.get("face_correct"), c.get("verdict_correct"), r.get("error")])
    overview = positional_overview(results)
    with open(os.path.join(out, "positional_overview.json"), "w") as f:
        json.dump(overview, f, indent=1, default=str)
    write_positional_csv(os.path.join(out, "positional.csv"), results)
    doc["positional_overview"] = overview
    with open(os.path.join(out, "results.json"), "w") as f:
        json.dump(doc, f, indent=1, default=str)
    text = summary_text(summary, results, unsupported, problems)
    with open(os.path.join(out, "summary.txt"), "w") as f:
        f.write(text)
    log("\n" + text)
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", default="Input Images", help="dataset folder (read only)")
    ap.add_argument("--out", default="dataset_results", help="results folder (not inside the input folder)")
    ap.add_argument("--drawings", default=None, help="library drawings folder (default: dxf_files)")
    ap.add_argument("--template", action="store_true", help="only write OUT/manifest_template.csv")
    args = ap.parse_args(argv)
    run(args.input, args.out, drawings=args.drawings, template=args.template)
    return 0


if __name__ == "__main__":
    sys.exit(main())
