"""Inspection persistence: the processing-start row, failure and completion transactions, artifact
publication and file metadata. Every function takes the session factory explicitly."""
import hashlib
import logging
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select

from ...db.models import File, Inspection, InspectionFeatureResult
from ...processing_service import ProcessingSuccess
from ...storage import FileStorage, StorageError
from .schemas import InspectionFileMetadata
from .upload_validation import CHUNK_SIZE, StoredUpload, _cleanup_uploads  # noqa: F401


log = logging.getLogger(__name__)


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
