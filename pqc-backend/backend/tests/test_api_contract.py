import unittest
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import ValidationError

from backend.partvision_backend.api.v1 import API_V1_PREFIX
from backend.partvision_backend.api.v1.schemas import (
    ErrorDetail,
    ErrorResponse,
    FeatureMeasurement,
    InspectionHistoryResponse,
    InspectionOptions,
    InspectionStatusResponse,
    InspectionSubmissionResponse,
)
from backend.partvision_backend.main import app
from backend.partvision_backend.settings import Settings


class TestVersionedApiContract(unittest.TestCase):
    def test_api_prefix_has_submission_route_and_future_contract_paths(self):
        self.assertEqual(API_V1_PREFIX, "/api/v1")
        paths = app.openapi()["paths"]
        self.assertIn("/health/live", paths)
        self.assertIn("/health/ready", paths)
        self.assertIn("/api/v1/inspections", paths)
        self.assertTrue(paths["/api/v1/inspections"]["post"]["x-runtime-route-registered"])
        self.assertTrue(paths["/api/v1/inspections"]["get"]["x-runtime-route-registered"])
        self.assertTrue(paths["/api/v1/inspections/{inspection_id}"]["get"]["x-runtime-route-registered"])

    def test_openapi_documents_operational_routes_and_error_status_codes(self):
        schema = app.openapi()
        post = schema["paths"]["/api/v1/inspections"]["post"]
        self.assertEqual(post["x-implementation-status"], "implemented")
        self.assertTrue(post["x-runtime-route-registered"])
        self.assertIn("multipart/form-data", post["requestBody"]["content"])
        self.assertEqual(
            post["requestBody"]["content"]["multipart/form-data"]["schema"]["required"],
            ["image"],
        )
        self.assertEqual(post["responses"]["200"]["description"], "Successful Response")
        self.assertIn("413", post["responses"])
        self.assertIn("415", post["responses"])
        self.assertIn("422", post["responses"])
        self.assertIn("429", post["responses"])
        self.assertIn("503", post["responses"])
        self.assertIn("504", post["responses"])
        self.assertIn("500", post["responses"])
        get = schema["paths"]["/api/v1/inspections"]["get"]
        self.assertEqual(get["x-implementation-status"], "implemented")
        self.assertTrue(get["x-runtime-route-registered"])
        self.assertIn("404", schema["paths"]["/api/v1/inspections/{inspection_id}"]["get"]["responses"])
        report = schema["paths"]["/api/v1/inspections/{inspection_id}/report"]["get"]
        self.assertIn("413", report["responses"])
        measurements = schema["paths"]["/api/v1/inspections/{inspection_id}/measurements"]["get"]
        self.assertIn("limit", {parameter["name"] for parameter in measurements["parameters"]})
        download = schema["paths"]["/api/v1/inspections/{inspection_id}/files/{file_id}/content"]["get"]
        self.assertIn("application/octet-stream", download["responses"]["200"]["content"])
        self.assertIn("image/png", download["responses"]["200"]["content"])
        self.assertIn("model/step", download["responses"]["200"]["content"])
        self.assertIn("FeatureMeasurement", schema["components"]["schemas"])
        self.assertIn("InspectionOptions", schema["components"]["schemas"])
        self.assertIn("error_code", schema["components"]["schemas"]["ErrorResponse"]["properties"])

    def test_inspection_read_routes_are_registered(self):
        paths = app.openapi()["paths"]
        self.assertIn("get", paths[f"{API_V1_PREFIX}/inspections"])
        self.assertIn("get", paths[f"{API_V1_PREFIX}/inspections/{{inspection_id}}/report"])
        self.assertIn(
            "get", paths[f"{API_V1_PREFIX}/inspections/{{inspection_id}}/files/{{file_id}}/content"]
        )

    def test_uuid_and_aware_timestamp_validation(self):
        inspection_id = uuid4()
        created_at = datetime.now(timezone.utc)
        response = InspectionSubmissionResponse(
            inspection_id=inspection_id,
            status="COMPLETED",
            result_status="DETECTION_ONLY",
            verdict={"verdict": "DETECTION_ONLY", "rule_version": "test", "reasons": ["photo-only"]},
            scale={"source": "none"},
            summary={},
            measurements=[],
            total_measurements=0,
            files=[],
            status_url=f"{API_V1_PREFIX}/inspections/{inspection_id}",
            report_url=f"{API_V1_PREFIX}/inspections/{inspection_id}/report",
            measurements_url=f"{API_V1_PREFIX}/inspections/{inspection_id}/measurements",
            files_url=f"{API_V1_PREFIX}/inspections/{inspection_id}/files",
            created_at=created_at,
            started_at=created_at,
            completed_at=created_at,
        )
        self.assertEqual(response.inspection_id, inspection_id)
        self.assertIsNotNone(response.created_at.tzinfo)
        # only the backend's four verdicts and four scale sources are valid
        for field, value in (("result_status", "PERFECT"), ("result_status", "ENGINE_RESULT")):
            with self.assertRaises(ValidationError):
                InspectionSubmissionResponse(**{**response.model_dump(), field: value})
        with self.assertRaises(ValidationError):
            InspectionSubmissionResponse(**{**response.model_dump(), "scale": {"source": "guessed"}})

        with self.assertRaises(ValidationError):
            InspectionStatusResponse(
                inspection_id=str(inspection_id),
                status="PROCESSING",
                created_at="2026-11-28T10:00:00",
            )
        with self.assertRaises(ValidationError):
            InspectionStatusResponse(
                inspection_id="not-a-uuid",
                status="PROCESSING",
                created_at=created_at,
            )

    def test_request_options_and_pagination_constraints(self):
        options = InspectionOptions.model_validate({"profile": "drawing", "tol": 0.2})
        self.assertEqual(options.profile, "drawing")
        with self.assertRaises(ValidationError):
            InspectionOptions.model_validate({"config": "C:\\private\\config.json"})
        with self.assertRaises(ValidationError):
            InspectionOptions.model_validate({"tol": -0.1})
        with self.assertRaises(ValidationError):
            InspectionOptions.model_validate({"known_mm": ["bore=NaN"]})
        with self.assertRaises(ValidationError):
            InspectionOptions.model_validate({"pockets": "1,2,-3"})
        with self.assertRaises(ValidationError):
            InspectionOptions.model_validate({"segmentation": "shell"})
        with self.assertRaises(ValidationError):
            InspectionHistoryResponse(inspections=[], total=0, limit=101, offset=0)

    def test_feature_measurement_matches_engine_result_shape_without_global_verdict(self):
        result = FeatureMeasurement.model_validate({
            "id": "H1",
            "kind": "hole",
            "status": "OK",
            "dimension_check": "OK",
            "detected": True,
            "nominal": {"x": 12.0, "y": 8.0, "d": 5.0},
            "position_dev_mm": 0.02,
            "diameter_dev_mm": -0.01,
            "note": "",
        })
        self.assertEqual(result.feature_id, "H1")
        self.assertFalse(hasattr(result, "verdict"))
        unknown = FeatureMeasurement.model_validate({
            "id": "U1",
            "kind": "unknown",
            "status": "UNKNOWN",
            "detected": False,
            "measured": {"x": 3.0, "y": 4.0, "size": 2.0},
            "shape": "round",
        })
        self.assertEqual(unknown.measured.size, 2.0)

    def test_error_response_contract(self):
        response = ErrorResponse(
            error_code="VALIDATION_ERROR",
            message="Invalid request.",
            details=[ErrorDetail(location=["body", "options", "tol"],
                                 error_code="GREATER_THAN_EQUAL", message="must be non-negative")],
        )
        self.assertEqual(response.error_code, "VALIDATION_ERROR")
        self.assertEqual(response.details[0].location, ["body", "options", "tol"])

    def test_file_metadata_does_not_expose_storage_location(self):
        from backend.partvision_backend.api.v1.schemas import InspectionFileMetadata

        self.assertNotIn("storage_key", InspectionFileMetadata.model_fields)
        self.assertNotIn("path", InspectionFileMetadata.model_fields)

    def test_upload_settings_can_be_configured_and_reject_invalid_values(self):
        settings = Settings(
            _env_file=None,
            max_image_upload_bytes=1000,
            max_drawing_upload_bytes=2000,
            supported_image_extensions="JPG,png",
            supported_drawing_extensions=".DXF,step",
        )
        self.assertEqual(settings.max_image_upload_bytes, 1000)
        self.assertEqual(settings.supported_image_extensions, (".jpg", ".png"))
        self.assertEqual(settings.supported_drawing_extensions, (".dxf", ".step"))
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, max_image_upload_bytes=0)
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, supported_image_extensions=".jpg,.JPG")
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, max_drawing_upload_bytes=2_147_483_648)
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, max_concurrent_inspections=0)

    def test_health_route_registration_remains_unchanged(self):
        paths = app.openapi()["paths"]
        self.assertEqual(set(paths["/health/live"]), {"get"})
        self.assertEqual(set(paths["/health/ready"]), {"get"})


if __name__ == "__main__":
    unittest.main()
