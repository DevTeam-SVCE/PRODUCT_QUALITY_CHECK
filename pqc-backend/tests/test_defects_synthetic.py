"""SYNTHETIC seeded-defect tests of the drawing check on the Circular model (dxf_files/circular_top.dxf).

Each case renders a modified copy of the drawing model (tests/synth.render_part_photo: ideal edges, 0.25 mm/px,
no lens, no perspective) and inspects it against the ORIGINAL drawing. They show what the pipeline detects and
how the QC rules decide; they are NOT evidence of real-world accuracy (real photographs have blur, reflections,
chamfers, perspective and parallax). Real-photo behaviour is covered by the fixtures of backend/tests and by
partvision/dataset.py on the "Input Images" dataset.
"""
import copy
import json
import math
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

DXF = os.path.join(ROOT, "dxf_files", "circular_top.dxf")
MM_PER_PX = 1.0 / synth.WORLD_PPM  # the render's exact scale: plays the part of a validated capture calibration
EXTRA_AT = (194.9, -97.7)          # free material between H4 and H5
NARROWED_FLOOR_GRAY = 75           # counterbore floor of the narrowed bore (part face 55): a visible step


def feat(m, fid):
    return next(f for f in m["features"] if f["id"] == fid)


def seeded(model, case):
    m = copy.deepcopy(model)
    if case == "moved":
        feat(m, "H5")["cx"] += 1.5
    elif case == "oversize":
        feat(m, "H6")["d"] += 1.2
    elif case == "missing":
        m["features"] = [f for f in m["features"] if f["id"] != "H7"]
    elif case == "extra":
        m["features"].append(dict(id="X1", kind="hole", cx=EXTRA_AT[0], cy=EXTRA_AT[1], d=4.0))
    elif case == "pattern_shift":
        for f in m["features"]:
            if f["kind"] == "hole" and f["id"] != "H1":
                f["cx"] += 0.9
    elif case == "narrowed_bore":
        # the 29 mm bore H1 made a 16 mm through-hole: the drawn edge stays as the step of a shallow counterbore
        feat(m, "H1")["d"] = 16.0
        m["features"].append(dict(id="STEP", kind="ring", cx=feat(m, "H1")["cx"], cy=feat(m, "H1")["cy"], d=29.0,
                                  gray=NARROWED_FLOOR_GRAY))
    elif case == "mirrored":
        m["outline"]["pts"] = m["outline"]["pts"] * [-1, 1]
        for f in m["features"]:
            if "cx" in f:
                f["cx"] = -f["cx"]
            if f.get("pts") is not None:
                f["pts"] = f["pts"] * [-1, 1]
    return m


class SyntheticDefects(unittest.TestCase):
    runs = {}

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-synth-")
        cls.model = dwg.load(DXF)[0]
        # the same drawing with APPROVED tolerances (a parts-library sidecar), to exercise the confirmation rules
        cls.approved = os.path.join(cls.tmp, "lib", "circular_top.dxf")
        os.makedirs(os.path.dirname(cls.approved))
        shutil.copy(DXF, cls.approved)
        with open(cls.approved.replace(".dxf", ".part.json"), "w") as f:
            json.dump({"tolerance_mm": 0.5, "position_tolerance_mm": 0.5}, f)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_case(self, case, *, k=1.0, capture=False, approved=False):
        key = (case, k, capture, approved)
        if key not in self.runs:
            path = os.path.join(self.tmp, f"{case}_{k}.png")
            if not os.path.exists(path):
                synth.render_part_photo(seeded(self.model, case), path, k=k)
            opts = {"mm_per_px": MM_PER_PX} if capture else {}
            self.runs[key] = api.inspect(path, self.approved if approved else DXF, **opts).data
        return self.runs[key]

    @staticmethod
    def by_id(rep):
        return {r["id"]: r for r in rep["drawing"]["results"]}

    def verdict(self, rep, capture):
        """QC verdict with the scale the API would have: a VALIDATED capture calibration (constructed here: the
        render's scale is exact) or the drawing-fitted scale."""
        cap = {"mm_per_px": MM_PER_PX, "lens_calibrated": True, "manual": False, "failing_checks_at_capture": []} \
            if capture else None
        _, info = qc.resolve_scale({}, True, cap, None)
        rep = dict(rep, alignment_assessment={"evaluated": True, "reliable": True, "failed_criteria": []})
        return qc.evaluate(rep, has_drawing=True, scale=qc.finish_scale(info, rep))

    # --- what the drawing check finds -------------------------------------------------------------------------

    def test_clean_part(self):
        res = self.by_id(self.run_case("clean"))
        holes = [r for r in res.values() if r.get("kind") == "hole"]
        self.assertEqual(len(holes), 20)
        self.assertFalse([r["id"] for r in holes if r["dimension_check"] in ("DEVIATES", "MISSING")])
        self.assertFalse([r for r in res.values() if r["status"] == "UNKNOWN"])
        self.assertNotEqual(res["SPACING"]["status"], "DEVIATES")
        self.assertFalse(self.run_case("clean")["drawing"]["registration"]["mirror"])

    def test_moved_hole(self):
        res = self.by_id(self.run_case("moved"))
        self.assertEqual(res["H5"]["dimension_check"], "DEVIATES")
        self.assertAlmostEqual(res["H5"]["position_dev_mm"], 1.5, delta=0.35)
        self.assertEqual(res["SPACING"]["status"], "DEVIATES")
        self.assertIn("H5", res["SPACING"]["spacing"]["worst"]["pair"])

    def test_oversized_hole(self):
        res = self.by_id(self.run_case("oversize"))
        self.assertEqual(res["H6"]["dimension_check"], "DEVIATES")
        self.assertAlmostEqual(res["H6"]["diameter_dev_mm"], 1.2, delta=0.4)
        self.assertLess(abs(res["H6"]["position_dev_mm"]), 0.3)

    def test_missing_hole(self):
        self.assertEqual(self.by_id(self.run_case("missing"))["H7"]["status"], "MISSING")

    def test_narrowed_bore_is_measured_at_its_open_hole(self):
        # the drawn bore edge is still visible (the step); the open hole inside it is what is measured
        h1 = self.by_id(self.run_case("narrowed_bore"))["H1"]
        self.assertIn("bore narrowed", h1["note"])
        self.assertEqual(h1["dimension_check"], "DEVIATES")
        self.assertAlmostEqual(h1["diameter_dev_mm"], 16.0 - 29.0, delta=1.0)

    def test_open_bore_is_not_reported_narrowed(self):
        self.assertNotIn("bore narrowed", self.by_id(self.run_case("clean"))["H1"].get("note", ""))

    def test_extra_hole(self):
        unknown = [r for r in self.run_case("extra")["drawing"]["results"] if r["status"] == "UNKNOWN"]
        self.assertEqual(len(unknown), 1)
        m = unknown[0]["measured"]
        self.assertLess(math.dist((m["x"], m["y"]), EXTRA_AT), 1.0)
        self.assertAlmostEqual(m["size"], 4.0, delta=0.5)

    def test_whole_pattern_shift_is_measured_against_the_outline(self):
        # every small hole moved 0.9 mm (the bore H1 was not): the per-hole checks absorb most of it, the alignment
        # follows the holes, so the unmoved bore is the one that looks displaced ...
        res = self.by_id(self.run_case("pattern_shift", capture=True))
        self.assertFalse([r["id"] for r in res.values() if r.get("kind") == "hole" and r["id"] != "H1"
                          and r["dimension_check"] == "DEVIATES" and r.get("position_dev_mm", 0) > 0.8])
        # ... the PATTERN check measures it against the outline datum
        shift = res["PATTERN"]["pattern"]["components"]["shift"]
        self.assertAlmostEqual(shift["value_mm"], 0.9, delta=0.2)
        self.assertNotEqual(res["PATTERN"]["status"], "OK")

    def test_whole_pattern_shift_with_a_fitted_scale_is_shown_but_not_confirmable(self):
        res = self.by_id(self.run_case("pattern_shift"))
        self.assertAlmostEqual(res["PATTERN"]["pattern"]["components"]["shift"]["value_mm"], 0.9, delta=0.25)
        self.assertIn(res["PATTERN"]["status"], ("CAN'T VERIFY", "DEVIATES"))

    def test_mirrored_part(self):
        rep = self.run_case("mirrored")
        self.assertTrue(rep["drawing"]["registration"]["mirror"])
        v = self.verdict(rep, capture=True)
        self.assertEqual(v["verdict"], qc.NEEDS_REVIEW)
        self.assertTrue(any("MIRROR" in d for d in v["comparison_doubts"]))

    def test_uniformly_oversized_part(self):
        # +3 % everywhere. With the drawing-fitted scale it is INVISIBLE (the known blind spot) -> never PASS ...
        fitted = self.run_case("clean", k=1.03)
        self.assertNotEqual(self.by_id(fitted)["outline"]["dimension_check"], "DEVIATES")
        self.assertNotEqual(self.verdict(fitted, capture=False)["verdict"], qc.PASS)
        # ... with an independent (capture) scale the outline is out of tolerance
        fixed = self.run_case("clean", k=1.03, capture=True)
        self.assertEqual(self.by_id(fixed)["outline"]["dimension_check"], "DEVIATES")

    # --- QC decisions with APPROVED tolerances (parts-library sidecar) and a validated capture scale -----------

    def test_qc_confirms_the_moved_hole_and_the_spacing(self):
        v = self.verdict(self.run_case("moved", capture=True, approved=True), capture=True)
        self.assertEqual(v["verdict"], qc.REJECT)
        status = {f["feature_id"]: f["qc_status"] for f in v["features"]}
        self.assertEqual(status["H5"], qc.F_CONFIRMED_DEFECT)
        self.assertEqual(status["SPACING"], qc.F_CONFIRMED_DEFECT)
        self.assertEqual(status["H4"], qc.F_VERIFIED)

    def test_qc_confirms_a_missing_hole(self):
        v = self.verdict(self.run_case("missing", capture=True, approved=True), capture=True)
        self.assertEqual(v["verdict"], qc.REJECT)
        self.assertEqual({f["feature_id"]: f["qc_status"] for f in v["features"]}["H7"], qc.F_CONFIRMED_DEFECT)

    def test_qc_extra_hole_needs_review(self):
        v = self.verdict(self.run_case("extra", capture=True, approved=True), capture=True)
        self.assertNotEqual(v["verdict"], qc.PASS)
        self.assertIn(qc.F_UNEXPECTED, {f["qc_status"] for f in v["features"]})

    def test_qc_clean_part_holes_are_verified(self):
        v = self.verdict(self.run_case("clean", capture=True, approved=True), capture=True)
        self.assertNotEqual(v["verdict"], qc.REJECT)
        holes = [f for f in v["features"] if f["feature_id"].startswith("H")]
        self.assertTrue(holes and all(f["qc_status"] == qc.F_VERIFIED for f in holes), holes)
        self.assertEqual(v["tolerances"]["not_approved"], [])  # RING1 is judged with H1, not on its own
        self.assertEqual(v["tolerances"]["by_source"], {qc.TOL_PARTS_LIBRARY: len(v["features"]) - 1})


if __name__ == "__main__":
    unittest.main()
