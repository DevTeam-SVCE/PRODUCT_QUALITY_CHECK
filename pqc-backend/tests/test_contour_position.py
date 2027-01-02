"""Position of an inner contour (rule position-check-2026-12-28.3) and coordinate consistency of the positional
pipeline.

ROOT CAUSE (backend audit 2027-01-02): a contour's position was judged as the MEDIAN of its edge offsets against
the PER-POINT edge uncertainty (judge.unc_edge, ~0.45 mm on tablet captures). Two errors:
  1. statistic/uncertainty mismatch: the uncertainty of one edge point was used for a statistic of hundreds of
     points, so W1 of "9.04.00 AM.jpeg" at 0.018 mm was "within the photo's uncertainty (+-0.48 mm) of the 0.50 mm
     limit" and live tablet captures stayed NEEDS_REVIEW for a contour that is in place;
  2. the median of normal offsets is not a position: a contour moved sideways gives +d on one side and -d on the
     other (median ~0), so a misplaced contour could pass.
Fixed by fitting the contour's translation (off_i = n_i . t + s) with the uncertainty of that translation
(drawing_check/features.contour_position); positional._position uses it. Reports without it keep the old rule.

Expected results come from geometry (a known shift, a known resize / rotation of the same photo), never from the
values the engine produced.
"""
import io
import math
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
from partvision import api, config, dataset, positional  # noqa: E402
from partvision import drawing as dwg  # noqa: E402
from partvision.drawing_check.features import contour_position  # noqa: E402

DXF = os.path.join(ROOT, "dxf_files", "circular_top.dxf")
TABLET_AC8 = os.path.join(HERE, "data", "tablet_2026-12-28_ac8adaa8.png")
MPP_AC8 = 0.22275894808966362
PHOTO7 = os.path.join(ROOT, "photo7.png")


def by_id(rep):
    return {r["id"]: r for r in rep["drawing"]["results"]}


def circle(n=400, R=180.0, c=(500.0, 500.0)):
    th = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[c[0] + R * np.cos(th), c[1] + R * np.sin(th)], np.c_[np.cos(th), np.sin(th)]


class ContourTranslation(unittest.TestCase):
    """The estimator on exact geometry (no image)."""

    def test_recovers_a_known_translation_and_separates_size(self):
        poly, nrm = circle()
        rng = np.random.default_rng(7)
        for t in ((0.0, 0.0), (3.0, 0.0), (2.0, -2.0), (-1.0, 2.5)):
            off = nrm @ np.array(t) + 1.5 + rng.normal(0, 0.5, len(poly))   # shift t, drawn 1.5 px larger, noise
            r = contour_position(poly, off, np.ones(len(poly), bool), 0.2, 0.2, 0.07, 40.0, 2.0)
            self.assertAlmostEqual(r["dx_px"], t[0], delta=0.15)
            self.assertAlmostEqual(r["dy_px"], t[1], delta=0.15)
            self.assertAlmostEqual(r["offset_mm"], 1.5 * 0.2, delta=0.03)   # size, not position
            self.assertAlmostEqual(r["dev_mm"], 0.2 * math.hypot(*t), delta=0.04)

    def test_a_sideways_shift_is_a_position_error_the_median_cannot_see(self):
        poly, nrm = circle()
        off = nrm @ np.array([4.0, 0.0])                     # 4 px = 0.8 mm sideways, same size
        self.assertAlmostEqual(float(np.median(off)), 0.0, delta=0.1)   # the old statistic: "in place"
        r = contour_position(poly, off, np.ones(len(poly), bool), 0.2, 0.1, 0.07, 40.0, 2.0)
        self.assertAlmostEqual(r["dev_mm"], 0.8, delta=0.01)

    def test_uncertainty_is_independent_of_the_deviation(self):
        poly, nrm = circle()
        a = contour_position(poly, nrm @ np.array([0.0, 0.0]), np.ones(len(poly), bool), 0.2, 0.3, 0.07, 40.0, 2.0)
        b = contour_position(poly, nrm @ np.array([5.0, 0.0]), np.ones(len(poly), bool), 0.2, 0.3, 0.07, 40.0, 2.0)
        self.assertAlmostEqual(a["u_mm"], b["u_mm"], places=9)
        # a closed round contour counts as 40 points: sigma_t = sigma_pt x sqrt(2 / 40); u = hypot(k sigma_t, u_ref)
        self.assertAlmostEqual(a["u_mm"], math.hypot(2.0 * 0.3 * math.sqrt(2 / 40.0), 0.07), places=6)

    def test_a_one_sided_contour_cannot_fix_its_position(self):
        poly, nrm = circle()
        sel = np.zeros(len(poly), bool)
        sel[:40] = True                                       # a 36 degree arc only
        r = contour_position(poly, nrm @ np.array([3.0, 0.0]), sel, 0.2, 0.2, 0.07, 40.0, 2.0)
        self.assertTrue(r is None or r["u_mm"] > 1.0)
        self.assertIsNone(contour_position(poly, np.zeros(len(poly)), np.zeros(len(poly), bool), 0.2, 0.2, 0.07,
                                           40.0, 2.0))


class ContourRule(unittest.TestCase):
    """positional._position on contour results (no image): the guard band at, below and above its edges."""

    reg = {"position_reference": {"consistent": True}}

    def contour(self, dev, u, **kw):
        return dict(id="W1", kind="contour", status="DETECTED", pos_tol_mm=0.5, position_dev_mm=dev,
                    position_uncertainty_mm=u, median_offset_mm=0.0, uncertainty_mm=0.45, **kw)

    def test_tolerance_boundary(self):
        u = 0.1
        for dev, want in ((0.39, "correct"), (0.40, "correct"), (0.41, "uncertain"), (0.50, "uncertain"),
                          (0.60, "uncertain"), (0.61, "misplaced"), (1.20, "misplaced")):
            self.assertEqual(positional._position(self.contour(dev, u), self.reg)[0], want, dev)

    def test_legacy_reports_keep_their_rule(self):
        old = dict(id="W1", kind="contour", status="DETECTED", pos_tol_mm=0.5, median_offset_mm=0.018,
                   uncertainty_mm=0.4832)                  # stored before rule .3: no translation fields
        self.assertEqual(positional._position(old, self.reg)[0], "uncertain")

    def test_an_inconsistent_mapping_only_suggests_a_contour_misplacement(self):
        reg = {"position_reference": {"consistent": False, "consistency_ratio": 7.5}}
        pos, why, _ = positional._position(self.contour(1.2, 0.1), reg)
        self.assertEqual(pos, "uncertain")
        self.assertIn("possible misplacement", why)


class SyntheticContourShift(unittest.TestCase):
    """SYNTHETIC renders (ideal edges): a known physical shift of the recess contour W1."""

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-contour-")
        cls.model = dwg.load(DXF)[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def render(self, name, shift_mm):
        import copy
        m = copy.deepcopy(self.model)
        for f in m["features"]:
            if f["id"] == "W1":
                f["pts"] = np.asarray(f["pts"], float) + np.asarray(shift_mm, float)
                f["cx"], f["cy"] = f["cx"] + shift_mm[0], f["cy"] + shift_mm[1]
        path = synth.render_part_photo(m, os.path.join(self.tmp, name), recess_gray=200)
        return api.inspect(path, DXF, mm_per_px=1 / synth.WORLD_PPM).data

    def test_contour_in_place_is_correct(self):
        rep = self.render("w1_in_place.png", (0.0, 0.0))
        w1 = by_id(rep)["W1"]
        self.assertEqual(w1["kind"], "contour")
        self.assertEqual(positional._position(w1, rep["drawing"]["registration"])[0], "correct",
                         (w1.get("position_dev_mm"), w1.get("position_uncertainty_mm")))

    def test_contour_shifted_1_5_mm_is_misplaced(self):
        rep = self.render("w1_shifted.png", (1.5, 0.0))
        w1 = by_id(rep)["W1"]
        pos, why, dev = positional._position(w1, rep["drawing"]["registration"])
        self.assertEqual(pos, "misplaced", why)
        self.assertAlmostEqual(dev, 1.5, delta=0.35)


class RealCaptureCoordinates(unittest.TestCase):
    """REAL photos: the same photo resized or stored rotated (EXIF) must give the same positions."""

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-coords-")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_tablet_capture_contour_in_place_and_resize_invariant(self):
        full = api.inspect(TABLET_AC8, DXF, mm_per_px=MPP_AC8).data
        im = cv2.imread(TABLET_AC8)
        s = 0.75
        small = os.path.join(self.tmp, "ac8_075.png")
        cv2.imwrite(small, cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA))
        part = api.inspect(small, DXF, mm_per_px=MPP_AC8 / s).data
        A, B = by_id(full), by_id(part)
        self.assertEqual(positional._position(A["W1"], full["drawing"]["registration"])[0], "correct")
        self.assertIn("position_dev_mm", A["W1"])
        # positions in drawing mm do not depend on the photo's resolution (within the smaller photo's precision)
        for fid in ("H2", "H5", "H8", "H11", "H14", "H19", "H20"):
            self.assertLess(abs(A[fid]["position_dev_mm"] - B[fid]["position_dev_mm"]), 0.15, fid)
            for ax in ("x", "y"):
                self.assertAlmostEqual(A[fid]["measured"][ax], B[fid]["measured"][ax], delta=0.15, msg=fid)

    def test_exif_rotated_photo_is_decoded_upright(self):
        from PIL import Image
        src = cv2.imread(PHOTO7)
        rotated = cv2.rotate(src, cv2.ROTATE_90_COUNTERCLOCKWISE)      # stored sideways ...
        ex = Image.Exif()
        ex[0x0112] = 6                                                  # ... with "rotate 90 CW to display"
        path = os.path.join(self.tmp, "photo7_exif6.jpg")
        Image.fromarray(cv2.cvtColor(rotated, cv2.COLOR_BGR2RGB)).save(path, "JPEG", quality=97, exif=ex)
        decoded = cv2.imread(path)
        self.assertEqual(decoded.shape[:2], src.shape[:2])              # the engine's decoder applies EXIF
        self.assertEqual(dataset.image_record(path)["width"], src.shape[1])   # and so does the dataset record
        a = api.inspect(PHOTO7, DXF).data
        b = api.inspect(path, DXF).data
        A, B = by_id(a), by_id(b)
        for fid in ("H2", "H5", "H8", "H11", "H14"):
            for ax in ("x", "y"):
                self.assertAlmostEqual(A[fid]["measured"][ax], B[fid]["measured"][ax], delta=0.15, msg=fid)


if __name__ == "__main__":
    unittest.main()
