# PartVision backend

The backend is a synchronous FastAPI service around the existing PartVision engine. It validates and stages each
request, runs one inspection in an isolated spawned child process, persists the terminal inspection record,
measurements, report and file metadata, and returns the result in the submission response. There is no separate
queue, polling worker, lease, retry scheduler or worker startup command.

The React frontend communicates with FastAPI over HTTP. It must not connect directly to PostgreSQL or the storage
directory. Authentication and authorization are not implemented; inspection UUIDs are identifiers, not
authorization. Keep the API on a trusted network until an explicit access-control boundary exists.

## Setup and startup

From the repository root in PowerShell:

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-api.txt
Copy-Item .env.example .env
```

Set `PQC_DATABASE_URL` and `PQC_DATA_DIR` in the ignored local `.env`. Storage must be outside the repository. On
Windows, configure its ACLs for the service account; the application does not set Windows ACLs. On POSIX, the
storage implementation applies restrictive directory and file permissions.

The API uses the existing engine STEP/STP path. Install its optional CAD dependency only when STEP/STP support is
needed:

```powershell
python -m pip install -r requirements-step.txt
```

### Database migration

The latest schema revision is `0004_qc_verdict_scale`. The migration history is preserved:

`0001_backend_schema` → `0002_inspection_job_leases` → `0003_synchronous_inspections` →
`0004_qc_verdict_scale`

Starting from revision 0001, Alembic first runs the historical 0002 migration and then 0003 in the same upgrade
operation. Migration 0003 refuses to proceed if RUNNING jobs exist; it preserves terminal inspection history,
marks any remaining QUEUED records FAILED with `QUEUE_REMOVED`, renames `job_status` to `status`, and removes
queue-only columns, constraints and indexes. Do not edit historical migration 0002.

Before upgrading an environment, stop all API instances and any legacy workers, verify the target database,
create and validate a fresh backup, and inspect outstanding RUNNING jobs. Resolve active work before attempting
the migration. The existing backup at `C:\Users\User\Documents\PartVisionBackups\pqc_db-before-0002-20261129-215405.dump`
is not overwritten by this code and is not a substitute for a fresh pre-migration backup.

Apply migrations only after a separately approved, verified backup:

```powershell
alembic -c backend\alembic.ini upgrade head
```

The application code and migration files do not apply migrations automatically. Readiness checks require the
database to be at the latest migration revision and to contain the model-required tables and columns.

Start only the API:

```powershell
python -m uvicorn backend.partvision_backend.main:app --host 127.0.0.1 --port 8000
```

## Synchronous request flow

`POST /api/v1/inspections` accepts multipart form data: required `image`, optional `drawing`, and optional
`options` JSON string. Images are JPEG/PNG; drawings can be DXF, JSON, STEP, or STP. The API validates extensions,
content, image dimensions, upload size and options before invoking the existing `partvision.api.inspect()` path.
STEP/STP file paths are passed unchanged to the engine's existing conversion integration.

Each request takes a process-local admission permit, stores source files, commits a PROCESSING record and source
metadata, and releases its database session before engine execution. The processing service awaits one spawned
child without blocking the async event loop. It sanitizes the engine report, validates generated artifacts and
enforces the processing timeout. The API then publishes artifacts atomically, persists completion plus feature
measurements in a transaction, and returns HTTP 200 with the result, summary, bounded measurements, file metadata,
timestamps, and report/status/files/measurement URLs. The response preserves engine result semantics and does not
invent a global PASS/FAIL verdict.

Processing failures are recorded as FAILED when persistence remains available. Invalid uploads rejected before
processing do not create inspection records. If a database commit outcome is uncertain, files are preserved for
recovery rather than deleted. Report data larger than `PQC_MAX_REPORT_RESPONSE_BYTES` is omitted from the POST
body; use its `report_url`. Measurements in the POST body are bounded by record and response-byte settings; use the
paginated measurements endpoint when truncated.

## HTTP API

OpenAPI JSON is at `/openapi.json`; Swagger UI is at `/docs`.

| Method and path | Behavior |
|---|---|
| `GET /health/live` | Liveness; does not require the database. |
| `GET /health/ready` | Readiness including database availability. |
| `POST /api/v1/inspections` | Synchronously process and persist a multipart inspection; returns HTTP 200 and result. |
| `GET /api/v1/inspections` | Paginated history; optional `status`, `profile`, and `result_status` filters. |
| `GET /api/v1/inspections/{inspection_id}` | Current status, engine result status, summary, errors and timestamps. |
| `GET /api/v1/inspections/{inspection_id}/report` | Sanitized report; returns 409 until complete and 413 if it exceeds the report response limit. |
| `GET /api/v1/inspections/{inspection_id}/files` | File metadata without storage paths or keys. |
| `GET /api/v1/inspections/{inspection_id}/files/{file_id}/content` | Download a file after validating its inspection association and storage path. |
| `GET /api/v1/inspections/{inspection_id}/measurements?limit=100&offset=0` | Paginated feature measurements, bounded by configured record and response-byte limits. |

Submission responses include `inspection_id`, terminal `status`, profile, `result_status` when the engine provides
one, summary, report when it fits the configured response cap, measurements (possibly truncated), file metadata,
and retrieval URLs. Errors use `{error_code, message, details?}`. Expected processing errors include 413 for
upload/image limits, 415 for unsupported extensions, 422 for invalid input or drawings, 429 when local processing
capacity is full, 503 for missing optional dependencies, 504 for timeouts, and 500 for unexpected engine/storage/
persistence failures.

History sorts by `created_at DESC, id DESC` for stable pagination. The file endpoint is available only within the
current internal-only service boundary; UUID knowledge does not grant authorization.

## Configuration and operational limits

Important settings use the `PQC_` prefix:

| Setting | Default | Purpose |
|---|---:|---|
| `PQC_INSPECTION_TIMEOUT_SECONDS` | 900 | Maximum child-process inspection runtime. |
| `PQC_MAX_CONCURRENT_INSPECTIONS` | 2 | Concurrent request permits per API process. |
| `PQC_MAX_ARTIFACT_BYTES` | 104857600 | Maximum aggregate generated artifact size per inspection. |
| `PQC_MAX_REPORT_RESPONSE_BYTES` | 5242880 | Maximum report bytes included in a response. |
| `PQC_MAX_MEASUREMENT_RESPONSE_RECORDS` | 5000 | Maximum measurement records returned in one response. |
| `PQC_MAX_MEASUREMENT_RESPONSE_BYTES` | 5242880 | Maximum serialized measurement response size. |
| `PQC_MAX_IMAGE_UPLOAD_BYTES` | 20971520 | Per-image upload cap. |
| `PQC_MAX_DRAWING_UPLOAD_BYTES` | 52428800 | Per-drawing upload cap. |
| `PQC_DATA_DIR` | platform data directory | Durable source and generated-file storage, outside the repository. |

Admission control is process-local: running multiple Uvicorn processes multiplies the configured concurrency
limit. Python timeouts and process termination do not enforce hard CPU or memory limits. Configure appropriate
OS/container CPU, memory, process-count and request-body limits at deployment.

## Recovery and maintenance

The API does not automatically delete files or reconcile interrupted requests. An API crash can leave a PROCESSING
record; after stopping the API and confirming no request is still executing, mark records older than the configured
timeout as failed:

```powershell
python -m backend.partvision_backend.maintenance --fail-stale-processing
```

The command defaults to an age greater than `PQC_INSPECTION_TIMEOUT_SECONDS`. Orphan artifact cleanup is an explicit
age-gated operation. It verifies database file references and preserves artifacts for PROCESSING inspections:

```powershell
python -m backend.partvision_backend.maintenance --recover-orphan-artifacts --older-than-days 7
```

Run maintenance only after confirming API state and database connectivity. Unreadable database or filesystem state
is preserved for later review. Abandoned-upload recovery remains separate and never removes files for committed
inspection records.
