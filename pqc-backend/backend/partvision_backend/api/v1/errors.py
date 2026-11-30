"""Stable error envelope for version 1 API operations."""
import logging

from fastapi import Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ...storage import StorageError


log = logging.getLogger(__name__)


def _is_api_request(request: Request) -> bool:
    return request.url.path == "/api/v1" or request.url.path.startswith("/api/v1/")


class APIError(Exception):
    def __init__(self, status_code: int, error_code: str, message: str):
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


async def api_error_handler(_request: Request, exc: APIError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": exc.error_code,
            "message": exc.message,
        },
    )


async def storage_error_handler(_request: Request, exc: StorageError) -> JSONResponse:
    log.error("Inspection storage is unavailable: %s", exc)
    return JSONResponse(
        status_code=500,
        content={
            "error_code": "STORAGE_FAILURE",
            "message": "The uploaded files could not be stored.",
        },
    )


async def api_unexpected_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not _is_api_request(request):
        raise exc
    log.exception("Unexpected version 1 API failure")
    return JSONResponse(
        status_code=500,
        content={
            "error_code": "INTERNAL_ERROR",
            "message": "The request could not be completed.",
        },
    )


async def api_request_validation_handler(request: Request, exc: RequestValidationError):
    if not _is_api_request(request):
        return await request_validation_exception_handler(request, exc)
    details = [
        {
            "location": list(error.get("loc", ())),
            "error_code": error.get("type", "INVALID_VALUE"),
            "message": error.get("msg", "Invalid value."),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error_code": "VALIDATION_ERROR",
            "message": "One or more request fields are invalid.",
            "details": details,
        },
    )


async def api_http_exception_handler(request: Request, exc: StarletteHTTPException):
    if not _is_api_request(request):
        return await http_exception_handler(request, exc)
    codes = {
        400: ("BAD_REQUEST", "The request is malformed."),
        404: ("NOT_FOUND", "The requested resource was not found."),
        405: ("METHOD_NOT_ALLOWED", "The HTTP method is not supported for this path."),
        413: ("FILE_TOO_LARGE", "The request exceeds the configured size limit."),
        415: ("UNSUPPORTED_FILE_TYPE", "The request media type is not supported."),
        429: ("RATE_LIMITED", "The request limit was exceeded."),
    }
    error_code, message = codes.get(exc.status_code, ("HTTP_ERROR", "The request could not be completed."))
    return JSONResponse(
        status_code=exc.status_code,
        content={"error_code": error_code, "message": message},
    )
