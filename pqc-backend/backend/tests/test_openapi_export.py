"""The frontend's committed OpenAPI snapshot must match the API (regenerate with backend.scripts.export_openapi)."""
import unittest
from pathlib import Path

from backend.scripts.export_openapi import schema_text

SNAPSHOT = Path(__file__).resolve().parents[3] / "PQC_FRONTEND" / "src" / "api" / "generated" / "openapi.json"


class TestOpenApiSnapshot(unittest.TestCase):
    @unittest.skipUnless(SNAPSHOT.exists(), "frontend checkout not present")
    def test_frontend_snapshot_matches_the_api(self):
        self.assertEqual(
            SNAPSHOT.read_text(encoding="utf-8"), schema_text(),
            "The API changed: run `venv/bin/python -m backend.scripts.export_openapi` and "
            "`npm run gen:api` in PQC_FRONTEND, then fix the frontend types.",
        )


if __name__ == "__main__":
    unittest.main()
