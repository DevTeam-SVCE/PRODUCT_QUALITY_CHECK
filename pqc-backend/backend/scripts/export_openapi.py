"""Write the backend's OpenAPI schema for the frontend's generated API types.

    venv/bin/python -m backend.scripts.export_openapi ../PQC_FRONTEND/src/api/generated/openapi.json

The frontend turns it into TypeScript (PQC_FRONTEND/scripts/gen-api-types.mjs). backend/tests/test_openapi_export.py
fails when the committed file no longer matches the API, so the two cannot drift apart silently.
"""
import json
import sys
from pathlib import Path

from backend.partvision_backend.main import app


def schema_text() -> str:
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        Path(__file__).resolve().parents[3] / "PQC_FRONTEND" / "src" / "api" / "generated" / "openapi.json"
    out.write_text(schema_text(), encoding="utf-8")
    print(f"wrote {out}")
