"""SPACING / PATTERN are hole checks: on a drawing without holes they do not apply and are not listed, so they
cannot turn the QC verdict into NEEDS_REVIEW. A drawing WITH holes whose holes the photo does not position keeps
them as NOT MEASURED. SYNTHETIC renders (ideal edges), never accuracy evidence."""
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
from partvision.drawing_check.pattern import check_pattern  # noqa: E402


class HolelessDrawing(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        config.load()
        cls.tmp = tempfile.mkdtemp(prefix="pqc-pattern-")
        cls.dxf = os.path.join(cls.tmp, "box_rear.dxf")
        shutil.copy(os.path.join(ROOT, "dxf_files", "box_rear.dxf"), cls.dxf)
        model = dwg.load(cls.dxf)[0]
        assert not any(f["kind"] == "hole" for f in model["features"])   # the premise: no holes drawn
        img = synth.render_part_photo(model, os.path.join(cls.tmp, "box_rear.png"))
        cls.report = api.inspect(img, cls.dxf).data

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_hole_checks_are_not_listed(self):
        ids = {r["id"] for r in self.report["drawing"]["results"]}
        self.assertNotIn("SPACING", ids)
        self.assertNotIn("PATTERN", ids)
        pat = self.report["drawing"]["pattern"]
        self.assertEqual(pat["drawing_holes"], 0)
        self.assertFalse(pat["spacing"]["applicable"])
        self.assertFalse(pat["pattern"]["applicable"])

    def test_qc_reasons_do_not_mention_hole_checks(self):
        v = qc.evaluate(self.report, has_drawing=True, scale={})
        self.assertFalse(any(f["feature_id"] in ("SPACING", "PATTERN") for f in v["features"]))
        self.assertFalse(any("SPACING" in r or "PATTERN" in r for r in v["reasons"]))


class DrawingWithHoles(unittest.TestCase):
    """The drawing has holes but none is positioned: the checks apply and stay NOT MEASURED (needs review)."""

    def test_not_measured_when_the_photo_cannot_support_it(self):
        config.load()
        model = {"features": [dict(kind="hole", id=f"H{i}") for i in range(4)]}
        reg = {"uncertainty_hole_position_mm": 0.1, "uncertainty_edge_mm": 0.2}
        _rows, out, summary = check_pattern(None, model, [], reg, None, {}, (), False)
        st = {r["id"]: r["status"] for r in out}
        self.assertEqual(st, {"SPACING": "NOT MEASURED", "PATTERN": "NOT MEASURED"})
        self.assertEqual(summary["drawing_holes"], 4)


if __name__ == "__main__":
    unittest.main()
