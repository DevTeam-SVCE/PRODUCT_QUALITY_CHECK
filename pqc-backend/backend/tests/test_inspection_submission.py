import asyncio
import hashlib
import json
from io import BytesIO
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
import os
import time
from unittest import mock

import httpx
from PIL import Image
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.partvision_backend.api.v1 import API_V1_PREFIX
from backend.partvision_backend.api.v1 import inspections as inspection_routes
from backend.partvision_backend.db.base import Base
from backend.partvision_backend.db.models import File, Inspection, InspectionFeatureResult
from backend.partvision_backend.db.session import get_db_session
from backend.partvision_backend.main import app
from backend.partvision_backend.processing_service import GeneratedArtifact, ProcessingSuccess, measurement_rows
from backend.partvision_backend.settings import Settings, get_settings
from backend.partvision_backend.storage import FileStorage, get_storage


@compiles(JSONB, "sqlite")
def compile_jsonb_for_sqlite(_type, _compiler, **_kw):
    return "JSON"


def make_image(image_format, size=(4, 4)):
    output = BytesIO()
    Image.new("RGB", size, (50, 100, 150)).save(output, format=image_format)
    return output.getvalue()


PNG_BYTES = make_image("PNG")
JPEG_BYTES = make_image("JPEG")
DXF_BYTES = b"0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n"
JSON_DRAWING = b'{"outline":{"type":"rect","length":90,"width":56}}'
STEP_BYTES = b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;"


class TestInspectionSubmission(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.storage = FileStorage(self.root / "storage")
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.settings = Settings(
            _env_file=None,
            max_image_upload_bytes=4096,
            max_drawing_upload_bytes=4096,
            max_image_pixels=40,
            supported_image_extensions=".jpg,.jpeg,.png",
            supported_drawing_extensions=".dxf,.json,.step,.stp",
            drawing_library_dir=None,
        )

        def db_override():
            session = self.factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db_session] = db_override
        app.dependency_overrides[get_storage] = lambda: self.storage
        app.dependency_overrides[get_settings] = lambda: self.settings
        self.processing_patch = mock.patch.object(
            inspection_routes, "process_inspection", new=self.fake_process_inspection
        )
        self.processing_patch.start()
        app.state.inspection_semaphore = threading.BoundedSemaphore(
            self.settings.max_concurrent_inspections
        )
        self.session_factory_patch = mock.patch.object(
            inspection_routes, "get_session_factory", return_value=self.factory
        )
        self.session_factory_patch.start()

    def tearDown(self):
        self.session_factory_patch.stop()
        self.processing_patch.stop()
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.temp_dir.cleanup()

    async def fake_process_inspection(
        self, image_path, drawing_path, options, staging_root, **_kwargs
    ):
        staging_dir = Path(tempfile.mkdtemp(prefix="test-inspection-", dir=staging_root))
        report = {
            "profile": options.get("profile", "auto"),
            "result_status": "ENGINE_RESULT",
            "drawing": {
                "file": Path(drawing_path).name if drawing_path else None,
                "status_counts": {"OK": 1},
                "results": [{
                    "id": "H1",
                    "kind": "hole",
                    "status": "OK",
                    "nominal": {"x": 1.0, "y": 2.0, "d": 3.0},
                    "measured": {"x": 1.1, "y": 2.1, "size": 2.9},
                }] if drawing_path else [],
            },
            "warnings": [],
            "source_files": {
                "image": Path(image_path).name,
                **({"drawing": Path(drawing_path).name} if drawing_path else {}),
            },
        }
        artifact_specs = (
            ("inspection_report.json", "REPORT_JSON", "application/json", json.dumps(report).encode()),
            ("inspection_measurements.csv", "MEASUREMENTS_CSV", "text/csv", b"feature,status\nH1,OK\n"),
        )
        artifacts = []
        for name, kind, media_type, contents in artifact_specs:
            path = staging_dir / name
            path.write_bytes(contents)
            artifacts.append(GeneratedArtifact(
                name=name,
                kind=kind,
                media_type=media_type,
                path=path,
                size_bytes=len(contents),
                sha256=hashlib.sha256(contents).hexdigest(),
            ))
        return ProcessingSuccess(
            report=report,
            profile=report["profile"],
            result_status=report["result_status"],
            summary=report["drawing"]["status_counts"] if drawing_path else {"warnings_count": 0},
            measurements=measurement_rows(report),
            artifacts=tuple(artifacts),
            staging_dir=staging_dir,
        )

    def post(self, files=None, data=None):
        async def make_request():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                return await client.post(f"{API_V1_PREFIX}/inspections", files=files, data=data)

        return asyncio.run(make_request())

    def get(self, path):
        async def make_request():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                return await client.get(path)

        return asyncio.run(make_request())

    def inspections(self):
        with self.factory() as session:
            return list(session.scalars(select(Inspection)).all())

    def file_records(self):
        with self.factory() as session:
            return list(session.scalars(select(File)).all())

    def saved_uploads(self):
        return [path for path in self.storage.root.rglob("*") if path.is_file()]

    def assert_error(self, response, status_code, error_code):
        self.assertEqual(response.status_code, status_code)
        self.assertEqual(response.json()["error_code"], error_code)
        self.assertIn("message", response.json())
        self.assertNotIn("detail", response.json())

    def test_image_only_submission_runs_synchronously_and_persists_result_and_file(self):
        response = self.post(files={"image": ("part.PNG", PNG_BYTES, "text/plain")})

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["status"], "COMPLETED")
        # the fake engine injects result_status "ENGINE_RESULT": the backend never trusts it; photo-only
        # inspections are DETECTION_ONLY
        self.assertEqual(result["result_status"], "DETECTION_ONLY")
        self.assertEqual(result["verdict"]["verdict"], "DETECTION_ONLY")
        self.assertEqual(result["scale"]["source"], "none")
        inspection_id = uuid.UUID(result["inspection_id"])
        self.assertEqual(result["status_url"], f"{API_V1_PREFIX}/inspections/{inspection_id}")
        self.assertEqual(result["report_url"], f"{API_V1_PREFIX}/inspections/{inspection_id}/report")
        self.assertTrue(result["created_at"].endswith("Z") or "+" in result["created_at"])
        inspections = self.inspections()
        records = self.file_records()
        self.assertEqual(len(inspections), 1)
        self.assertEqual(inspections[0].status, "COMPLETED")
        self.assertEqual({item.kind for item in records}, {"SOURCE_IMAGE", "REPORT_JSON", "MEASUREMENTS_CSV"})
        source = next(item for item in records if item.kind == "SOURCE_IMAGE")
        self.assertEqual(source.original_filename, "part.PNG")
        self.assertEqual(source.media_type, "image/png")
        self.assertEqual(source.extension, ".png")
        self.assertEqual(source.size_bytes, len(PNG_BYTES))
        self.assertEqual(source.sha256, hashlib.sha256(PNG_BYTES).hexdigest())
        self.assertEqual(self.storage.resolve(source.storage_key).read_bytes(), PNG_BYTES)
        self.assertNotIn(str(self.storage.root), response.text)
        self.assertNotIn("storage_key", response.text)

    def test_status_history_file_metadata_and_file_content_endpoints(self):
        submitted = self.post(files={"image": ("part.PNG", PNG_BYTES, "image/png")})
        inspection_id = uuid.UUID(submitted.json()["inspection_id"])

        status = self.get(f"{API_V1_PREFIX}/inspections/{inspection_id}")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["status"], "COMPLETED")
        self.assertNotIn("storage_key", status.text)

        history = self.get(f"{API_V1_PREFIX}/inspections?limit=10&offset=0&status=COMPLETED")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()["total"], 1)
        self.assertEqual(history.json()["inspections"][0]["inspection_id"], str(inspection_id))

        file_record = self.file_records()[0]
        metadata = self.get(f"{API_V1_PREFIX}/inspections/{inspection_id}/files")
        self.assertEqual(metadata.status_code, 200)
        self.assertEqual(metadata.json()["files"][0]["file_id"], str(file_record.id))
        self.assertNotIn("storage_key", metadata.text)
        self.assertNotIn(str(self.storage.root), metadata.text)

        content = self.get(
            f"{API_V1_PREFIX}/inspections/{inspection_id}/files/{file_record.id}/content"
        )
        self.assertEqual(content.status_code, 200)
        self.assertEqual(content.content, PNG_BYTES)

        mismatch = self.get(
            f"{API_V1_PREFIX}/inspections/{uuid.uuid4()}/files/{file_record.id}/content"
        )
        self.assertEqual(mismatch.status_code, 404)

    def test_report_and_measurements_are_unavailable_while_processing(self):
        inspection_id = uuid.uuid4()
        with self.factory.begin() as session:
            session.add(Inspection(id=inspection_id, status="PROCESSING", options={}))
        report = self.get(f"{API_V1_PREFIX}/inspections/{inspection_id}/report")
        measurements = self.get(f"{API_V1_PREFIX}/inspections/{inspection_id}/measurements")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["error_code"], "REPORT_NOT_READY")
        self.assertEqual(measurements.status_code, 409)

    def test_completed_report_and_persisted_feature_measurements_are_returned(self):
        submitted = self.post(files={
            "image": ("part.png", PNG_BYTES, "image/png"),
            "drawing": ("drawing.json", JSON_DRAWING, "application/json"),
        })
        inspection_id = uuid.UUID(submitted.json()["inspection_id"])

        report = self.get(f"{API_V1_PREFIX}/inspections/{inspection_id}/report")
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.json()["report"]["drawing"]["results"][0]["id"], "H1")
        measurements = self.get(f"{API_V1_PREFIX}/inspections/{inspection_id}/measurements")
        self.assertEqual(measurements.status_code, 200)
        self.assertEqual(measurements.json()["measurements"][0]["feature_id"], "H1")
        self.assertEqual(measurements.json()["total"], 1)

    def test_completed_report_and_measurements_obey_configured_response_limits(self):
        inspection_id = uuid.uuid4()
        token = uuid.uuid4()
        report_path = self.storage.artifact_staging_dir(inspection_id, token) / "inspection_report.json"
        report_path.write_text('{"large":"payload"}', encoding="utf-8")
        with self.factory.begin() as session:
            session.add(Inspection(id=inspection_id, status="COMPLETED", options={}))
            session.add(File(
                inspection_id=inspection_id,
                kind="REPORT_JSON",
                storage_key=self.storage.storage_key(report_path),
                original_filename="inspection_report.json",
                media_type="application/json",
                extension=".json",
                size_bytes=report_path.stat().st_size,
                sha256=hashlib.sha256(report_path.read_bytes()).hexdigest(),
            ))
            session.add_all(
                InspectionFeatureResult(
                    inspection_id=inspection_id,
                    feature_id=feature_id,
                    status="OK",
                    details={"id": feature_id, "status": "OK"},
                )
                for feature_id in ("H1", "H2")
            )
        self.settings = self.settings.model_copy(update={
            "max_report_response_bytes": 5,
            "max_measurement_response_records": 1,
        })

        report = self.get(f"{API_V1_PREFIX}/inspections/{inspection_id}/report")
        measurements = self.get(f"{API_V1_PREFIX}/inspections/{inspection_id}/measurements")
        self.assert_error(report, 413, "REPORT_TOO_LARGE")
        self.assertEqual(measurements.status_code, 200)
        self.assertEqual(len(measurements.json()["measurements"]), 1)
        self.assertEqual(measurements.json()["total"], 2)

    def test_image_with_drawing_and_options(self):
        response = self.post(
            files={
                "image": ("part.jpg", JPEG_BYTES, "application/octet-stream"),
                "drawing": ("part.dxf", DXF_BYTES, "text/plain"),
            },
            data={"options": '{"profile":"drawing","tol":0.2}'},
        )

        self.assertEqual(response.status_code, 200)
        records = sorted(self.file_records(), key=lambda record: record.kind)
        self.assertEqual(
            {record.kind for record in records},
            {"SOURCE_DRAWING", "SOURCE_IMAGE", "REPORT_JSON", "MEASUREMENTS_CSV"},
        )
        inspection = self.inspections()[0]
        self.assertEqual(inspection.options, {"profile": "drawing", "tol": 0.2})
        self.assertEqual(inspection.profile, "drawing")
        self.assertEqual({record.sha256 for record in records if record.kind.startswith("SOURCE_")}, {
            hashlib.sha256(JPEG_BYTES).hexdigest(),
            hashlib.sha256(DXF_BYTES).hexdigest(),
        })

    def test_json_drawing_content_is_accepted(self):
        response = self.post(
            files={
                "image": ("part.jpg", JPEG_BYTES, "image/jpeg"),
                "drawing": ("drawing.json", JSON_DRAWING, "application/octet-stream"),
            }
        )
        self.assertEqual(response.status_code, 200)

    def test_step_drawings_are_rejected_explicitly_and_never_run_photo_only(self):
        for filename in ("drawing.stp", "PART.STEP"):
            with self.subTest(filename=filename):
                response = self.post(
                    files={
                        "image": ("part.jpg", JPEG_BYTES, "image/jpeg"),
                        "drawing": (filename, STEP_BYTES, "model/step"),
                    }
                )
                self.assert_error(response, 415, "STEP_NOT_SUPPORTED")
                self.assertIn("STEP", response.json()["message"])
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.file_records(), [])

    def test_processing_failure_is_persisted_and_dependency_maps_to_503(self):
        async def fail_processing(*_args, **_kwargs):
            from backend.partvision_backend.processing_service import ProcessingFailure, ProcessingFailureCode

            return ProcessingFailure(
                ProcessingFailureCode.DEPENDENCY_MISSING,
                "Optional STEP dependency missing.",
            )

        with mock.patch.object(inspection_routes, "process_inspection", new=fail_processing):
            response = self.post(files={
                "image": ("part.png", PNG_BYTES, "image/png"),
                "drawing": ("part.json", JSON_DRAWING, "application/json"),
            })
        self.assert_error(response, 503, "INSPECTION_DEPENDENCY_UNAVAILABLE")
        inspection = self.inspections()[0]
        self.assertEqual(inspection.status, "FAILED")
        self.assertEqual(inspection.error_code, "DEPENDENCY_MISSING")
        self.assertEqual({item.kind for item in self.file_records()}, {"SOURCE_IMAGE", "SOURCE_DRAWING"})

    def test_engine_rejection_returns_the_engine_reason_without_paths(self):
        async def reject(*_args, **_kwargs):
            from backend.partvision_backend.processing_service import ProcessingFailure, ProcessingFailureCode

            return ProcessingFailure(
                ProcessingFailureCode.ENGINE_REJECTED_INPUT,
                "The inspection engine could not process the submitted input.",
                "No closed outline found in the drawing /srv/pqc/data/uploads/abc/drawing.dxf.",
            )

        with mock.patch.object(inspection_routes, "process_inspection", new=reject):
            response = self.post(files={
                "image": ("part.png", PNG_BYTES, "image/png"),
                "drawing": ("part.json", JSON_DRAWING, "application/json"),
            })
        self.assert_error(response, 422, "INSPECTION_INPUT_INVALID")
        message = response.json()["message"]
        self.assertIn("No closed outline found in the drawing", message)
        self.assertNotIn("/srv/pqc", message)
        self.assertEqual(self.inspections()[0].status, "FAILED")

    def test_processing_timeout_maps_to_504_and_persists_failure(self):
        async def time_out(*_args, **_kwargs):
            from backend.partvision_backend.processing_service import ProcessingFailure, ProcessingFailureCode

            return ProcessingFailure(
                ProcessingFailureCode.PROCESSING_TIMEOUT,
                "Processing exceeded time limit.",
            )

        with mock.patch.object(inspection_routes, "process_inspection", new=time_out):
            response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")})
        self.assert_error(response, 504, "INSPECTION_TIMEOUT")
        self.assertEqual(self.inspections()[0].status, "FAILED")
        self.assertEqual(self.inspections()[0].error_code, "PROCESSING_TIMEOUT")

    def test_concurrency_limit_rejects_without_staging_uploads(self):
        permits = self.settings.max_concurrent_inspections
        self.assertEqual(sum(
            app.state.inspection_semaphore.acquire(blocking=False) for _ in range(permits)
        ), permits)
        try:
            response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")})
        finally:
            for _ in range(permits):
                app.state.inspection_semaphore.release()
        self.assert_error(response, 429, "INSPECTION_CAPACITY_REACHED")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_deeply_nested_json_is_rejected_and_all_upload_state_is_cleaned(self):
        nested_json = b"[" * 1200 + b"0" + b"]" * 1200
        response = self.post(files={
            "image": ("part.png", PNG_BYTES, "image/png"),
            "drawing": ("deep.json", nested_json, "application/json"),
        })

        self.assert_error(response, 422, "INVALID_FILE_CONTENT")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.file_records(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_unexpected_json_parser_error_is_standardized_and_cleans_uploads(self):
        with mock.patch.object(inspection_routes.json, "load", side_effect=RuntimeError("parser failure")):
            response = self.post(files={
                "image": ("part.png", PNG_BYTES, "image/png"),
                "drawing": ("drawing.json", JSON_DRAWING, "application/json"),
            })

        self.assert_error(response, 422, "INVALID_FILE_CONTENT")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.file_records(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_missing_image_is_rejected(self):
        response = self.post()
        self.assert_error(response, 422, "IMAGE_REQUIRED")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_non_file_image_field_uses_standard_error_envelope(self):
        response = self.post(files={"image": (None, "not an uploaded file")})
        self.assert_error(response, 422, "VALIDATION_ERROR")

    def test_unsupported_image_and_drawing_extensions_are_rejected(self):
        image_response = self.post(files={"image": ("part.gif", b"GIF89a", "image/gif")})
        self.assert_error(image_response, 415, "UNSUPPORTED_FILE_TYPE")

        drawing_response = self.post(
            files={
                "image": ("part.png", PNG_BYTES, "image/png"),
                "drawing": ("drawing.pdf", b"%PDF-1.7", "application/pdf"),
            }
        )
        self.assert_error(drawing_response, 415, "UNSUPPORTED_FILE_TYPE")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_oversized_image_and_drawing_are_rejected_and_cleaned(self):
        large_image = PNG_BYTES + b"x" * 5000
        image_response = self.post(files={"image": ("part.png", large_image, "image/png")})
        self.assert_error(image_response, 413, "FILE_TOO_LARGE")
        self.assertEqual(self.saved_uploads(), [])

        drawing_response = self.post(
            files={
                "image": ("part.jpg", JPEG_BYTES, "image/jpeg"),
                "drawing": ("drawing.dxf", DXF_BYTES + b"x" * 5000, "application/dxf"),
            }
        )
        self.assert_error(drawing_response, 413, "FILE_TOO_LARGE")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_empty_and_invalid_content_are_rejected(self):
        empty_response = self.post(files={"image": ("part.png", b"", "image/png")})
        self.assert_error(empty_response, 422, "INVALID_FILE_CONTENT")

        invalid_response = self.post(files={"image": ("part.png", b"not a PNG", "image/png")})
        self.assert_error(invalid_response, 422, "INVALID_FILE_CONTENT")

        drawing_response = self.post(
            files={
                "image": ("part.jpg", JPEG_BYTES, "image/jpeg"),
                "drawing": ("drawing.json", b'{"not_outline": true}', "application/json"),
            }
        )
        self.assert_error(drawing_response, 422, "INVALID_FILE_CONTENT")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_truncated_corrupt_invalid_dimension_and_oversized_images_are_rejected(self):
        cases = (
            ("truncated.png", PNG_BYTES[:-12], "INVALID_FILE_CONTENT"),
            ("corrupt.jpg", b"\xff\xd8\xffnot-a-decodable-jpeg\xff\xd9", "INVALID_FILE_CONTENT"),
            ("truncated.jpg", JPEG_BYTES[:-20], "INVALID_FILE_CONTENT"),
            ("zero-width.png", PNG_BYTES[:16] + b"\x00\x00\x00\x00" + PNG_BYTES[20:], "INVALID_FILE_CONTENT"),
            ("too-many-pixels.png", make_image("PNG", (7, 6)), "IMAGE_PIXEL_LIMIT_EXCEEDED"),
        )
        for filename, body, error_code in cases:
            with self.subTest(filename=filename):
                response = self.post(files={"image": (filename, body, "application/octet-stream")})
                self.assert_error(response, 413 if error_code == "IMAGE_PIXEL_LIMIT_EXCEEDED" else 422, error_code)
                self.assertEqual(self.inspections(), [])
                self.assertEqual(self.saved_uploads(), [])

    def test_profile_drawing_requires_a_drawing(self):
        response = self.post(
            files={"image": ("part.png", PNG_BYTES, "image/png")},
            data={"options": '{"profile":"drawing"}'},
        )
        self.assert_error(response, 422, "INVALID_OPTIONS")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_numeric_options_have_service_bounds(self):
        response = self.post(
            files={"image": ("part.png", PNG_BYTES, "image/png")},
            data={"options": '{"tol":1001}'},
        )
        self.assert_error(response, 422, "INVALID_OPTIONS")
        self.assertEqual(self.inspections(), [])

    def test_malformed_and_unsupported_options_are_rejected(self):
        for options in (
            "{",
            '{"tol":-1}',
            '{"config":"C:\\\\private\\\\config.json"}',
            '{"known_mm":["bore=NaN"]}',
            '{"pockets":"1,2,-3"}',
            "[]",
        ):
            with self.subTest(options=options):
                response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")}, data={"options": options})
                self.assert_error(response, 422, "INVALID_OPTIONS")
                self.assertEqual(self.inspections(), [])
                self.assertEqual(self.saved_uploads(), [])

    def test_database_failure_rolls_back_records_and_removes_uploads(self):
        def fail_before_commit(_session):
            raise SQLAlchemyError("simulated commit failure")

        event.listen(self.factory.class_, "before_commit", fail_before_commit)
        try:
            response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")})
        finally:
            event.remove(self.factory.class_, "before_commit", fail_before_commit)
        self.assert_error(response, 500, "DATABASE_PERSISTENCE_FAILED")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.file_records(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_flush_failure_rolls_back_records_and_removes_uploads(self):
        def fail_before_flush(_session, _flush_context, _instances):
            raise SQLAlchemyError("simulated flush failure")

        event.listen(self.factory.class_, "before_flush", fail_before_flush)
        try:
            response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")})
        finally:
            event.remove(self.factory.class_, "before_flush", fail_before_flush)
        self.assert_error(response, 500, "DATABASE_PERSISTENCE_FAILED")
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.file_records(), [])
        self.assertEqual(self.saved_uploads(), [])

    def test_commit_error_with_confirmed_commit_preserves_files_and_returns_result(self):
        def fail_after_commit(_session):
            raise SQLAlchemyError("simulated lost commit acknowledgement")

        event.listen(self.factory.class_, "after_commit", fail_after_commit)
        try:
            response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")})
        finally:
            event.remove(self.factory.class_, "after_commit", fail_after_commit)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.inspections()), 1)
        self.assertEqual(len(self.file_records()), 3)
        self.assertEqual(len(self.saved_uploads()), 3)

    def test_unverified_commit_outcome_preserves_uploads(self):
        uncertain_factory = mock.Mock()
        uncertain_factory.begin.side_effect = SQLAlchemyError("database unavailable")
        uncertain_factory.side_effect = SQLAlchemyError("database unavailable")
        with mock.patch.object(inspection_routes, "get_session_factory", return_value=uncertain_factory):
            response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")})
        self.assert_error(response, 500, "DATABASE_OUTCOME_UNCERTAIN")
        self.assertGreater(len(self.saved_uploads()), 0)
        self.assertEqual(self.inspections(), [])

    def test_storage_failure_is_reported_without_database_records(self):
        class FailingStorage(FileStorage):
            def upload_path(self, inspection_id, filename):
                raise OSError("private filesystem path details")

        app.dependency_overrides[get_storage] = lambda: FailingStorage(self.root / "failing-storage")
        response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")})
        self.assert_error(response, 500, "STORAGE_FAILURE")
        self.assertNotIn(str(self.root), response.text)
        self.assertEqual(self.inspections(), [])
        self.assertEqual(self.file_records(), [])

    def test_storage_initialization_failure_uses_standard_error_envelope(self):
        from backend.partvision_backend.storage import StorageError

        def fail_storage():
            raise StorageError("internal path should not be exposed")

        app.dependency_overrides[get_storage] = fail_storage
        response = self.post(files={"image": ("part.png", PNG_BYTES, "image/png")})
        self.assert_error(response, 500, "STORAGE_FAILURE")
        self.assertNotIn("internal path", response.text)

    def test_windows_path_in_filename_is_metadata_only(self):
        response = self.post(files={"image": (r"C:\private\part.png", PNG_BYTES, "image/png")})
        self.assertEqual(response.status_code, 200)
        record = self.file_records()[0]
        self.assertEqual(record.original_filename, "part.png")
        self.assertNotIn("private", record.original_filename)

    def test_orphan_recovery_removes_only_stale_uncommitted_uploads(self):
        inspection_id = uuid.uuid4()
        self.storage.begin_upload(inspection_id)
        path = self.storage.upload_path(inspection_id, "part.png")
        with self.storage.open_upload(inspection_id, path) as output:
            output.write(PNG_BYTES)
        old_time = time.time() - 3600
        os.utime(self.storage.uploads_dir(inspection_id) / ".uploading", (old_time, old_time))

        result = self.storage.recover_abandoned_uploads(
            self.factory,
            older_than=timedelta(seconds=1),
            now=datetime.now(timezone.utc),
        )
        self.assertEqual(result["removed"], 1)
        self.assertFalse(path.exists())
        self.assertFalse((self.storage.root / str(inspection_id)).exists())

    def test_orphan_recovery_preserves_files_for_committed_inspections(self):
        inspection_id = uuid.uuid4()
        self.storage.begin_upload(inspection_id)
        path = self.storage.upload_path(inspection_id, "part.png")
        with self.storage.open_upload(inspection_id, path) as output:
            output.write(PNG_BYTES)
        old_time = time.time() - 3600
        os.utime(self.storage.uploads_dir(inspection_id) / ".uploading", (old_time, old_time))
        with self.factory.begin() as session:
            session.add(Inspection(id=inspection_id, status="PROCESSING", options={}))

        result = self.storage.recover_abandoned_uploads(
            self.factory,
            older_than=timedelta(seconds=1),
            now=datetime.now(timezone.utc),
        )
        self.assertEqual(result["preserved"], 1)
        self.assertTrue(path.exists())

    def test_orphan_recovery_preserves_files_when_database_cannot_be_checked(self):
        inspection_id = uuid.uuid4()
        self.storage.begin_upload(inspection_id)
        path = self.storage.upload_path(inspection_id, "part.png")
        with self.storage.open_upload(inspection_id, path) as output:
            output.write(PNG_BYTES)
        old_time = time.time() - 3600
        os.utime(self.storage.uploads_dir(inspection_id) / ".uploading", (old_time, old_time))

        class UnavailableSession:
            def query(self, _model):
                raise SQLAlchemyError("database unavailable")

            def rollback(self):
                return None

            def close(self):
                return None

        result = self.storage.recover_abandoned_uploads(
            UnavailableSession,
            older_than=timedelta(seconds=1),
            now=datetime.now(timezone.utc),
        )
        self.assertEqual(result["unresolved"], 1)
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
