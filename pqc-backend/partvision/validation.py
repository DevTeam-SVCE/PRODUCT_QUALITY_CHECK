"""Validation metrics from a dataset run (partvision.dataset): identification confusion matrices, per-defect
TP / FP / FN with precision, recall and F1, and a verdict table (false PASS / false REJECT).

    python3 -m partvision.dataset inputs --out dataset_results
    python3 -m partvision.validation dataset_results/results.json --out dataset_results

Writes OUT/validation_metrics.json and OUT/validation_metrics.md. Nothing is estimated or extrapolated: every
number is a count over the labelled images of that run. The metrics are computed twice: over all images and over
unique images (identical files, same SHA-256, counted once), and kept apart for real and synthetic sources.

What the numbers are NOT:
  * not dimensional accuracy (no independently measured part is involved; see docs/VALIDATION_REPORT.md);
  * not a held-out evaluation unless the run says so: by default every image is assumed to have been available
    while the engine was developed (--held-out only when the images were never used for tuning).

Ground truth per image comes from the manifest columns model, face, expected_verdict and expected_defects.
Defect metrics use only images whose expected_defects is filled in (``none`` for a good part); an image labelled
defective without naming the defect is left out of the defect metrics and listed as such.
Verdict truth: an image with expected_defects ``none`` is a good part; an image with a named defect or with
expected_verdict REJECT is a defective part. For a good part NEEDS_REVIEW is safe (a human decides), REJECT is a
false reject. For a defective part PASS is a FALSE PASS (the one outcome that must never happen), NEEDS_REVIEW is
an escalation (safe, but the defect was not confirmed automatically) and REJECT is a detection.
"""
import argparse
import json
import os
import sys

from .dataset import DEFECTS, SYNTHETIC_SOURCES, split_defects

NOT_IDENTIFIED = "(not identified)"
NOT_A_LIBRARY_PART = "(not a library part)"
FAILED = "(failed)"
DEFAULT_LEAKAGE = ("All images of this run were available while the engine was developed and tuned; there is no "
                   "held-out set. The rates show agreement on known images, not expected performance on new ones.")


def _ratio(num, den):
    return None if not den else round(num / den, 4)


def prf(tp, fp, fn):
    """Precision, recall and F1 (None where the denominator is 0)."""
    p, r = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = None if p is None or r is None or (p + r) == 0 else round(2 * p * r / (p + r), 4)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def unique_images(results):
    """First image of every SHA-256 (file order); the duplicates are returned too."""
    seen, out, dups = {}, [], []
    for r in results:
        h = r.get("sha256")
        if h and h in seen:
            dups.append({"file": r["file"], "same_as": seen[h]})
            continue
        if h:
            seen[h] = r["file"]
        out.append(r)
    return out, dups


def _expected_face(r):
    lb = r.get("labels") or {}
    if lb.get("face"):
        return lb["face"]
    if lb.get("model") == "unknown":
        return NOT_A_LIBRARY_PART
    return None


def _predicted_face(r):
    if r.get("verdict") == "FAILED":
        return FAILED
    return r.get("drawing") or NOT_IDENTIFIED


def confusion(results, truth, pred):
    """{expected: {predicted: count}}, the labels in order, correct count and total (labelled images only)."""
    m, labels, correct, total = {}, [], 0, 0
    for r in results:
        t = truth(r)
        if t is None:
            continue
        p = pred(r)
        m.setdefault(t, {}).setdefault(p, 0)
        m[t][p] += 1
        for x in (t, p):
            if x not in labels:
                labels.append(x)
        total += 1
        correct += (t == p) or (t == NOT_A_LIBRARY_PART and p == NOT_IDENTIFIED)
    return {"labels": sorted(labels), "matrix": m, "correct": correct, "total": total,
            "accuracy": _ratio(correct, total)}


def defect_metrics(results):
    """Per defect: TP / FP / FN, precision, recall, F1 over images with labelled expected_defects."""
    used, skipped = [], []
    for r in results:
        lb = r.get("labels") or {}
        exp = set(split_defects(lb.get("expected_defects")))
        if not exp:
            if lb.get("expected_verdict") == "REJECT":
                skipped.append(r["file"])
            continue
        used.append((r, exp - {"none"}, set(r.get("evidence") or [])))
    per = {}
    for d in DEFECTS[1:]:
        tp = sum(d in e and d in f for _, e, f in used)
        fn = sum(d in e and d not in f for _, e, f in used)
        fp = sum(d not in e and d in f for _, e, f in used)
        if tp or fn or fp:
            per[d] = prf(tp, fp, fn)
    tp, fp, fn = (sum(v[k] for v in per.values()) for k in ("tp", "fp", "fn"))
    false_findings = [{"file": r["file"], "found": sorted(f - e)} for r, e, f in used if f - e]
    return {"images": len(used), "per_defect": per, "micro": prf(tp, fp, fn),
            "excluded_defective_without_named_defect": skipped, "false_findings": false_findings}


def _truth_class(r):
    lb = r.get("labels") or {}
    exp = set(split_defects(lb.get("expected_defects")))
    if exp - {"none"} or lb.get("expected_verdict") == "REJECT":
        return "defective"
    if exp == {"none"}:
        return "good"
    return None


def verdict_table(results):
    """Truth class x backend verdict, with the safety counts (false PASS above all)."""
    table, false_pass, false_reject, escalated, detected = {}, [], [], [], []
    for r in results:
        t = _truth_class(r)
        if t is None:
            continue
        v = r.get("verdict") or "NONE"
        table.setdefault(t, {}).setdefault(v, 0)
        table[t][v] += 1
        if t == "defective" and v == "PASS":
            false_pass.append(r["file"])
        elif t == "defective" and v == "REJECT":
            detected.append(r["file"])
        elif t == "defective":
            escalated.append(r["file"])
        elif t == "good" and v == "REJECT":
            false_reject.append(r["file"])
    good = sum(table.get("good", {}).values())
    bad = sum(table.get("defective", {}).values())
    return {"table": table, "false_pass": false_pass, "false_reject": false_reject,
            "defective_escalated_to_review": escalated, "defective_rejected": detected,
            "false_pass_rate": _ratio(len(false_pass), bad), "false_reject_rate": _ratio(len(false_reject), good),
            "defect_rejection_rate": _ratio(len(detected), bad),
            "good_parts_passed": table.get("good", {}).get("PASS", 0)}


def metrics_for(results):
    return {
        "images": len(results),
        "identification_drawing": confusion(results, _expected_face, _predicted_face),
        "identification_model": confusion(
            results,
            lambda r: (r.get("labels") or {}).get("model") or None,
            lambda r: FAILED if r.get("verdict") == "FAILED" else (
                ((r.get("product_model") or {}).get("model")) or
                ("unknown" if r.get("identification") == "not_identified" else NOT_IDENTIFIED))),
        "defects": defect_metrics(results),
        "verdicts": verdict_table(results),
    }


def compute(doc, *, held_out=False):
    """All metrics of a dataset run (results.json as a dict)."""
    results = doc.get("results") or []
    uniq, dups = unique_images(results)
    out = {"input_folder": doc.get("input_folder"), "drawings": doc.get("drawings"),
           "leakage": "Held-out images: never used while the engine was developed." if held_out else DEFAULT_LEAKAGE,
           "duplicates": dups, "groups": {}}
    for name, rs in (("all_images", results), ("unique_images", uniq)):
        by_kind = {}
        for r in rs:
            src = (r.get("labels") or {}).get("source") or "unlabelled"
            kind = "synthetic" if src in SYNTHETIC_SOURCES else ("unlabelled" if src == "unlabelled" else "real")
            by_kind.setdefault(kind, []).append(r)
        out["groups"][name] = {k: metrics_for(v) for k, v in sorted(by_kind.items())}
    return out


def _fmt(x):
    return "n/a" if x is None else (f"{x:.2f}" if isinstance(x, float) else str(x))


def markdown(m):
    L = ["# Validation metrics (generated by partvision.validation)", "",
         f"Leakage: {m['leakage']}", "",
         "Counts over labelled images only; agreement with the labels, not dimensional accuracy.", ""]
    if m["duplicates"]:
        L.append("Identical files (same SHA-256), counted once in *unique_images*: " +
                 "; ".join(f"{d['file']} = {d['same_as']}" for d in m["duplicates"]))
        L.append("")
    for gname, groups in m["groups"].items():
        for kind, g in groups.items():
            L += [f"## {gname} / {kind} ({g['images']} images)", ""]
            for key, title in (("identification_drawing", "Drawing identification"),
                               ("identification_model", "Product-model identification")):
                c = g[key]
                if not c["total"]:
                    continue
                L += [f"### {title}: {c['correct']}/{c['total']} correct", ""]
                labels = c["labels"]
                L.append("| expected \\ predicted | " + " | ".join(labels) + " |")
                L.append("|---|" + "---|" * len(labels))
                for t in labels:
                    if t in c["matrix"]:
                        L.append(f"| {t} | " + " | ".join(str(c["matrix"][t].get(p, 0)) for p in labels) + " |")
                L.append("")
            d = g["defects"]
            if d["images"]:
                L += [f"### Defects ({d['images']} images with labelled defects)", "",
                      "| defect | TP | FP | FN | precision | recall | F1 |", "|---|---|---|---|---|---|---|"]
                for name, v in list(d["per_defect"].items()) + [("**all (micro)**", d["micro"])]:
                    L.append(f"| {name} | {v['tp']} | {v['fp']} | {v['fn']} | {_fmt(v['precision'])} | "
                             f"{_fmt(v['recall'])} | {_fmt(v['f1'])} |")
                if d["excluded_defective_without_named_defect"]:
                    L.append("")
                    L.append("Left out (defective, defect not named): "
                             + ", ".join(d["excluded_defective_without_named_defect"]))
                L.append("")
            v = g["verdicts"]
            if v["table"]:
                verdicts = sorted({k for row in v["table"].values() for k in row})
                L += ["### Verdicts", "", "| truth \\ verdict | " + " | ".join(verdicts) + " |",
                      "|---|" + "---|" * len(verdicts)]
                for t, row in v["table"].items():
                    L.append(f"| {t} | " + " | ".join(str(row.get(x, 0)) for x in verdicts) + " |")
                L += ["", f"- false PASS (defective part passed): **{len(v['false_pass'])}**"
                      + (f" ({', '.join(v['false_pass'])})" if v["false_pass"] else ""),
                      f"- false REJECT (good part rejected): {len(v['false_reject'])}"
                      + (f" ({', '.join(v['false_reject'])})" if v["false_reject"] else ""),
                      f"- defective parts rejected: {len(v['defective_rejected'])}; escalated to review: "
                      f"{len(v['defective_escalated_to_review'])}",
                      f"- good parts passed: {v['good_parts_passed']}", ""]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results", help="results.json of a partvision.dataset run")
    ap.add_argument("--out", default=None, help="folder for validation_metrics.{json,md} (default: next to results)")
    ap.add_argument("--held-out", action="store_true",
                    help="the images were never used while developing the engine (otherwise leakage is stated)")
    a = ap.parse_args(argv)
    with open(a.results) as f:
        doc = json.load(f)
    m = compute(doc, held_out=a.held_out)
    out = a.out or os.path.dirname(os.path.abspath(a.results))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "validation_metrics.json"), "w") as f:
        json.dump(m, f, indent=1)
    text = markdown(m)
    with open(os.path.join(out, "validation_metrics.md"), "w") as f:
        f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
