"""Measurement basis (partvision/qc.py measurement_basis): every inspection states whether its millimetre values
are a calibrated measurement or an image estimate, and never claims validated physical accuracy.

Uses a real engine report (backend/tests/fixtures/qc_reports) for the registration's uncertainty figures."""
import json
import unittest
from pathlib import Path

from backend.partvision_backend import qc
from backend.partvision_backend.api.v1.schemas import ScaleInfo

FIXTURES = Path(__file__).parent / "fixtures" / "qc_reports"
CAPTURE = {"mm_per_px": 0.33, "lens_calibrated": True, "manual": False, "failing_checks_at_capture": [],
           "session_id": "s", "capture_id": "c"}


def report():
    return json.loads((FIXTURES / "photo1.json").read_text())


def basis(options=None, has_drawing=True, capture=None, rep=None):
    _, info = qc.resolve_scale(options or {}, has_drawing, capture, None)
    return qc.finish_scale(info, rep if rep is not None else report())


class MeasurementBasis(unittest.TestCase):
    def test_drawing_fit_is_an_image_estimate(self):
        s = basis()
        b = s["measurement_basis"]
        self.assertEqual(s["source"], qc.SCALE_DRAWING_FIT)
        self.assertEqual(b["kind"], "image_estimate")
        self.assertFalse(b["accuracy_validated"])
        self.assertIn("not physical measurements", b["statement"])
        self.assertIn("drawing", b["statement"])

    def test_manual_scale_is_an_image_estimate(self):
        b = basis(options={"mm_per_px": 0.3})["measurement_basis"]
        self.assertEqual(b["kind"], "image_estimate")
        self.assertIn("manually", b["statement"])

    def test_unvalidated_capture_is_an_image_estimate(self):
        b = basis(capture=dict(CAPTURE, lens_calibrated=False))["measurement_basis"]
        self.assertEqual(b["kind"], "image_estimate")
        self.assertIn("not validated", b["statement"])

    def test_validated_capture_is_calibrated_but_accuracy_not_claimed(self):
        b = basis(capture=CAPTURE)["measurement_basis"]
        self.assertEqual(b["kind"], "calibrated_measurement")
        self.assertFalse(b["accuracy_validated"])
        self.assertIn("has not been established", b["statement"])

    def test_no_scale_is_pixels_only(self):
        b = basis(has_drawing=False, rep={})["measurement_basis"]
        self.assertEqual(b["kind"], "pixels_only")
        self.assertIsNone(b["image_uncertainty_mm"])

    def test_uncertainty_comes_from_the_engine_and_lists_what_it_excludes(self):
        rep = report()
        reg = rep["drawing"]["registration"]
        # the stored fixtures are trimmed reports: the engine's uncertainty figures are set here explicitly (the
        # engine writes them in drawing_check/outline.py)
        reg.update(uncertainty_edge_mm=0.21, uncertainty_hole_position_mm=0.12, uncertainty_hole_size_mm=0.18)
        b = basis(rep=rep)["measurement_basis"]
        self.assertAlmostEqual(b["image_uncertainty_mm"]["edge"], reg["uncertainty_edge_mm"], places=3)
        self.assertIn("lens distortion", b["uncertainty_excludes"])
        # an old report without uncertainty figures: nothing is invented
        old = json.loads((FIXTURES / "legacy_stored_report.json").read_text())
        old.get("drawing", {}).get("registration", {}).pop("uncertainty_edge_mm", None)
        self.assertNotIn("edge", basis(rep=old)["measurement_basis"]["image_uncertainty_mm"] or {})

    def test_api_schema_accepts_it(self):
        s = basis()
        self.assertEqual(ScaleInfo.model_validate(s).measurement_basis.kind, "image_estimate")
        # inspections stored before this field existed still read back
        legacy = {k: v for k, v in s.items() if k != "measurement_basis"}
        self.assertIsNone(ScaleInfo.model_validate(legacy).measurement_basis)


if __name__ == "__main__":
    unittest.main()
