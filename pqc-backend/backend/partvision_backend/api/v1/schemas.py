"""Typed request and response schemas for the version 1 inspection API."""
import math
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_serializer


InspectionStatus = Literal["PROCESSING", "COMPLETED", "FAILED"]
# Overall QC verdict, computed only by the backend (partvision_backend/qc.py). null = not evaluated.
ResultStatus = Literal["PASS", "REJECT", "NEEDS_REVIEW", "DETECTION_ONLY"]
ScaleSource = Literal["capture_calibration", "manual_entry", "drawing_fit", "none"]


class PositionCounts(BaseModel):
    """Feature counts of one kind (or all kinds). Percentages are null when a feature could not be checked."""

    expected: int
    detected: int
    missing: int
    not_checked: int
    correct: int
    misplaced: int
    uncertain: int
    wrong_size: int
    extra: int = 0
    cannot_decide: int = Field(default=0, description="Holes neither found nor shown absent (hole-scale structure at "
                                                      "their place): counted in not_checked, never missing.")
    detection_pct: float | None = None
    position_pct: float | None = None


class PositionDefect(BaseModel):
    feature_id: str
    kind: str
    problem: Literal["missing", "misplaced", "wrong_size", "extra", "pattern"]
    detail: str
    deviation_mm: float | None = None


class PositionNote(BaseModel):
    feature_id: str
    kind: str
    reason: str


class PositionExtra(BaseModel):
    feature_id: str
    kind: str
    size_mm: float | None = None
    at_mm: list[float | None] = Field(default_factory=list)


class PositionSurfaceMark(BaseModel):
    """A region that stands out from the surface (colour, texture) without a physical wall: not an extra feature."""

    feature_id: str
    size_mm: float | None = None
    at_mm: list[float | None] = Field(default_factory=list)
    reason: str | None = None


class PositionPatternCheck(BaseModel):
    check: str
    status: str | None = None
    note: str = ""


class PositionFeature(BaseModel):
    """One expected feature's positional class (each expected feature exactly once)."""

    feature_id: str
    kind: str
    position: Literal["correct", "misplaced", "uncertain", "missing", "not_checked"]
    presence: Literal["found", "missing", "cannot_decide"] | None = Field(
        default=None, description="found (measured), missing (searched and the place is plain: evidence of absence) "
                                  "or cannot_decide (not measurable, not shown absent); null when not searched or on "
                                  "older rules.")
    deviation_mm: float | None = None
    limit_mm: float | None = None
    uncertainty_mm: float | None = None
    reason: str | None = None


PositionResult = Literal["MATCHED", "MISMATCH", "NEEDS_REVIEW"]
LEGACY_POSITION_RESULT = {"PERFECT": "MATCHED", "INCONCLUSIVE": "NEEDS_REVIEW"}


class PositionCheck(BaseModel):
    """Feature presence and positional verification (partvision/positional.py), computed by the backend: the
    primary inspection result. MATCHED (all found and verified in position, nothing extra, pattern checks agree,
    trusted comparison), MISMATCH (a confirmed missing, misplaced, grossly wrong-size or extra feature, or an off
    pattern) or NEEDS_REVIEW (the photo cannot decide; a possible defect is never a confirmed MISMATCH).
    Inspections stored before rule 2026-12-28 said PERFECT / INCONCLUSIVE: mapped to MATCHED / NEEDS_REVIEW on read
    (legacy_result keeps the stored word). It does not replace the QC verdict."""

    rule_version: str
    result: PositionResult
    legacy_result: str | None = Field(default=None, description="The stored result word of an older rule, if mapped.")
    trusted_comparison: bool
    confirmed: bool | None = Field(default=None, description="True when the result is decided on a trusted "
                                                             "comparison (MATCHED or MISMATCH); null on older rules.")
    affected_features: list[str] = Field(default_factory=list)
    features: list[PositionFeature] = Field(default_factory=list)
    reference: dict[str, Any] | None = Field(default=None, description="Positional reference: model, datums, "
                                                                       "consistency of the photo's mapping.")
    by_kind: dict[str, PositionCounts]
    totals: PositionCounts
    defects: list[PositionDefect] = Field(default_factory=list)
    uncertain: list[PositionNote] = Field(default_factory=list)
    not_checked: list[PositionNote] = Field(default_factory=list)
    extras: list[PositionExtra] = Field(default_factory=list)
    surface_marks: list[PositionSurfaceMark] = Field(default_factory=list)
    capture_quality: dict[str, Any] | None = Field(
        default=None, description="How the photo's geometry limits the comparison (mapping model, consistency, "
                                  "face-height scale conflict, parallax features, undecided presence) with "
                                  "operator warnings; null on older rules.")
    pattern_checks: list[PositionPatternCheck] = Field(default_factory=list)
    summary: str | None = None
    reasons: list[str] = Field(default_factory=list)
    basis: str | None = None

    @field_validator("result", mode="before")
    @classmethod
    def _legacy(cls, v):
        return LEGACY_POSITION_RESULT.get(v, v)


class PositionHeadline(BaseModel):
    """The positional result shown in the history list (same values as verdict.position_check)."""

    result: PositionResult
    position_pct: float | None = None
    expected: int
    correct: int
    misplaced: int
    missing: int
    extra: int
    uncertain: int
    not_checked: int


class QCVerdict(BaseModel):
    """Why the inspection got its result_status."""

    verdict: ResultStatus
    rule_version: str
    reasons: list[str]
    feature_counts: dict[str, int] | None = None
    alignment: dict[str, Any] | None = None
    required_features: str | None = None
    comparison_doubts: list[str] | None = Field(
        default=None, description="Why the comparison with the drawing is in doubt (mirror image, ambiguous "
                                  "alignment or identification): nothing is confirmed while any is present.")
    tolerances: dict[str, Any] | None = Field(
        default=None, description="Tolerance source of the judged features: counts per source and the features "
                                  "without an approved tolerance.")
    identification: dict[str, Any] | None = Field(
        default=None, description="Drawing identification used for this verdict: status identified / ambiguous / "
                                  "not_identified, scores and the product model.")
    position_check: PositionCheck | None = Field(
        default=None, description="Feature presence and positional verification. Null for photo-only inspections "
                                  "and for inspections stored before it existed (2026-12-23).")


class ScaleUnits(BaseModel):
    feature_results: str | None = None
    image_dims: str = "px"
    image_dims_mm_available: bool = False


class MeasurementBasis(BaseModel):
    """What the millimetre values are: calibrated_measurement, image_estimate or pixels_only. accuracy_validated is
    False until measurements are compared with independently measured parts."""

    kind: Literal["calibrated_measurement", "image_estimate", "pixels_only"]
    accuracy_validated: bool = False
    statement: str
    image_uncertainty_mm: dict[str, float] | None = None
    uncertainty_excludes: list[str] = Field(default_factory=list)


class ScaleInfo(BaseModel):
    """Where the inspection's mm scale came from. Only a verified, validated capture_calibration supports PASS."""

    source: ScaleSource
    mm_per_px: float | None = None
    independent: bool = False
    validated: bool = False
    issues: list[str] = Field(default_factory=list)
    capture: dict[str, Any] | None = None
    engine_scale_from: str | None = None
    drawing_alignment_px_per_mm: float | None = None
    scale_conflict: dict[str, Any] | None = Field(
        default=None, description="Set when the capture scale did not fit the drawing (the face is above the A4 "
                                  "sheet, or the part is not to drawing size): the engine aligned at the drawing's own "
                                  "scale; fixed vs fitted px/mm, their difference and both alignments' scores. "
                                  "Absolute size is then not verified.")
    units: ScaleUnits | None = None
    measurement_basis: MeasurementBasis | None = None


class InspectionOptions(BaseModel):
    """Subset of PartVision analysis options intended for the future HTTP API."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    profile: Literal["auto", "inspect", "drawing"] = "auto"
    shape: Literal["auto", "round", "other"] = "auto"
    known_mm: list[str] = Field(default_factory=list, max_length=50)
    bore_mm: float | None = Field(default=None, gt=0, le=100_000)
    pockets: str = Field(default="", max_length=2000)
    hole_polarity: Literal["dark", "bright"] = "dark"
    segmentation: Literal["auto", "edges", "otsu"] | None = None
    tol: float | None = Field(default=None, ge=0, le=1_000)
    pos_tol: float | None = Field(default=None, ge=0, le=1_000)
    detect_pos_tol: float | None = Field(default=None, ge=0, le=1_000)
    detect_size_tol: float | None = Field(default=None, ge=0, le=1_000)
    mm_per_px: float | None = Field(default=None, gt=0, le=1_000)
    ignore_calib: bool = False
    calib_fixed_scale: bool = False
    mirror: Literal["auto", "no", "yes"] = "auto"
    library_drawing: str | None = Field(
        default=None, min_length=1, max_length=200, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.\- ]*\.(dxf|json)$",
        description="File name of a parts-library drawing (GET /api/v1/library/parts) to compare the photo with "
                    "instead of identifying the part automatically: the user's choice of product / face, e.g. to "
                    "settle an ambiguous identification. Not with an uploaded drawing or profile 'inspect'.")

    @field_validator("known_mm")
    @classmethod
    def validate_known_dimensions(cls, values):
        for value in values:
            if not isinstance(value, str) or "=" not in value:
                raise ValueError("each known_mm item must use FEATURE=MM format")
            feature, dimension = value.split("=", 1)
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", feature.strip()):
                raise ValueError("known_mm feature names must be simple identifiers")
            try:
                parsed_dimension = float(dimension)
            except ValueError as exc:
                raise ValueError("known_mm dimensions must be numeric") from exc
            if not math.isfinite(parsed_dimension) or not 0 < parsed_dimension <= 100_000:
                raise ValueError("known_mm dimensions must be finite and between 0 and 100000 mm")
            if len(value) > 100:
                raise ValueError("known_mm items must be at most 100 characters")
        return values

    @field_validator("pockets")
    @classmethod
    def validate_pocket_estimates(cls, value):
        if not value:
            return value
        for pocket in value.split(";"):
            coordinates = pocket.split(",")
            if len(coordinates) != 3:
                raise ValueError("pockets must use x,y,r;... format")
            try:
                x, y, radius = (float(coordinate) for coordinate in coordinates)
            except ValueError as exc:
                raise ValueError("pocket coordinates must be numeric") from exc
            if not all(math.isfinite(number) and abs(number) <= 40_000_000 for number in (x, y)) or \
                    not math.isfinite(radius) or not 0 < radius <= 40_000_000:
                raise ValueError("pocket coordinates must be finite and radius must be positive and bounded")
        return value


class InspectionSubmissionResponse(BaseModel):
    inspection_id: UUID
    status: Literal["COMPLETED"]
    profile: str | None = None
    result_status: ResultStatus
    verdict: QCVerdict
    scale: ScaleInfo
    summary: dict[str, Any]
    report: dict[str, Any] | None = None
    measurements: list[dict[str, Any]]
    total_measurements: int = Field(ge=0)
    measurements_truncated: bool = False
    files: list["InspectionFileMetadata"]
    status_url: str = Field(min_length=1)
    report_url: str = Field(min_length=1)
    measurements_url: str = Field(min_length=1)
    files_url: str = Field(min_length=1)
    created_at: AwareDatetime
    started_at: AwareDatetime
    completed_at: AwareDatetime


class InspectionStatusResponse(BaseModel):
    inspection_id: UUID
    status: InspectionStatus
    result_status: ResultStatus | None = None
    verdict: QCVerdict | None = None
    scale: ScaleInfo | None = None
    scale_source: ScaleSource | None = None
    profile: str | None = None
    summary: dict[str, Any] | None = None
    created_at: AwareDatetime
    started_at: AwareDatetime | None = None
    completed_at: AwareDatetime | None = None
    error_code: str | None = None
    error_message: str | None = None


class InspectionHistoryItem(BaseModel):
    inspection_id: UUID
    status: InspectionStatus
    result_status: ResultStatus | None = None
    scale_source: ScaleSource | None = None
    profile: str | None = None
    created_at: AwareDatetime
    started_at: AwareDatetime | None = None
    completed_at: AwareDatetime | None = None
    summary: dict[str, Any] | None = None
    position: PositionHeadline | None = Field(
        default=None, description="Positional result (verdict.position_check); null for photo-only inspections and "
                                  "inspections stored before it existed.")


class InspectionHistoryResponse(BaseModel):
    inspections: list[InspectionHistoryItem]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class InspectionReportResponse(BaseModel):
    inspection_id: UUID
    # Keep report fields engine-defined rather than guessing their shape.
    report: dict[str, Any]


class InspectionFileMetadata(BaseModel):
    file_id: UUID
    kind: Literal[
        "SOURCE_IMAGE",
        "SOURCE_DRAWING",
        "ANNOTATED_IMAGE",
        "REPORT_JSON",
        "MEASUREMENTS_CSV",
        "DEBUG_IMAGE",
    ]
    original_filename: str | None = None
    media_type: str | None = None
    size_bytes: int | None = Field(default=None, ge=0)
    created_at: AwareDatetime
    content_url: str | None = None


class InspectionFilesResponse(BaseModel):
    files: list[InspectionFileMetadata]


class _OpeningSizeOptional(BaseModel):
    """length / width exist only for openings: left out (not null) for every other feature, so hole values are
    returned exactly as the engine reported them."""

    @model_serializer(mode="wrap")
    def _drop_unset_size(self, handler):
        data = handler(self)
        for key in ("length", "width"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class FeatureNominal(_OpeningSizeOptional):
    x: float | None = None
    y: float | None = None
    d: float | None = None
    length: float | None = None  # openings (mm)
    width: float | None = None


class FeatureMeasured(_OpeningSizeOptional):
    x: float | None = None
    y: float | None = None
    size: float | None = None
    length: float | None = None  # openings (mm)
    width: float | None = None


class FeatureMeasurement(BaseModel):
    """Fields currently emitted by drawing_check feature results; no global verdict is implied."""

    feature_id: str = Field(
        min_length=1,
        max_length=64,
        validation_alias=AliasChoices("feature_id", "id"),
    )
    kind: str | None = None
    status: str = Field(min_length=1, max_length=32)
    dimension_check: str | None = None
    detected: bool | None = None
    nominal: FeatureNominal | None = None
    measured: FeatureMeasured | None = None
    position_dev_mm: float | None = None
    diameter_dev_mm: float | None = None
    size_dev_mm: float | None = Field(default=None, description="Openings: the larger signed length/width deviation.")
    length_dev_mm: float | None = None
    width_dev_mm: float | None = None
    size_only: bool | None = Field(default=None, description="Opening at its drawn place, cut to another size.")
    edge_dev_mm: float | None = Field(default=None, description="Inner contours: percentile of |edge offset|.")
    median_offset_mm: float | None = None
    uncertainty_mm: float | None = None
    rms_mm: float | None = None
    max_excess_mm: float | None = None
    max_shortfall_mm: float | None = None
    fraction_out: float | None = Field(default=None, ge=0, le=1)
    edge_found: float | None = Field(default=None, ge=0, le=1)
    shape: str | None = None
    note: str | None = None
    tol_mm: float | None = None
    pos_tol_mm: float | None = None
    size_tolerance_source: str | None = None
    position_tolerance_source: str | None = None
    tolerance_source: str | None = None
    qc_status: str | None = None
    qc_reason: str | None = None


class MeasurementUnits(BaseModel):
    nominal_and_measured: str = "mm (drawing coordinates)"
    deviations: str = "mm"
    tolerances: str = "mm"


class InspectionMeasurementsResponse(BaseModel):
    inspection_id: UUID
    units: MeasurementUnits = Field(default_factory=MeasurementUnits)
    scale_source: ScaleSource | None = None
    measurements: list[FeatureMeasurement]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class ErrorDetail(BaseModel):
    location: list[str | int] | None = None
    error_code: str
    message: str


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: list[ErrorDetail] | None = None
