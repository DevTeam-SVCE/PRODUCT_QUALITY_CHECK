"""Opt-in PostgreSQL verification; requires an explicitly named test database URL."""
import os
import re
import unittest
import uuid
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, delete
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.partvision_backend.db.base import Base
from backend.partvision_backend.db.models import File, Inspection, InspectionFeatureResult


TEST_DATABASE_URL = os.environ.get("PQC_TEST_DATABASE_URL")
MIGRATIONS = Path(__file__).parents[1] / "alembic" / "versions"


@unittest.skipUnless(
    TEST_DATABASE_URL,
    "PQC_TEST_DATABASE_URL is not set; PostgreSQL integration tests were skipped.",
)
class TestPostgreSQLIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parsed_url = make_url(TEST_DATABASE_URL)
        if not parsed_url.drivername.startswith("postgresql"):
            raise RuntimeError("PQC_TEST_DATABASE_URL must use a PostgreSQL driver.")
        database_name = parsed_url.database or ""
        if re.match(r"pqc_db(?:[_-]|$)", database_name, re.IGNORECASE):
            raise RuntimeError("PQC_TEST_DATABASE_URL must never target the pqc_db development database.")
        if not re.search(r"(?:^|[_-])test(?:[_-]|$)", database_name, re.IGNORECASE):
            raise RuntimeError("PQC_TEST_DATABASE_URL database name must clearly contain a test marker.")

        cls.engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
        cls.schema = f"pvision_sync_test_{uuid.uuid4().hex}"
        with cls.engine.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA "{cls.schema}"')
        cls.engine.dispose()
        cls.engine = create_engine(
            TEST_DATABASE_URL,
            pool_pre_ping=True,
            connect_args={"options": f"-csearch_path={cls.schema}"},
        )
        Base.metadata.create_all(cls.engine)

    @classmethod
    def tearDownClass(cls):
        try:
            Base.metadata.drop_all(cls.engine)
            with cls.engine.begin() as connection:
                connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{cls.schema}" CASCADE')
        finally:
            cls.engine.dispose()

    def setUp(self):
        with Session(self.engine) as session, session.begin():
            session.execute(delete(InspectionFeatureResult))
            session.execute(delete(File))
            session.execute(delete(Inspection))

    def test_postgresql_persists_completed_inspection_and_file_metadata(self):
        inspection_id, file_id = uuid.uuid4(), uuid.uuid4()
        with Session(self.engine) as session, session.begin():
            session.add(Inspection(
                id=inspection_id,
                status="COMPLETED",
                profile="drawing",
                result_status="NEEDS_REVIEW",
                verdict_rule_version="test",
                scale_source="drawing_fit",
                options={"profile": "drawing", "tol": 0.25, "nested": {"enabled": True}},
                summary={"OK": 1},
            ))
            session.add(File(
                id=file_id,
                inspection_id=inspection_id,
                kind="SOURCE_IMAGE",
                storage_key=f"{inspection_id}/uploads/{file_id}.png",
                original_filename="source.png",
                media_type="image/png",
                extension=".png",
                size_bytes=123,
                sha256="a" * 64,
            ))
            session.add(InspectionFeatureResult(
                inspection_id=inspection_id,
                feature_id="H1",
                status="OK",
                details={"id": "H1", "status": "OK"},
            ))

        with Session(self.engine) as session:
            inspection = session.get(Inspection, inspection_id)
            stored_file = session.get(File, file_id)
            feature = session.query(InspectionFeatureResult).filter_by(
                inspection_id=inspection_id
            ).one()
            self.assertEqual(inspection.status, "COMPLETED")
            self.assertEqual((inspection.result_status, inspection.scale_source), ("NEEDS_REVIEW", "drawing_fit"))
            self.assertEqual(inspection.options["nested"]["enabled"], True)
            self.assertEqual(stored_file.size_bytes, 123)
            self.assertEqual(stored_file.sha256, "a" * 64)
            self.assertEqual(feature.feature_id, "H1")

    def test_position_check_round_trips_through_jsonb_and_the_read_api(self):
        """The positional summary is stored inside verdict_details (JSONB): no new column, read back unchanged."""
        import json
        from backend.partvision_backend import qc
        from backend.partvision_backend.api.v1.read_inspections import _verdict_fields
        from backend.partvision_backend.api.v1.schemas import PositionCheck

        report = json.loads((Path(__file__).parent / "fixtures" / "qc_reports" / "photo1.json").read_text())
        verdict = qc.evaluate(report, has_drawing=True, scale={"source": "drawing_fit"})
        self.assertIsNotNone(verdict["position_check"])
        inspection_id = uuid.uuid4()
        with Session(self.engine) as session, session.begin():
            session.add(Inspection(id=inspection_id, status="COMPLETED", profile="auto",
                                   result_status=verdict["verdict"], verdict_rule_version=verdict["rule_version"],
                                   scale_source="drawing_fit", options={}, summary={},
                                   verdict_details={"verdict": verdict, "scale": {"source": "drawing_fit"}}))
        with Session(self.engine) as session:
            stored = session.get(Inspection, inspection_id)
            self.assertEqual(stored.verdict_details["verdict"]["position_check"], verdict["position_check"])
            public = _verdict_fields(stored)["verdict"]
        checked = PositionCheck.model_validate(public["position_check"])
        self.assertEqual(checked.result, verdict["position_check"]["result"])
        self.assertEqual(checked.totals.expected, verdict["position_check"]["totals"]["expected"])

    def test_foreign_key_and_status_constraints_are_enforced(self):
        with Session(self.engine) as session:
            session.add(File(
                inspection_id=uuid.uuid4(),
                kind="SOURCE_IMAGE",
                storage_key=f"missing/{uuid.uuid4()}.png",
            ))
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

            session.add(Inspection(id=uuid.uuid4(), status="QUEUED", options={}))
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

    def test_transaction_rollback_leaves_no_inspection_or_files(self):
        inspection_id, file_id = uuid.uuid4(), uuid.uuid4()
        with Session(self.engine) as session:
            with self.assertRaises(RuntimeError):
                with session.begin():
                    session.add(Inspection(id=inspection_id, status="PROCESSING", options={}))
                    session.add(File(
                        id=file_id,
                        inspection_id=inspection_id,
                        kind="SOURCE_IMAGE",
                        storage_key=f"{inspection_id}/uploads/{file_id}.png",
                    ))
                    session.flush()
                    raise RuntimeError("intentional test rollback")

        with Session(self.engine) as session:
            self.assertIsNone(session.get(Inspection, inspection_id))
            self.assertIsNone(session.get(File, file_id))

    def _run_migration(self, schema, revision, action):
        path = MIGRATIONS / f"{revision}.py"
        spec = spec_from_file_location(f"migration_{revision}_{uuid.uuid4().hex}", path)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        if revision == "0001_initial_backend_schema":
            with self.engine.begin() as connection:
                connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        connection = self.engine.connect()
        try:
            connection.exec_driver_sql(f'SET search_path TO "{schema}"')
            connection.commit()
            operations = Operations(MigrationContext.configure(connection))
            with mock.patch.object(module, "op", operations):
                with connection.begin():
                    getattr(module, action)()
        finally:
            connection.close()

    def test_migration_0004_adds_verdict_columns_without_touching_history(self):
        schema = f"pvision_migration_test_{uuid.uuid4().hex}"
        inspection_id = uuid.uuid4()
        try:
            for revision in ("0001_initial_backend_schema", "0002_inspection_job_leases",
                             "0003_synchronous_inspections"):
                self._run_migration(schema, revision, "upgrade")

            def query(sql):
                with self.engine.connect() as connection:
                    try:
                        with connection.begin():
                            connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
                            return connection.exec_driver_sql(sql).all()
                    finally:
                        connection.rollback()

            query("INSERT INTO inspections (id, status, options, summary) VALUES "
                  f"('{inspection_id}', 'COMPLETED', '{{}}', '{{\"OK\": 1}}') RETURNING id")
            query("INSERT INTO inspection_feature_results (id, inspection_id, feature_id, status, details) VALUES "
                  f"('{uuid.uuid4()}', '{inspection_id}', 'H1', 'OK', '{{\"position_dev_mm\": 0.1}}') RETURNING id")
            before = query("SELECT id, status, summary, result_status FROM inspections")
            self._run_migration(schema, "0004_qc_verdict_scale_measurements", "upgrade")
            after = query("SELECT id, status, summary, result_status, scale_source, verdict_details, "
                          "client_request_id FROM inspections")
            self.assertEqual([tuple(r[:4]) for r in after], [tuple(r) for r in before])
            self.assertEqual(tuple(after[0][4:]), (None, None, None))  # nothing back-filled
            feature = query("SELECT details, qc_status, tol_mm, tol_source FROM inspection_feature_results")[0]
            self.assertEqual(tuple(feature), ({"position_dev_mm": 0.1}, None, None, None))
            for bad in ("result_status = 'PERFECT'", "scale_source = 'guessed'"):
                with self.assertRaises(IntegrityError):
                    query(f"UPDATE inspections SET {bad} RETURNING id")
            request_id = uuid.uuid4()
            query(f"UPDATE inspections SET result_status = 'REJECT', client_request_id = '{request_id}' RETURNING id")
            with self.assertRaises(IntegrityError):
                query("INSERT INTO inspections (id, status, options, client_request_id) VALUES "
                      f"('{uuid.uuid4()}', 'COMPLETED', '{{}}', '{request_id}') RETURNING id")
            self._run_migration(schema, "0004_qc_verdict_scale_measurements", "downgrade")
            rows = query("SELECT id, status, summary FROM inspections")
            self.assertEqual([tuple(r) for r in rows], [tuple(r[:3]) for r in before])
        finally:
            with self.engine.begin() as connection:
                connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            self.engine.dispose()  # _run_migration leaves pooled connections on the dropped schema

    def test_migration_0005_adds_authentication_without_touching_users_or_history(self):
        schema = f"pvision_migration_test_{uuid.uuid4().hex}"
        user_id, inspection_id = uuid.uuid4(), uuid.uuid4()
        try:
            for revision in ("0001_initial_backend_schema", "0002_inspection_job_leases",
                             "0003_synchronous_inspections", "0004_qc_verdict_scale_measurements"):
                self._run_migration(schema, revision, "upgrade")

            def query(sql):
                with self.engine.connect() as connection:
                    try:
                        with connection.begin():
                            connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
                            return connection.exec_driver_sql(sql).all()
                    finally:
                        connection.rollback()

            query(f"INSERT INTO users (id, email) VALUES ('{user_id}', 'existing@example.com') RETURNING id")
            query("INSERT INTO inspections (id, status, options, user_id, result_status) VALUES "
                  f"('{inspection_id}', 'COMPLETED', '{{}}', '{user_id}', 'NEEDS_REVIEW') RETURNING id")
            before = query("SELECT id, status, user_id, result_status FROM inspections")
            self._run_migration(schema, "0005_user_authentication", "upgrade")
            # existing account kept, cannot log in until a password is set, active by default
            self.assertEqual([tuple(r) for r in query("SELECT email, password_hash, is_active FROM users")],
                             [("existing@example.com", None, True)])
            self.assertEqual([tuple(r) for r in query("SELECT id, status, user_id, result_status FROM inspections")],
                             [tuple(r) for r in before])
            query("INSERT INTO auth_sessions (id, user_id, token_hash, expires_at) VALUES "
                  f"('{uuid.uuid4()}', '{user_id}', '{'a' * 64}', now() + interval '1 hour') RETURNING id")
            with self.assertRaises(IntegrityError):  # token hashes are unique
                query("INSERT INTO auth_sessions (id, user_id, token_hash, expires_at) VALUES "
                      f"('{uuid.uuid4()}', '{user_id}', '{'a' * 64}', now()) RETURNING id")
            self._run_migration(schema, "0005_user_authentication", "downgrade")
            self.assertEqual([tuple(r) for r in query("SELECT email FROM users")], [("existing@example.com",)])
            self.assertEqual(query("SELECT to_regclass('auth_sessions')")[0][0], None)
            self.assertEqual([tuple(r) for r in query("SELECT id, status, user_id, result_status FROM inspections")],
                             [tuple(r) for r in before])
        finally:
            with self.engine.begin() as connection:
                connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            self.engine.dispose()

    def test_migration_from_0001_reaches_synchronous_schema_and_preserves_history(self):
        schema = f"pvision_migration_test_{uuid.uuid4().hex}"
        try:
            self._run_migration(schema, "0001_initial_backend_schema", "upgrade")
            with self.engine.connect() as connection:
                connection.exec_driver_sql(f'SET search_path TO "{schema}"')
                connection.commit()
                with connection.begin():
                    connection.exec_driver_sql(
                        "INSERT INTO inspections (id, job_status, options) VALUES "
                        f"('{uuid.uuid4()}', 'QUEUED', '{{}}'), "
                        f"('{uuid.uuid4()}', 'COMPLETED', '{{}}')"
                    )

            self._run_migration(schema, "0002_inspection_job_leases", "upgrade")
            self._run_migration(schema, "0003_synchronous_inspections", "upgrade")
            with self.engine.connect() as connection:
                connection.exec_driver_sql(f'SET search_path TO "{schema}"')
                connection.commit()
                statuses = connection.exec_driver_sql(
                    "SELECT status, error_code FROM inspections"
                ).all()
                columns = {
                    row.column_name for row in connection.exec_driver_sql(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = current_schema() AND table_name = 'inspections'"
                    )
                }
            self.assertEqual({row.status for row in statuses}, {"FAILED", "COMPLETED"})
            failed = next(row for row in statuses if row.status == "FAILED")
            self.assertEqual(failed.error_code, "QUEUE_REMOVED")
            self.assertIn("status", columns)
            self.assertNotIn("job_status", columns)
            for queue_column in (
                "attempt_count", "available_at", "worker_id", "lease_token",
                "lease_expires_at", "heartbeat_at",
            ):
                self.assertNotIn(queue_column, columns)

            self._run_migration(schema, "0003_synchronous_inspections", "downgrade")
            with self.engine.connect() as connection:
                connection.exec_driver_sql(f'SET search_path TO "{schema}"')
                connection.commit()
                old_status = connection.exec_driver_sql(
                    "SELECT job_status FROM inspections"
                ).all()
            self.assertEqual({row.job_status for row in old_status}, {"FAILED", "COMPLETED"})
        finally:
            with self.engine.begin() as connection:
                connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            self.engine.dispose()

    def test_synchronous_migration_refuses_running_jobs(self):
        schema = f"pvision_active_test_{uuid.uuid4().hex}"
        try:
            self._run_migration(schema, "0001_initial_backend_schema", "upgrade")
            self._run_migration(schema, "0002_inspection_job_leases", "upgrade")
            with self.engine.connect() as connection:
                connection.exec_driver_sql(f'SET search_path TO "{schema}"')
                connection.commit()
                with connection.begin():
                    connection.exec_driver_sql(
                        "INSERT INTO inspections "
                        "(id, job_status, options, worker_id, lease_token, lease_expires_at, heartbeat_at) "
                        f"VALUES ('{uuid.uuid4()}', 'RUNNING', '{{}}', 'test-worker', "
                        f"'{uuid.uuid4()}', '{datetime.now(timezone.utc).isoformat()}', "
                        f"'{datetime.now(timezone.utc).isoformat()}')"
                    )
            with self.assertRaisesRegex(RuntimeError, "RUNNING"):
                self._run_migration(schema, "0003_synchronous_inspections", "upgrade")
        finally:
            with self.engine.begin() as connection:
                connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            self.engine.dispose()


if __name__ == "__main__":
    unittest.main()
