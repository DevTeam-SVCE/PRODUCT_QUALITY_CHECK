import importlib.util
from pathlib import Path
import unittest
from unittest import mock

from alembic.config import Config
from alembic.script import ScriptDirectory


ROOT = Path(__file__).parents[1]
MIGRATION_PATH = ROOT / "alembic" / "versions" / "0003_synchronous_inspections.py"
SPEC = importlib.util.spec_from_file_location("synchronous_inspection_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


class TestSynchronousMigration(unittest.TestCase):
    def test_revision_chain_keeps_0002_then_applies_synchronous_schema(self):
        config = Config(str(ROOT / "alembic.ini"))
        scripts = ScriptDirectory.from_config(config)
        self.assertEqual(MIGRATION.down_revision, "0002_inspection_job_leases")
        self.assertEqual(scripts.get_current_head(), "0005_user_authentication")
        self.assertEqual(scripts.get_revision("0005_user_authentication").down_revision, "0004_qc_verdict_scale")
        self.assertEqual(scripts.get_revision("0004_qc_verdict_scale").down_revision, "0003_synchronous_inspections")
        self.assertEqual(
            scripts.get_revision("0002_inspection_job_leases").down_revision,
            "0001_backend_schema",
        )

    def test_upgrade_refuses_running_jobs_before_schema_changes(self):
        bind = mock.Mock()
        bind.execute.return_value.scalar_one.return_value = 1
        operations = mock.Mock()
        operations.get_bind.return_value = bind

        with mock.patch.object(MIGRATION, "op", operations):
            with self.assertRaisesRegex(RuntimeError, "RUNNING"):
                MIGRATION.upgrade()

        operations.drop_column.assert_not_called()
        operations.alter_column.assert_not_called()

    def test_upgrade_fails_queued_rows_then_removes_queue_schema(self):
        bind = mock.Mock()
        bind.execute.return_value.scalar_one.return_value = 0
        operations = mock.Mock()
        operations.get_bind.return_value = bind

        with mock.patch.object(MIGRATION, "op", operations):
            MIGRATION.upgrade()

        operations.execute.assert_called_once()
        self.assertEqual(operations.alter_column.call_count, 1)
        self.assertEqual(operations.drop_column.call_count, 6)
        self.assertEqual(operations.drop_index.call_count, 2)

    def test_downgrade_refuses_in_flight_synchronous_records(self):
        bind = mock.Mock()
        bind.execute.return_value.scalar_one.return_value = 1
        operations = mock.Mock()
        operations.get_bind.return_value = bind

        with mock.patch.object(MIGRATION, "op", operations):
            with self.assertRaisesRegex(RuntimeError, "PROCESSING"):
                MIGRATION.downgrade()

        operations.add_column.assert_not_called()


if __name__ == "__main__":
    unittest.main()
