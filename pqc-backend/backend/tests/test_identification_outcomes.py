"""Identification outcomes through the API: an AMBIGUOUS identification is never the basis of a REJECT or a PASS,
and the verdict carries the identification and the product model (Square / Circular).

Uses the harness of test_drawing_library (fake engine returning a REAL stored engine report, photo1 fixture: H17
MISSING, which on its own is a REJECT) and replaces only the identification child."""
import unittest
from unittest import mock

from backend.partvision_backend import drawing_library
from backend.tests import test_drawing_library as _harness


class TestIdentificationOutcomes(unittest.TestCase):
    # the harness of TestLibraryIdentificationApi, without re-running its tests
    fixture = "photo1"
    setUp = _harness.TestLibraryIdentificationApi.setUp
    setUp_base = _harness.TestLibraryIdentificationApi.setUp_base
    tearDown = _harness.TestLibraryIdentificationApi.tearDown
    request = _harness.TestLibraryIdentificationApi.request
    submit = _harness.TestLibraryIdentificationApi.submit
    fake_engine_base = _harness.TestLibraryIdentificationApi.fake_engine_base
    fake_engine = _harness.TestLibraryIdentificationApi.fake_engine

    def outcome(self, status, runner=None):
        async def identify(image_path, drawings, *, timeout_seconds):
            match = drawings[0]
            return {"attempted": True, "method": "automatic_identification", "library_size": len(drawings),
                    "drawing": match, "name": "circular_top.dxf", "status": status, "score": 0.9, "margin": 0.02,
                    "reason": "ambiguous" if status == "ambiguous" else None, "runner_up": runner,
                    "candidates": [], "skipped_by_shape_screen": [],
                    "product_model": {"model": "circular", "label": "Circular model", "face": "top face"}}
        return mock.patch.object(drawing_library, "identify_drawing", new=identify)

    def test_ambiguous_identification_cannot_reject(self):
        with self.outcome("ambiguous", {"drawing": "circular_rear.dxf", "score": 0.88}):
            body = self.submit(drawing=False).json()
        self.assertEqual(body["result_status"], "NEEDS_REVIEW")  # the same report is a REJECT when identified
        v = body["verdict"]
        self.assertEqual(v["identification"]["status"], "ambiguous")
        self.assertTrue(any("identification is ambiguous" in d for d in v["comparison_doubts"]))
        self.assertTrue(any("identification is ambiguous" in r for r in v["reasons"]))

    def test_identified_part_keeps_its_verdict_and_reports_the_product_model(self):
        with self.outcome("identified"):
            body = self.submit(drawing=False).json()
        self.assertEqual(body["result_status"], "REJECT")
        v = body["verdict"]
        self.assertEqual(v["identification"]["product_model"]["model"], "circular")
        self.assertEqual(v["comparison_doubts"], [])
        self.assertIn("not_approved", v["tolerances"])  # every tolerance of the fixture is a default
        self.assertEqual(v["tolerances"]["by_source"].get("parts_library", 0), 0)


if __name__ == "__main__":
    unittest.main()
