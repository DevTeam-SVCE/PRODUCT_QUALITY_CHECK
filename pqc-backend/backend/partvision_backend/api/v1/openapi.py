"""OpenAPI metadata for the implemented version 1 inspection operations."""
from typing import Type

from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel

from . import API_V1_PREFIX
from .schemas import (
    ErrorResponse,
    InspectionFilesResponse,
    InspectionHistoryResponse,
    InspectionMeasurementsResponse,
    InspectionOptions,
    InspectionReportResponse,
    InspectionStatusResponse,
    InspectionSubmissionResponse,
)


_MODELS = (
    InspectionOptions,
    InspectionSubmissionResponse,
    InspectionStatusResponse,
    InspectionHistoryResponse,
    InspectionReportResponse,
    InspectionFilesResponse,
    InspectionMeasurementsResponse,
    ErrorResponse,
)


def _register_schema(components: dict, model: Type[BaseModel]) -> None:
    schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
    components.update(schema.pop("$defs", {}))
    components[model.__name__] = schema


def openapi_with_current_routes(app) -> dict:
    """Generate documentation only for registered routes; no planned/fake paths are added."""
    if app.openapi_schema is not None:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    for model in _MODELS:
        _register_schema(components, model)

    api_error = {
        "description": "A standardized error response.",
        "content": {
            "application/json": {
                "schema": {"$ref": "#/components/schemas/ErrorResponse"},
            }
        },
    }
    documented_errors = {
        (f"{API_V1_PREFIX}/inspections", "post"): (
            "413", "415", "422", "429", "500", "503", "504",
        ),
        (f"{API_V1_PREFIX}/inspections", "get"): ("422", "500"),
        (f"{API_V1_PREFIX}/inspections/{{inspection_id}}", "get"): ("404", "422", "500"),
        (f"{API_V1_PREFIX}/inspections/{{inspection_id}}/report", "get"):
            ("404", "409", "413", "422", "500"),
        (f"{API_V1_PREFIX}/inspections/{{inspection_id}}/files", "get"): ("404", "422", "500"),
        (f"{API_V1_PREFIX}/inspections/{{inspection_id}}/files/{{file_id}}/content", "get"):
            ("404", "422", "500"),
        (f"{API_V1_PREFIX}/inspections/{{inspection_id}}/measurements", "get"):
            ("404", "409", "413", "422", "500"),
    }
    for path, operations in schema.get("paths", {}).items():
        if not path.startswith(f"{API_V1_PREFIX}/"):
            continue
        for method, operation in operations.items():
            operation["x-implementation-status"] = "implemented"
            operation["x-runtime-route-registered"] = True
            operation.setdefault("tags", ["Inspections"])
            for status in documented_errors.get((path, method), ()):
                operation["responses"].setdefault(status, api_error)

    submit_path = schema["paths"].get(f"{API_V1_PREFIX}/inspections", {})
    submit = submit_path.get("post")
    if submit:
        request = submit.get("requestBody", {}).get("content", {}).get("multipart/form-data", {}).get("schema", {})
        request["required"] = ["image"]

    download = schema["paths"].get(
        f"{API_V1_PREFIX}/inspections/{{inspection_id}}/files/{{file_id}}/content", {}
    ).get("get")
    if download:
        download["responses"]["200"] = {
            "description": "The requested inspection file as a binary attachment.",
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in (
                    "image/png",
                    "image/jpeg",
                    "application/dxf",
                    "application/json",
                    "model/step",
                    "text/csv",
                    "application/octet-stream",
                )
            },
        }

    schema["info"]["description"] = (
        "Internal-only PartVision inspection API. POST submissions are processed synchronously in a spawned "
        "child process, then persisted to PostgreSQL with their report, measurements, and file metadata. "
        "All registered /api/v1 operations are implemented. Authentication is not implemented; "
        "inspection UUIDs are identifiers, not authorization. Restrict network access until an access-control "
        "boundary is deployed. Errors use {error_code, message, details?}; internal paths, SQL errors, and "
        "stack traces are not public API data."
    )
    app.openapi_schema = schema
    return schema
