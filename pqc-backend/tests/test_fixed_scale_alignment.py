"""SYNTHETIC regression test: alignment with a FIXED (capture) scale on a rectified A4 reference-frame capture.

Bug (found in the 2026-12-21 audit): with a fixed scale, every hole-pair start that hole_hypotheses had upgraded to
a homography was dropped, so only the outline-overlap search was left; on a low-resolution rectified capture (about
2.8 px/mm) that search can settle on a MIRRORED fit and report many features as DEVIATES on a perfect part. The
hole-pair starts are now kept as fixed-scale similarities.

The scene is rendered by tests/synth (pinhole camera over a textured A4 sheet with the part on it) and rectified with
partvision.refframe.rectify exactly as a capture session does. Synthetic: ideal edges, no lens distortion; it shows
the alignment logic, never real-world accuracy.
"""
import os
import shutil
import sys
import tempfile
import unittest
from collections import Counter

import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import synth  # noqa: E402
from partvision import api, config, refframe  # noqa: E402
from partvision import drawing as dwg  # noqa: E402

DXF = os.path.join(ROOT, "dxf_files", "circular_top.dxf")
A4 = (210.0, 297.0)


def rectified_capture(path, *, part_rot, pose):
    model = dwg.load(DXF)[0]
    # recess W1 drawn as a through-opening (as the audit's camera scene did): the case where the outline search
    # alone settled on a mirrored fit
    world = synth.make_world(sheet_mm=A4, part=model, part_at=(105.0, 148.5), part_rot=part_rot, recess_gray=None)
    cam = synth.Camera()
    img = cam.render(world, **pose)
    quad = cam.corners(A4, **pose)
    rect = refframe.rectify(img, quad, A4)
    cv2.imwrite(path, rect["image"])
    return 1.0 / rect["px_per_mm"]


class FixedScaleAlignment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-fixed-scale-")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def check(self, name, part_rot, pose):
        path = os.path.join(self.tmp, name + ".png")
        mm_per_px = rectified_capture(path, part_rot=part_rot, pose=pose)
        self.assertGreater(mm_per_px, 0.3)  # a low-resolution capture, as the camera page produces
        fitted = api.inspect(path, DXF).data["drawing"]
        fixed = api.inspect(path, DXF, mm_per_px=mm_per_px).data["drawing"]
        for d in (fitted, fixed):
            self.assertFalse(d["registration"]["mirror"], name)
        counts = Counter(r.get("dimension_check") for r in fixed["results"])
        self.assertEqual(counts.get("DEVIATES", 0), 0, (name, counts))
        # the regression is the mirror / DEVIATES above; a tilted, low-resolution capture leaves many features in the
        # guard band (CAN'T VERIFY), so only a floor of clear agreements is required here
        self.assertGreaterEqual(counts.get("OK", 0), 6, (name, counts))
        self.assertAlmostEqual(fixed["registration"]["px_per_mm"], 1.0 / mm_per_px, places=6)

    def test_top_down_capture_rotated_part(self):
        self.check("top30", 30.0, dict(Z=520.0))

    def test_top_down_capture_quarter_turn(self):
        self.check("top90", 90.0, dict(Z=520.0))

    def test_tilted_camera(self):
        self.check("tilted", 200.0, dict(Z=560.0, tilt_x=12.0, tilt_y=-6.0, yaw=8.0))


if __name__ == "__main__":
    unittest.main()
