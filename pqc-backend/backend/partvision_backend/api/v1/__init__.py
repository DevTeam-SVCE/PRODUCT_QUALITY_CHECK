"""Versioned inspection API routes."""
from fastapi import APIRouter, Depends

from ...auth import require_user
from .auth import router as auth_router
from .capture import router as capture_router
from .inspections import router as inspections_router
from .library import router as library_router
from .read_inspections import router as read_inspections_router

API_V1_PREFIX = "/api/v1"
router = APIRouter(prefix=API_V1_PREFIX)
# authentication routes are open; every other route goes through require_user (enforced when
# settings.auth_required is True; an invalid token is refused either way)
router.include_router(auth_router)
protected = [Depends(require_user)]
router.include_router(inspections_router, dependencies=protected)
router.include_router(read_inspections_router, dependencies=protected)
router.include_router(capture_router, dependencies=protected)
router.include_router(library_router, dependencies=protected)
