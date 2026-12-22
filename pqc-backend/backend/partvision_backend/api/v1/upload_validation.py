"""Inspection uploads: streaming to storage with size limits, content and signature validation, library
drawing copies and the options field. Used by the inspection submission route (api/v1/inspections.py)."""
import hashlib
import json
import logging
from pathlib import Path
import re
import uuid
import warnings

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError

from ...storage import FileStorage, StorageError
from .errors import APIError
from .schemas import InspectionOptions


log = logging.getLogger(__name__)
CHUNK_SIZE = 1024 * 1024
MAX_FILENAME_LENGTH = 255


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
