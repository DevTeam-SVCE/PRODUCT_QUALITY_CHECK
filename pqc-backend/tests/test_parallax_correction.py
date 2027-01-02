"""Parallax correction of features below the measured face (drawing_check/parallax.py), on EXACT synthetic camera
geometry (no image): a known camera over an A4 sheet, a face h above it, a floor D below the face. The expected
values come from projecting known 3-D points, never from the engine's output.

Not shown here: accuracy on a real capture (needs a capture's calibration sidecar and the measured heights).
"""
import json
import math
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from partvision import config, positional  # noqa: E402
from partvision.drawing_check import parallax as px  # noqa: E402

A4 = (210.0, 297.0)
PPM, INSET = 4.5, 5.0


def rot(ax, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return {"x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]),
            "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])}[ax]


def synthetic_calibration(tilt_deg=8.0, Z=420.0, f=1500.0, lens="assumed (diagonal FOV 70 deg, no lens correction)"):
    """A capture's calibration sidecar for a known camera: centre above (105, 148.5) at height Z, tilted."""
    K = np.array([[f, 0, 960.0], [0, f, 540.0], [0, 0, 1]])
    # camera looks down (-z of the sheet frame): a 180 deg turn about x, then a tilt
    R = rot("x", tilt_deg) @ rot("x", 180.0)
    C = np.array([105.0, 148.5, Z])
    t = -R @ C
    H_img_mm = K @ np.c_[R[:, 0], R[:, 1], t]
    mm_from_img = np.linalg.inv(H_img_mm)
    S = np.array([[PPM, 0, -INSET * PPM], [0, PPM, -INSET * PPM], [0, 0, 1]])
    rect_from_img = S @ mm_from_img
    corners_mm = [[0, 0], [A4[0], 0], [A4[0], A4[1]], [0, A4[1]]]
    und = []
    for x, y in corners_mm:
        v = H_img_mm @ [x, y, 1]
        und.append([v[0] / v[2], v[1] / v[2]])
    calib = dict(camera=dict(model=lens, camera_matrix=K.tolist()),
                 homography=dict(mm_from_image=mm_from_img.tolist(), rectified_from_image=rect_from_img.tolist()),
                 corners=dict(mm=corners_mm, undistorted_px=und), mm_per_px=1 / PPM)
    return calib, dict(K=K, R=R, C=C, t=t, S=S)


def project(truth, X):
    v = truth["K"] @ (truth["R"] @ np.asarray(X, float) + truth["t"])
    w = truth["S"] @ np.linalg.inv(truth["K"] @ np.c_[truth["R"][:, 0], truth["R"][:, 1], truth["t"]]) @ v
    return w[:2] / w[2]


class Geometry(unittest.TestCase):

    def setUp(self):
        config.load()

    def test_pose_is_recovered_from_the_sheet_homography(self):
        calib, truth = synthetic_calibration()
        g, why = px.geometry(calib)
        self.assertIsNone(why)
        np.testing.assert_allclose(g.C, truth["C"], atol=1e-6)
        self.assertLess(g.reprojection_px, 1e-6)
        self.assertEqual(g.up, 1.0)
        self.assertFalse(g.lens_calibrated)

    def test_projection_round_trip(self):
        calib, truth = synthetic_calibration()
        g, _ = px.geometry(calib)
        X = np.array([120.0, 160.0, 31.0])
        p = g.project(X)
        np.testing.assert_allclose(p, project(truth, X), atol=1e-6)
        np.testing.assert_allclose(g.backproject(p, 31.0), X, atol=1e-6)


class Correction(unittest.TestCase):
    h, D = 30.0, 6.0

    def setUp(self):
        config.load()
        self.calib, self.truth = synthetic_calibration()
        self.g, _ = px.geometry(self.calib)

    def case(self, xy_drawn, offset=(0.0, 0.0)):
        """A feature drawn at xy on the face; physically on the floor D below, moved by offset (mm)."""
        p_face = project(self.truth, [*xy_drawn, self.h])                       # where the alignment puts it
        p_meas = project(self.truth, [xy_drawn[0] + offset[0], xy_drawn[1] + offset[1], self.h - self.D])
        return px.correct(self.g, p_face, p_meas, self.h, self.D, u_ref_mm=0.07)

    def test_a_floor_feature_in_its_place_has_no_deviation_after_correction(self):
        c = self.case((150.0, 100.0))                  # ~56 mm from the axis: a shift of about D x 56 / Z
        self.assertLess(c["dev_mm"], 1e-6)
        self.assertGreater(c["shift_mm"], 0.5)        # uncorrected it would look this far off
        p_true = project(self.truth, [150.0, 100.0, self.h - self.D])
        np.testing.assert_allclose(c["expected_px"], p_true, atol=1e-6)

    def test_shift_grows_with_distance_from_the_axis_and_with_depth(self):
        near, far = self.case((110.0, 150.0)), self.case((180.0, 60.0))
        self.assertLess(near["shift_mm"], far["shift_mm"])
        p_face = project(self.truth, [180.0, 60.0, self.h])
        deeper = px.correct(self.g, p_face, p_face, self.h, 2 * self.D, u_ref_mm=0.07)
        self.assertGreater(deeper["shift_mm"], 1.8 * far["shift_mm"])

    def test_a_misplaced_floor_feature_keeps_its_misplacement(self):
        c = self.case((150.0, 100.0), offset=(0.8, -0.3))
        self.assertAlmostEqual(c["dev_mm"], math.hypot(0.8, 0.3), places=6)

    def test_uncertainty_composition(self):
        c = self.case((150.0, 100.0))
        k = config.C["drawing_check"]["parallax_correction"]
        s = c["shift_mm"]
        want = math.sqrt(0.07 ** 2 + (s * k["rel_uncertainty_assumed_lens"]) ** 2
                         + (s * k["depth_uncertainty_mm"] / self.D) ** 2)
        self.assertAlmostEqual(c["u_mm"], want, places=9)
        cal, truth = synthetic_calibration(lens="calibrated")
        g2, _ = px.geometry(cal)
        p_face = project(truth, [150.0, 100.0, self.h])
        c2 = px.correct(g2, p_face, project(truth, [150.0, 100.0, self.h - self.D]), self.h, self.D, 0.07)
        self.assertLess(c2["u_model_mm"], c["u_model_mm"])   # a calibrated lens: a smaller model term

    def test_a_pose_that_misses_the_sheet_corners_is_refused(self):
        calib, _ = synthetic_calibration()
        calib["corners"]["undistorted_px"][2][0] += 25.0
        g, why = px.geometry(calib)
        self.assertIsNone(g)
        self.assertIn("corners", why)

    def test_inputs(self):
        self.assertIsNone(px.geometry(None)[0])
        self.assertEqual(px.feature_depth_mm({"feature_depth_mm": {"H17": 6.5}}, "H17", {"H1", "H17"}), 6.5)
        self.assertIsNone(px.feature_depth_mm({"feature_depth_mm": {"H17": 6.5}}, "H1", {"H1", "H17"}))
        self.assertEqual(px.feature_depth_mm({"feature_depth_mm": 6.0}, "H1", {"H1", "H17"}), 6.0)
        self.assertIsNone(px.feature_depth_mm({"feature_depth_mm": 6.0}, "H5", {"H1", "H17"}))
        self.assertEqual(px.face_height_mm({"height_mm": 30}, None), (30.0, "parts library (height_mm)"))
        self.assertEqual(px.face_height_mm({}, {"part_plane": {"height_mm": 28.0}})[0], 28.0)
        self.assertEqual(px.face_height_mm({}, {}), (None, None))


class EngineEndToEnd(unittest.TestCase):
    """SYNTHETIC render + a self-consistent capture sidecar (a camera square above the sheet) + declared heights.
    The render is flat: H17 really lies on the face, so after the correction its error must equal the computed
    shift (the correction is applied, not hidden), and without the heights it stays 'not checkable'."""

    @classmethod
    def setUpClass(cls):
        import shutil
        import tempfile
        sys.path.insert(0, HERE)
        import synth
        from partvision import api
        from partvision import drawing as dwg
        config.load()
        cls.api, cls.tmp = api, tempfile.mkdtemp(prefix="pqc-parallax-")
        root = os.path.dirname(HERE)
        cls.dxf = os.path.join(cls.tmp, "circular_top.dxf")
        shutil.copy(os.path.join(root, "dxf_files", "circular_top.dxf"), cls.dxf)
        cls.img = synth.render_part_photo(dwg.load(cls.dxf)[0], os.path.join(cls.tmp, "cap.png"), recess_gray=200)
        ppm, Z = synth.WORLD_PPM, 420.0
        import cv2
        h_img, w_img = cv2.imread(cls.img).shape[:2]
        f = ppm * Z
        K = np.array([[f, 0, (w_img - 1) / 2], [0, f, (h_img - 1) / 2], [0, 0, 1]])
        S = np.array([[ppm, 0, 0], [0, ppm, 0], [0, 0, 1]])          # sheet mm -> px (the image is the rectified one)
        t = np.linalg.inv(K) @ S[:, 2] * Z                               # camera over the image centre, R = I
        H = K @ np.c_[[1, 0, 0], [0, 1, 0], t]
        corners_mm = [[0, 0], [260, 0], [260, 260], [0, 260]]
        und = [list((H @ [x, y, 1])[:2] / (H @ [x, y, 1])[2]) for x, y in corners_mm]
        cal = dict(mm_per_px=1 / ppm, camera=dict(model="assumed (test)", camera_matrix=K.tolist()),
                   homography=dict(mm_from_image=np.linalg.inv(H).tolist(), rectified_from_image=np.eye(3).tolist()),
                   corners=dict(mm=corners_mm, undistorted_px=und))
        with open(os.path.splitext(cls.img)[0] + ".calib.json", "w") as fh:
            json.dump(cal, fh)

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_with(self, meta):
        side = os.path.join(self.tmp, "circular_top.part.json")
        if meta is None:
            if os.path.exists(side):
                os.remove(side)
        else:
            with open(side, "w") as fh:
                json.dump(meta, fh)
        rep = self.api.inspect(self.img, self.dxf, mm_per_px=1 / 4.0).data
        return {r["id"]: r for r in rep["drawing"]["results"]}

    def test_without_heights_the_floor_hole_is_not_corrected(self):
        h17 = self.run_with(None)["H17"]
        self.assertNotIn("parallax_correction", h17)
        self.assertNotIn("view-angle shift was computed", h17.get("note") or "")

    def test_with_heights_the_correction_is_applied_and_judged(self):
        h17 = self.run_with({"height_mm": 30.0, "feature_depth_mm": {"H17": 6.0}})["H17"]
        pc = h17["parallax_correction"]
        self.assertGreater(pc["shift_mm"], 0.3)
        self.assertAlmostEqual(h17["position_dev_mm"], pc["shift_mm"], delta=0.15)   # flat render: error = shift
        self.assertEqual(h17["position_reference"], "parallax-corrected (capture camera geometry)")
        self.assertIn("view-angle shift was computed", h17["note"])
        self.assertNotIn("position n/a", h17["dimension_check"])


class Verdict(unittest.TestCase):
    """A corrected floor feature is judged like any position (positional._position)."""

    reg = {"position_reference": {"consistent": True}}

    def hole(self, dev, u, note):
        return dict(id="H17", kind="hole", status="DETECTED", pos_tol_mm=0.6, position_dev_mm=dev,
                    position_uncertainty_mm=u, note=note, dimension_check="OK")

    def test_corrected_is_judged_uncorrected_is_not(self):
        corrected = "on the recess floor 6 mm below the face: its 2.50 mm view-angle shift was computed ... removed"
        self.assertEqual(positional._position(self.hole(0.15, 0.40, corrected), self.reg)[0], "correct")
        self.assertEqual(positional._position(self.hole(0.35, 0.40, corrected), self.reg)[0], "uncertain")
        self.assertEqual(positional._position(self.hole(1.20, 0.40, corrected), self.reg)[0], "misplaced")
        uncorrected = "appears 3.5 mm from the drawing position ... (parallax); position not checkable"
        self.assertEqual(positional._position(self.hole(0.15, 0.40, uncorrected), self.reg)[0], "uncertain")


if __name__ == "__main__":
    unittest.main()
