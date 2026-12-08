"""Inspection submission and source file validation."""
import asyncio
import dataclasses
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import uuid
import warnings
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File as FormFile, Form, Request, UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select

from ... import qc
from ... import drawing_library
from ...capture_sessions import get_capture_manager
from ...db.models import File, Inspection, InspectionFeatureResult
from ...db.session import get_session_factory
from ...processing_service import (
    ProcessingFailure,
    ProcessingFailureCode,
    ProcessingSuccess,
    cleanup_processing_staging,
    measurement_rows,
    process_inspection,
)
from ...settings import Settings, get_settings
from ...storage import FileStorage, StorageError, get_storage
from .errors import APIError
from .schemas import (
    ErrorResponse,
    InspectionFileMetadata,
    InspectionOptions,
    InspectionSubmissionResponse,
)


log = logging.getLogger(__name__)
router = APIRouter()
CHUNK_SIZE = 1024 * 1024
MAX_FILENAME_LENGTH = 255


def get_inspection_semaphore(request: Request) -> threading.BoundedSemaphore:
    return request.app.state.inspection_semaphore

MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".dxf": "application/dxf",
    ".json": "application/json",
    ".step": "model/step",
    ".stp": "model/step",
}
# STEP/STP is not accepted for inspections: the projected 2D view is guessed and a STEP file carries no approved
# tolerances. It returns through the parts library (Phase 1) with an explicit view and tolerance reference.
UNSUPPORTED_DRAWING_EXTENSIONS = {".step", ".stp"}
_UUID_TEXT = re.compile(r"^[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}$")
_CAPTURE_ID_TEXT = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
DXF_BINARY_SIGNATURE = b"AutoCAD Binary DXF\r\n\x1a\x00"


class StoredUpload:
    def __init__(self, path: Path, size_bytes: int, sha256: str, extension: str, media_type: str,
                 original_filename: str):
        self.path = path
        self.size_bytes = size_bytes
        self.sha256 = sha256
        self.extension = extension
        self.media_type = media_type
        self.original_filename = original_filename


def _client_filename(filename: str | None, extension: str) -> str:
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if char.isprintable() and char not in "\r\n")
    if not name or name in (".", ".."):
        name = f"upload{extension}"
    return name[:MAX_FILENAME_LENGTH]


def _validate_signature(extension: str, path: Path, prefix: bytes, tail: bytes, max_pixels: int) -> None:
    valid = False
    if extension in (".jpg", ".jpeg"):
        _validate_image(path, "JPEG", max_pixels)
        return
    elif extension == ".png":
        _validate_image(path, "PNG", max_pixels)
        return
    elif extension == ".dxf":
        if prefix.startswith(DXF_BINARY_SIGNATURE):
            valid = True
        else:
            saw_section = saw_endsec = saw_eof = False
            previous_was_zero = False
            with path.open("rb") as source:
                for line in source:
                    value = line.strip().upper()
                    if previous_was_zero:
                        saw_section |= value == b"SECTION"
                        saw_endsec |= value == b"ENDSEC"
                        saw_eof |= value == b"EOF"
                    previous_was_zero = value == b"0"
            valid = saw_section and saw_endsec and saw_eof
    elif extension == ".json":
        try:
            with path.open("r", encoding="utf-8-sig") as source:
                data = json.load(source)
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError):
            data = None
        valid = isinstance(data, dict) and isinstance(data.get("outline"), dict) and \
            data["outline"].get("type") in ("rect", "circle", "polygon")
    elif extension in (".step", ".stp"):
        head = prefix.lstrip(b"\xef\xbb\xbf \t\r\n")
        valid = head.startswith(b"ISO-10303-21;") and b"END-ISO-10303-21;" in tail

    if not valid:
        raise APIError(422, "INVALID_FILE_CONTENT", "The uploaded file content is invalid for its file type.")


def _delete_partial(storage: FileStorage, inspection_id: uuid.UUID, path: Path) -> None:
    try:
        storage.delete_file(inspection_id, path)
    except OSError:
        log.exception("Failed to remove a partial inspection upload")


def _validate_image(path: Path, expected_format: str, max_pixels: int) -> None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as image:
                width, height = image.size
                if width <= 0 or height <= 0:
                    raise APIError(422, "INVALID_FILE_CONTENT", "The uploaded image has invalid dimensions.")
                if width > max_pixels or height > max_pixels or width * height > max_pixels:
                    raise APIError(413, "IMAGE_PIXEL_LIMIT_EXCEEDED", "The uploaded image exceeds the pixel limit.")
                if image.format != expected_format:
                    raise APIError(422, "INVALID_FILE_CONTENT", "The uploaded image format does not match its extension.")
                image.verify()
            with Image.open(path) as image:
                image.load()
    except APIError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning, UnidentifiedImageError,
            OSError, SyntaxError, ValueError) as exc:
        raise APIError(422, "INVALID_FILE_CONTENT", "The uploaded image is corrupt or truncated.") from exc


def _write_upload(upload: UploadFile, inspection_id: uuid.UUID, kind: str, extensions: tuple[str, ...],
                  max_bytes: int, max_pixels: int, storage: FileStorage) -> StoredUpload:
    filename = upload.filename or ""
    extension = Path(filename.replace("\\", "/")).suffix.lower()
    if extension not in extensions or extension not in MEDIA_TYPES:
        raise APIError(415, "UNSUPPORTED_FILE_TYPE", "The uploaded file extension is not supported.")

    path = storage.upload_path(inspection_id, f"{uuid.uuid4()}{extension}")
    try:
        upload.file.seek(0)
        hasher = hashlib.sha256()
        size_bytes = 0
        prefix = bytearray()
        tail = b""
        with storage.open_upload(inspection_id, path) as target:
            while True:
                chunk = upload.file.read(CHUNK_SIZE)
                if not chunk:
                    break
                size_bytes += len(chunk)
                if size_bytes > max_bytes:
                    raise APIError(413, "FILE_TOO_LARGE", f"The {kind.lower()} exceeds its configured size limit.")
                storage.touch_upload(inspection_id)
                target.write(chunk)
                hasher.update(chunk)
                if len(prefix) < 512:
                    prefix.extend(chunk[:512 - len(prefix)])
                tail = (tail + chunk)[-512:]
    except APIError:
        _delete_partial(storage, inspection_id, path)
        raise
    except OSError as exc:
        _delete_partial(storage, inspection_id, path)
        raise APIError(500, "STORAGE_FAILURE", "The uploaded file could not be stored.") from exc
    except Exception as exc:
        _delete_partial(storage, inspection_id, path)
        raise APIError(500, "STORAGE_FAILURE", "The uploaded file could not be stored.") from exc

    if size_bytes == 0:
        _delete_partial(storage, inspection_id, path)
        raise APIError(422, "INVALID_FILE_CONTENT", "Uploaded files must not be empty.")

    try:
        if extension in (".jpg", ".jpeg", ".png"):
            _validate_image(path, "JPEG" if extension in (".jpg", ".jpeg") else "PNG", max_pixels)
        else:
            _validate_signature(extension, path, bytes(prefix), tail, max_pixels)
    except OSError as exc:
        _delete_partial(storage, inspection_id, path)
        raise APIError(500, "STORAGE_FAILURE", "The stored upload could not be validated.") from exc
    except APIError:
        _delete_partial(storage, inspection_id, path)
        raise
    except Exception as exc:
        _delete_partial(storage, inspection_id, path)
        raise APIError(
            422, "INVALID_FILE_CONTENT", "The uploaded file content could not be validated."
        ) from exc

    return StoredUpload(
        path=path,
        size_bytes=size_bytes,
        sha256=hasher.hexdigest(),
        extension=extension,
        media_type=MEDIA_TYPES[extension],
        original_filename=_client_filename(filename, extension),
    )


def _store_library_drawing(source: Path, inspection_id: uuid.UUID, storage: FileStorage) -> StoredUpload:
    """Copy an identified library drawing into the inspection's uploads, so the inspection keeps the exact
    drawing it was checked against (SOURCE_DRAWING), even if the library changes later."""
    extension = source.suffix.lower()
    if extension not in MEDIA_TYPES:
        raise APIError(500, "STORAGE_FAILURE", "The identified library drawing has an unsupported type.")
    path = storage.upload_path(inspection_id, f"{uuid.uuid4()}{extension}")
    hasher = hashlib.sha256()
    size_bytes = 0
    try:
        with source.open("rb") as origin, storage.open_upload(inspection_id, path) as target:
            for chunk in iter(lambda: origin.read(CHUNK_SIZE), b""):
                size_bytes += len(chunk)
                target.write(chunk)
                hasher.update(chunk)
    except (OSError, StorageError) as exc:
        _delete_partial(storage, inspection_id, path)
        raise APIError(500, "STORAGE_FAILURE", "The identified library drawing could not be stored.") from exc
    return StoredUpload(
        path=path, size_bytes=size_bytes, sha256=hasher.hexdigest(), extension=extension,
        media_type=MEDIA_TYPES[extension], original_filename=_client_filename(source.name, extension),
    )


def _parse_options(options_text: str | None) -> InspectionOptions:
    if options_text is None:
        return InspectionOptions()
    if len(options_text) > 8192:
        raise APIError(422, "INVALID_OPTIONS", "The options field exceeds its maximum length.")
    try:
        def reject_nonstandard_constant(value):
            raise ValueError(f"Invalid JSON constant: {value}")

        value = json.loads(options_text, parse_constant=reject_nonstandard_constant)
    except (json.JSONDecodeError, TypeError, ValueError, RecursionError) as exc:
        raise APIError(422, "INVALID_OPTIONS", "The options field must contain valid JSON.") from exc
    if not isinstance(value, dict):
        raise APIError(422, "INVALID_OPTIONS", "The options field must be a JSON object.")
    try:
        return InspectionOptions.model_validate(value)
    except ValidationError as exc:
        raise APIError(422, "INVALID_OPTIONS", "The options field contains unsupported or invalid values.") from exc


def _cleanup_uploads(storage: FileStorage, inspection_id: uuid.UUID, uploads: list[StoredUpload | Path]) -> None:
    for upload in reversed(uploads):
        path = upload.path if isinstance(upload, StoredUpload) else upload
        _delete_partial(storage, inspection_id, path)
    try:
        storage.finish_upload(inspection_id)
    except OSError:
        log.exception("Failed to remove the upload-in-progress marker")
    try:
        storage.remove_empty_inspection_dirs(inspection_id)
    except OSError:
        log.exception("Failed to remove empty directories for a partial inspection upload")


class _PersistenceError(Exception):
    def __init__(self, uncertain: bool = False):
        self.uncertain = uncertain


def _check_start_commit(factory, inspection_id: uuid.UUID, storage_keys: set[str]) -> bool | None:
    session = None
    try:
        session = factory()
        inspection = session.get(Inspection, inspection_id)
        if inspection is None:
            return False
        keys = set(session.scalars(
            select(File.storage_key).where(File.inspection_id == inspection_id)
        ).all())
        return storage_keys.issubset(keys)
    except SQLAlchemyError:
        log.exception("Could not verify inspection start transaction %s", inspection_id)
        return None
    finally:
        if session is not None:
            session.close()


def _persist_processing_start(factory, inspection: Inspection, files: list[File]) -> None:
    storage_keys = {item.storage_key for item in files}
    try:
        with factory.begin() as session:
            session.add(inspection)
            session.add_all(files)
    except SQLAlchemyError as exc:
        log.exception("Could not persist inspection %s before engine execution", inspection.id)
        committed = _check_start_commit(factory, inspection.id, storage_keys)
        if committed is True:
            return
        raise _PersistenceError(uncertain=committed is None) from exc


def _persist_failed(factory, inspection_id: uuid.UUID, code: str, message: str) -> None:
    with factory.begin() as session:
        inspection = session.get(Inspection, inspection_id)
        if inspection is None or inspection.status != "PROCESSING":
            return
        inspection.status = "FAILED"
        inspection.error_code = code[:64]
        inspection.error_message = message[:1000]
        inspection.completed_at = datetime.now(timezone.utc)


def _check_completed_commit(factory, inspection_id: uuid.UUID, storage_keys: set[str]) -> bool | None:
    session = None
    try:
        session = factory()
        inspection = session.get(Inspection, inspection_id)
        if inspection is None:
            return False
        keys = set(session.scalars(
            select(File.storage_key).where(File.inspection_id == inspection_id)
        ).all())
        return inspection.status == "COMPLETED" and storage_keys.issubset(keys)
    except SQLAlchemyError:
        log.exception("Could not verify inspection completion transaction %s", inspection_id)
        return None
    finally:
        if session is not None:
            session.close()


def _publish_artifacts(storage: FileStorage, inspection_id: uuid.UUID, token: uuid.UUID,
                       outcome: ProcessingSuccess) -> list[File]:
    directory = storage.artifact_staging_dir(inspection_id, token)
    published: list[File] = []
    try:
        for artifact in outcome.artifacts:
            if artifact.name not in {
                "inspection_annotated.png",
                "inspection_measurements.csv",
                "inspection_report.json",
            }:
                raise StorageError("The engine returned an unsupported artifact.")
            destination = directory / artifact.name
            temporary = directory / f".{artifact.name}.{uuid.uuid4().hex}.tmp"
            digest = hashlib.sha256()
            size = 0
            try:
                with artifact.path.open("rb") as source, temporary.open("xb") as target:
                    while chunk := source.read(CHUNK_SIZE):
                        target.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                    target.flush()
                    os.fsync(target.fileno())
                if size != artifact.size_bytes or digest.hexdigest() != artifact.sha256:
                    raise StorageError("A generated artifact changed before it could be published.")
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)

            published.append(File(
                id=uuid.uuid4(),
                inspection_id=inspection_id,
                kind=artifact.kind,
                storage_key=storage.storage_key(destination),
                original_filename=artifact.name,
                media_type=artifact.media_type,
                extension=destination.suffix,
                size_bytes=size,
                sha256=digest.hexdigest(),
            ))
        if not any(item.kind == "REPORT_JSON" for item in published):
            raise StorageError("The engine did not generate the required report artifact.")
        return published
    except BaseException:
        try:
            storage.remove_artifact_staging(inspection_id, token)
        except (OSError, ValueError):
            log.exception("Could not clean incomplete artifact publication for %s", inspection_id)
        raise


def _persist_completed(factory, inspection_id: uuid.UUID, outcome: ProcessingSuccess,
                       artifact_files: list[File], verdict: dict | None = None,
                       scale: dict | None = None) -> bool | None:
    storage_keys = {item.storage_key for item in artifact_files}
    try:
        with factory.begin() as session:
            inspection = session.get(Inspection, inspection_id)
            if inspection is None or inspection.status != "PROCESSING":
                raise SQLAlchemyError("The inspection is not in PROCESSING state.")
            inspection.status = "COMPLETED"
            inspection.result_status = verdict["verdict"] if verdict else None
            inspection.verdict_rule_version = verdict["rule_version"] if verdict else None
            inspection.verdict_details = {"verdict": verdict, "scale": scale} if verdict else None
            inspection.scale_source = scale["source"] if scale else None
            inspection.profile = outcome.profile or inspection.profile
            inspection.summary = outcome.summary
            inspection.completed_at = datetime.now(timezone.utc)
            session.add_all(artifact_files)
            session.add_all([
                InspectionFeatureResult(
                    inspection_id=inspection_id,
                    feature_id=row["feature_id"],
                    kind=row.get("kind"),
                    status=row["status"],
                    nominal_size=row.get("nominal_size"),
                    measured_size=row.get("measured_size"),
                    nominal_x=row.get("nominal_x"),
                    nominal_y=row.get("nominal_y"),
                    measured_x=row.get("measured_x"),
                    measured_y=row.get("measured_y"),
                    dimension_check=row.get("dimension_check"),
                    position_dev_mm=row.get("position_dev_mm"),
                    diameter_dev_mm=row.get("diameter_dev_mm"),
                    tol_mm=row.get("tol_mm"),
                    pos_tol_mm=row.get("pos_tol_mm"),
                    tol_source=row.get("tol_source"),
                    qc_status=row.get("qc_status"),
                    details=row.get("details"),
                )
                for row in outcome.measurements
            ])
        return True
    except SQLAlchemyError:
        log.exception("Could not persist completed inspection %s", inspection_id)
        return _check_completed_commit(factory, inspection_id, storage_keys)


def _inspection_file_metadata(factory, inspection_id: uuid.UUID) -> list[InspectionFileMetadata]:
    with factory() as session:
        files = session.scalars(
            select(File).where(File.inspection_id == inspection_id).order_by(File.created_at, File.id)
        ).all()
        return [
            InspectionFileMetadata(
                file_id=item.id,
                kind=item.kind,
                original_filename=item.original_filename,
                media_type=item.media_type,
                size_bytes=item.size_bytes,
                created_at=(
                    item.created_at.replace(tzinfo=timezone.utc)
                    if item.created_at.tzinfo is None else item.created_at
                ),
                content_url=f"/api/v1/inspections/{inspection_id}/files/{item.id}/content",
            )
            for item in files
        ]


def _find_client_request(request_uuid: uuid.UUID) -> uuid.UUID | None:
    factory = get_session_factory()
    with factory() as session:
        return session.scalar(select(Inspection.id).where(Inspection.client_request_id == request_uuid))


def public_verdict(verdict: dict | None) -> dict | None:
    """The verdict object returned by the API (per-feature QC statuses are on the measurement rows)."""
    if not verdict:
        return None
    return {k: verdict.get(k) for k in ("verdict", "rule_version", "reasons", "feature_counts", "alignment",
                                        "required_features")}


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
) -> InspectionSubmissionResponse:
    """Run one bounded inspection request synchronously and persist its result."""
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
    if parsed_options.profile == "drawing" and drawing is None:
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
        library = await asyncio.to_thread(drawing_library.list_drawings, settings.library_dirs())
        engine_drawing_path = drawing_upload.path if drawing_upload else None
        identification = None
        if drawing_upload is None and parsed_options.profile == "auto" and library:
            identification = await drawing_library.identify_drawing(
                image_upload.path, library, timeout_seconds=settings.identification_timeout_seconds)
            if identification["drawing"] is not None:
                drawing_upload = await asyncio.to_thread(
                    _store_library_drawing, identification["drawing"], inspection_id, storage)
                stored.append(drawing_upload)
                engine_drawing_path = identification["drawing"]
        elif drawing_upload is not None and library:
            library_match = await asyncio.to_thread(drawing_library.find_by_sha256, library, drawing_upload.sha256)
            if library_match is not None:
                engine_drawing_path = library_match
                identification = {"attempted": False, "method": "uploaded_library_drawing",
                                  "library_size": len(library), "name": library_match.name}

        # Scale source: a capture counts only if the uploaded image is exactly that capture's rectified image.
        capture_evidence = capture_reference = None
        if capture_id is not None:
            evidence, reason = get_capture_manager().verify_capture(capture_session_id, capture_id, image_upload.sha256)
            capture_evidence = evidence.as_dict() if evidence is not None else None
            capture_reference = {"session_id": capture_session_id, "capture_id": capture_id, "reason": reason}
        engine_options = parsed_options.model_dump(exclude_unset=True)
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
        scale = qc.finish_scale(scale_info, outcome.report)
        verdict = qc.evaluate(outcome.report, has_drawing=drawing_upload is not None, scale=scale)
        if identification and identification.get("method") == "automatic_identification" \
                and identification.get("drawing") is None:
            verdict["reasons"].append(
                "no drawing uploaded and the part was not identified in the drawing library "
                f"({identification.get('reason') or 'no match'}); attach the drawing to check it")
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
