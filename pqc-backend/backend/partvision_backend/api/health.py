"""Application liveness and dependency readiness endpoints."""
import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError

from ..db.session import check_database


log = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live():
    return {"status": "live"}


@router.get("/ready")
def ready():
    from ..settings import get_settings

    problems = get_settings().configuration_problems()
    if any(p.startswith("PQC_DATABASE_URL") for p in problems):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "checks": {"database": "not configured"}, "configuration": problems},
        )
    try:
        check_database()
    except SQLAlchemyError:
        log.exception("Database readiness check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "checks": {"database": "unavailable"}},
        )
    return {"status": "ready", "checks": {"database": "available"}}
