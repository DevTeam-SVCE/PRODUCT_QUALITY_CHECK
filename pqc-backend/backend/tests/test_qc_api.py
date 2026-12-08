"""QC verdict, scale source, measurements, History filters and lost-response recovery through the HTTP API.

The engine is replaced by a stand-in that returns a REAL engine report (backend/tests/fixtures/qc_reports) and,
deliberately, a bogus result_status: the API must compute its own verdict and ignore it.
"""
import asyncio
import hashlib
import json
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest import mock

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.partvision_backend import qc
from backend.partvision_backend.api.v1 import API_V1_PREFIX
from backend.partvision_backend.api.v1 import inspections as inspection_routes
from backend.partvision_backend.capture_sessions import CaptureEvidence
from backend.partvision_backend.db.base import Base
from backend.partvision_backend.db.models import Inspection, InspectionFeatureResult
from backend.partvision_backend.db.session import get_db_session
from backend.partvision_backend.main import app
from backend.partvision_backend.processing_service import GeneratedArtifact, ProcessingSuccess, measurement_rows
from backend.partvision_backend.settings import Settings, get_settings
from backend.partvision_backend.storage import FileStorage, get_storage
from backend.tests.test_inspection_submission import DXF_BYTES, JPEG_BYTES, PNG_BYTES


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(_type, _compiler, **_kw):
    return "JSON"


FIXTURES = Path(__file__).parent / "fixtures" / "qc_reports"


class TestQcApi(unittest.TestCase):
    fixture = "photo1"

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.storage = FileStorage(self.root / "storage")
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.settings = Settings(_env_file=None, max_image_upload_bytes=4096, max_drawing_upload_bytes=4096,
                                 max_image_pixels=40, supported_image_extensions=".jpg,.jpeg,.png",
                                 supported_drawing_extensions=".dxf,.json", drawing_library_dir=None)
        self.engine_options = []

        def db_override():
            session = self.factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db_session] = db_override
        app.dependency_overrides[get_storage] = lambda: self.storage
        app.dependency_overrides[get_settings] = lambda: self.settings
        app.state.inspection_semaphore = threading.BoundedSemaphore(2)
        self.tolerance_source_override = None
        for patcher in (mock.patch.object(inspection_routes, "process_inspection", new=self.fake_engine),
                        mock.patch.object(inspection_routes, "get_session_factory", return_value=self.factory)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.temp_dir.cleanup()

    async def fake_engine(self, image_path, drawing_path, options, staging_root, **_kwargs):
        self.engine_options.append(dict(options))
        staging = Path(tempfile.mkdtemp(prefix="qc-api-", dir=staging_root))
        if drawing_path:
            report = json.loads((FIXTURES / f"{self.fixture}.json").read_text())
            if self.tolerance_source_override:
                feature = next(result for result in report["drawing"]["results"] if result["id"] == "H1")
                feature.update(
                    tol_source=self.tolerance_source_override[0],
                    pos_tol_source=self.tolerance_source_override[1],
                )
        else:
            report = {"profile": "inspect", "dims_px": {"outer_d": 812.5}, "holes": [{}, {}], "warnings": []}
        report["result_status"] = "PASS"  # a bogus engine verdict: must be ignored
        if options.get("mm_per_px"):
            report["mm_per_px"], report["scale_from"] = options["mm_per_px"], "calibration (--mm-per-px)"
        body = json.dumps(report).encode()
        path = staging / "inspection_report.json"
        path.write_bytes(body)
        artifact = GeneratedArtifact(name=path.name, kind="REPORT_JSON", media_type="application/json", path=path,
                                     size_bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        counts = (report.get("drawing") or {}).get("status_counts")
        return ProcessingSuccess(report=report, profile=report.get("profile"), result_status=None,
                                 summary=counts or {"warnings_count": 0}, measurements=measurement_rows(report),
                                 artifacts=(artifact,), staging_dir=staging)

    def request(self, method, path, **kwargs):
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
                return await c.request(method, path, **kwargs)
        return asyncio.run(run())

    def submit(self, drawing=True, data=None, image=("part.jpg", JPEG_BYTES, "image/jpeg")):
        files = {"image": image}
        if drawing:
            files["drawing"] = ("part.dxf", DXF_BYTES, "application/dxf")
        return self.request("POST", f"{API_V1_PREFIX}/inspections", files=files, data=data or {})

    def add_legacy_inspection(self):
        """A completed inspection stored before verdicts existed (result_status NULL)."""
        legacy_id = uuid.uuid4()
        with self.factory.begin() as session:
            session.add(Inspection(id=legacy_id, status="COMPLETED", profile="drawing", options={},
                                   summary={"OK": 1}))
            session.add(InspectionFeatureResult(inspection_id=legacy_id, feature_id="H1", kind="hole", status="OK",
                                                nominal_size=5.0, details={"id": "H1", "status": "OK",
                                                                           "position_dev_mm": 0.1}))
        return legacy_id

    # ------------------------------------------------------------------------------------------------------

    def test_drawing_inspection_verdict_is_computed_by_backend_and_persisted(self):
        response = self.submit()
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["result_status"], "REJECT")  # not the engine's bogus "PASS"
        self.assertEqual(body["verdict"]["rule_version"], qc.RULE_VERSION)
        self.assertTrue(any(r.startswith("H17:") for r in body["verdict"]["reasons"]))
        self.assertEqual(body["scale"]["source"], "drawing_fit")
        self.assertEqual(body["scale"]["units"]["feature_results"], "mm (drawing coordinates)")
        inspection_id = body["inspection_id"]

        status = self.request("GET", f"{API_V1_PREFIX}/inspections/{inspection_id}").json()
        self.assertEqual((status["result_status"], status["scale_source"]), ("REJECT", "drawing_fit"))
        self.assertEqual(status["verdict"]["reasons"], body["verdict"]["reasons"])
        with self.factory() as session:
            row = session.get(Inspection, uuid.UUID(inspection_id))
            self.assertEqual((row.result_status, row.verdict_rule_version), ("REJECT", qc.RULE_VERSION))

    def test_measurements_carry_values_tolerances_sources_and_match_the_immediate_result(self):
        body = self.submit().json()
        page = self.request("GET", f"{API_V1_PREFIX}/inspections/{body['inspection_id']}/measurements",
                            params={"limit": 1000}).json()
        self.assertEqual(page["units"]["nominal_and_measured"], "mm (drawing coordinates)")
        self.assertEqual(page["scale_source"], "drawing_fit")
        rows = {m["feature_id"]: m for m in page["measurements"]}
        # the History view (GET /measurements) shows the same features and statuses as the POST response
        immediate = {m["id"]: m["status"] for m in body["measurements"]}
        self.assertEqual({k: v["status"] for k, v in rows.items()}, immediate)
        self.assertEqual(page["total"], body["total_measurements"])
        h1 = rows["H1"]
        report_h1 = next(r for r in json.loads((FIXTURES / "photo1.json").read_text())["drawing"]["results"]
                         if r["id"] == "H1")
        self.assertEqual(h1["measured"], report_h1["measured"])  # the engine's values, unchanged
        self.assertEqual(h1["position_dev_mm"], report_h1["position_dev_mm"])
        self.assertEqual((h1["tol_mm"], h1["tolerance_source"]), (0.5, "default_experimental"))
        self.assertEqual(
            (h1["size_tolerance_source"], h1["position_tolerance_source"]),
            ("default_experimental", "default_experimental"),
        )
        self.assertEqual(h1["qc_status"], "NOT_CONFIGURED")
        self.assertEqual(rows["H17"]["qc_status"], "CONFIRMED_DEFECT")
        with self.factory() as session:
            stored = session.scalars(select(InspectionFeatureResult).where(
                InspectionFeatureResult.feature_id == "H1")).one()
            self.assertEqual((stored.measured_size, stored.tol_mm, stored.qc_status),
                             (report_h1["measured"]["size"], 0.5, "NOT_CONFIGURED"))

    def test_size_and_position_tolerance_sources_survive_storage_and_history(self):
        self.tolerance_source_override = ("drawing_spec", "default")
        body = self.submit().json()
        immediate = next(item for item in body["measurements"] if item["id"] == "H1")
        self.assertEqual(
            (immediate["size_tolerance_source"], immediate["position_tolerance_source"],
             immediate["tolerance_source"]),
            ("drawing_specification", "default_experimental", "default_experimental"),
        )

        inspection_id = uuid.UUID(body["inspection_id"])
        with self.factory() as session:
            stored = session.scalars(select(InspectionFeatureResult).where(
                InspectionFeatureResult.inspection_id == inspection_id,
                InspectionFeatureResult.feature_id == "H1",
            )).one()
            self.assertEqual(
                (stored.details["tol_source"], stored.details["pos_tol_source"],
                 stored.details["size_tolerance_source"], stored.details["position_tolerance_source"]),
                ("drawing_spec", "default", "drawing_specification", "default_experimental"),
            )

        history = self.request(
            "GET", f"{API_V1_PREFIX}/inspections/{body['inspection_id']}/measurements",
            params={"limit": 1000},
        ).json()
        h1 = next(item for item in history["measurements"] if item["feature_id"] == "H1")
        self.assertEqual(
            (h1["size_tolerance_source"], h1["position_tolerance_source"], h1["tolerance_source"]),
            ("drawing_specification", "default_experimental", "default_experimental"),
        )

    def test_photo_only_is_detection_only_and_reports_pixels(self):
        body = self.submit(drawing=False).json()
        self.assertEqual(body["result_status"], "DETECTION_ONLY")
        self.assertEqual(body["scale"]["source"], "none")
        self.assertFalse(body["scale"]["units"]["image_dims_mm_available"])
        self.assertEqual(body["total_measurements"], 0)

    def test_manual_scale_is_manual_entry_and_never_passes(self):
        body = self.submit(data={"options": json.dumps({"mm_per_px": 0.25})}).json()
        self.assertEqual(body["scale"]["source"], "manual_entry")
        self.assertNotEqual(body["result_status"], "PASS")
        self.assertEqual(self.engine_options[-1]["mm_per_px"], 0.25)

    def test_verified_capture_supplies_the_scale(self):
        sha = hashlib.sha256(JPEG_BYTES).hexdigest()
        evidence = CaptureEvidence("sess1", "cap1", sha, 0.3271, True, "calibrated", 10.0, False, (), 0.1, 0.0)
        manager = mock.Mock()
        manager.verify_capture.side_effect = lambda s, c, digest: (
            (evidence, "") if (s, c, digest) == ("sess1", "cap1", sha) else (None, "not that capture"))
        with mock.patch.object(inspection_routes, "get_capture_manager", return_value=manager):
            body = self.submit(data={"capture_session_id": "sess1", "capture_id": "cap1"}).json()
            self.assertEqual(body["scale"]["source"], "capture_calibration")
            self.assertTrue(body["scale"]["validated"])
            self.assertEqual(self.engine_options[-1]["mm_per_px"], 0.3271)  # engine runs at the capture's scale
            self.assertEqual(body["scale"]["capture"]["part_height_mm"], 10.0)
            # an edited scale, or an image that is not the capture, is a manual entry
            edited = self.submit(data={"capture_session_id": "sess1", "capture_id": "cap1",
                                       "options": json.dumps({"mm_per_px": 0.33})}).json()
            self.assertEqual(edited["scale"]["source"], "manual_entry")
            other = self.submit(data={"capture_session_id": "sess1", "capture_id": "cap1",
                                      "options": json.dumps({"mm_per_px": 0.3271})},
                                image=("other.png", PNG_BYTES, "image/png")).json()
            self.assertEqual(other["scale"]["source"], "manual_entry")
            self.assertFalse(other["scale"]["capture"]["verified"])

    def test_history_filters_use_stored_verdicts_and_keep_legacy_rows(self):
        legacy_id = self.add_legacy_inspection()
        rejected = self.submit().json()["inspection_id"]
        photo_only = self.submit(drawing=False).json()["inspection_id"]

        def ids(**params):
            response = self.request("GET", f"{API_V1_PREFIX}/inspections", params=params)
            self.assertEqual(response.status_code, 200, response.text)
            return {item["inspection_id"] for item in response.json()["inspections"]}

        self.assertEqual(ids(result_status="REJECT"), {rejected})
        self.assertEqual(ids(result_status="DETECTION_ONLY"), {photo_only})
        self.assertEqual(ids(result_status="NOT_EVALUATED"), {str(legacy_id)})
        self.assertEqual(ids(result_status="PASS"), set())
        bad = self.request("GET", f"{API_V1_PREFIX}/inspections", params={"result_status": "PERFECT"})
        self.assertEqual(bad.status_code, 422)
        # the legacy inspection is untouched: no verdict, no back-filled measurements
        legacy = self.request("GET", f"{API_V1_PREFIX}/inspections/{legacy_id}").json()
        self.assertIsNone(legacy["result_status"])
        self.assertIsNone(legacy["verdict"])
        rows = self.request("GET", f"{API_V1_PREFIX}/inspections/{legacy_id}/measurements").json()["measurements"]
        self.assertEqual(len(rows), 1)
        self.assertNotIn("measured", {k for k, v in rows[0].items() if v is not None})
        self.assertIsNone(rows[0]["qc_status"])
        self.assertEqual(rows[0]["position_dev_mm"], 0.1)

    def test_lost_response_recovery_by_client_request_id(self):
        request_id = str(uuid.uuid4())
        first = self.submit(data={"client_request_id": request_id}).json()
        found = self.request("GET", f"{API_V1_PREFIX}/inspections", params={"client_request_id": request_id}).json()
        self.assertEqual([i["inspection_id"] for i in found["inspections"]], [first["inspection_id"]])
        again = self.submit(data={"client_request_id": request_id})
        self.assertEqual((again.status_code, again.json()["error_code"]), (409, "DUPLICATE_SUBMISSION"))
        self.assertIn(first["inspection_id"], again.json()["message"])
        bad = self.submit(data={"client_request_id": "not-a-uuid"})
        self.assertEqual((bad.status_code, bad.json()["error_code"]), (422, "INVALID_CLIENT_REQUEST_ID"))

    def test_photo_only_profile_with_a_drawing_is_refused(self):
        response = self.submit(data={"options": json.dumps({"profile": "inspect"})})
        self.assertEqual((response.status_code, response.json()["error_code"]), (422, "INVALID_OPTIONS"))
        with self.factory() as session:
            self.assertEqual(session.scalars(select(Inspection)).all(), [])


class TestQcApiWrongDrawing(TestQcApi):
    """Same API flow with the photo checked against a wrong drawing: many MISSING, alignment unreliable."""

    fixture = "photo3_wrong_drawing"

    def test_drawing_inspection_verdict_is_computed_by_backend_and_persisted(self):
        body = self.submit().json()
        self.assertEqual(body["result_status"], "NEEDS_REVIEW")
        self.assertFalse(body["verdict"]["alignment"]["reliable"])

    def test_measurements_carry_values_tolerances_sources_and_match_the_immediate_result(self):
        body = self.submit().json()
        page = self.request("GET", f"{API_V1_PREFIX}/inspections/{body['inspection_id']}/measurements",
                            params={"limit": 1000}).json()
        self.assertNotIn("CONFIRMED_DEFECT", {m["qc_status"] for m in page["measurements"]})

    test_history_filters_use_stored_verdicts_and_keep_legacy_rows = None
    test_lost_response_recovery_by_client_request_id = None
    test_verified_capture_supplies_the_scale = None
    test_manual_scale_is_manual_entry_and_never_passes = None
    test_photo_only_is_detection_only_and_reports_pixels = None
    test_photo_only_profile_with_a_drawing_is_refused = None


if __name__ == "__main__":
    unittest.main()
