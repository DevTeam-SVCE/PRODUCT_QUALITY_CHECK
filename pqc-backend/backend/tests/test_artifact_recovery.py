from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import tempfile
import unittest
import uuid

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.partvision_backend.db.base import Base
from backend.partvision_backend.db.models import File, Inspection
from backend.partvision_backend.storage import FileStorage


@compiles(JSONB, "sqlite")
def _compile_jsonb_for_sqlite(_type, _compiler, **_kw):
    return "JSON"


class TestArtifactRecovery(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.storage = FileStorage(Path(self.temporary.name) / "data")
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    def tearDown(self):
        self.engine.dispose()
        self.temporary.cleanup()

    def _artifact(self, inspection_id, token, name="inspection_report.json"):
        path = self.storage.artifact_staging_dir(inspection_id, token) / name
        path.write_text("{}", encoding="utf-8")
        old = (datetime.now(timezone.utc) - timedelta(days=10)).timestamp()
        os.utime(path.parent, (old, old))
        return path

    def _inspection(self, inspection_id, status="FAILED", token=None):
        with self.factory.begin() as session:
            session.add(Inspection(
                id=inspection_id,
                status=status,
                options={},
            ))

    def test_removes_only_old_unreferenced_inactive_attempts_and_is_idempotent(self):
        inspection_id = uuid.uuid4()
        token = uuid.uuid4()
        attempt = self._artifact(inspection_id, token)
        self._inspection(inspection_id)

        result = self.storage.recover_orphan_artifacts(
            self.factory, older_than=timedelta(days=7)
        )
        self.assertEqual(result, {"removed": 1, "preserved": 0, "unresolved": 0})
        self.assertFalse(attempt.parent.exists())
        self.assertEqual(
            self.storage.recover_orphan_artifacts(self.factory, older_than=timedelta(days=7)),
            {"removed": 0, "preserved": 0, "unresolved": 0},
        )

    def test_preserves_committed_artifacts_and_processing_inspections(self):
        committed_id, active_id = uuid.uuid4(), uuid.uuid4()
        committed_token, active_token = uuid.uuid4(), uuid.uuid4()
        committed = self._artifact(committed_id, committed_token)
        active = self._artifact(active_id, active_token)
        self._inspection(committed_id, status="COMPLETED")
        self._inspection(active_id, status="PROCESSING", token=active_token)
        with self.factory.begin() as session:
            session.add(File(
                inspection_id=committed_id,
                kind="REPORT_JSON",
                storage_key=self.storage.storage_key(committed),
            ))

        result = self.storage.recover_orphan_artifacts(
            self.factory, older_than=timedelta(days=7)
        )
        self.assertEqual(result, {"removed": 0, "preserved": 2, "unresolved": 0})
        self.assertTrue(committed.exists())
        self.assertTrue(active.exists())

    def test_database_verification_failure_preserves_candidate(self):
        inspection_id, token = uuid.uuid4(), uuid.uuid4()
        attempt = self._artifact(inspection_id, token)

        def unavailable_session():
            raise SQLAlchemyError("database unavailable")

        result = self.storage.recover_orphan_artifacts(
            unavailable_session, older_than=timedelta(days=7)
        )
        self.assertEqual(result, {"removed": 0, "preserved": 0, "unresolved": 1})
        self.assertTrue(attempt.exists())


if __name__ == "__main__":
    unittest.main()
