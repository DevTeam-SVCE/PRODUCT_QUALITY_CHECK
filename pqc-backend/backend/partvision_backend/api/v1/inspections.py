"""Inspection submission and source file validation."""
import asyncio
import dataclasses
import json  # noqa: F401  (tests patch inspection_routes.json)
import logging
from pathlib import Path
import threading
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File as FormFile, Form, Request, UploadFile
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select

from ... import qc
from ... import drawing_library
from ... import inspection_service
from ...capture_sessions import get_capture_manager
from ...db.models import File, Inspection
from ...db.session import get_session_factory
from ...processing_service import (
    ProcessingFailure,
    ProcessingFailureCode,
    ProcessingSuccess,
    cleanup_processing_staging,
    clean_report,
    measurement_rows,
    process_inspection,
)
from ...settings import Settings, get_settings
from ...storage import FileStorage, get_storage
from .errors import APIError
from .schemas import ErrorResponse, InspectionSubmissionResponse
from .upload_validation import (  # noqa: F401  (re-exported: the route and tests use these names)
    CHUNK_SIZE,
    MAX_FILENAME_LENGTH,
    MEDIA_TYPES,
    UNSUPPORTED_DRAWING_EXTENSIONS,
    _UUID_TEXT,
    _CAPTURE_ID_TEXT,
    DXF_BINARY_SIGNATURE,
    StoredUpload,
    _client_filename,
    _validate_signature,
    _delete_partial,
    _validate_image,
    _write_upload,
    _store_library_drawing,
    _parse_options,
    _cleanup_uploads,
)
from .inspection_persistence import (  # noqa: F401
    _PersistenceError,
    _check_start_commit,
    _persist_processing_start,
    _persist_failed,
    _check_completed_commit,
    _publish_artifacts,
    _persist_completed,
    _inspection_file_metadata,
)


log = logging.getLogger(__name__)
router = APIRouter()


def get_inspection_semaphore(request: Request) -> threading.BoundedSemaphore:
    return request.app.state.inspection_semaphore


def _find_client_request(request_uuid: uuid.UUID) -> uuid.UUID | None:
    factory = get_session_factory()
    with factory() as session:
        return session.scalar(select(Inspection.id).where(Inspection.client_request_id == request_uuid))


def public_verdict(verdict: dict | None) -> dict | None:
    """The verdict object returned by the API (per-feature QC statuses are on the measurement rows)."""
    if not verdict:
        return None
    return {k: verdict.get(k) for k in qc.PUBLIC_VERDICT_KEYS if k in verdict}


def _api_error_for_processing_failure(failure: ProcessingFailure) -> APIError:
    mapping = {
        ProcessingFailureCode.DEPENDENCY_MISSING: (
            503, "INSPECTION_DEPENDENCY_UNAVAILABLE",
            "A required optional inspection dependency is not installed.",
        ),
        ProcessingFailureCode.STEP_CONVERSION_FAILED: (
            422, "INVALID_DRAWING", "The technical drawing could not be processed.",
        ),
        ProcessingFailureCode.INVALID_INPUT: (
            422, "INSPECTION_INPUT_INVALID", "The inspection input or options are invalid.",
        ),
        ProcessingFailureCode.ENGINE_REJECTED_INPUT: (
            422, "INSPECTION_INPUT_INVALID", "The inspection engine rejected the submitted input.",
        ),
        ProcessingFailureCode.PROCESSING_TIMEOUT: (
            504, "INSPECTION_TIMEOUT", "Inspection processing exceeded the configured time limit.",
        ),
    }
    status_code, error_code, message = mapping.get(
        failure.code,
        (500, "INSPECTION_PROCESSING_FAILED", "The inspection could not be processed."),
    )
    if failure.code == ProcessingFailureCode.ENGINE_REJECTED_INPUT and failure.diagnostic:
        # the engine's own explanation of what is wrong with the input (e.g. "No closed outline found in the
        # drawing."), with any file path redacted: the operator can act on it
        reason = str(clean_report(failure.diagnostic)).strip()[:300]
        if reason:
            message = f"{message} {reason}"
    return APIError(status_code, error_code, message)


@router.post(
    "/inspections",
    response_model=InspectionSubmissionResponse,
    status_code=200,
    summary="Submit an inspection",
    description=(
        "Validate and stage multipart source files, run the existing inspection engine in an isolated spawned "
        "process, persist the terminal result, and return the result directly."
    ),
    responses={
        413: {"model": ErrorResponse, "description": "An upload exceeds its configured size limit."},
        409: {"model": ErrorResponse, "description": "client_request_id was already used (DUPLICATE_SUBMISSION)."},
        415: {"model": ErrorResponse, "description": "A file extension is unsupported (STEP/STP: STEP_NOT_SUPPORTED)."},
        422: {"model": ErrorResponse, "description": "A file or options value failed validation."},
        429: {"model": ErrorResponse, "description": "The configured processing concurrency limit is reached."},
        503: {"model": ErrorResponse, "description": "An optional engine dependency is unavailable."},
        504: {"model": ErrorResponse, "description": "Inspection processing timed out."},
        500: {"model": ErrorResponse, "description": "Storage or database persistence failed."},
    },
)
async def submit_inspection(
    image: UploadFile | None = FormFile(default=None, description="Required JPEG or PNG inspection image."),
    drawing: UploadFile | None = FormFile(default=None, description="Optional DXF or JSON drawing (STEP/STP is rejected)."),
    options: str | None = Form(default=None, description="Optional JSON string matching InspectionOptions."),
    client_request_id: str | None = Form(
        default=None,
        description="Optional client-generated UUID. If the response is lost, the client finds this inspection with "
                    "GET /inspections?client_request_id=...; reusing it returns 409 DUPLICATE_SUBMISSION.",
    ),
    capture_session_id: str | None = Form(
        default=None, description="Reference-frame capture session whose capture is the uploaded image."),
    capture_id: str | None = Form(
        default=None, description="Capture id: the image must be that capture's rectified image (byte-identical) "
                                  "for its calibration to count as capture_calibration."),
    settings: Settings = Depends(get_settings),
    storage: FileStorage = Depends(get_storage),
    admission: threading.BoundedSemaphore = Depends(get_inspection_semaphore),
    request: Request = None,
) -> InspectionSubmissionResponse:
    """Run one bounded inspection request synchronously and persist its result."""
    # set by the router's require_user dependency when the request carries a valid session
    owner_id = getattr(getattr(request, "state", None), "user_id", None) if request is not None else None
    if image is None:
        raise APIError(422, "IMAGE_REQUIRED", "The image field is required.")
    if drawing is not None:
        drawing_extension = Path((drawing.filename or "").replace("\\", "/")).suffix.lower()
        if drawing_extension in UNSUPPORTED_DRAWING_EXTENSIONS:
            raise APIError(
                415, "STEP_NOT_SUPPORTED",
                "A STEP/STP model is not used directly as an inspection drawing. Add the part to the parts library "
                "with its STEP model (POST /api/v1/library/parts): its faces are converted to drawings and the "
                "photo is then matched automatically. Or upload the drawing as DXF or a JSON spec.",
            )
    parsed_options = _parse_options(options)
    chosen_drawing = None
    if parsed_options.library_drawing is not None:
        if drawing is not None:
            raise APIError(422, "INVALID_OPTIONS",
                           "Choose either a parts-library drawing (library_drawing) or upload a drawing file, not both.")
        if parsed_options.profile == "inspect":
            raise APIError(422, "INVALID_OPTIONS",
                           "profile='inspect' is photo-only and would ignore library_drawing; use 'auto' or 'drawing'.")
        library = await asyncio.to_thread(drawing_library.list_drawings, settings.library_dirs())
        chosen_drawing = next((p for p in library if p.name == parsed_options.library_drawing), None)
        if chosen_drawing is None:
            raise APIError(422, "LIBRARY_DRAWING_NOT_FOUND",
                           f"The parts library has no drawing named '{parsed_options.library_drawing}' "
                           "(see GET /api/v1/library/parts).")
    if parsed_options.profile == "drawing" and drawing is None and chosen_drawing is None:
        raise APIError(422, "INVALID_OPTIONS", "profile='drawing' requires a drawing file.")
    if parsed_options.profile == "inspect" and drawing is not None:
        raise APIError(
            422, "INVALID_OPTIONS",
            "profile='inspect' is photo-only and would ignore the drawing; remove the drawing or use 'auto'/'drawing'.",
        )
    request_uuid = None
    if client_request_id is not None:
        if not _UUID_TEXT.match(client_request_id.strip()):
            raise APIError(422, "INVALID_CLIENT_REQUEST_ID", "client_request_id must be a UUID.")
        request_uuid = uuid.UUID(client_request_id.strip())
    if (capture_session_id is None) != (capture_id is None) or any(
            value is not None and not _CAPTURE_ID_TEXT.match(value) for value in (capture_session_id, capture_id)):
        raise APIError(422, "INVALID_CAPTURE_REFERENCE",
                       "capture_session_id and capture_id must be given together as plain identifiers.")
    if request_uuid is not None:
        existing = await asyncio.to_thread(_find_client_request, request_uuid)
        if existing is not None:
            raise APIError(
                409, "DUPLICATE_SUBMISSION",
                f"An inspection was already submitted with this client_request_id: {existing}.",
            )
    if not admission.acquire(blocking=False):
        raise APIError(429, "INSPECTION_CAPACITY_REACHED", "Inspection processing capacity is currently full.")

    inspection_id = uuid.uuid4()
    stored: list[StoredUpload | Path] = []
    inspection_persisted = False
    preserve_uploads = False
    processing_root: Path | None = None
    artifact_token: uuid.UUID | None = None
    artifacts_published = False
    completion_persisted = False
    factory = None
    try:
        try:
            factory = get_session_factory()
        except SQLAlchemyError as exc:
            _cleanup_uploads(storage, inspection_id, stored)
            raise APIError(
                500, "DATABASE_PERSISTENCE_FAILED", "The inspection could not be started."
            ) from exc
        storage.begin_upload(inspection_id)
        image_upload = await asyncio.to_thread(
            _write_upload, image, inspection_id, "IMAGE", settings.supported_image_extensions,
            settings.max_image_upload_bytes, settings.max_image_pixels, storage,
        )
        stored.append(image_upload)

        drawing_upload = None
        if drawing is not None:
            drawing_upload = await asyncio.to_thread(
                _write_upload, drawing, inspection_id, "DRAWING", settings.supported_drawing_extensions,
                settings.max_drawing_upload_bytes, settings.max_image_pixels, storage,
            )
            stored.append(drawing_upload)

        # Parts library: with no drawing uploaded (profile auto), identify the part and use its library drawing;
        # an uploaded drawing byte-identical to a library drawing is run from the library (approved tolerances).
        async def store_library_drawing(path):
            upload = await asyncio.to_thread(_store_library_drawing, path, inspection_id, storage)
            stored.append(upload)
            return upload

        selection = await inspection_service.select_drawing(
            library_dirs=settings.library_dirs(), profile=parsed_options.profile, image_path=image_upload.path,
            drawing_upload=drawing_upload, identification_timeout=settings.identification_timeout_seconds,
            store_library_drawing=store_library_drawing, chosen_drawing=chosen_drawing)
        drawing_upload = selection.drawing_upload
        engine_drawing_path = selection.engine_drawing_path
        identification = selection.identification

        # Scale source: a capture counts only if the uploaded image is exactly that capture's rectified image.
        capture_evidence = capture_reference = None
        if capture_id is not None:
            evidence, reason = get_capture_manager().verify_capture(capture_session_id, capture_id, image_upload.sha256)
            capture_evidence = evidence.as_dict() if evidence is not None else None
            capture_reference = {"session_id": capture_session_id, "capture_id": capture_id, "reason": reason}
        # library_drawing selects the drawing (above); it is not an engine option
        engine_options = parsed_options.model_dump(exclude_unset=True, exclude={"library_drawing"})
        engine_mm_per_px, scale_info = qc.resolve_scale(
            engine_options, drawing_upload is not None, capture_evidence, capture_reference)
        if engine_mm_per_px is not None:
            engine_options["mm_per_px"] = engine_mm_per_px

        started_at = datetime.now(timezone.utc)
        inspection = Inspection(
            id=inspection_id,
            status="PROCESSING",
            profile=parsed_options.profile,
            options=engine_options,
            scale_source=scale_info["source"],
            client_request_id=request_uuid,
            started_at=started_at,
            user_id=owner_id,
        )
        source_files = [
            File(
                id=uuid.uuid4(),
                inspection_id=inspection_id,
                kind="SOURCE_IMAGE",
                storage_key=storage.storage_key(image_upload.path),
                original_filename=image_upload.original_filename,
                media_type=image_upload.media_type,
                extension=image_upload.extension,
                size_bytes=image_upload.size_bytes,
                sha256=image_upload.sha256,
            )
        ]
        if drawing_upload is not None:
            source_files.append(
                File(
                    id=uuid.uuid4(),
                    inspection_id=inspection_id,
                    kind="SOURCE_DRAWING",
                    storage_key=storage.storage_key(drawing_upload.path),
                    original_filename=drawing_upload.original_filename,
                    media_type=drawing_upload.media_type,
                    extension=drawing_upload.extension,
                    size_bytes=drawing_upload.size_bytes,
                    sha256=drawing_upload.sha256,
                )
            )
        try:
            await asyncio.to_thread(_persist_processing_start, factory, inspection, source_files)
            inspection_persisted = True
        except _PersistenceError as exc:
            if not exc.uncertain:
                _cleanup_uploads(storage, inspection_id, stored)
            else:
                preserve_uploads = True
            error_code = "DATABASE_OUTCOME_UNCERTAIN" if exc.uncertain else "DATABASE_PERSISTENCE_FAILED"
            message = (
                "The database outcome is uncertain; uploaded files were preserved for recovery."
                if exc.uncertain else "The inspection could not be started."
            )
            raise APIError(500, error_code, message) from exc

        try:
            storage.finish_upload(inspection_id)
        except OSError:
            log.exception("Committed inspection %s retains its upload marker for recovery", inspection_id)

        processing_root = storage.processing_staging_dir(inspection_id)
        outcome = await process_inspection(
            image_upload.path,
            engine_drawing_path,
            engine_options,
            processing_root,
            timeout_seconds=settings.inspection_timeout_seconds,
            max_artifact_bytes=settings.max_artifact_bytes,
            source_image_name=image_upload.original_filename,
            source_drawing_name=drawing_upload.original_filename if drawing_upload else None,
            report_extra=(
                {"drawing_identification": drawing_library.public_identification(identification)}
                if identification else None
            ),
            capture_calibration=evidence.calibration if capture_evidence is not None else None,
        )
        if isinstance(outcome, ProcessingFailure):
            failure_error = _api_error_for_processing_failure(outcome)
            await asyncio.to_thread(
                _persist_failed, factory, inspection_id, outcome.code.value, failure_error.message,
            )
            raise failure_error
        if not isinstance(outcome, ProcessingSuccess):
            raise RuntimeError("The processing service returned an unsupported outcome.")

        # Overall QC verdict: computed here, by the backend, from the engine's evidence and the scale source.
        verdict, scale = inspection_service.decide_verdict(outcome.report, selection, scale_info)
        outcome = dataclasses.replace(
            outcome,
            result_status=verdict["verdict"],
            measurements=measurement_rows(outcome.report, qc_features=verdict["features"]),
        )

        artifact_token = uuid.uuid4()
        artifact_files = await asyncio.to_thread(
            _publish_artifacts, storage, inspection_id, artifact_token, outcome,
        )
        artifacts_published = True
        completed = await asyncio.to_thread(
            _persist_completed, factory, inspection_id, outcome, artifact_files, verdict, scale,
        )
        if completed is not True:
            if completed is False:
                storage.remove_artifact_staging(inspection_id, artifact_token)
                artifacts_published = False
                await asyncio.to_thread(
                    _persist_failed,
                    factory,
                    inspection_id,
                    "DATABASE_PERSISTENCE_FAILED",
                    "The inspection result could not be persisted.",
                )
                raise APIError(
                    500, "DATABASE_PERSISTENCE_FAILED", "The inspection result could not be persisted."
                )
            raise APIError(
                500,
                "DATABASE_OUTCOME_UNCERTAIN",
                "The database outcome is uncertain; generated files were preserved for recovery.",
            )
        completion_persisted = True

        report_size = next(item.size_bytes for item in outcome.artifacts if item.name == "inspection_report.json")
        report = outcome.report if report_size <= settings.max_report_response_bytes else None
        max_measurements = settings.max_measurement_response_records
        measurement_items = [row["details"] for row in outcome.measurements[:max_measurements]]
        if len(json.dumps(measurement_items, separators=(",", ":"), allow_nan=False).encode("utf-8")) \
                > settings.max_measurement_response_bytes:
            measurement_items = []
        files = await asyncio.to_thread(_inspection_file_metadata, factory, inspection_id)
        completed_at = datetime.now(timezone.utc)
        response = InspectionSubmissionResponse(
            inspection_id=inspection_id,
            status="COMPLETED",
            profile=outcome.profile,
            result_status=outcome.result_status,
            verdict=public_verdict(verdict),
            scale=scale,
            summary=outcome.summary,
            report=report,
            measurements=measurement_items,
            total_measurements=len(outcome.measurements),
            measurements_truncated=(
                len(outcome.measurements) > len(measurement_items)
                or not measurement_items and bool(outcome.measurements)
            ),
            files=files,
            status_url=f"/api/v1/inspections/{inspection_id}",
            report_url=f"/api/v1/inspections/{inspection_id}/report",
            measurements_url=f"/api/v1/inspections/{inspection_id}/measurements",
            files_url=f"/api/v1/inspections/{inspection_id}/files",
            created_at=inspection.created_at,
            started_at=started_at,
            completed_at=completed_at,
        )
        return response
    except asyncio.CancelledError:
        if inspection_persisted:
            try:
                persist_task = asyncio.create_task(asyncio.to_thread(
                    _persist_failed,
                    factory,
                    inspection_id,
                    ProcessingFailureCode.PROCESS_CANCELLED.value,
                    "The inspection request was cancelled.",
                ))
                await asyncio.shield(persist_task)
            except Exception:
                log.exception("Could not persist cancellation of inspection %s", inspection_id)
        else:
            _cleanup_uploads(storage, inspection_id, stored)
        raise
    except APIError:
        if not inspection_persisted and not preserve_uploads:
            _cleanup_uploads(storage, inspection_id, stored)
        raise
    except Exception as exc:
        log.exception("Unexpected synchronous inspection failure for %s", inspection_id)
        if inspection_persisted:
            try:
                await asyncio.to_thread(
                    _persist_failed,
                    factory,
                    inspection_id,
                    "INSPECTION_PROCESSING_FAILED",
                    "The inspection could not be processed.",
                )
            except SQLAlchemyError:
                log.exception("Could not persist failure state for inspection %s", inspection_id)
        else:
            _cleanup_uploads(storage, inspection_id, stored)
        if artifact_token is not None and artifacts_published and not completion_persisted:
            try:
                storage.remove_artifact_staging(inspection_id, artifact_token)
            except (OSError, ValueError):
                log.exception("Could not remove unpublished artifacts for %s", inspection_id)
        if not inspection_persisted and isinstance(exc, (OSError, ValueError)):
            raise APIError(500, "STORAGE_FAILURE", "The uploaded files could not be stored.") from exc
        raise APIError(500, "INSPECTION_PROCESSING_FAILED", "The inspection could not be completed.") from exc
    finally:
        if "outcome" in locals() and isinstance(outcome, ProcessingSuccess):
            cleanup_processing_staging(outcome.staging_dir)
        if processing_root is not None:
            try:
                processing_root.rmdir()
            except FileNotFoundError:
                pass
            except OSError:
                log.exception("Could not remove processing staging root for %s", inspection_id)
        admission.release()
