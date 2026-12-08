# PartVision / Part Quality Check

PartVision is a full-stack visual inspection application:

- `PQC_FRONTEND` - React 19, TypeScript, Vite frontend.
- `pqc-backend` - FastAPI, SQLAlchemy, PostgreSQL and the PartVision inspection engine.
- PostgreSQL stores inspection records, feature measurements, file metadata and QC verdict data.

The application supports JPEG/PNG image-only inspections and JPEG/PNG with DXF or JSON drawing references. STEP/STP drawings are not supported by the HTTP inspection API in the current Phase 0 release.

## Requirements

- Windows PowerShell
- Python 3.11 or later
- Node.js 20 or later
- PostgreSQL 18 or a compatible PostgreSQL installation
- PostgreSQL database user and database for the application
- NPM

Optional:

- OCP/CAD dependencies are not required for normal JPEG/PNG, DXF or JSON inspection workflows.
- A physical camera is optional. Browser camera hardware and independent ground-truth measurement validation are separate requirements.

## Project layout

```text
PRODUCT_QUALITY_CHECK/
├── pqc-backend/                 Python/FastAPI/PartVision backend
│   ├── backend/                 Application package and Alembic migrations
│   ├── partvision/              Inspection engine
│   ├── .env.example             Backend environment template
│   └── requirements*.txt        Python dependencies
├── PQC_FRONTEND/                React/Vite frontend
│   ├── src/
│   └── package.json
└── README.md
```

## 1. Create the PostgreSQL database

Use the PostgreSQL user and database intended for this environment. The existing application configuration expects `pqc_db` and a `pqc_app` login, but verify the values for your installation.

One possible setup using `psql`:

```sql
CREATE ROLE pqc_app LOGIN PASSWORD 'replace-with-a-strong-local-password';
CREATE DATABASE pqc_db OWNER pqc_app;
```

Do not commit database passwords or put them in documentation.

## 2. Configure the backend

Open PowerShell in the backend directory:

```powershell
cd C:\Users\User\Desktop\projects\pqc-integrationn\PRODUCT_QUALITY_CHECK\pqc-backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-api.txt
```

Create the local environment file from the template:

```powershell
Copy-Item .env.example .env
```

Edit `pqc-backend/.env` and set:

```text
PQC_DATABASE_URL=postgresql+psycopg://pqc_app:<URL_ENCODED_PASSWORD>@127.0.0.1:5432/pqc_db
PQC_DATA_DIR=C:\Users\<username>\AppData\Local\PQC
PQC_CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
PQC_LOG_LEVEL=INFO
```

Replace `<URL_ENCODED_PASSWORD>` with the URL-encoded PostgreSQL password. Use an encoded form for characters such as spaces, `/`, `#`, `?`, `%`, `@`, `:` and `&`.

Example of encoding a password in Python:

```powershell
python -c "from urllib.parse import quote; print(quote('your password', safe=''))"
```

Do not print or commit `.env`. It must remain ignored by Git.

`PQC_DATA_DIR` must be outside the repository. The backend stores uploaded source files and generated artifacts there.

## 3. Initialize or verify the database schema

Stop every backend/API process before schema operations.

Check the current and target migration revision:

```powershell
cd C:\Users\User\Desktop\projects\pqc-integrationn\PRODUCT_QUALITY_CHECK\pqc-backend
python -m alembic -c backend\alembic.ini current
python -m alembic -c backend\alembic.ini heads
python -m alembic -c backend\alembic.ini check
```

If a migration upgrade is actually required, create and verify a PostgreSQL backup first. Never use destructive database commands.

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" -h 127.0.0.1 -p 5432 -U pqc_app -d pqc_db -F c -f C:\Users\<username>\Documents\pqc_db-backup.dump
python -m alembic -c backend\alembic.ini upgrade head
```

Then re-run `current`, `heads` and `check`.

## 4. Start the backend

From `pqc-backend`:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.partvision_backend.main:app --host 127.0.0.1 --port 8000
```

Useful URLs:

- API documentation: `http://127.0.0.1:8000/docs`
- OpenAPI: `http://127.0.0.1:8000/openapi.json`
- Liveness: `http://127.0.0.1:8000/health/live`
- Readiness: `http://127.0.0.1:8000/health/ready`

Expected ready result:

```json
{"status":"ready","checks":{"database":"available"}}
```

Keep this terminal running while using the frontend.

## 5. Configure and start the frontend

Open a second PowerShell terminal:

```powershell
cd C:\Users\User\Desktop\projects\pqc-integrationn\PRODUCT_QUALITY_CHECK\PQC_FRONTEND
npm install
npm run dev
```

Open `http://127.0.0.1:3000/` or `http://localhost:3000/`.

The frontend defaults to `http://127.0.0.1:8000`. To configure a different backend URL explicitly, create `PQC_FRONTEND/.env.local`:

```text
VITE_INSPECTION_API_BASE_URL=http://127.0.0.1:8000
```

Restart Vite after changing that file.

## Supported inspection workflows

### Image of a known part (automatic drawing identification)

1. Open `/app/inspect`.
2. Capture or upload a JPEG or PNG image.
3. Do not select a drawing.
4. Submit.

The backend matches the photo against the parts library (`PQC_DRAWING_LIBRARY_DIR`, default `pqc-backend/dxf_files`) with the engine's matcher (`partvision/matching.py`) and, when a drawing is accepted, runs the full drawing check against it. The identified drawing is stored with the inspection as its `SOURCE_DRAWING`, and the report's `drawing_identification` records the match score and candidates. Identification adds roughly 20–40 s per inspection with the four sample drawings; it grows with the library size.

A part that is not identified is inspected photo-only: the result is `DETECTION_ONLY` and the verdict reasons say that no library drawing matched. Image dimensions are displayed in pixels and are not dimensional conformity. To force a photo-only inspection, use the `inspect` profile.

### Approved tolerances for library parts

A library drawing may have a sidecar `NAME.part.json` next to it with the tolerances an engineer approved for that part:

```json
{"tolerance_mm": 0.3, "position_tolerance_mm": 0.4,
 "feature_tolerances": {"H1": {"tol": 0.1, "pos_tol": 0.2}, "outline": {"tol": 0.5}}}
```

These features get tolerance source `parts_library`, which QC treats as approved, so they can be `VERIFIED` (and the inspection can `PASS`) or a `CONFIRMED_DEFECT`. Tolerances stated in a JSON drawing still win, and `tol`/`pos_tol` sent with a request stay an engineer override (not approved). A DXF without a sidecar keeps `default_experimental` tolerances and can never PASS. An uploaded drawing that is byte-identical to a library drawing is run from the library, so it uses the sidecar too. No sidecar values are shipped: they must come from the part's engineering specification.

### Image + DXF or JSON

1. Upload a JPEG or PNG image.
2. Select a `.dxf` or `.json` drawing.
3. Optionally select the `drawing` profile.
4. Submit.

The backend performs drawing parsing, alignment, feature matching and backend QC evaluation. Drawing-fitted scale is not independently calibrated and must not be interpreted as verified physical accuracy.

### STEP/STP

STEP/STP uploads are rejected by the frontend and by `POST /api/v1/inspections` with HTTP 415 `STEP_NOT_SUPPORTED`. They are not end-to-end supported in this release.

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health/live` | Liveness |
| GET | `/health/ready` | Database readiness |
| POST | `/api/v1/inspections` | Submit one image, optionally with DXF/JSON, and process it synchronously |
| GET | `/api/v1/inspections` | Paginated inspection history |
| GET | `/api/v1/inspections/{id}` | Inspection status and backend verdict |
| GET | `/api/v1/inspections/{id}/report` | Sanitized engine report |
| GET | `/api/v1/inspections/{id}/measurements` | Paginated feature measurements |
| GET | `/api/v1/inspections/{id}/files` | Stored source/report/artifact metadata |
| GET | `/api/v1/inspections/{id}/files/{file_id}/content` | Download or preview a stored file |

The submission is multipart form data:

- `image`: required JPEG/PNG file
- `drawing`: optional DXF/JSON file
- `options`: optional JSON-encoded `InspectionOptions`
- `client_request_id`: optional UUID for lost-response recovery
- `capture_session_id` and `capture_id`: optional verified camera-capture reference

## Tests

Run backend API/service tests:

```powershell
cd C:\Users\User\Desktop\projects\pqc-integrationn\PRODUCT_QUALITY_CHECK\pqc-backend
.\.venv\Scripts\Activate.ps1
python -m pytest backend\tests -q
```

Run engine/camera unit tests:

```powershell
python -m pytest tests -q
```

PostgreSQL integration tests require an explicitly configured test database:

```text
PQC_TEST_DATABASE_URL
```

The test database name must contain `test`, and must not target the `pqc_db` development database.

Run frontend tests and checks:

```powershell
cd C:\Users\User\Desktop\projects\pqc-integrationn\PRODUCT_QUALITY_CHECK\PQC_FRONTEND
npm test
npm run lint
npm run gen:api:check
npm run build
```

## Browser verification checklist

Independent testers should verify:

- Image-only upload, loading state and `DETECTION_ONLY` result.
- Image + DXF upload and persisted feature measurements.
- Image + JSON upload and result classification.
- Browser History refresh and reopening of inspection details.
- Source image, annotated image, CSV and JSON downloads.
- Missing image and unsupported drawing-file errors.
- STEP/STP rejection as `STEP_NOT_SUPPORTED`.
- Camera permission/camera hardware behavior on the target device.
- Independent ground-truth metrology and approved engineering tolerances.

Browser workflows, JSON validity and physical accuracy cannot be inferred from unit tests alone.

## Data safety

- Never reset, drop, truncate or recreate the existing PostgreSQL database.
- Never delete existing inspection or artifact records.
- Take a verified backup before any migration or database operation that modifies existing state.
- Keep `.env` credentials out of Git, logs, terminal evidence and reports.
- Do not claim physical accuracy without independent ground-truth measurements.
