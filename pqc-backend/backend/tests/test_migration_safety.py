import importlib.util
from pathlib import Path
import unittest
from unittest import mock


MIGRATION_PATH = Path(__file__).parents[1] / "alembic" / "versions" / "0002_inspection_job_leases.py"
SPEC = importlib.util.spec_from_file_location("stage2c_job_lease_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


class TestJobLeaseMigrationSafety(unittest.TestCase):
    def test_downgrade_refuses_queued_running_or_attempted_rows_before_dropping_schema(self):
        bind = mock.Mock()
        bind.execute.return_value.scalar_one.return_value = 1
        operations = mock.Mock()
        operations.get_bind.return_value = bind

        with mock.patch.object(MIGRATION, "op", operations):
            with self.assertRaisesRegex(RuntimeError, "queued work, active leases, or attempt history"):
                MIGRATION.downgrade()

        operations.drop_index.assert_not_called()
        operations.drop_column.assert_not_called()

    def test_downgrade_proceeds_when_no_queue_state_would_be_lost(self):
        bind = mock.Mock()
        bind.execute.return_value.scalar_one.return_value = 0
        operations = mock.Mock()
        operations.get_bind.return_value = bind

        with mock.patch.object(MIGRATION, "op", operations):
            MIGRATION.downgrade()

        self.assertEqual(operations.drop_index.call_count, 2)
        self.assertEqual(operations.drop_constraint.call_count, 2)
        self.assertEqual(operations.drop_column.call_count, 6)


if __name__ == "__main__":
    unittest.main()
