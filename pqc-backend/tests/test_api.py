"""Python API, per-call configs and edge rules (python3 -m unittest discover -s tests -v)."""
import json
import math
import os
import sys
import tempfile
import threading
import unittest

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from partvision import api, cli, config  # noqa: E402
from partvision.core import EDGE_RULES, pick_edges  # noqa: E402


def _plate(path):
    """A dark plate with a square window and two round holes on a light background."""
    img = np.full((700, 900), 225, np.uint8)
    cv2.rectangle(img, (150, 150), (750, 550), 90, -1)
    cv2.rectangle(img, (380, 280), (520, 420), 225, -1)
    for x in (250, 650):
        cv2.circle(img, (x, 350), 30, 225, -1)
    cv2.imwrite(path, cv2.GaussianBlur(img, (5, 5), 0))


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.photo = os.path.join(cls.tmp.name, "plate.png")
        _plate(cls.photo)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        config.load()

    def test_report_in_memory_equals_written_json(self):
        rep = api.inspect(self.photo)
        paths = rep.write(os.path.join(self.tmp.name, "a"))
        with open(paths["json"]) as f:
            self.assertEqual(rep.data, json.load(f))
        self.assertTrue(os.path.isfile(paths["image"]) and os.path.isfile(paths["csv"]))

    def test_cli_and_api_write_the_same_files(self):
        out_cli, out_api = os.path.join(self.tmp.name, "cli"), os.path.join(self.tmp.name, "api")
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main([self.photo, out_cli, "--name", "p", "--no-image"])
        api.inspect(self.photo).write(out_api, name="p", image=False)
        for f in ("p_measurements.csv", "p_report.json"):
            with open(os.path.join(out_cli, f), "rb") as a, open(os.path.join(out_api, f), "rb") as b:
                self.assertEqual(a.read(), b.read(), f)

    def test_unknown_option_rejected(self):
        with self.assertRaises(TypeError):
            api.inspect(self.photo, no_such_option=1)

    def test_per_call_config_leaves_process_config_alone(self):
        strict = config.make(overrides={"tolerance": {"default_mm": 0.01}})
        api.inspect(self.photo, config=strict)
        self.assertEqual(config.C["tolerance"]["default_mm"], config.DEFAULTS["tolerance"]["default_mm"])
        with config.use(strict):
            self.assertEqual(config.C["tolerance"]["default_mm"], 0.01)
        self.assertEqual(config.C["tolerance"]["default_mm"], config.DEFAULTS["tolerance"]["default_mm"])

    def test_config_in_another_thread_does_not_leak(self):
        other, seen, go = config.make(overrides={"tolerance": {"default_mm": 0.123}}), {}, threading.Event()

        def worker():
            with config.use(other):
                seen["in_thread"] = config.C["tolerance"]["default_mm"]
                go.wait(5)

        t = threading.Thread(target=worker)
        t.start()
        try:
            while "in_thread" not in seen:
                pass
            self.assertEqual(seen["in_thread"], 0.123)
            self.assertEqual(config.C["tolerance"]["default_mm"], config.DEFAULTS["tolerance"]["default_mm"])
        finally:
            go.set()
            t.join()

    def test_make_rejects_unknown_keys(self):
        with self.assertRaises(SystemExit):
            config.make(overrides={"tolerance": {"no_such_key": 1}})


class TestEdgeRules(unittest.TestCase):
    def setUp(self):
        config.load()

    def test_rules(self):
        # two edges on one profile: a weaker inner one (index 2) and the strongest outer one (index 7)
        gr = np.array([[0, 0, 6, 0, 0, 0, 0, 10, 0, 0], [0, 9, 0, 0, 0, 0, 0, 0, 4, 0]], float)
        self.assertEqual(pick_edges(gr, "strongest").tolist(), [7, 1])
        self.assertEqual(pick_edges(gr, "innermost").tolist(), [2, 1])   # 6 >= 0.5 x 10; 4 < 0.5 x 9
        self.assertEqual(pick_edges(gr, "outermost").tolist(), [7, 1])
        with config.use(config.make(overrides={"analysis": {"edge_rules": {"strong_frac": 0.4}}})):
            self.assertEqual(pick_edges(gr, "outermost").tolist(), [7, 8])

    def test_default_is_strongest_and_unknown_rule_fails(self):
        self.assertEqual(config.C["analysis"]["rect_fit"]["edge_rule"], "strongest")
        self.assertEqual(config.C["analysis"]["ray_edge_fit"]["edge_rule"], "strongest")
        self.assertIn("strongest", EDGE_RULES)
        with self.assertRaises(SystemExit):
            pick_edges(np.ones((1, 3)), "no_such_rule")


class TestModularity(unittest.TestCase):
    def setUp(self):
        config.load()

    def test_custom_match_scorer_selected_by_config(self):
        from partvision import matching
        matching.scorer("outline_only")(lambda rep, cov: (rep["drawing"]["registration"]["coarse_iou"], {}))
        try:
            rep = {"drawing": {"registration": {"coarse_iou": 0.42, "hole_agreement": 1.0}, "results": [],
                               "detected": {"found": 1, "checked": 1}}}
            self.assertNotEqual(matching.match_score(rep, (1.0, 0, 0))[0], 0.42)  # default: weighted
            with config.use(config.make(overrides={"matching": {"scorer": "outline_only"}})):
                self.assertEqual(matching.match_score(rep, (1.0, 0, 0))[0], 0.42)
            with config.use(config.make(overrides={"matching": {"scorer": "no_such"}})):
                with self.assertRaises(SystemExit):
                    matching.match_score(rep, (1.0, 0, 0))
        finally:
            matching.SCORERS.pop("outline_only", None)

    def test_drawing_table_read_by_column_name(self):
        from partvision.drawing_check.report import COLUMNS, row_dict
        r = row_dict(list(range(len(COLUMNS))))
        self.assertEqual((r["feature"], r["status"], r["detected"]), (0, COLUMNS.index("status"), len(COLUMNS) - 1))

    def test_api_does_not_need_the_command_line(self):
        import subprocess
        code = "import sys; from partvision import api; api.options(tol=0.1); print('partvision.cli' in sys.modules)"
        out = subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(HERE), capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


class TestVerify(unittest.TestCase):
    """partvision/verify.py on hand-made drawing-check rows (no photo needed)."""

    @staticmethod
    def row(f, status="OK", dim="OK", nx="", ny="", mx="", my="", kind="hole", note="", tol="0.5/0.5"):
        from partvision.drawing_check.report import COLUMNS
        r = dict.fromkeys(COLUMNS, "")
        r.update(feature=f, kind=kind, status=status, dimension_check=dim, nominal_x=nx, nominal_y=ny,
                 measured_x=mx, measured_y=my, note=note, tol_mm=tol)
        return r

    def test_perfect_not_confirmed_mismatch(self):
        from partvision import verify
        a = self.row("H1", nx="0", ny="0", mx="0.05", my="0")
        b = self.row("H2", nx="10", ny="0", mx="10.02", my="0")
        self.assertEqual(verify.judge([a, b], 0.1)["verdict"], "PERFECT")
        self.assertEqual(verify.judge([a, b, self.row("H3", "DETECTED", "CAN'T VERIFY")], 0.1)["verdict"], "NOT CONFIRMED")
        v = verify.judge([a, b, self.row("H3", "MISSING", "MISSING")], 0.1)
        self.assertEqual((v["verdict"], v["out"][0][0]), ("MISMATCH", "H3"))

    def test_distance_out_and_parallax_excluded(self):
        from partvision import verify
        a = self.row("H1", nx="0", ny="0", mx="0", my="0")
        b = self.row("H2", nx="10", ny="0", mx="11", my="0", dim="OK")          # 1 mm too far apart
        p = self.row("H3", nx="5", ny="5", mx="9", my="9", dim="size ok, position n/a")  # other height
        v = verify.judge([a, b, p], 0.1)
        self.assertEqual([x[0] for x in v["out_distances"]], ["H1-H2"])
        self.assertEqual(len(v["distances"]), 1)
        self.assertEqual(v["verdict"], "MISMATCH")

    def test_csv_round_trip(self):
        from partvision import verify
        from partvision.drawing_check.report import COLUMNS, TABLE_TITLE
        rows = [self.row("H1", nx="0", ny="0", mx="0.1", my="0")]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x_measurements.csv")
            import csv
            with open(p, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["# other table"]); w.writerow(["a"]); w.writerow(["1"]); w.writerow([])
                w.writerow(["# " + TABLE_TITLE]); w.writerow(COLUMNS); w.writerow([rows[0][c] for c in COLUMNS])
            self.assertEqual(verify.rows_from_csv(p), rows)


class TestSoftWall(unittest.TestCase):
    """holefit.edge_width and the soft-wall uncertainty on synthetic holes (no real photo)."""

    def setUp(self):
        config.load()

    @staticmethod
    def _hole(path, ramp_px):
        """Dark hole of radius 20 px in a light plate; its wall ramps over ramp_px (0 = sharp step)."""
        yy, xx = np.mgrid[0:200, 0:200]
        d = np.hypot(xx - 100, yy - 100)
        t = np.clip((d - 20) / max(ramp_px, 1e-6), 0, 1) if ramp_px else (d > 20).astype(float)
        cv2.imwrite(path, cv2.GaussianBlur((30 + 170 * t).astype(np.uint8), (5, 5), 1.0))

    def test_ramped_wall_is_wider_than_sharp_wall(self):
        import argparse
        from partvision.core import Context
        from partvision.holefit import edge_width
        with tempfile.TemporaryDirectory() as d:
            w = {}
            for ramp in (0, 8):
                p = os.path.join(d, f"h{ramp}.png")
                self._hole(p, ramp)
                w[ramp] = edge_width(Context(p, argparse.Namespace()), 100.0, 100.0, 20 + ramp / 2)
        self.assertLess(w[0], 4.0)
        self.assertGreater(w[8], 2 * w[0])

    def test_soft_wall_widens_size_uncertainty_only_when_clearly_soft(self):
        from partvision.drawing_check.features import _soft_wall
        self.assertEqual(_soft_wall({"edge_width_px": 3.0}, 2.5, 5.0, 0.2), (0.2, ""))  # sharp: unchanged
        u, note = _soft_wall({"edge_width_px": 8.5}, 2.5, 5.0, 0.2)
        self.assertAlmostEqual(u, 0.2 + 6.0 / 5.0)
        self.assertIn("soft wall", note)
        self.assertEqual(_soft_wall({}, 2.5, 5.0, 0.2), (0.2, ""))  # not measured: unchanged
        with config.use(config.make(overrides={"drawing_check": {"soft_edge": {"min_excess_px": 10}}})):
            self.assertEqual(_soft_wall({"edge_width_px": 8.5}, 2.5, 5.0, 0.2)[1], "")


class TestSharedPieces(unittest.TestCase):
    """One rule, one format, one place: guard band, table cell formats, camera modules."""

    def test_guard_band_shared_by_judge_and_verify(self):
        from partvision import verify
        from partvision.drawing_check.judge import guard_band
        self.assertEqual([guard_band(d, 0.5, 0.1) for d in (0.3, 0.45, 0.55, 0.7, -0.7)],
                         ["OK", "CLOSE", "CLOSE", "OUT", "OUT"])
        self.assertEqual(verify.guard(0.45, 0.5, 0.1), "CAN'T VERIFY")
        self.assertEqual(verify.guard(0.7, 0.5, 0.1), "OUT")

    def test_tol_cell_round_trip(self):
        from partvision.drawing_check.report import format_tol, number, parse_tol
        self.assertEqual(parse_tol(format_tol(0.5, 0.3)), (0.5, 0.3))
        self.assertEqual(parse_tol("0.2"), (0.2, 0.2))
        self.assertEqual(parse_tol(""), (None, None))
        self.assertEqual((number("1.5"), number("rms 0.4"), number("")), (1.5, None, None))

    def test_camera_names_still_importable(self):
        from partvision import camera, camera_source, capture_logic, capture_save
        self.assertIs(camera.CameraSource, camera_source.CameraSource)
        self.assertIs(camera.CaptureController, capture_logic.CaptureController)
        self.assertIs(camera.finalize_capture, capture_save.finalize_capture)


class TestUnknownFeatures(unittest.TestCase):
    """drawing_check/unknown.py: what the drawing explains, on a hand-made drawing model (no photo)."""

    def setUp(self):
        config.load()

    def test_explained_or_unknown(self):
        from partvision.drawing_check.common import _k
        from partvision.drawing_check.unknown import _explained
        sq = np.array([[0, 0], [100, 0], [100, 60], [0, 60]], float)
        model = dict(outline=dict(pts=sq, size=100.0),
                     features=[dict(id="H1", kind="hole", cx=20.0, cy=30.0, d=6.0),
                               dict(id="W1", kind="opening", cx=70.0, cy=30.0, size=20.0,
                                    pts=np.array([[60, 20], [80, 20], [80, 40], [60, 40]], float))])
        ku = _k("unknown_features")
        ex = lambda mm, size, px=(0, 0), res=None: _explained(mm, size, px, model, res or {}, 1.0, 5.0, ku)
        self.assertEqual(ex((20.5, 30.0), 6.0), "at H1")
        self.assertEqual(ex((72.0, 28.0), 4.0), "inside W1")
        self.assertEqual(ex((150.0, 30.0), 4.0), "outside the drawing outline")
        self.assertIsNone(ex((45.0, 30.0), 4.0))                       # an extra hole: UNKNOWN
        self.assertEqual(ex((45.0, 30.0), 4.0, px=(225, 150),          # ... unless a drawing feature was measured there
                            res={"H9": dict(meas_x=226.0, meas_y=150.0, meas_r=10.0)}), "at measured H9")

    def test_surface_anomaly_finds_a_feature_the_hole_finder_cannot(self):
        """A counterbore-like ring whose floor is as bright as the surface: no dark hole, but it stands out."""
        import argparse
        from partvision.core import Context
        from partvision.drawing_check.unknown import surface_anomalies
        from partvision.registry import run
        with tempfile.TemporaryDirectory() as d:
            out = {}
            for name, ring in (("plain", False), ("ring", True)):
                img = np.full((700, 900), 225, np.uint8)
                cv2.rectangle(img, (150, 150), (750, 550), 100, -1)
                if ring:
                    cv2.circle(img, (450, 350), 26, 200, 3)   # bright rim
                    cv2.circle(img, (450, 350), 20, 40, 3)    # dark inner edge; floor stays 100
                p = os.path.join(d, name + ".png")
                cv2.imwrite(p, cv2.GaussianBlur(img, (3, 3), 0))
                ctx = Context(p, argparse.Namespace(shape="other"))
                run(ctx, ["part"])
                out[name] = surface_anomalies(ctx)
        self.assertEqual(out["plain"], [])
        self.assertEqual(len(out["ring"]), 1)
        self.assertLess(math.hypot(out["ring"][0]["x"] - 450, out["ring"][0]["y"] - 350), 6)

    def test_unknown_counts_against_the_verdict(self):
        from partvision import verify
        rows = [TestVerify.row("H1", nx="0", ny="0", mx="0", my="0"),
                TestVerify.row("U1", status="UNKNOWN", dim="UNKNOWN", kind="not in drawing", tol="")]
        v = verify.judge(rows, 0.1)
        self.assertEqual((v["verdict"], v["out"][0][0]), ("MISMATCH", "U1"))



class TestAccuracyRules(unittest.TestCase):
    """Matching acceptance, declared chamfers and the benchmark's painted defects (no real photo needed)."""

    def setUp(self):
        config.load()

    def test_a_drawing_that_explains_few_holes_is_not_accepted(self):
        from partvision import matching
        good = matching.Candidate("a.dxf", 0.9, dict(detected=1.0, hole_coverage=0.8, photo_holes_on_part=10,
                                                      explained_by_drawing=8), None, True)
        other = matching.Candidate("b.dxf", 0.78, dict(detected=1.0, hole_coverage=0.2, photo_holes_on_part=18,
                                                        explained_by_drawing=3), None, True)
        self.assertTrue(matching.accepted(good))
        self.assertFalse(matching.accepted(other))
        self.assertIn("3 of the 18 holes", matching.rejections(other)[0])

    def test_declared_chamfer(self):
        from partvision.drawing_check.features import _chamfered
        from partvision.partmeta import hole_chamfer_mm
        f = dict(id="H18", d=3.3)
        self.assertEqual(hole_chamfer_mm({}, f), 0.0)
        self.assertEqual(hole_chamfer_mm({"hole_chamfer_mm": 0.4}, f), 0.4)
        self.assertEqual(hole_chamfer_mm({"hole_chamfer_mm": {"3.3": 0.5}}, f), 0.5)
        self.assertEqual(hole_chamfer_mm({"hole_chamfer_mm": {"3.3": 0.5, "H18": 0.3}}, f), 0.3)
        self.assertEqual(_chamfered(1.1, f, {})[0], 1.1)                                  # nothing declared
        self.assertAlmostEqual(_chamfered(1.1, f, {"hole_chamfer_mm": 0.5})[0], 0.1)      # within bore + 2c
        self.assertAlmostEqual(_chamfered(1.6, f, {"hole_chamfer_mm": 0.5})[0], 0.6)      # beyond it: still out
        self.assertAlmostEqual(_chamfered(-0.7, f, {"hole_chamfer_mm": 0.5})[0], -0.7)    # undersize unchanged

    def test_a_ring_explains_its_edge_not_everything_inside(self):
        from partvision.drawing_check.common import _k
        from partvision.drawing_check.unknown import _explained
        sq = np.array([[0, 0], [100, 0], [100, 100], [0, 100]], float)
        model = dict(outline=dict(pts=sq, size=100.0),
                     features=[dict(id="RING1", kind="ring", cx=50.0, cy=50.0, d=60.0)])
        ex = lambda mm, size: _explained(mm, size, (0, 0), model, {}, 1.0, 5.0, _k("unknown_features"))
        self.assertEqual(ex((80.0, 50.0), 2.0), "at RING1")      # on the ring's edge
        self.assertEqual(ex((50.0, 50.0), 58.0), "at RING1")     # the ring seen as a whole
        self.assertIsNone(ex((60.0, 45.0), 3.0))                 # an extra hole inside the recess

    def test_painted_hole_and_erased_hole(self):
        from partvision.benchmark import _erase_hole, _paint_hole
        img = np.full((120, 120, 3), 180, np.uint8)
        out = _paint_hole(img.astype(np.float32), 60, 60, 10, np.array([20.0, 20.0, 20.0]), 1.0)
        self.assertLess(out[60, 60].mean(), 30)
        self.assertGreater(out[60, 80].mean(), 170)
        back = _erase_hole(out, 60, 60, 10)
        self.assertGreater(back[60, 60].mean(), 150)


if __name__ == "__main__":
    unittest.main()
