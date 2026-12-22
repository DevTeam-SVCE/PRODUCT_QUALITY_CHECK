import asyncio
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

import httpx
from sqlalchemy.exc import OperationalError

from backend.partvision_backend.api import health
from backend.partvision_backend.db.base import Base
from backend.partvision_backend.db.models import File, Inspection, InspectionFeatureResult, User
from backend.partvision_backend.db.session import DatabaseSchemaError
from backend.partvision_backend.main import app
from backend.partvision_backend.settings import REPOSITORY_ROOT, Settings
from backend.partvision_backend.storage import FileStorage


class TestBackendHealth(unittest.TestCase):
    def get(self, path):
        async def make_request():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                return await client.get(path)

        return asyncio.run(make_request())

    def test_liveness_does_not_require_database(self):
        with mock.patch.object(health, "check_database", side_effect=AssertionError("unexpected DB call")):
            response = self.get("/health/live")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "live"})

    def test_readiness_when_database_is_available(self):
        with mock.patch.object(health, "check_database"):
            response = self.get("/health/ready")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready", "checks": {"database": "available"}})

    def test_readiness_returns_service_unavailable_on_database_error(self):
        error = OperationalError("SELECT 1", {}, RuntimeError("unavailable"))
        with mock.patch.object(health, "check_database", side_effect=error), \
                mock.patch.object(health.log, "exception"):
            response = self.get("/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["status"], "not_ready")
        self.assertEqual(response.json()["detail"]["checks"]["database"], "unavailable")

    def test_readiness_returns_service_unavailable_on_schema_mismatch(self):
        error = DatabaseSchemaError("Database migration revision does not match the application.")
        with mock.patch.object(health, "check_database", side_effect=error), \
                mock.patch.object(health.log, "exception"):
            response = self.get("/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["checks"]["database"], "unavailable")


class TestBackendStorage(unittest.TestCase):
    def test_paths_are_scoped_by_inspection_and_relative_storage_key(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            storage = FileStorage(Path(temp_dir) / "data")
            inspection_id = uuid.uuid4()
            upload = storage.uploads_dir(inspection_id)
            artifacts = storage.artifacts_dir(inspection_id)
            self.assertEqual(upload.parent, artifacts.parent)
            self.assertEqual(storage.resolve(storage.storage_key(upload)), upload)
            source_path = storage.upload_path(inspection_id, "unsafe name.step")
            self.assertEqual(source_path.suffix, ".step")
            self.assertNotEqual(source_path.name, "unsafe name.step")
            with self.assertRaises(ValueError):
                storage.artifact_path(inspection_id, "../report.json")

    def test_rejects_traversal_and_repository_data_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            storage = FileStorage(temp_dir)
            with self.assertRaises(ValueError):
                storage.resolve("../outside")
        with self.assertRaises(ValueError):
            Settings(data_dir=REPOSITORY_ROOT)


class TestBackendModels(unittest.TestCase):
    def test_expected_tables_and_synchronous_status_are_separate_from_engine_result(self):
        self.assertEqual(
            set(Base.metadata.tables),
            {"users", "auth_sessions", "inspections", "files", "inspection_feature_results"},
        )
        self.assertIn("status", Inspection.__table__.columns)
        self.assertIn("result_status", Inspection.__table__.columns)
        for queue_column in (
            "attempt_count", "available_at", "worker_id", "lease_token",
            "lease_expires_at", "heartbeat_at",
        ):
            self.assertNotIn(queue_column, Inspection.__table__.columns)
        self.assertIn("inspection_id", File.__table__.columns)
        self.assertIn("inspection_id", InspectionFeatureResult.__table__.columns)
        self.assertIn("email", User.__table__.columns)

    def test_settings_parse_cors_and_mask_database_url(self):
        settings = Settings(
            database_url="postgresql+psycopg://user:secret@localhost/db",
            cors_origins="http://localhost:5173,https://example.test",
        )
        self.assertEqual(settings.cors_origins, ["http://localhost:5173", "https://example.test"])
        self.assertNotIn("secret", repr(settings.database_url))


if __name__ == "__main__":
    unittest.main()
