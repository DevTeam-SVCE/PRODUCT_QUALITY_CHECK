"""REGRESSION (Phase 2.8, 2026-12-28): presence needs evidence both ways -- MISSING needs evidence of absence, an
extra needs geometric evidence, and the photo's geometry limits what a position check can confirm.

Real cases: three tablet auto-captures of a good Circular part (circular_top.dxf), stored as pqc_run inspections
70cd5710, ac8adaa8 and 6d901d51 (tests/data/tablet_2026-12-28_*.png = their stored rectified source images; the
capture scale is the sheet plane's). Before the fix:
  ac8adaa8  REJECT / MISMATCH: H17 MISSING (a 4 mm through-hole on the boss, lit interior: no dark spot, only a
            wall crescent) and U1 EXTRA (a rust stain: texture, no wall);
  6d901d51  REJECT / MISMATCH: H17 MISSING -- its similarity fit skipped the recess re-search (homography only).
Fix: steps/drawing_check._absence_evidence (for a hole at another height -- inside a recess -- a clean round edge
of its size near its place, not another hole and not a drawn contour -> presence cannot_decide, status UNCERTAIN,
never MISSING; a face-level hole keeps MISSING when no open hole is at its place), the recess re-search in every fit mode, _surface_marks (a
"surface feature" blob without a wall as clean as the photo's holes is a surface mark M#, not an extra), and
positional.capture_quality. Erased holes (inpainted: a plain place) stay MISSING; a drawn-in hole stays EXTRA.

The real photos show one good part under one lighting setup: they show what the rules decide on these photos, not
real-world accuracy (no part was measured independently).
"""
import copy
import os
import shutil
import sys
import tempfile
import unittest

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import synth  # noqa: E402
from partvision import api, config, matching, qc  # noqa: E402
from partvision import drawing as dwg  # noqa: E402
from partvision import positional as P  # noqa: E402
from partvision.drawing_check import assign as asg  # noqa: E402

DXF = os.path.join(ROOT, "dxf_files", "circular_top.dxf")
DATA = os.path.join(HERE, "data")
CAPTURES = {  # stored inspection -> capture scale (sheet plane, mm/px) of its session
    "70cd5710": 0.23658788154842136,
    "ac8adaa8": 0.22275894808966362,
    "6d901d51": 0.2236391916296021,
}


def photo(s):
    return os.path.join(DATA, f"tablet_2026-12-28_{s}.png")


def verdict(path, rep, model, mm_per_px):
    """The backend's verdict path (as tests/test_fixed_scale_conflict.py): alignment acceptance, capture scale, QC."""
    rep = dict(rep, alignment_assessment=matching.assess_alignment(path, rep, model))
    cap = {"mm_per_px": mm_per_px, "lens_calibrated": False, "manual": False, "failing_checks_at_capture": []}
    _, info = qc.resolve_scale({}, True, cap, None)
    return rep, qc.evaluate(rep, has_drawing=True, scale=qc.finish_scale(info, rep))


def by_id(rep):
    return {r.get("id"): r for r in rep["drawing"]["results"]}


def feature(pc, fid):
    return next(f for f in pc["features"] if f["feature_id"] == fid)


def to_px(reg, x, y):
    T = reg["transform_px_from_mm"]
    if "H" in T:
        v = np.array(T["H"]) @ [x, y, 1.0]
        return v[:2] / v[2]
    return np.array(T["A"]) @ [x, y] + np.array(T["t"])


@unittest.skipUnless(all(os.path.isfile(photo(s)) for s in CAPTURES), "tablet capture fixtures not present")
class RealTabletCaptures(unittest.TestCase):
    runs = {}

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-presence-")
        cls.model = dwg.load(DXF)[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_photo(self, path, mm_per_px):
        if path not in self.runs:
            rep = api.inspect(path, DXF, mm_per_px=mm_per_px).data
            self.runs[path] = verdict(path, rep, self.model, mm_per_px)
        return self.runs[path]

    def capture(self, s):
        return self.run_photo(photo(s), CAPTURES[s])

    # 1 -- bright interior: no dark spot, but a clean round edge of its size -> cannot decide, never MISSING
    def test_bright_interior_hole_is_not_missing(self):
        rep, v = self.capture("ac8adaa8")
        h17 = by_id(rep)["H17"]
        self.assertEqual(h17["status"], "UNCERTAIN", h17["note"])
        self.assertEqual(h17["presence"], "cannot_decide")
        self.assertLessEqual(h17["absence_check"]["distance_radii"], 4.5)
        pc = v["position_check"]
        self.assertEqual(feature(pc, "H17")["presence"], "cannot_decide")
        self.assertEqual(pc["totals"]["missing"], 0)
        self.assertEqual(pc["totals"]["cannot_decide"], 1)
        self.assertNotEqual(pc["result"], "MISMATCH")
        self.assertNotEqual(v["verdict"], "PASS")  # undecided is not a pass either
        self.assertIsNone(pc["totals"]["position_pct"])  # not every feature checked: no percentage

    # 2 -- partial wall (crescent) on a similarity fit: the recess re-search now runs in every fit mode
    def test_partial_wall_on_similarity_fit_is_not_missing(self):
        rep, v = self.capture("6d901d51")
        reg = rep["drawing"]["registration"]
        self.assertNotIn("H", reg["transform_px_from_mm"])  # this capture ends on a similarity fit
        h17 = by_id(rep)["H17"]
        self.assertNotIn("within 1.25 diameters", h17["note"])  # searched with the recess reach, not the default
        self.assertEqual(h17["presence"], "cannot_decide", h17["note"])
        self.assertNotEqual(v["position_check"]["result"], "MISMATCH")

    # 3 -- recessed hole found off its place (parallax): present, position not checkable, never misplaced
    def test_recessed_hole_found_with_parallax(self):
        rep, v = self.capture("70cd5710")
        h17 = by_id(rep)["H17"]
        self.assertEqual(h17["presence"], "found")
        self.assertIn("parallax", h17["note"])
        f = feature(v["position_check"], "H17")
        self.assertEqual(f["position"], "uncertain")
        self.assertIn("H17", v["position_check"]["capture_quality"]["parallax_features"])

    # 5 -- a real missing hole (erased: plain place) stays MISSING, with the evidence of absence recorded
    def test_erased_holes_stay_missing(self):
        rep0, _ = self.capture("ac8adaa8")
        reg, res = rep0["drawing"]["registration"], by_id(rep0)
        im = cv2.imread(photo("ac8adaa8"))
        for fid in ("H18", "H5"):  # the small hole next to H17, and a hole on the hole circle
            m = res[fid]["measured"]
            c = to_px(reg, m["x"], m["y"])
            r = 0.5 * m["size"] * reg["px_per_mm"]
            mask = np.zeros(im.shape[:2], np.uint8)
            cv2.circle(mask, (int(round(c[0])), int(round(c[1]))), int(r * 1.35) + 2, 255, -1)
            im = cv2.inpaint(im, mask, 7, cv2.INPAINT_TELEA)
        path = os.path.join(self.tmp, "erased_H18_H5.png")
        cv2.imwrite(path, im)
        rep, v = self.run_photo(path, CAPTURES["ac8adaa8"])
        res = by_id(rep)
        for fid in ("H18", "H5"):
            self.assertEqual(res[fid]["status"], "MISSING", res[fid]["note"])
            self.assertEqual(res[fid]["presence"], "missing")
        # both are face-level holes in the drawing (features_inside_recess: H1, H17): check_hole's rule applies
        self.assertNotIn("H18", rep["drawing"]["registration"]["features_inside_recess"])
        self.assertEqual(v["position_check"]["result"], "MISMATCH")
        self.assertEqual(v["verdict"], "REJECT")
        self.assertEqual(res["H17"]["presence"], "cannot_decide")  # the neighbour of an erased hole is unchanged

    # 6 -- a stain is a surface mark (no wall), not an extra feature
    def test_stain_is_a_surface_mark_not_an_extra(self):
        rep, v = self.capture("ac8adaa8")
        unknown = [r for r in rep["drawing"]["results"] if r.get("kind") == "unknown"]
        self.assertEqual([r["status"] for r in unknown], ["UNCERTAIN"])
        mark = unknown[0]
        self.assertTrue(mark["surface_mark"])
        self.assertFalse(mark["physical_evidence"]["confirmed"])
        self.assertAlmostEqual(mark["measured"]["x"], 169.7, delta=1.0)  # the rust stain
        pc = v["position_check"]
        self.assertEqual(pc["extras"], [])
        self.assertEqual([m["feature_id"] for m in pc["surface_marks"]], [mark["id"]])
        self.assertIn(mark["id"], [u["feature_id"] for u in pc["uncertain"]])
        self.assertNotIn("extra_hole", [d["problem"] for d in pc["defects"]])

    # 7 -- a genuine extra hole (dark, round, enclosed: drawn into the real photo on the plain face) stays EXTRA
    def test_genuine_extra_hole_is_still_reported(self):
        rep0, _ = self.capture("ac8adaa8")
        reg = rep0["drawing"]["registration"]
        c = to_px(reg, 126.0, -104.4)  # plain face between the bore and the hole circle (no drawing feature)
        r = 2.6 * reg["px_per_mm"]      # a 5.2 mm hole, like the drawing's
        im = cv2.imread(photo("ac8adaa8"))
        cv2.circle(im, (int(round(c[0])), int(round(c[1]))), int(round(r)), (22, 20, 24), -1, cv2.LINE_AA)
        path = os.path.join(self.tmp, "extra_hole.png")
        cv2.imwrite(path, im)
        rep, v = self.run_photo(path, CAPTURES["ac8adaa8"])
        extras = v["position_check"]["extras"]
        self.assertTrue(any(abs(e["at_mm"][0] - 126.0) < 2 and abs(e["at_mm"][1] + 104.4) < 2 for e in extras),
                        extras)
        self.assertEqual(v["position_check"]["result"], "MISMATCH")  # positional: a confirmed extra feature
        # QC (partvision/qc.py): an unexpected feature is NEEDS_REVIEW by rule, never PASS
        self.assertEqual(v["verdict"], "NEEDS_REVIEW")
        self.assertTrue(any("UNEXPECTED_FEATURE" in r for r in v["reasons"]), v["reasons"])

    # 8 -- partially obscured: half a face hole covered by face-coloured debris is never MISSING-with-evidence
    def test_partially_obscured_hole_is_not_confirmed_missing(self):
        rep0, _ = self.capture("ac8adaa8")
        reg, res = rep0["drawing"]["registration"], by_id(rep0)
        m = res["H5"]["measured"]
        c = to_px(reg, m["x"], m["y"])
        r = 0.5 * m["size"] * reg["px_per_mm"]
        im = cv2.imread(photo("ac8adaa8"))
        face = cv2.medianBlur(im, 31)[int(c[1] + 2.2 * r), int(c[0])].tolist()  # the face just beside it
        cv2.rectangle(im, (int(c[0] - 1.6 * r), int(c[1] - 1.6 * r)), (int(c[0] + 1.6 * r), int(c[1])), face, -1)
        path = os.path.join(self.tmp, "obscured_H5.png")
        cv2.imwrite(path, im)
        rep, v = self.run_photo(path, CAPTURES["ac8adaa8"])
        h5 = by_id(rep)["H5"]
        self.assertNotEqual(h5.get("presence"), "missing", h5["note"])
        self.assertNotEqual(feature(v["position_check"], "H5")["position"], "missing")

    # 9 -- an angle the homography handles: positions confirmed, the mapping consistent
    def test_reliable_homography_capture(self):
        rep, v = self.capture("70cd5710")
        cq = v["position_check"]["capture_quality"]
        self.assertEqual(cq["model"], "homography")
        self.assertTrue(cq["consistent"])
        self.assertGreaterEqual(v["position_check"]["totals"]["correct"], 19)
        self.assertEqual(v["position_check"]["totals"]["misplaced"], 0)

    # 10 -- perspective/depth the mapping cannot model: warned, nothing confirmed as misplaced
    def test_unreliable_perspective_depth_is_warned(self):
        rep, v = self.capture("6d901d51")
        cq = v["position_check"]["capture_quality"]
        self.assertEqual(cq["model"], "similarity")
        self.assertIn("H17", cq["features_other_height"])
        self.assertTrue(any("similarity" in w for w in cq["warnings"]), cq["warnings"])
        self.assertGreater(cq["scale_conflict_pct"], 5.0)  # the face is above the sheet: absolute size not verified
        self.assertEqual(v["position_check"]["totals"]["misplaced"], 0)
        self.assertEqual(feature(v["position_check"], "H18")["position"], "uncertain")  # 0.52 mm, within u


class SyntheticPresence(unittest.TestCase):
    """SYNTHETIC renders (ideal edges): what the rules decide, not real-world accuracy."""

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-presence-syn-")
        cls.model = dwg.load(DXF)[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # 4 -- a recess floor (lit, larger than any hole, with its own round edges) is not taken as the missing hole
    def test_recess_floor_is_not_evidence_for_a_missing_hole(self):
        m = copy.deepcopy(self.model)
        m["features"] = [f for f in m["features"] if f["id"] != "H17"]  # the hole on the recess floor not drilled
        path = synth.render_part_photo(m, os.path.join(self.tmp, "no_h17.png"), recess_gray=200)
        rep = api.inspect(path, DXF, mm_per_px=1 / synth.WORLD_PPM).data
        h17 = by_id(rep)["H17"]
        self.assertEqual(h17["status"], "MISSING", h17["note"])
        self.assertEqual(h17["presence"], "missing")
        self.assertIn("H17", rep["drawing"]["registration"]["features_inside_recess"])
        self.assertIn("evidence of absence", h17["note"])  # searched for a round edge of its size: none


class AssignmentAndPattern(unittest.TestCase):
    """Rule-level cases on report dicts (no image)."""

    def setUp(self):
        config.load()

    @staticmethod
    def report(rows, **reg):
        return {"drawing": {"results": rows, "registration": dict({"px_per_mm": 4.0}, **reg)}}

    @staticmethod
    def hole(fid, status="OK", dev=0.1, **kw):
        return dict(dict(id=fid, kind="hole", status=status, dimension_check=status, detected=True, pos_tol_mm=0.5,
                         position_dev_mm=dev, position_uncertainty_mm=0.1, tol_mm=0.1, diameter_dev_mm=0.0,
                         presence="found"), **kw)

    # 11 -- ambiguous assignment: an undecided hole is never paired with an unexplained hole as MISPLACED
    def test_undecided_hole_is_not_paired_with_an_extra(self):
        model = {"features": [dict(id="H1", kind="hole", cx=0.0, cy=0.0, d=4.0),
                              dict(id="H2", kind="hole", cx=20.0, cy=0.0, d=4.0)]}
        results = [self.hole("H1", measured=dict(x=0.0, y=0.0, size=4.0)),
                   dict(id="H2", kind="hole", status="UNCERTAIN", dimension_check="UNCERTAIN", detected=None,
                        presence="cannot_decide", measured=None)]
        extra = [dict(id="U1", shape="round", x=0.0, y=0.0, r_px=8.0, size_mm=4.0, mm=(21.0, 0.0))]
        out = asg.assign(model, results, extra, 0.3, 0.1)
        self.assertEqual(out["misplaced"], [])
        self.assertEqual(out["lost"], [])

    # 12 -- uncertain spacing/pattern on an inconsistent mapping, plus an undecided hole: NEEDS_REVIEW, no defect
    def test_uncertain_pattern_and_undecided_hole_need_review(self):
        rows = [self.hole(f"H{i}") for i in range(1, 5)]
        rows.append(dict(id="H5", kind="hole", status="UNCERTAIN", dimension_check="UNCERTAIN", detected=None,
                         presence="cannot_decide", pos_tol_mm=0.5, note="not found as a measurable hole"))
        rows.append(dict(id="SPACING", kind="pattern", status="DEVIATES", note="H1-H2 off by 0.8 mm", pos_tol_mm=0.5))
        rep = self.report(rows, position_reference={"consistent": False, "consistency_ratio": 4.2,
                                                    "max_consistency_ratio": 3.0})
        pc = P.summarise(rep, trusted=True)
        self.assertEqual(pc["result"], "NEEDS_REVIEW")
        self.assertEqual(pc["defects"], [])
        self.assertEqual(pc["totals"]["missing"], 0)
        self.assertEqual(pc["totals"]["cannot_decide"], 1)
        self.assertEqual(feature(pc, "H5")["presence"], "cannot_decide")
        self.assertIn("SPACING", [u["feature_id"] for u in pc["uncertain"]])
        self.assertTrue(any("consistency" in w for w in pc["capture_quality"]["warnings"]))


if __name__ == "__main__":
    unittest.main()
