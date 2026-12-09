"""Configuration validation: clear messages for settings that cannot work, never a secret in them."""
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.partvision_backend.main import app
from backend.partvision_backend.settings import Settings, get_settings


class TestConfigurationProblems(unittest.TestCase):
    def test_example_password_is_reported_without_the_secret(self):
        s = Settings(_env_file=None, database_url="postgresql+psycopg://u:replace-this-password@h:5432/pqc_db",
                     cors_origins="http://localhost:3000")
        problems = s.configuration_problems()
        self.assertTrue(any("example password" in p for p in problems))
        self.assertFalse(any("replace-this-password" in p for p in problems))

    def test_non_postgres_url_and_missing_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(_env_file=None, database_url="sqlite:///x.db", drawing_library_dir=Path(tmp) / "missing")
            problems = " | ".join(s.configuration_problems())
        self.assertIn("must be a PostgreSQL URL", problems)
        self.assertIn("PQC_DRAWING_LIBRARY_DIR", problems)
        self.assertIn("PQC_CORS_ORIGINS is empty", problems)

    def test_working_configuration_has_no_problems(self):
        s = Settings(_env_file=None, database_url="postgresql+psycopg://u:secret@127.0.0.1:5432/pqc_db",
                     cors_origins="http://localhost:3000")
        self.assertEqual(s.configuration_problems(), [])
        self.assertTrue(Path(s.product_models_file).is_file())

    def test_readiness_reports_an_unconfigured_database(self):
        s = Settings(_env_file=None, database_url="postgresql+psycopg://u:replace-this-password@h:5432/pqc_db")
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        import backend.partvision_backend.settings as settings_module
        original = settings_module.get_settings
        try:
            settings_module.get_settings = lambda: s
            r = TestClient(app).get("/health/ready")
        finally:
            settings_module.get_settings = original
            get_settings.cache_clear()
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"]["checks"]["database"], "not configured")


if __name__ == "__main__":
    unittest.main()
