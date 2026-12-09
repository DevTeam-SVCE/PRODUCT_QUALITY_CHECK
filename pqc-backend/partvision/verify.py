"""Drawing CONSISTENCY of one drawing check: summary per photo, feature positions and centre-to-centre distances.

This is NOT the QC verdict. The QC verdict (PASS / REJECT / NEEDS_REVIEW / DETECTION_ONLY) comes from
partvision/qc.py for the API and the CLI alike; it also weighs tolerance approval, the scale source and the
alignment. This module only says whether the photo is consistent with the drawing at the stated tolerances
(the drawing check itself also reports SPACING and PATTERN results: drawing_check/pattern.py).

Works on any drawing check (any photo, any DXF/JSON drawing): it only reads the drawing-check table
(drawing_check/report.COLUMNS) and the alignment's photo uncertainty from the report.

    PERFECT        every measurable feature and every centre distance is within tolerance
    NOT CONFIRMED  nothing is out, but some features or distances are too close to the limit for this photo's
                   accuracy (or found, but not dimensionally verifiable) to decide
    MISMATCH       at least one feature is out of tolerance or missing, or a centre distance is out

Distances: every pair of features whose centre was measured, except features whose position cannot be checked
(at another height than the fitted face: parallax). The guard band is the same idea as the feature verdicts:
OK if |dev| <= tol - u, OUT if |dev| >= tol + u, else CAN'T VERIFY; u is the photo's hole-position uncertainty
(x sqrt(2) for a distance between two centres).

The batch (partvision/batch.py) runs it for every matched photo and writes OUT/verification/. For an existing
batch output folder: python3 -m partvision.verify OUT
"""
import csv
import glob
import itertools
import json
import math
import os
import sys

from .drawing_check.judge import guard_band
from .drawing_check.report import TABLE_TITLE, number, parse_tol, row_dict

VERDICTS = ("PERFECT", "NOT CONFIRMED", "MISMATCH")


def guard(dev, tol, unc):
    """The drawing check's own guard-band rule (drawing_check.judge.guard_band) in this module's words."""
    return {"OK": "OK", "OUT": "OUT", "CLOSE": "CAN'T VERIFY"}[guard_band(dev, tol, unc)]


def no_position(r):
    """Features whose position cannot be compared (another height than the fitted face)."""
    return "position n/a" in str(r.get("dimension_check", "")) or "parallax" in str(r.get("note", ""))


def positions(rows, u_pos):
    """Measured vs nominal centre of every feature with both, as dicts."""
    out = []
    for r in rows:
        nx, ny, mx, my = (number(r.get(k)) for k in ("nominal_x", "nominal_y", "measured_x", "measured_y"))
        tol = parse_tol(r.get("tol_mm"))[1]
        if None in (nx, ny, mx, my, tol) or no_position(r):
            continue
        dev = math.hypot(mx - nx, my - ny)
        out.append(dict(feature=r["feature"], kind=r["kind"], nominal_x=nx, nominal_y=ny, measured_x=mx, measured_y=my,
                        dx=mx - nx, dy=my - ny, position_dev_mm=dev, pos_tol_mm=tol, result=guard(dev, tol, u_pos)))
    return out


def distances(pos, u_pos):
    """Centre-to-centre distance of every pair of positioned features, measured vs nominal."""
    unc = math.sqrt(2) * u_pos
    out = []
    for a, b in itertools.combinations(pos, 2):
        dn = math.hypot(a["nominal_x"] - b["nominal_x"], a["nominal_y"] - b["nominal_y"])
        dm = math.hypot(a["measured_x"] - b["measured_x"], a["measured_y"] - b["measured_y"])
        tol = max(a["pos_tol_mm"], b["pos_tol_mm"])
        out.append(dict(feature_a=a["feature"], feature_b=b["feature"], nominal_mm=dn, measured_mm=dm,
                        deviation_mm=dm - dn, tol_mm=tol, uncertainty_mm=unc, result=guard(dm - dn, tol, unc)))
    return out


def _why(r):
    if r["dimension_check"] == "MISSING":
        return "not found in the photo"
    if r["kind"] == "outline":
        return "outline: " + str(r.get("note", "")).split(";")[0]
    parts = []
    if r.get("size_dev_mm"):
        parts.append(f"size {r['measured_size']} vs {r['nominal_size']} mm ({r['size_dev_mm']} mm)")
    if r.get("position_dev_mm"):
        parts.append(f"position off {r['position_dev_mm']} mm")
    return ", ".join(parts) or str(r.get("note", ""))


def judge(rows, u_pos):
    """Verdict of one drawing check from its table rows (dicts keyed by COLUMNS) and the hole-position
    uncertainty (mm). Returns a dict: verdict, ok, out [(feature, why)], out_distances [(pair, why)], unsure,
    skipped, positions, distances."""
    ok, out, unsure, skipped = [], [], [], []
    for r in rows:
        if r["status"] == "NOT MEASURED" or r["kind"] in ("ring", "visual"):
            skipped.append(r["feature"])
        elif r["dimension_check"] == "OK":
            ok.append(r["feature"])
        elif r["status"] == "UNKNOWN":
            out.append((r["feature"], "UNKNOWN: in the photo but not in the drawing"))
        elif r["dimension_check"] in ("DEVIATES", "MISSING"):
            out.append((r["feature"], _why(r)))
        else:
            unsure.append(r["feature"])
    pos = positions(rows, u_pos)
    pairs = distances(pos, u_pos)
    out_d = [(f"{p['feature_a']}-{p['feature_b']}", f"distance {p['measured_mm']:.2f} vs {p['nominal_mm']:.2f} mm "
              f"({p['deviation_mm']:+.3f} mm)") for p in pairs if p["result"] == "OUT"]
    d_unsure = sum(p["result"] == "CAN'T VERIFY" for p in pairs)
    verdict = "MISMATCH" if out or out_d else "PERFECT" if not unsure and not d_unsure else "NOT CONFIRMED"
    return dict(verdict=verdict, ok=ok, out=out, out_distances=out_d, unsure=unsure, skipped=skipped, positions=pos, distances=pairs,
                distances_ok=sum(p["result"] == "OK" for p in pairs), distances_unsure=d_unsure,
                hole_position_uncertainty_mm=u_pos)


# ----------------------------------------------------------------------------------------- inputs

def rows_from_report(report):
    """Table rows of an api.Report of a drawing check (in memory)."""
    tbl = next((t for t in report.ctx.tables if t["title"] == TABLE_TITLE), None)
    return [row_dict(r, tbl["header"]) for r in tbl["rows"]] if tbl else []


def rows_from_csv(path):
    """Table rows from a written NAME_measurements.csv (its '# drawing check' section)."""
    rows, header, inside = [], None, False
    with open(path, newline="") as f:
        for rec in csv.reader(f):
            if rec and rec[0].startswith("#"):
                inside, header = rec[0] == "# " + TABLE_TITLE, None
                continue
            if not inside or not rec:
                continue
            if header is None:
                header = rec
                continue
            rows.append(row_dict(rec, header))
    return rows


def check_report(report):
    """judge() of an api.Report of a drawing check."""
    u = report.data["drawing"]["registration"]["uncertainty_hole_position_mm"]
    return judge(rows_from_report(report), u)


# ----------------------------------------------------------------------------------------- outputs

def text(photo, drawing, v, max_pairs=10):
    """Readable lines for one photo."""
    L = [f"{photo}  vs  {drawing}:  drawing consistency {v['verdict']} (informative, not the QC verdict)",
         f"   features: {len(v['ok'])} within tolerance, {len(v['out'])} out, "
         f"{len(v['unsure'])} can't confirm" + (f", {len(v['skipped'])} not measurable from the top "
                                                f"({', '.join(v['skipped'])})" if v["skipped"] else "")]
    pairs = v["distances"]
    if pairs:
        L.append(f"   centre distances: {v['distances_ok']}/{len(pairs)} within tolerance, {v['distances_unsure']} can't "
                 f"confirm, {sum(p['result'] == 'OUT' for p in pairs)} out (uncertainty "
                 f"+-{pairs[0]['uncertainty_mm']:.2f} mm)")
    bad = v["out"] + v["out_distances"]
    for f, why in bad[:max_pairs]:
        L.append(f"   MISMATCH  {f:<9} {why}")
    if len(bad) > max_pairs:
        L.append(f"   ... and {len(bad) - max_pairs} more (see the CSV files)")
    if v["unsure"]:
        L.append(f"   can't confirm (too close to the limit for this photo's accuracy): {', '.join(v['unsure'])}")
    return L


def write(v, folder, stem):
    """NAME_positions.csv and NAME_distances.csv in folder."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{stem}_positions.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        cols = ["feature", "kind", "nominal_x", "nominal_y", "measured_x", "measured_y", "dx", "dy",
                "position_dev_mm", "pos_tol_mm", "result"]
        w.writerow(cols)
        for p in v["positions"]:
            w.writerow([f"{p[c]:.3f}" if isinstance(p[c], float) and c != "pos_tol_mm" else p[c] for c in cols])
    with open(os.path.join(folder, f"{stem}_distances.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        cols = ["feature_a", "feature_b", "nominal_mm", "measured_mm", "deviation_mm", "tol_mm", "uncertainty_mm", "result"]
        w.writerow(cols)
        for p in v["distances"]:
            w.writerow([p["feature_a"], p["feature_b"], f"{p['nominal_mm']:.3f}", f"{p['measured_mm']:.3f}",
                        f"{p['deviation_mm']:+.3f}", p["tol_mm"], f"{p['uncertainty_mm']:.3f}", p["result"]])


def short(v):
    """The part of a verdict kept in summary.json."""
    return dict(verdict=v["verdict"], features_ok=len(v["ok"]), out=[f for f, _ in v["out"]],
                distances_out=[f for f, _ in v["out_distances"]], unsure=v["unsure"],
                distances_ok=v["distances_ok"], distances=len(v["distances"]))


def table(summary):
    """Closing table over a batch summary (entries with a 'verification')."""
    w = max([28] + [len(os.path.basename(s["photo"])) + 1 for s in summary])
    L = [f"{'photo':<{w}} {'drawing':<26} {'verdict':<15} features ok/out/unsure   distances ok"]
    for s in summary:
        photo = os.path.basename(s["photo"])
        v = s.get("verification")
        if not s.get("drawing") or not v:
            L.append(f"{photo:<{w}} {'UNKNOWN PART (no DXF)':<26} {'UNKNOWN':<15}")
            continue
        counts = f"{v['features_ok']} / {len(v['out'])} / {len(v['unsure'])}"
        L.append(f"{photo:<{w}} {os.path.basename(s['drawing']):<26} {v['verdict']:<15} {counts:<24} "
                 + (f"{v['distances_ok']}/{v['distances']}" if v["distances"] else "-"))
    return L


def verify_folder(out, summary=None):
    """Verdicts for a batch output folder (its summary, by default OUT/summary.json, and data/*_drawing_check_*).
    Writes OUT/verification/ and returns (summary entries with their 'verification', readable lines)."""
    from .config import C
    folder = os.path.join(out, C["verification"]["folder"])
    if summary is None:
        with open(os.path.join(out, "summary.json")) as f:
            summary = json.load(f)
    lines = []
    for s in summary:
        if not s.get("drawing"):
            continue
        stem = os.path.splitext(os.path.basename(s.get("image") or s["photo"]))[0]
        csv_p = os.path.join(out, "data", f"{stem}_drawing_check_measurements.csv")
        if not os.path.isfile(csv_p):
            cand = glob.glob(os.path.join(out, "data", "*_drawing_check_measurements.csv"))
            csv_p = next((c for c in cand if os.path.basename(c).startswith(stem)), None)
            if csv_p is None:
                continue
        with open(csv_p.replace("_measurements.csv", "_report.json")) as f:
            u = json.load(f)["drawing"]["registration"]["uncertainty_hole_position_mm"]
        v = judge(rows_from_csv(csv_p), u)
        write(v, folder, stem)
        s["verification"] = short(v)
        lines += [""] + text(os.path.basename(s["photo"]), os.path.basename(s["drawing"]), v,
                             C["verification"]["max_listed"])
    lines += [""] + table(summary)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "verdict.txt"), "w") as f:
        f.write("\n".join(lines).lstrip("\n") + "\n")
    return summary, lines


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -m partvision.verify BATCH_OUTPUT_FOLDER")
    print("\n".join(verify_folder(sys.argv[1])[1]))
