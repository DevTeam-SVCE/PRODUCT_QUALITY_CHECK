"""Positional comparison as the primary result: independent uncertainty, leave-one-out reference, one-to-one matching.

REGRESSION (inspection 2ec3560f, photo6.jpeg vs circular_rear.dxf, a good part): 0 of 5 holes "correct". The photo-wide
position uncertainty was derived from the hole deviations themselves (1.2 x median deviation -> 0.5006 mm) and was
>= the 0.5 mm tolerance, so the guard band made "correct" impossible for every hole. Fix (drawing_check/datum.py):
each hole is compared with a reference fitted WITHOUT it (outline + the other holes, weighted by their own wall-fit
precision), and its uncertainty comes from that precision and the reference's conditioning, not from the deviations.

Real photos used (repository root): photo6.jpeg (circular_rear, 5 holes, a hand-held photo whose mapping does not fit
within the measurement precision), photo7.png (circular_top, 20 holes, angled photo, consistent). The edited copies
(erased / moved / added holes, warped, mirrored, degraded) are made from photo7 here, so defects are known by
construction. These are photo-level tests; they say nothing about real-world accuracy, which needs parts measured
independently.
"""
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

from partvision import api, config, matching, qc  # noqa: E402
from partvision import drawing as dwg  # noqa: E402
from partvision import positional as P  # noqa: E402
from partvision.drawing_check import assign  # noqa: E402

TOP = os.path.join(ROOT, "dxf_files", "circular_top.dxf")
REAR = os.path.join(ROOT, "dxf_files", "circular_rear.dxf")
PHOTO6 = os.path.join(ROOT, "photo6.jpeg")
PHOTO7 = os.path.join(ROOT, "photo7.png")


def judged(photo, dxf):
    """The backend's verdict path with a drawing-fitted scale (no capture)."""
    rep = api.inspect(photo, dxf).data
    rep = dict(rep, alignment_assessment=matching.assess_alignment(photo, rep, dwg.load(dxf)[0]))
    _, info = qc.resolve_scale({}, True, None, None)
    return rep, qc.evaluate(rep, has_drawing=True, scale=qc.finish_scale(info, rep))


def classes(pc):
    return {f["feature_id"]: f["position"] for f in pc["features"]}


def ids(pc, cls):
    return sorted(f["feature_id"] for f in pc["features"] if f["position"] == cls)


class Photo6Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config.load()
        cls.rep, cls.v = judged(PHOTO6, REAR)
        cls.pc = cls.v["position_check"]

    def test_uncertainty_is_not_derived_from_the_deviations(self):
        reg = self.rep["drawing"]["registration"]
        holes = [r for r in self.rep["drawing"]["results"] if r.get("kind") == "hole"]
        self.assertEqual(len(holes), 5)
        for r in holes:  # before: 0.5006 mm for every hole, >= the 0.5 mm tolerance
            self.assertLess(r["position_uncertainty_mm"], 0.5 * r["pos_tol_mm"], r["id"])
            self.assertEqual(r["position_reference"], "leave-one-out")
        # the deviation statistic is kept only as a diagnostic
        self.assertGreater(reg["hole_centre_rms_px"], 2.0)

    def test_correct_is_possible_and_nothing_false_is_confirmed(self):
        t = self.pc["totals"]
        self.assertGreaterEqual(t["correct"], 1)  # before: 0
        self.assertEqual(t["correct"] + t["misplaced"] + t["uncertain"] + t["missing"] + t["not_checked"], t["expected"])
        # a good part: the photo's mapping does not fit within the measurement precision (consistency ~6), so a hole
        # beyond its limit is a POSSIBLE misplacement for a check on the part, never a confirmed defect
        self.assertFalse(self.pc["reference"]["consistent"])
        self.assertEqual(t["misplaced"], 0)
        self.assertNotEqual(self.pc["result"], P.MISMATCH)
        self.assertFalse(self.pc["confirmed"])


class Photo7Edits(unittest.TestCase):
    runs = {}

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-posref-")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_photo(self, path):
        if path not in self.runs:
            self.runs[path] = judged(path, TOP)
        return self.runs[path]

    def base(self):
        rep, _ = self.run_photo(PHOTO7)
        reg = rep["drawing"]["registration"]
        T = reg["transform_px_from_mm"]
        H = np.array(T["H"]) if "H" in T else np.vstack([np.c_[np.array(T["A"]), np.array(T["t"])], [0, 0, 1]])
        return H, {r["id"]: r for r in rep["drawing"]["results"]}

    def edited(self, name, edit):
        path = os.path.join(self.tmp, name + ".png")
        if not os.path.exists(path):
            H, res = self.base()
            cv2.imwrite(path, edit(cv2.imread(PHOTO7), H, res))
        return self.run_photo(path)

    @staticmethod
    def _px(H, x, y):
        p = H @ [x, y, 1.0]
        return p[:2] / p[2]

    def _r_px(self, H, r):
        a, b = self._px(H, r["nominal"]["x"], r["nominal"]["y"]), self._px(H, r["nominal"]["x"] + 1, r["nominal"]["y"])
        return 0.5 * r["nominal"]["d"] * float(np.hypot(*(b - a)))

    def _erase(self, img, H, r):
        c = self._px(H, r["measured"]["x"], r["measured"]["y"]).round().astype(int)
        m = np.zeros(img.shape[:2], np.uint8)
        cv2.circle(m, (int(c[0]), int(c[1])), int(self._r_px(H, r) * 1.7), 255, -1)
        return cv2.inpaint(img, m, 7, cv2.INPAINT_TELEA)

    def _copy(self, src, img, H, r, dst_mm):
        s = self._px(H, r["measured"]["x"], r["measured"]["y"]).round().astype(int)
        d = self._px(H, *dst_mm).round().astype(int)
        R = int(self._r_px(H, r) * 1.5)
        patch = src[s[1] - R:s[1] + R + 1, s[0] - R:s[0] + R + 1].copy()
        m = np.zeros(patch.shape[:2], np.uint8)
        cv2.circle(m, (R, R), R, 255, -1)
        out = img.copy()
        roi = out[d[1] - R:d[1] + R + 1, d[0] - R:d[0] + R + 1]
        roi[m > 0] = patch[m > 0]
        return out

    def _move(self, img, H, r, dx, dy):
        return self._copy(img, self._erase(img, H, r), H, r, (r["nominal"]["x"] + dx, r["nominal"]["y"] + dy))

    # ---------------------------------------------------------------- the good part

    def test_good_part_every_hole_present_none_misplaced(self):
        rep, v = self.run_photo(PHOTO7)
        pc = v["position_check"]
        t = pc["totals"]
        self.assertTrue(pc["reference"]["consistent"], pc["reference"])
        self.assertEqual((t["expected"], t["missing"], t["misplaced"], t["extra"]), (21, 0, 0, 0))
        self.assertGreaterEqual(t["correct"], 19)
        holes = [r for r in rep["drawing"]["results"] if r.get("kind") == "hole"]
        self.assertTrue(all(r["position_uncertainty_mm"] < 0.25 for r in holes))
        # drawing-fitted scale: absolute size not verified -> never MATCHED, but no defect either
        self.assertEqual(pc["defects"], [])
        if pc["trusted_comparison"]:
            self.assertEqual(pc["totals"]["position_pct"], round(100.0 * t["correct"] / t["expected"], 1))
        else:
            self.assertIsNone(pc["totals"]["position_pct"])

    # ---------------------------------------------------------------- defects by construction

    def test_one_misplaced_hole_is_named_and_its_neighbours_stay_correct(self):
        _, v = self.edited("moved_H5", lambda img, H, res: self._move(img, H, res["H5"], 1.2, 0.0))
        pc = v["position_check"]
        self.assertEqual(ids(pc, "misplaced"), ["H5"])
        f = next(f for f in pc["features"] if f["feature_id"] == "H5")
        self.assertAlmostEqual(f["deviation_mm"], 1.2, delta=0.3)
        # leave-one-out: the moved hole does not drag the reference, its neighbours are not blamed
        self.assertGreaterEqual(pc["totals"]["correct"], 18)
        self.assertEqual((pc["totals"]["missing"], pc["totals"]["extra"]), (0, 0))
        self.assertEqual(pc["result"], P.MISMATCH)
        self.assertIn("H5", pc["affected_features"])

    def test_several_misplaced_holes(self):
        def edit(img, H, res):
            img = self._move(img, H, res["H3"], 1.5, 0.0)
            img = self._move(img, H, res["H12"], 0.0, -1.5)
            return self._move(img, H, res["H16"], -1.0, 1.0)
        _, v = self.edited("moved_3", edit)
        pc = v["position_check"]
        self.assertEqual(ids(pc, "misplaced"), ["H12", "H16", "H3"])
        self.assertEqual(pc["result"], P.MISMATCH)
        self.assertGreaterEqual(pc["totals"]["correct"], 16)

    def test_missing_hole(self):
        _, v = self.edited("missing_H9", lambda img, H, res: self._erase(img, H, res["H9"]))
        pc = v["position_check"]
        self.assertEqual(ids(pc, "missing"), ["H9"])
        self.assertEqual((pc["result"], pc["totals"]["misplaced"], pc["totals"]["extra"]), (P.MISMATCH, 0, 0))

    def test_extra_hole(self):
        H, res = self.base()
        o = res["H11"]["nominal"]
        cx, cy = np.mean([[r["nominal"]["x"], r["nominal"]["y"]] for r in res.values() if r.get("kind") == "hole"], 0)
        dst = (0.6 * cx + 0.4 * o["x"], 0.6 * cy + 0.4 * o["y"])  # on the plain face, between centre and H11
        _, v = self.edited("extra", lambda img, H, res: self._copy(img, img, H, res["H11"], dst))
        pc = v["position_check"]
        self.assertEqual((pc["result"], pc["totals"]["extra"], pc["totals"]["missing"]), (P.MISMATCH, 1, 0))
        self.assertEqual(pc["totals"]["misplaced"], 0)  # the extra hole is not taken for a misplaced H11

    # ---------------------------------------------------------------- geometry and quality

    def test_rotated_and_tilted_photo_keeps_the_classification(self):
        def warp(img, H, res):
            h, w = img.shape[:2]
            R = cv2.getRotationMatrix2D((w / 2, h / 2), 33.0, 1.0)
            P3 = np.vstack([R, [0, 0, 1]])
            src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
            dst = np.float32([[0.04 * w, 0.02 * h], [0.97 * w, 0], [w, h], [0, 0.95 * h]])  # mild tilt
            M = cv2.getPerspectiveTransform(src, dst) @ P3
            return cv2.warpPerspective(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        _, v = self.edited("warped", warp)
        pc = v["position_check"]
        self.assertEqual((pc["totals"]["missing"], pc["totals"]["misplaced"], pc["totals"]["extra"]), (0, 0, 0),
                         pc["features"])
        self.assertGreaterEqual(pc["totals"]["correct"], 17)

    def test_mirrored_photo_is_never_confirmed(self):
        _, v = self.edited("mirrored", lambda img, H, res: cv2.flip(img, 1))
        pc = v["position_check"]
        self.assertNotEqual(pc["result"], P.MATCHED)
        if pc["result"] == P.MISMATCH:  # only on a trusted comparison
            self.assertTrue(pc["trusted_comparison"])
        else:
            self.assertEqual(pc["result"], P.NEEDS_REVIEW)

    def test_degraded_photo_raises_uncertainty_and_confirms_no_false_defect(self):
        def degrade(img, H, res):
            h, w = img.shape[:2]
            small = cv2.resize(cv2.GaussianBlur(img, (0, 0), 2.0), (w // 3, h // 3), interpolation=cv2.INTER_AREA)
            noise = np.random.default_rng(7).normal(0, 6, small.shape)
            return np.clip(small + noise, 0, 255).astype(np.uint8)
        rep, v = self.edited("degraded", degrade)
        pc = v["position_check"]
        self.assertEqual(pc["totals"]["misplaced"], 0, pc["features"])
        self.assertNotEqual(pc["result"], P.MATCHED)
        holes = [r for r in rep["drawing"]["results"] if r.get("kind") == "hole" and "position_uncertainty_mm" in r]
        base, _ = self.run_photo(PHOTO7)
        u0 = np.median([r["position_uncertainty_mm"] for r in base["drawing"]["results"]
                        if r.get("kind") == "hole" and "position_uncertainty_mm" in r])
        if holes:  # at a third of the resolution each pixel is 3x larger: the uncertainty in mm grows
            self.assertGreater(np.median([r["position_uncertainty_mm"] for r in holes]), 1.5 * u0)


class OneToOneAssignment(unittest.TestCase):
    """drawing_check/assign.py on hand-made result rows (drawing mm)."""

    MODEL = {"features": [dict(id=f"H{i}", kind="hole", cx=20.0 * i, cy=0.0, d=6.0) for i in range(1, 5)]}

    @staticmethod
    def hole(i, status="OK", at=None):
        r = dict(id=f"H{i}", kind="hole", status=status, nominal=dict(x=20.0 * i, y=0.0, d=6.0))
        r["measured"] = None if status == "MISSING" else dict(x=at[0], y=at[1], size=6.0)
        return r

    @staticmethod
    def unknown(uid, x, y, size=6.0):
        return dict(id=uid, shape="round", mm=(x, y), size_mm=size)

    def setUp(self):
        config.load()

    def test_a_hole_beyond_the_search_reach_is_associated_as_misplaced(self):
        res = [self.hole(1, at=(20, 0)), self.hole(2, "MISSING"), self.hole(3, at=(60, 0)), self.hole(4, at=(80, 0))]
        out = assign.assign(self.MODEL, res, [self.unknown("U1", 40.0, 7.0)], 0.5, 0.15)
        self.assertEqual([(h, u["id"]) for h, u, _ in out["misplaced"]], [("H2", "U1")])
        self.assertAlmostEqual(out["misplaced"][0][2], 7.0, places=6)

    def test_a_detection_of_another_size_is_not_associated(self):
        res = [self.hole(1, at=(20, 0)), self.hole(2, "MISSING"), self.hole(3, at=(60, 0)), self.hole(4, at=(80, 0))]
        out = assign.assign(self.MODEL, res, [self.unknown("U1", 40.0, 7.0, size=12.0)], 0.5, 0.15)
        self.assertEqual(out["misplaced"], [])

    def test_a_detection_beyond_half_the_neighbour_spacing_is_not_associated(self):
        res = [self.hole(1, at=(20, 0)), self.hole(2, "MISSING"), self.hole(3, at=(60, 0)), self.hole(4, at=(80, 0))]
        out = assign.assign(self.MODEL, res, [self.unknown("U1", 40.0, 11.0)], 0.5, 0.15)
        self.assertEqual(out["misplaced"], [])

    def test_an_ambiguous_pairing_is_not_guessed(self):
        # H2 missing, two holes of its size about as far from its place on either side: either could be it
        res = [self.hole(1, at=(20, 0)), self.hole(2, "MISSING"), self.hole(3, at=(60, 0)), self.hole(4, at=(80, 0))]
        out = assign.assign(self.MODEL, res, [self.unknown("U1", 40.0, 6.0), self.unknown("U2", 40.0, -6.5)],
                            0.5, 0.15)
        self.assertEqual(out["misplaced"], [])
        self.assertEqual([h for h, _ in out["ambiguous"]], ["H2"])

    def test_one_detection_cannot_be_two_features(self):
        # H2 and H3 were both measured on the same physical hole near H2
        res = [self.hole(1, at=(20, 0)), self.hole(2, at=(40.3, 0)), self.hole(3, at=(40.5, 0.1)),
               self.hole(4, at=(80, 0))]
        out = assign.assign(self.MODEL, res, [], 0.5, 0.15)
        self.assertEqual(out["lost"], [("H3", "H2")])

    def test_hungarian_is_optimal(self):
        rng = np.random.default_rng(3)
        from itertools import permutations
        for _ in range(20):
            C = rng.random((4, 5))
            col = assign.hungarian(C)
            best = min(sum(C[i, p[i]] for i in range(4)) for p in permutations(range(5), 4))
            self.assertAlmostEqual(sum(C[i, col[i]] for i in range(4)), best)
            self.assertEqual(len(set(col)), 4)


class PositionSemantics(unittest.TestCase):
    def test_percentage_counts_each_expected_feature_once_and_is_withheld_when_untrusted(self):
        rows = [dict(id=f"H{i}", kind="hole", status="OK", detected=True, pos_tol_mm=0.5, position_dev_mm=0.1,
                     position_uncertainty_mm=0.1) for i in range(1, 9)]
        rows[0].update(position_dev_mm=1.2)                   # misplaced
        rows[1].update(status="MISSING", position_dev_mm=None)
        rows[2].update(position_dev_mm=0.48)                  # within its uncertainty of the limit
        rep = {"drawing": {"registration": {}, "results": rows}}
        s = P.summarise(rep, trusted=True)
        t = s["totals"]
        self.assertEqual((t["expected"], t["correct"], t["misplaced"], t["missing"], t["uncertain"]), (8, 5, 1, 1, 1))
        self.assertEqual(t["position_pct"], 62.5)
        self.assertEqual(s["result"], P.MISMATCH)
        self.assertEqual(s["affected_features"], ["H1", "H2", "H3"])
        self.assertEqual(len(s["features"]), 8)
        u = P.summarise(rep, trusted=False)
        self.assertEqual((u["result"], u["totals"]["position_pct"], u["confirmed"]), (P.NEEDS_REVIEW, None, False))

    def test_inconsistent_mapping_makes_a_misplacement_possible_not_confirmed(self):
        rows = [dict(id="H1", kind="hole", status="DEVIATES", detected=True, pos_tol_mm=0.5, position_dev_mm=0.9,
                     position_uncertainty_mm=0.1),
                dict(id="H2", kind="hole", status="OK", detected=True, pos_tol_mm=0.5, position_dev_mm=0.1,
                     position_uncertainty_mm=0.1)]
        reg = {"position_reference": {"consistent": False, "consistency_ratio": 6.0, "max_consistency_ratio": 3.0}}
        s = P.summarise({"drawing": {"registration": reg, "results": rows}}, trusted=True)
        self.assertEqual((s["result"], s["totals"]["misplaced"], s["totals"]["uncertain"]), (P.NEEDS_REVIEW, 0, 1))

    def test_legacy_words_map(self):
        self.assertEqual(P.LEGACY_RESULT, {"PERFECT": P.MATCHED, "INCONCLUSIVE": P.NEEDS_REVIEW})


if __name__ == "__main__":
    unittest.main()
