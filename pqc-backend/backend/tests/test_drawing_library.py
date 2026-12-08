"""Parts library: automatic drawing identification through the API, and approved library tolerances.

The API tests reuse the fake engine of test_qc_api (a REAL engine report, fixtures/qc_reports) and replace only
the identification child; the tolerance tests run the real drawing loader on a repository DXF.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.partvision_backend import drawing_library, qc
from backend.partvision_backend.api.v1 import API_V1_PREFIX
from backend.tests.test_qc_api import TestQcApi
from backend.tests.test_inspection_submission import DXF_BYTES

REPO = Path(__file__).resolve().parents[2]
LIBRARY_DXF = REPO / "dxf_files" / "circular_top.dxf"


def broken_child(image_path, drawing_paths, connection):
    connection.close()  # exits without a result


class TestLibraryIdentificationApi(unittest.TestCase):
    fixture = "photo1"
    setUp_base = TestQcApi.setUp
    tearDown = TestQcApi.tearDown
    request = TestQcApi.request
    submit = TestQcApi.submit
    fake_engine_base = TestQcApi.fake_engine

    def setUp(self):
        self.setUp_base()
        self.library = self.root / "library"
        self.library.mkdir()
        (self.library / "flange.dxf").write_bytes(DXF_BYTES)
        (self.library / "flange.part.json").write_text("{}")  # a sidecar is not a drawing
        self.settings.drawing_library_dir = self.library
        self.engine_drawings = []

    async def fake_engine(self, image_path, drawing_path, options, staging_root, **kwargs):
        self.engine_drawings.append(drawing_path)
        self.report_extra = kwargs.get("report_extra")
        return await self.fake_engine_base(image_path, drawing_path, options, staging_root, **kwargs)

    def identified(self, name):
        async def identify(image_path, drawings, *, timeout_seconds):
            self.offered = drawings
            match = next((d for d in drawings if d.name == name), None)
            return {"attempted": True, "method": "automatic_identification", "library_size": len(drawings),
                    "drawing": match, "name": name if match else None, "score": 0.91 if match else 0.2,
                    "margin": 0.3 if match else None, "reason": None if match else "below threshold",
                    "candidates": [{"drawing": "flange.dxf", "score": 0.91 if match else 0.2}]}
        return mock.patch.object(drawing_library, "identify_drawing", new=identify)

    def files(self, inspection_id):
        return self.request("GET", f"{API_V1_PREFIX}/inspections/{inspection_id}/files").json()["files"]

    def test_library_lists_drawings_without_sidecars(self):
        self.assertEqual([p.name for p in drawing_library.list_drawings(self.library)], ["flange.dxf"])
        self.assertEqual(drawing_library.list_drawings(None), [])
        self.assertEqual(drawing_library.list_drawings(self.root / "missing"), [])

    def test_photo_without_drawing_uses_the_identified_library_drawing(self):
        with self.identified("flange.dxf"):
            response = self.submit(drawing=False)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertNotEqual(body["result_status"], "DETECTION_ONLY")  # checked against the drawing
        self.assertEqual(body["result_status"], "REJECT")             # photo1 fixture: H17 missing
        self.assertEqual(self.offered, [(self.library / "flange.dxf").resolve()])
        # the engine runs the library file itself (so its sidecar is found), not an upload copy
        self.assertEqual(Path(self.engine_drawings[-1]), (self.library / "flange.dxf").resolve())
        ident = self.report_extra["drawing_identification"]
        self.assertEqual((ident["matched"], ident["name"], ident["method"]),
                         (True, "flange.dxf", "automatic_identification"))
        self.assertNotIn("drawing", ident)  # no filesystem path leaves the backend
        drawings = [f for f in self.files(body["inspection_id"]) if f["kind"] == "SOURCE_DRAWING"]
        self.assertEqual([f["original_filename"] for f in drawings], ["flange.dxf"])
        self.assertEqual(drawings[0]["size_bytes"], len(DXF_BYTES))

    def test_unidentified_part_stays_detection_only_and_says_why(self):
        with self.identified("unknown.dxf"):
            body = self.submit(drawing=False).json()
        self.assertEqual(body["result_status"], "DETECTION_ONLY")
        self.assertIsNone(self.engine_drawings[-1])
        self.assertTrue(any("not identified in the drawing library" in r for r in body["verdict"]["reasons"]))
        self.assertEqual([f["kind"] for f in self.files(body["inspection_id"])], ["SOURCE_IMAGE", "REPORT_JSON"])

    def test_explicit_photo_only_profile_skips_identification(self):
        async def never(*_args, **_kwargs):
            raise AssertionError("identification must not run for profile=inspect")
        with mock.patch.object(drawing_library, "identify_drawing", new=never):
            body = self.submit(drawing=False, data={"options": json.dumps({"profile": "inspect"})}).json()
        self.assertEqual(body["result_status"], "DETECTION_ONLY")

    def test_uploaded_copy_of_a_library_drawing_runs_from_the_library(self):
        async def never(*_args, **_kwargs):
            raise AssertionError("an uploaded drawing is never replaced by identification")
        with mock.patch.object(drawing_library, "identify_drawing", new=never):
            body = self.submit(drawing=True).json()
        self.assertEqual(Path(self.engine_drawings[-1]), (self.library / "flange.dxf").resolve())
        self.assertEqual(self.report_extra["drawing_identification"]["method"], "uploaded_library_drawing")
        self.assertEqual(body["result_status"], "REJECT")

    def test_identification_failure_never_fails_the_inspection(self):
        library = drawing_library.list_drawings(self.library)
        import asyncio
        import threading
        result = asyncio.run(asyncio.to_thread(
            drawing_library._identify_spawned, self.root / "x.jpg", library, 30, threading.Event(),
            child_target=broken_child))
        self.assertFalse(result["ok"])


class TestLibraryTolerances(unittest.TestCase):
    """A NAME.part.json sidecar with approved tolerances makes them parts_library (approved) tolerances."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.dxf = self.dir / "circular_top.dxf"
        shutil.copyfile(LIBRARY_DXF, self.dxf)

    def tearDown(self):
        self.temp.cleanup()

    def load(self, sidecar=None, tol=None):
        from partvision import drawing as dwg
        from partvision.partmeta import part_meta
        if sidecar is not None:
            (self.dir / "circular_top.part.json").write_text(json.dumps(sidecar))
        model = dwg.load(str(self.dxf), tol, None, default_source="request")[0]
        dwg.apply_library_tolerances(model, part_meta(str(self.dxf)))
        return model

    def test_without_sidecar_dxf_tolerances_stay_default(self):
        model = self.load()
        self.assertEqual({f["tol_source"] for f in model["features"]}, {"default"})

    def test_sidecar_tolerances_are_parts_library_and_approved(self):
        model = self.load({"tolerance_mm": 0.3, "position_tolerance_mm": 0.4,
                           "feature_tolerances": {"H1": {"tol": 0.1}}})
        h1 = next(f for f in model["features"] if f["id"] == "H1")
        h2 = next(f for f in model["features"] if f["id"] == "H2")
        self.assertEqual((h1["tol"], h1["tol_source"], h1["pos_tol"], h1["pos_tol_source"]),
                         (0.1, "parts_library", 0.4, "parts_library"))
        self.assertEqual((h2["tol"], h2["pos_tol"]), (0.3, 0.4))
        self.assertEqual(model["outline"]["tol_source"], "parts_library")
        self.assertEqual(qc.feature_tolerance_source(h1), qc.TOL_PARTS_LIBRARY)
        self.assertIn(qc.feature_tolerance_source(h1), qc.APPROVED_TOLERANCE_SOURCES)

    def test_explicit_request_tolerance_is_an_override_not_an_approval(self):
        model = self.load({"tolerance_mm": 0.3}, tol=0.8)
        self.assertEqual({f["tol_source"] for f in model["features"]}, {"request"})

    def test_invalid_sidecar_tolerance_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.load({"tolerance_mm": -1})

    def test_approved_ok_feature_is_verified(self):
        result = {"id": "H1", "kind": "hole", "status": "OK", "dimension_check": "OK", "detected": True,
                  "tol_source": "parts_library", "pos_tol_source": "parts_library"}
        report = {"drawing": {"results": [result]},
                  "alignment_assessment": {"evaluated": True, "reliable": True}}
        scale = {"source": "capture_calibration", "validated": True, "independent": True}
        verdict = qc.evaluate(report, has_drawing=True, scale=scale)
        self.assertEqual(verdict["features"][0]["qc_status"], "VERIFIED")
        self.assertEqual(verdict["verdict"], "PASS")


if __name__ == "__main__":
    unittest.main()


class TestChamferCircleQc(unittest.TestCase):
    def evaluate(self, hole_status, hole_dim):
        results = [
            {"id": "H2", "kind": "hole", "status": hole_status, "dimension_check": hole_dim, "detected": True,
             "tol_source": "parts_library", "pos_tol_source": "parts_library"},
            {"id": "RING3", "kind": "ring", "status": "NOT MEASURED", "of_hole": "H2"},
        ]
        report = {"drawing": {"results": results}, "alignment_assessment": {"evaluated": True, "reliable": True}}
        scale = {"source": "capture_calibration", "validated": True, "independent": True}
        return qc.evaluate(report, has_drawing=True, scale=scale)

    def test_chamfer_circle_of_a_verified_hole_is_verified(self):
        v = self.evaluate("OK", "OK")
        self.assertEqual(v["features"][1]["qc_status"], "VERIFIED")
        self.assertEqual(v["verdict"], "PASS")

    def test_chamfer_circle_of_an_unverified_hole_needs_review_and_is_no_second_defect(self):
        v = self.evaluate("MISSING", "MISSING")
        self.assertEqual(v["verdict"], "REJECT")
        self.assertEqual([f["feature_id"] for f in v["features"] if f["qc_status"] == "CONFIRMED_DEFECT"], ["H2"])
        self.assertEqual(v["features"][1]["qc_status"], "NEEDS_REVIEW")

    def test_unlinked_ring_still_needs_review(self):
        report = {"drawing": {"results": [{"id": "RING1", "kind": "ring", "status": "NOT MEASURED"}]},
                  "alignment_assessment": {"evaluated": True, "reliable": True}}
        v = qc.evaluate(report, has_drawing=True, scale={"source": "capture_calibration", "validated": True})
        self.assertEqual(v["features"][0]["qc_status"], "NEEDS_REVIEW")
