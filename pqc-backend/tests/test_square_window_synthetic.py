"""SYNTHETIC seeded-defect tests of the window (rectangular opening) check on the Square model (box_rear / box_front).

Each case renders a modified copy of the drawing model (tests/synth.render_part_photo: ideal edges, 0.25 mm/px, no
lens, no perspective) and inspects it against the ORIGINAL drawing. The window interior can be rendered dark, as in
the real defect photo "9.04.00 AM (3)" where the shaded backdrop seen through the window is only a few gray levels
from the part face (a brightness segmentation then finds nothing). NOT evidence of real-world accuracy.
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

import numpy as np  # noqa: E402

import synth  # noqa: E402
from partvision import api, config  # noqa: E402
from partvision import drawing as dwg  # noqa: E402
from partvision import dataset  # noqa: E402

PART_GRAY = 55        # synth.make_world default part face
DARK_BACKDROP = 63    # seen through the window: 8 gray levels from the face


def window(m):
    return next(f for f in m["features"] if f["id"] == "W1")


def scaled_window(model, k, gray=None):
    m = copy.deepcopy(model)
    w = window(m)
    c = np.array([w["cx"], w["cy"]])
    w["pts"] = (np.asarray(w["pts"], float) - c) * k + c
    if gray is not None:
        w["gray"] = gray
    return m


class SquareWindow(unittest.TestCase):
    runs = {}

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-window-")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_case(self, face, k, gray):
        key = (face, k, gray)
        if key not in self.runs:
            dxf = os.path.join(ROOT, "dxf_files", face + ".dxf")
            model = dwg.load(dxf)[0]
            path = os.path.join(self.tmp, f"{face}_{k}_{gray}.png")
            synth.render_part_photo(scaled_window(model, k, gray), path, rot=23.0)
            rep = api.inspect(path, dxf, mm_per_px=1.0 / synth.WORLD_PPM).data
            self.runs[key] = (rep, window(model))
        return self.runs[key]

    @staticmethod
    def res(rep, fid):
        return next(r for r in rep["drawing"]["results"] if r["id"] == fid)

    def test_good_window_is_not_a_defect(self):
        for gray in (None, DARK_BACKDROP):
            rep, _ = self.run_case("box_rear", 1.0, gray)
            w = self.res(rep, "W1")
            self.assertEqual(w["kind"], "opening", gray)
            self.assertNotEqual(w["dimension_check"], "DEVIATES", (gray, w))
            self.assertLess(abs(w["size_dev_mm"]), 0.3, (gray, w))
            self.assertFalse([r for r in rep["drawing"]["results"] if r["status"] == "UNKNOWN"])

    def test_reduced_window_is_measured_at_its_size(self):
        for gray in (None, DARK_BACKDROP):
            rep, nominal = self.run_case("box_rear", 0.72, gray)
            w = self.res(rep, "W1")
            self.assertEqual(w["kind"], "opening", gray)
            self.assertEqual(w["dimension_check"], "DEVIATES", (gray, w))
            self.assertTrue(w["size_only"], w)
            expected = 0.72 * nominal["length"] - nominal["length"]
            self.assertAlmostEqual(w["length_dev_mm"], expected, delta=0.5)
            self.assertAlmostEqual(w["width_dev_mm"], 0.72 * nominal["width"] - nominal["width"], delta=0.5)
            # the smaller window is that window, not an extra feature
            self.assertFalse([r for r in rep["drawing"]["results"] if r["status"] == "UNKNOWN"], gray)
            self.assertIn("wrong_size_opening", dataset.evidence(rep, {"status": "identified"}))

    def test_enlarged_window_is_measured_at_its_size(self):
        rep, nominal = self.run_case("box_rear", 1.15, DARK_BACKDROP)
        w = self.res(rep, "W1")
        self.assertEqual(w["dimension_check"], "DEVIATES", w)
        self.assertAlmostEqual(w["length_dev_mm"], 0.15 * nominal["length"], delta=0.5)

    def test_box_front_reduced_window(self):
        rep, nominal = self.run_case("box_front", 0.72, DARK_BACKDROP)
        w = self.res(rep, "W1")
        self.assertEqual(w["dimension_check"], "DEVIATES", w)
        self.assertAlmostEqual(w["length_dev_mm"], -0.28 * nominal["length"], delta=0.5)


if __name__ == "__main__":
    unittest.main()
