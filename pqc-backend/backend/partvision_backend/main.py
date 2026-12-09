"""FastAPI application entry point."""
import logging
import os
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.health import router as health_router
from .api.v1 import router as api_v1_router
from .api.v1.errors import (
    APIError,
    api_error_handler,
    api_http_exception_handler,
    api_request_validation_handler,
    api_unexpected_exception_handler,
    storage_error_handler,
)
from .api.v1.openapi import openapi_with_current_routes
from .api.v1.upload_limit import UploadRequestSizeLimitMiddleware
from .storage import StorageError
from fastapi.exceptions import RequestValidationError
from .settings import get_settings
from starlette.exceptions import HTTPException as StarletteHTTPException


settings = get_settings()
logging.basicConfig(level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s")
# the engine (also in spawned children) reads the product model mapping from this variable
os.environ.setdefault("PQC_PRODUCT_MODELS_FILE", str(settings.product_models_file))
for _problem in settings.configuration_problems():
    logging.getLogger("partvision_backend.config").error("Configuration: %s", _problem)

app = FastAPI(
    title="PartVision Backend API",
    version="1.0.0",
    description="Internal HTTP API for synchronous PartVision inspection submission and results.",
)
app.state.inspection_semaphore = threading.BoundedSemaphore(settings.max_concurrent_inspections)
app.add_middleware(
    UploadRequestSizeLimitMiddleware,
    max_request_bytes=(
        settings.max_image_upload_bytes
        + settings.max_drawing_upload_bytes
        + settings.max_multipart_overhead_bytes
    ),
)
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
app.include_router(health_router)
app.include_router(api_v1_router)
app.add_exception_handler(APIError, api_error_handler)
app.add_exception_handler(RequestValidationError, api_request_validation_handler)
app.add_exception_handler(StarletteHTTPException, api_http_exception_handler)
app.add_exception_handler(StorageError, storage_error_handler)
app.add_exception_handler(Exception, api_unexpected_exception_handler)
app.openapi = lambda: openapi_with_current_routes(app)
