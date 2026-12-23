"""Feature presence and positional verification (partvision/positional.py).

Unit tests on hand-made engine results (the rules), then SYNTHETIC seeded-defect renders of both product models
(tests/synth.py: ideal edges, 0.25 mm/px). The renders show the summary follows the engine's evidence; they are NOT
evidence of real-world accuracy.
"""
import copy
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import synth  # noqa: E402
from partvision import api, config, qc  # noqa: E402
from partvision import drawing as dwg  # noqa: E402
from partvision import positional as P  # noqa: E402
from test_defects_synthetic import seeded  # noqa: E402

REG = {"uncertainty_hole_position_mm": 0.1, "uncertainty_edge_mm": 0.15, "px_per_mm": 4.0, "mirror": False}


def hole(fid, dev, status="OK", **kw):
    return dict(id=fid, kind="hole", status=status, dimension_check=status, detected=True, position_dev_mm=dev,
                pos_tol_mm=0.5, tol_mm=0.5, **kw)


def report(results, reg=REG):
    return {"drawing": {"registration": reg, "results": results}}


class PositionRules(unittest.TestCase):
    def test_all_found_and_in_place_is_perfect_with_percentages(self):
        s = P.summarise(report([hole(f"H{i}", 0.05) for i in range(19)] +
                               [dict(id="SPACING", kind="pattern", status="OK")]), trusted=True)
        self.assertEqual(s["result"], P.PERFECT)
        h = s["by_kind"]["hole"]
        self.assertEqual((h["expected"], h["detected"], h["correct"], h["misplaced"], h["missing"]), (19, 19, 19, 0, 0))
        self.assertEqual((h["detection_pct"], h["position_pct"]), (100.0, 100.0))

    def test_one_moved_hole_is_a_mismatch_94_7_percent(self):
        s = P.summarise(report([hole(f"H{i}", 0.05) for i in range(18)] + [hole("H18", 2.0, status="DEVIATES")]),
                        trusted=True)
        self.assertEqual(s["result"], P.MISMATCH)
        t = s["totals"]
        self.assertEqual((t["detected"], t["correct"], t["misplaced"], t["missing"], t["extra"]), (19, 18, 1, 0, 0))
        self.assertEqual((t["detection_pct"], t["position_pct"]), (100.0, 94.7))
        self.assertEqual(s["summary"], "One hole is incorrectly positioned (H18).")
        self.assertEqual(s["defects"][0]["deviation_mm"], 2.0)

    def test_missing_and_extra_features(self):
        s = P.summarise(report([hole("H1", 0.0), dict(id="H2", kind="hole", status="MISSING", pos_tol_mm=0.5),
                                dict(id="U1", kind="unknown", status="UNKNOWN", shape="round",
                                     measured={"x": 1.0, "y": 2.0, "size": 4.0})]), trusted=True)
        self.assertEqual(s["result"], P.MISMATCH)
        self.assertEqual((s["totals"]["missing"], s["totals"]["extra"], s["totals"]["detection_pct"]), (1, 1, 50.0))
        self.assertEqual(s["extras"][0]["kind"], "hole")
        self.assertIn("One hole is missing (H2)", s["summary"])
        self.assertIn("One extra feature not in the drawing (U1)", s["summary"])

    def test_position_is_judged_separately_from_size(self):
        # the engine's status says DEVIATES (size), but the hole is in place and within the detection size
        s = P.summarise(report([hole("H1", 0.05, status="DETECTED", diameter_dev_mm=0.9)]), trusted=True)
        self.assertEqual(s["result"], P.PERFECT)
        # far outside the detection size tolerance: a gross size difference is a mismatch
        r = hole("H1", 0.05, status="DEVIATES", diameter_dev_mm=-9.0)
        r["detected"] = False
        s = P.summarise(report([r]), trusted=True)
        self.assertEqual((s["result"], s["totals"]["wrong_size"], s["totals"]["correct"]), (P.MISMATCH, 1, 1))

    def test_a_position_within_the_photo_uncertainty_is_inconclusive_never_perfect(self):
        s = P.summarise(report([hole("H1", 0.05), hole("H2", 0.45)]), trusted=True)
        self.assertEqual(s["result"], P.INCONCLUSIVE)
        self.assertEqual((s["totals"]["correct"], s["totals"]["uncertain"], s["totals"]["position_pct"]), (1, 1, 50.0))
        self.assertIn("H2", s["uncertain"][0]["feature_id"])

    def test_untrusted_comparison_never_gives_perfect_or_mismatch(self):
        clean = report([hole("H1", 0.0)])
        bad = report([hole("H1", 0.0), dict(id="H2", kind="hole", status="MISSING", pos_tol_mm=0.5)])
        for rep in (clean, bad):
            s = P.summarise(rep, trusted=False, doubts=["the photo matches the MIRROR image of the drawing"])
            self.assertEqual(s["result"], P.INCONCLUSIVE)
            self.assertTrue(any("MIRROR" in r for r in s["reasons"]))
        self.assertIn("possible mismatch", P.summarise(bad, trusted=False)["reasons"][0])

    def test_features_out_of_view_give_no_percentages(self):
        s = P.summarise(report([hole("H1", 0.0), dict(id="H2", kind="hole", status="NOT MEASURED", pos_tol_mm=0.5)]),
                        trusted=True)
        self.assertEqual(s["result"], P.INCONCLUSIVE)
        self.assertIsNone(s["totals"]["detection_pct"])
        self.assertIsNone(s["totals"]["position_pct"])
        self.assertEqual(s["totals"]["not_checked"], 1)

    def test_parallax_and_independent_pattern_checks(self):
        s = P.summarise(report([hole("H1", 0.0), hole("H2", 1.4, status="DETECTED",
                                                      note="... (parallax); position not checkable from this photo"),
                                dict(id="PATTERN", kind="pattern", status="OK")]), trusted=True)
        self.assertEqual((s["result"], s["totals"]["uncertain"]), (P.INCONCLUSIVE, 1))
        s = P.summarise(report([hole("H1", 0.0), dict(id="PATTERN", kind="pattern", status="DEVIATES",
                                                      note="shift 0.9 mm")]), trusted=True)
        self.assertEqual(s["result"], P.MISMATCH)  # every hole in place against the fit, but off against the outline
        self.assertIn("off against the outline (PATTERN)", s["summary"])
        s = P.summarise(report([hole("H1", 0.0), dict(id="SPACING", kind="pattern", status="CAN'T VERIFY")]),
                        trusted=True)
        self.assertEqual(s["result"], P.INCONCLUSIVE)

    def test_openings_contours_and_skipped_rows(self):
        rows = [dict(id="W1", kind="opening", status="OK", detected=True, position_dev_mm=0.1, pos_tol_mm=0.5,
                     fit_std_px=0.4),
                dict(id="W2", kind="contour", status="DETECTED", detected=True, median_offset_mm=1.6, pos_tol_mm=0.5,
                     uncertainty_mm=0.2),
                dict(id="RING1", kind="ring", status="NOT MEASURED"),
                dict(id="C1", kind="hole", status="NOT MEASURED", of_hole="H1"),
                dict(id="outline", status="OK")]
        s = P.summarise(report(rows), trusted=True)
        self.assertEqual(set(s["by_kind"]), {"opening", "contour"})
        self.assertEqual(s["by_kind"]["contour"]["misplaced"], 1)
        self.assertEqual(s["summary"], "One cut-out is incorrectly positioned (W2).")

    def test_qc_evaluate_carries_the_summary_without_changing_the_verdict(self):
        rep = dict(report([hole("H1", 0.0)]), alignment_assessment={"evaluated": True, "reliable": True})
        v = qc.evaluate(rep, has_drawing=True, scale={"source": "drawing_fit"})
        self.assertEqual(v["position_check"]["result"], P.PERFECT)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)  # release still needs approved tolerances + a validated scale
        self.assertIn("position_check", qc.PUBLIC_VERDICT_KEYS)
        self.assertIsNone(qc.evaluate({}, has_drawing=False, scale={}).get("position_check"))


MM_PER_PX = 1.0 / synth.WORLD_PPM


class SyntheticPositions(unittest.TestCase):
    """Seeded defects on both product models, judged with the render's exact scale (a validated capture)."""
    runs = {}

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-pos-")
        cls.circ = os.path.join(ROOT, "dxf_files", "circular_top.dxf")
        cls.box = os.path.join(ROOT, "dxf_files", "box_front.dxf")
        cls.cm, cls.bm = dwg.load(cls.circ)[0], dwg.load(cls.box)[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def check(self, dxf, model, name, capture=True):
        key = (name, capture)
        if key not in self.runs:
            path = os.path.join(self.tmp, f"{name}.png")
            synth.render_part_photo(model, path)
            rep = api.inspect(path, dxf, **({"mm_per_px": MM_PER_PX} if capture else {})).data
            cap = {"mm_per_px": MM_PER_PX, "lens_calibrated": True, "manual": False,
                   "failing_checks_at_capture": []} if capture else None
            _, info = qc.resolve_scale({}, True, cap, None)
            rep = dict(rep, alignment_assessment={"evaluated": True, "reliable": True, "failed_criteria": []})
            self.runs[key] = qc.evaluate(rep, has_drawing=True, scale=qc.finish_scale(info, rep))["position_check"]
        return self.runs[key]

    def problems(self, s, problem):
        return sorted(d["feature_id"] for d in s["defects"] if d["problem"] == problem)

    def test_circular_clean_part_is_perfect(self):
        for capture in (True, False):
            s = self.check(self.circ, self.cm, "circ_clean", capture)
            self.assertEqual(s["result"], P.PERFECT, s["reasons"])
            self.assertEqual(s["by_kind"]["hole"]["expected"], 20)
            self.assertEqual(s["totals"]["position_pct"], 100.0)

    def test_circular_moved_hole(self):
        s = self.check(self.circ, seeded(self.cm, "moved"), "circ_moved")
        self.assertEqual(s["result"], P.MISMATCH)
        self.assertEqual(self.problems(s, "misplaced"), ["H5"])
        self.assertEqual((s["totals"]["missing"], s["totals"]["extra"]), (0, 0))

    def test_circular_missing_hole(self):
        s = self.check(self.circ, seeded(self.cm, "missing"), "circ_missing")
        self.assertEqual((s["result"], self.problems(s, "missing")), (P.MISMATCH, ["H7"]))
        self.assertEqual(s["totals"]["misplaced"], 0)

    def test_circular_extra_hole(self):
        s = self.check(self.circ, seeded(self.cm, "extra"), "circ_extra")
        self.assertEqual((s["result"], s["totals"]["extra"], s["totals"]["correct"]), (P.MISMATCH, 1, 21))

    def test_circular_mirrored_part_is_not_perfect(self):
        s = self.check(self.circ, seeded(self.cm, "mirrored"), "circ_mirrored")
        self.assertEqual(s["result"], P.INCONCLUSIVE)
        self.assertFalse(s["trusted_comparison"])

    def test_square_clean_moved_and_missing(self):
        self.assertEqual(self.check(self.box, self.bm, "box_clean")["result"], P.PERFECT)
        moved = copy.deepcopy(self.bm)
        next(f for f in moved["features"] if f["id"] == "H1")["cx"] += 2.0
        s = self.check(self.box, moved, "box_moved")
        self.assertEqual((s["result"], self.problems(s, "misplaced")), (P.MISMATCH, ["H1"]))
        missing = copy.deepcopy(self.bm)
        missing["features"] = [f for f in missing["features"] if f["id"] != "H2"]
        s = self.check(self.box, missing, "box_missing")
        self.assertEqual((s["result"], self.problems(s, "missing")), (P.MISMATCH, ["H2"]))


if __name__ == "__main__":
    unittest.main()
