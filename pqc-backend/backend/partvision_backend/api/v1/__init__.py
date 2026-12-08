"""Versioned inspection API routes."""
from fastapi import APIRouter

from .capture import router as capture_router
from .inspections import router as inspections_router
from .library import router as library_router
from .read_inspections import router as read_inspections_router

API_V1_PREFIX = "/api/v1"
router = APIRouter(prefix=API_V1_PREFIX)
router.include_router(inspections_router)
router.include_router(read_inspections_router)
router.include_router(capture_router)
router.include_router(library_router)
