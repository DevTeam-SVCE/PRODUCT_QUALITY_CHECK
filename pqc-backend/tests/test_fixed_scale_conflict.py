"""REGRESSION: a capture's fixed scale that does not fit the drawing must not force a wrong alignment.

Real case (tablet capture, 2026-12-23, tablet_capture_2026-12-23.png = the stored rectified A4 capture of the
Circular part, circular_top.dxf): the capture scale 0.2281 mm/px is valid on the A4 sheet, but the flange face lies
above the sheet and looks 7.2 % larger. At that fixed scale no alignment fits; the engine reported the best wrong
one -- MIRRORED, 43.7 deg, 21 % of holes on target, 9 of 22 features, 11 MISSING, 6 UNKNOWN, two alignments almost
tied. Fitted at the drawing's own scale every hole is where the drawing puts it.

Fix (partvision/steps/drawing_check.py _check_fixed_scale): the drawing is also aligned at its own scale and that
alignment is used when the scales differ by more than hole_pairs.fixed_scale_tol and it fits clearly better. The
outline is still judged at the capture scale (DEVIATES: the part is off size or its face is above the sheet -- one
photo cannot tell which), QC says NEEDS_REVIEW and the positional result is never MATCHED. Defects are still found: deliberately defective copies of the real
photo (a hole erased, a hole moved 2 mm, an extra hole) and synthetic renders.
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

DXF = os.path.join(ROOT, "dxf_files", "circular_top.dxf")
PHOTO = os.path.join(ROOT, "tablet_capture_2026-12-23.png")
CAPTURE_MM_PER_PX = 0.22807057859356905  # the capture session's scale for this image (sheet plane)


def verdict(photo, rep, model, mm_per_px):
    """The backend's verdict path: alignment acceptance, capture scale, QC verdict with the positional summary."""
    rep = dict(rep, alignment_assessment=matching.assess_alignment(photo, rep, model))
    cap = {"mm_per_px": mm_per_px, "lens_calibrated": True, "manual": False, "failing_checks_at_capture": []}
    _, info = qc.resolve_scale({}, True, cap, None)
    return rep, qc.evaluate(rep, has_drawing=True, scale=qc.finish_scale(info, rep))


class RealTabletCapture(unittest.TestCase):
    runs = {}

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-scale-conflict-")
        cls.model = dwg.load(DXF)[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_photo(self, path):
        if path not in self.runs:
            rep = api.inspect(path, DXF, mm_per_px=CAPTURE_MM_PER_PX).data
            self.runs[path] = verdict(path, rep, self.model, CAPTURE_MM_PER_PX)
        return self.runs[path]

    def test_real_capture_is_aligned_as_drawn_and_every_feature_found(self):
        rep, v = self.run_photo(PHOTO)
        d = rep["drawing"]
        reg = d["registration"]
        chk = reg["fixed_scale_check"]
        self.assertEqual(chk["used"], "fitted")
        self.assertTrue(chk["fixed_mirror"])             # what the fixed scale produced before the fix
        self.assertGreater(chk["fitted_vs_fixed_pct"], 5.0)
        self.assertFalse(reg["mirror"])
        self.assertFalse(reg["alignment_ambiguous"])
        self.assertGreaterEqual(reg["hole_agreement"], 0.85)
        self.assertGreaterEqual(reg["coarse_iou"], 0.95)
        self.assertTrue(rep["alignment_assessment"]["reliable"], rep["alignment_assessment"])
        counts = d["status_counts"]
        self.assertEqual((counts.get("MISSING", 0), counts.get("UNKNOWN", 0), counts.get("DEVIATES", 0)), (0, 0, 0),
                         counts)
        holes = [r for r in d["results"] if r.get("kind") == "hole"]
        self.assertEqual(len(holes), 20)
        self.assertTrue(all(r["detected"] for r in holes))
        self.assertTrue(any(w.startswith("Scale conflict") for w in rep["warnings"]))
        self.assertFalse(any(w.startswith("Two different alignments") for w in rep["warnings"]))
        # the size is still judged at the capture scale: the face looks 7.2 % larger (part off size, or above the
        # sheet) -> the outline is found but DEVIATES, ~3.8 mm at the rim of the 53 mm radius
        outline = next(r for r in d["results"] if r["id"] == "outline")
        self.assertEqual((outline["status"], outline["dimension_check"]), ("DETECTED", "DEVIATES"))
        self.assertAlmostEqual(outline["at_capture_scale"]["median_edge_deviation_mm"], 3.8, delta=0.4)

    def test_drawing_free_finder_sees_every_hole(self):
        # Before the fix the finder (no drawing; also used for UNKNOWN features and identification) found 14 of
        # the 20 holes: H6, H7, H8, H10, H14, H17 are through-holes seen obliquely whose lit wall makes them grey,
        # not black, and the surface source asked for a near-black interior. Such a region now counts when it
        # measures as a clean circular wall; a grey stain or shadow does not.
        from partvision import photofeatures
        rep, _ = self.run_photo(PHOTO)
        T = rep["drawing"]["registration"]["transform_px_from_mm"]["H"]
        holes = [r for r in rep["drawing"]["results"] if r.get("kind") == "hole"]
        items = photofeatures.photo_features(PHOTO)["items"]
        found = set()
        for r in holes:
            x, y = self._px(np.array(T), r["measured"]["x"], r["measured"]["y"])
            if any(np.hypot(h["x"] - x, h["y"] - y) < 0.5 * r["measured"]["size"] * rep["drawing"]["registration"]
                   ["px_per_mm"] for h in items):
                found.add(r["id"])
        self.assertEqual(sorted(set(r["id"] for r in holes) - found), [])
        self.assertEqual(len(items), 20)  # nothing extra

    def test_real_capture_verdict_is_honest(self):
        _, v = self.run_photo(PHOTO)
        pc = v["position_check"]
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertTrue(any("absolute size not verified" in r for r in v["reasons"]), v["reasons"])
        self.assertEqual(pc["result"], P.NEEDS_REVIEW)    # never MATCHED while the absolute size is unverified
        self.assertEqual(pc["defects"], [])
        self.assertEqual((pc["totals"]["expected"], pc["totals"]["detected"], pc["totals"]["missing"],
                          pc["totals"]["extra"]), (21, 21, 0, 0))
        self.assertGreaterEqual(pc["totals"]["correct"], 17)
        # H17 (recess floor, weak wall fit, ~2 mm off in this photo) is left for a check on the part
        self.assertIn("H17", [u["feature_id"] for u in pc["uncertain"]])

    def edited(self, name, edit):
        path = os.path.join(self.tmp, name + ".png")
        if not os.path.exists(path):
            rep, _ = self.run_photo(PHOTO)
            reg = rep["drawing"]["registration"]
            T = reg["transform_px_from_mm"]
            H = np.array(T["H"]) if "H" in T else np.vstack([np.c_[np.array(T["A"]), np.array(T["t"])], [0, 0, 1]])
            res = {r["id"]: r for r in rep["drawing"]["results"]}
            cv2.imwrite(path, edit(cv2.imread(PHOTO), H, reg["px_per_mm"], res))
        return self.run_photo(path)

    @staticmethod
    def _px(H, x, y):
        p = H @ [x, y, 1.0]
        return p[:2] / p[2]

    def _erase(self, img, H, ppm, r):
        c = self._px(H, r["measured"]["x"], r["measured"]["y"]).round().astype(int)
        m = np.zeros(img.shape[:2], np.uint8)
        cv2.circle(m, tuple(int(v) for v in c), int(r["measured"]["size"] / 2 * ppm * 1.6), 255, -1)
        return cv2.inpaint(img, m, 7, cv2.INPAINT_TELEA)

    def _copy_hole(self, src_img, img, H, ppm, r, dst_mm):
        s = self._px(H, r["measured"]["x"], r["measured"]["y"]).round().astype(int)
        d = self._px(H, *dst_mm).round().astype(int)
        R = int(r["measured"]["size"] / 2 * ppm * 1.5)
        patch = src_img[s[1] - R:s[1] + R + 1, s[0] - R:s[0] + R + 1].copy()
        m = np.zeros(patch.shape[:2], np.uint8)
        cv2.circle(m, (R, R), R, 255, -1)
        out = img.copy()
        roi = out[d[1] - R:d[1] + R + 1, d[0] - R:d[0] + R + 1]
        roi[m > 0] = patch[m > 0]
        return out

    def test_real_capture_with_an_erased_hole(self):
        _, v = self.edited("missing_H9", lambda img, H, ppm, res: self._erase(img, H, ppm, res["H9"]))
        pc = v["position_check"]
        self.assertEqual(pc["result"], P.MISMATCH)
        self.assertEqual([d["feature_id"] for d in pc["defects"] if d["problem"] == "missing"], ["H9"])

    def test_real_capture_with_a_moved_hole(self):
        def edit(img, H, ppm, res):
            r = res["H10"]
            return self._copy_hole(img, self._erase(img, H, ppm, r), H, ppm, r,
                                   (r["nominal"]["x"] + 2.0, r["nominal"]["y"]))
        _, v = self.edited("moved_H10", edit)
        pc = v["position_check"]
        self.assertEqual(pc["result"], P.MISMATCH)
        self.assertIn("H10", [d["feature_id"] for d in pc["defects"] if d["problem"] == "misplaced"])

    def test_real_capture_with_an_extra_hole(self):
        _, v = self.edited("extra", lambda img, H, ppm, res: self._copy_hole(img, img, H, ppm, res["H11"],
                                                                              (148.5 + 21.0, -105.0)))
        pc = v["position_check"]
        self.assertEqual((pc["result"], pc["totals"]["extra"]), (P.MISMATCH, 1))


class SyntheticScaleConflict(unittest.TestCase):
    """Synthetic renders at exactly 0.25 mm/px given as the fixed (capture) scale."""
    MM_PER_PX = 1.0 / synth.WORLD_PPM

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-scale-synth-")
        cls.model = dwg.load(DXF)[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_case(self, name, model, k):
        path = os.path.join(self.tmp, name + ".png")
        synth.render_part_photo(model, path, k=k)
        rep = api.inspect(path, DXF, mm_per_px=self.MM_PER_PX).data
        return verdict(path, rep, self.model, self.MM_PER_PX)

    def test_part_at_the_capture_scale_keeps_the_fixed_scale(self):
        rep, v = self.run_case("flat", self.model, 1.0)
        reg = rep["drawing"]["registration"]
        self.assertEqual(reg["fixed_scale_check"]["used"], "fixed")
        self.assertAlmostEqual(reg["px_per_mm"], 1.0 / self.MM_PER_PX, places=6)
        self.assertEqual(v["position_check"]["result"], P.MATCHED, v["position_check"]["reasons"])

    def test_uniformly_oversized_part_is_never_perfect(self):
        rep, v = self.run_case("oversized", self.model, 1.072)
        reg = rep["drawing"]["registration"]
        self.assertEqual(reg["fixed_scale_check"]["used"], "fitted")
        self.assertFalse(reg["mirror"])
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertEqual(v["position_check"]["result"], P.NEEDS_REVIEW)
        self.assertTrue(any("not confirmed MATCHED" in r for r in v["position_check"]["reasons"]))
        # positions match the drawing at its fitted scale, but the 7.2 % oversize is still reported
        outline = next(r for r in rep["drawing"]["results"] if r["id"] == "outline")
        self.assertEqual(outline["dimension_check"], "DEVIATES")
        self.assertAlmostEqual(outline["at_capture_scale"]["median_edge_deviation_mm"], 0.072 * 53, delta=0.3)

    def test_oversized_part_with_a_missing_hole_is_still_a_mismatch(self):
        m = copy.deepcopy(self.model)
        m["features"] = [f for f in m["features"] if f["id"] != "H7"]
        rep, v = self.run_case("oversized_missing", m, 1.072)
        pc = v["position_check"]
        self.assertEqual(rep["drawing"]["registration"]["fixed_scale_check"]["used"], "fitted")
        self.assertEqual((pc["result"], [d["feature_id"] for d in pc["defects"]]), (P.MISMATCH, ["H7"]))


if __name__ == "__main__":
    unittest.main()
