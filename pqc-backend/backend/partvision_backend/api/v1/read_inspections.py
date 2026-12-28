"""Read-only inspection status, report, file, and measurement operations."""
import json
import logging
import stat
from datetime import timezone
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import qc
from ...db.models import File, Inspection, InspectionFeatureResult
from ...db.session import get_db_session
from ...settings import Settings, get_settings
from ...storage import FileStorage, StorageError, get_storage
from .errors import APIError
from .schemas import (
    LEGACY_POSITION_RESULT,
    FeatureMeasurement,
    InspectionFileMetadata,
    InspectionFilesResponse,
    InspectionHistoryItem,
    InspectionHistoryResponse,
    InspectionMeasurementsResponse,
    InspectionReportResponse,
    InspectionStatusResponse,
)


log = logging.getLogger(__name__)
router = APIRouter()


def _utc(value):
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _inspection_or_404(db: Session, inspection_id: UUID) -> Inspection:
    inspection = db.get(Inspection, inspection_id)
    if inspection is None:
        raise APIError(404, "INSPECTION_NOT_FOUND", "The requested inspection was not found.")
    return inspection


def _position_check(verdict: dict | None) -> dict | None:
    """The stored position_check, with a result word of an older rule (PERFECT / INCONCLUSIVE) mapped to the current
    one and kept as legacy_result. Nothing stored is changed."""
    pc = verdict.get("position_check") if isinstance(verdict, dict) else None
    if not isinstance(pc, dict):
        return None
    word = pc.get("result")
    if word in LEGACY_POSITION_RESULT:
        pc = {**pc, "result": LEGACY_POSITION_RESULT[word], "legacy_result": word}
    return pc


def _verdict_fields(item: Inspection) -> dict:
    details = item.verdict_details if isinstance(item.verdict_details, dict) else {}
    verdict = details.get("verdict") if isinstance(details.get("verdict"), dict) else None
    public = None
    if verdict and item.result_status:
        public = {k: verdict.get(k) for k in qc.PUBLIC_VERDICT_KEYS if k in verdict}
        if "position_check" in public:
            public["position_check"] = _position_check(verdict)
    return {"verdict": public, "scale": details.get("scale") if public else None, "scale_source": item.scale_source}


def _position_headline(item: Inspection) -> dict | None:
    fields = _verdict_fields(item)
    pc = _position_check(fields["verdict"]) if fields["verdict"] else None
    t = pc.get("totals") if pc else None
    if not isinstance(t, dict) or pc.get("result") not in ("MATCHED", "MISMATCH", "NEEDS_REVIEW"):
        return None
    try:
        return {"result": pc["result"], "position_pct": t.get("position_pct"),
                **{k: int(t.get(k) or 0) for k in ("expected", "correct", "misplaced", "missing", "extra",
                                                   "uncertain", "not_checked")}}
    except (TypeError, ValueError):
        return None


def _metadata(item: File) -> InspectionFileMetadata:
    return InspectionFileMetadata(
        file_id=item.id,
        kind=item.kind,
        original_filename=item.original_filename,
        media_type=item.media_type,
        size_bytes=item.size_bytes,
        created_at=_utc(item.created_at),
        content_url=f"/api/v1/inspections/{item.inspection_id}/files/{item.id}/content",
    )


def _safe_file_path(storage: FileStorage, item: File) -> Path:
    try:
        path = storage.resolve_inspection_file(item.inspection_id, item.storage_key)
        info = path.stat()
    except (OSError, ValueError, StorageError) as exc:
        log.warning("Stored file %s is unavailable or has an invalid storage key", item.id)
        raise APIError(404, "FILE_NOT_FOUND", "The requested inspection file was not found.") from exc
    if not stat.S_ISREG(info.st_mode):
        raise APIError(404, "FILE_NOT_FOUND", "The requested inspection file was not found.")
    return path


@router.get(
    "/inspections",
    response_model=InspectionHistoryResponse,
    summary="List inspections",
    description="Returns a stable, paginated inspection history. No authentication or user filtering is implemented.",
)
def list_inspections(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: Literal["PROCESSING", "COMPLETED", "FAILED"] | None = None,
    profile: Literal["auto", "inspect", "drawing"] | None = None,
    result_status: Literal["PASS", "REJECT", "NEEDS_REVIEW", "DETECTION_ONLY", "NOT_EVALUATED"] | None = Query(
        default=None, description="Stored QC verdict; NOT_EVALUATED = completed inspections without a verdict."),
    client_request_id: UUID | None = Query(
        default=None, description="Find the inspection a client submitted (e.g. after a lost response)."),
    db: Session = Depends(get_db_session),
) -> InspectionHistoryResponse:
    conditions = []
    if status is not None:
        conditions.append(Inspection.status == status)
    if profile is not None:
        conditions.append(Inspection.profile == profile)
    if result_status == qc.NOT_EVALUATED:
        conditions += [Inspection.result_status.is_(None), Inspection.status == "COMPLETED"]
    elif result_status is not None:
        conditions.append(Inspection.result_status == result_status)
    if client_request_id is not None:
        conditions.append(Inspection.client_request_id == client_request_id)
    total = db.scalar(select(func.count()).select_from(Inspection).where(*conditions)) or 0
    rows = db.scalars(
        select(Inspection)
        .where(*conditions)
        .order_by(Inspection.created_at.desc(), Inspection.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return InspectionHistoryResponse(
        inspections=[
            InspectionHistoryItem(
                inspection_id=row.id,
                status=row.status,
                result_status=row.result_status,
                scale_source=row.scale_source,
                profile=row.profile,
                created_at=_utc(row.created_at),
                started_at=_utc(row.started_at),
                completed_at=_utc(row.completed_at),
                summary=row.summary,
                position=_position_headline(row),
            )
            for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/inspections/{inspection_id}",
    response_model=InspectionStatusResponse,
    summary="Get inspection status",
)
def get_inspection_status(
    inspection_id: UUID,
    db: Session = Depends(get_db_session),
) -> InspectionStatusResponse:
    item = _inspection_or_404(db, inspection_id)
    return InspectionStatusResponse(
        inspection_id=item.id,
        status=item.status,
        result_status=item.result_status,
        **_verdict_fields(item),
        profile=item.profile,
        summary=item.summary,
        created_at=_utc(item.created_at),
        started_at=_utc(item.started_at),
        completed_at=_utc(item.completed_at),
        error_code=item.error_code,
        error_message=item.error_message,
    )


@router.get(
    "/inspections/{inspection_id}/report",
    response_model=InspectionReportResponse,
    summary="Get inspection report",
    responses={409: {"description": "The inspection has not completed."}},
)
def get_inspection_report(
    inspection_id: UUID,
    db: Session = Depends(get_db_session),
    storage: FileStorage = Depends(get_storage),
    settings: Settings = Depends(get_settings),
) -> InspectionReportResponse:
    item = _inspection_or_404(db, inspection_id)
    if item.status != "COMPLETED":
        raise APIError(409, "REPORT_NOT_READY", "The inspection report is not available yet.")
    report_file = db.scalar(
        select(File).where(File.inspection_id == inspection_id, File.kind == "REPORT_JSON")
    )
    if report_file is None:
        raise APIError(404, "REPORT_NOT_FOUND", "The inspection report was not found.")
    path = _safe_file_path(storage, report_file)
    try:
        if path.stat().st_size > settings.max_report_response_bytes:
            raise APIError(413, "REPORT_TOO_LARGE", "The inspection report exceeds the response size limit.")
    except OSError as exc:
        log.warning("Persisted report for inspection %s could not be stat'ed", inspection_id)
        raise APIError(404, "REPORT_NOT_FOUND", "The inspection report was not found.") from exc
    try:
        with path.open("r", encoding="utf-8") as source:
            report = json.load(source)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        log.exception("Persisted report for inspection %s could not be read", inspection_id)
        raise APIError(500, "REPORT_UNAVAILABLE", "The inspection report could not be read.") from exc
    if not isinstance(report, dict):
        raise APIError(500, "REPORT_UNAVAILABLE", "The inspection report has an invalid format.")
    return InspectionReportResponse(inspection_id=inspection_id, report=report)


@router.get(
    "/inspections/{inspection_id}/files",
    response_model=InspectionFilesResponse,
    summary="List inspection files",
)
def list_inspection_files(
    inspection_id: UUID,
    db: Session = Depends(get_db_session),
) -> InspectionFilesResponse:
    _inspection_or_404(db, inspection_id)
    items = db.scalars(
        select(File).where(File.inspection_id == inspection_id).order_by(File.created_at, File.id)
    ).all()
    return InspectionFilesResponse(files=[_metadata(item) for item in items])


@router.get(
    "/inspections/{inspection_id}/files/{file_id}/content",
    summary="Download inspection file",
    responses={
        200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}},
        404: {"description": "The inspection or file was not found."},
    },
)
def get_inspection_file_content(
    inspection_id: UUID,
    file_id: UUID,
    db: Session = Depends(get_db_session),
    storage: FileStorage = Depends(get_storage),
):
    _inspection_or_404(db, inspection_id)
    item = db.scalar(
        select(File).where(File.id == file_id, File.inspection_id == inspection_id)
    )
    if item is None:
        raise APIError(404, "FILE_NOT_FOUND", "The requested inspection file was not found.")
    path = _safe_file_path(storage, item)
    name = Path(item.original_filename or f"{item.id}{item.extension or ''}").name
    return FileResponse(
        path,
        media_type=item.media_type or "application/octet-stream",
        filename=name,
        content_disposition_type="attachment",
    )


@router.get(
    "/inspections/{inspection_id}/measurements",
    response_model=InspectionMeasurementsResponse,
    summary="Get feature measurements",
    responses={409: {"description": "Measurements are not available yet."}},
)
def get_inspection_measurements(
    inspection_id: UUID,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> InspectionMeasurementsResponse:
    item = _inspection_or_404(db, inspection_id)
    if item.status != "COMPLETED":
        raise APIError(409, "MEASUREMENTS_NOT_READY", "Inspection measurements are not available yet.")
    total = db.scalar(
        select(func.count()).select_from(InspectionFeatureResult)
        .where(InspectionFeatureResult.inspection_id == inspection_id)
    ) or 0
    response_limit = min(limit, settings.max_measurement_response_records)
    rows = db.scalars(
        select(InspectionFeatureResult)
        .where(InspectionFeatureResult.inspection_id == inspection_id)
        .order_by(InspectionFeatureResult.feature_id, InspectionFeatureResult.id)
        .offset(offset)
        .limit(response_limit)
    ).all()
    measurements = []
    for row in rows:
        detail = dict(row.details or {})
        detail.setdefault("id", row.feature_id)
        detail.setdefault("kind", row.kind)
        detail.setdefault("status", row.status)
        detail["size_tolerance_source"] = detail.get(
            "size_tolerance_source", qc.tolerance_source(detail.get("tol_source"))
        )
        detail["position_tolerance_source"] = detail.get(
            "position_tolerance_source", qc.tolerance_source(detail.get("pos_tol_source"))
        )
        detail.setdefault("nominal", {
            "x": row.nominal_x, "y": row.nominal_y, "d": row.nominal_size,
        })
        if row.measured_x is not None or row.measured_y is not None or row.measured_size is not None:
            stored = detail.get("measured") if isinstance(detail.get("measured"), dict) else {}
            # the columns are authoritative for x / y / size; other measured values (opening length / width) stay
            detail["measured"] = {**stored, "x": row.measured_x, "y": row.measured_y, "size": row.measured_size}
        else:
            detail.pop("measured", None)  # no measured values stored: do not present empty ones
        for key in ("dimension_check", "position_dev_mm", "diameter_dev_mm", "tol_mm", "pos_tol_mm", "qc_status"):
            value = getattr(row, key)
            if value is not None:
                detail[key] = value
        if row.tol_source is not None:
            detail["tolerance_source"] = row.tol_source
        measurements.append(FeatureMeasurement.model_validate(detail))
    encoded_measurements = json.dumps(
        [item.model_dump(mode="json") for item in measurements],
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    if len(encoded_measurements) > settings.max_measurement_response_bytes:
        raise APIError(
            413,
            "MEASUREMENTS_TOO_LARGE",
            "The requested measurement page exceeds the response size limit; request a smaller page.",
        )
    return InspectionMeasurementsResponse(
        inspection_id=inspection_id,
        scale_source=item.scale_source,
        measurements=measurements,
        total=total,
        limit=response_limit,
        offset=offset,
    )
