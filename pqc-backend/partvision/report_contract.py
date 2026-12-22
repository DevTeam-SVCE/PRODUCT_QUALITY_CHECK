"""The engine -> backend report contract: the part of the engine's report (api.Report.data, NAME_report.json) that
the backend and the QC rules read. Everything else in the report is informative and may change freely.

    from partvision import report_contract
    problems = report_contract.check(report_dict)     # [] when the report satisfies the contract

Bump CONTRACT_VERSION when a field below changes meaning or type; adding optional fields does not need a bump.
"""
from typing import Any, Literal, TypedDict

CONTRACT_VERSION = "pqc-engine-report/1"

FeatureStatus = Literal["OK", "DETECTED", "DEVIATES", "MISSING", "CAN'T VERIFY", "UNCERTAIN", "NOT MEASURED",
                        "UNKNOWN"]
FEATURE_STATUSES = frozenset(FeatureStatus.__args__)
TOL_SOURCES = frozenset({"default", "request", "parts_library", "drawing_spec"})
FEATURE_KINDS = frozenset({"hole", "opening", "contour", "ring", "visual", "unknown", "pattern"})


class XY(TypedDict, total=False):
    x: float
    y: float
    d: float        # nominal diameter (holes)
    size: float     # measured size (holes: diameter)
    length: float   # openings: longer side (mm)
    width: float    # openings: shorter side (mm)


class FeatureResult(TypedDict, total=False):
    """One entry of drawing.results. id / status / dimension_check are always present."""
    id: str
    kind: str                     # FEATURE_KINDS; the outline row has no kind (id "outline")
    status: FeatureStatus
    dimension_check: str
    detected: bool
    nominal: XY
    measured: XY
    position_dev_mm: float
    diameter_dev_mm: float
    size_dev_mm: float            # openings: the larger (signed) of length_dev_mm / width_dev_mm
    length_dev_mm: float
    width_dev_mm: float
    size_only: bool               # openings: same rectangle at its drawn place, cut to another size
    tol_mm: float
    pos_tol_mm: float
    tol_source: str               # TOL_SOURCES
    pos_tol_source: str
    of_hole: str                  # rings: the hole they belong to
    note: str


class Registration(TypedDict, total=False):
    px_per_mm: float
    mirror: bool
    alignment_ambiguous: bool
    coarse_iou: float
    hole_agreement: float
    uncertainty_hole_position_mm: float
    uncertainty_edge_mm: float
    transform_px_from_mm: dict


class DrawingCheck(TypedDict, total=False):
    registration: Registration
    results: list[FeatureResult]
    detected: dict                # {"found": int, "checked": int}
    status_counts: dict
    pattern: dict                 # drawing_check/pattern.py summary


class AlignmentAssessment(TypedDict, total=False):
    evaluated: bool
    reliable: bool
    failed_criteria: list[str]


class EngineReport(TypedDict, total=False):
    profile: str
    mm_per_px: float
    scale_from: str
    drawing: DrawingCheck         # only for a drawing check
    alignment_assessment: AlignmentAssessment   # added by the backend's engine child
    warnings: list[str]
    notes: list[str]


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check(report: Any) -> list[str]:
    """Contract problems of one report dict ([] = fine). Never raises."""
    if not isinstance(report, dict):
        return ["report is not an object"]
    problems = []
    if not isinstance(report.get("profile"), str):
        problems.append("profile missing")
    drawing = report.get("drawing")
    if drawing is None:
        return problems
    if not isinstance(drawing, dict):
        return problems + ["drawing is not an object"]
    reg = drawing.get("registration")
    if not isinstance(reg, dict):
        problems.append("drawing.registration missing")
    else:
        if not _num(reg.get("px_per_mm")):
            problems.append("drawing.registration.px_per_mm missing")
        for key in ("mirror", "alignment_ambiguous"):
            if key in reg and not isinstance(reg[key], bool):
                problems.append(f"drawing.registration.{key} is not a boolean")
    results = drawing.get("results")
    if not isinstance(results, list):
        return problems + ["drawing.results missing"]
    for i, r in enumerate(results):
        where = f"drawing.results[{i}]"
        if not isinstance(r, dict):
            problems.append(f"{where} is not an object")
            continue
        if not isinstance(r.get("id"), str) or not r["id"]:
            problems.append(f"{where}.id missing")
        if r.get("status") not in FEATURE_STATUSES:
            problems.append(f"{where}.status {r.get('status')!r} unknown")
        if "kind" in r and r["kind"] not in FEATURE_KINDS:
            problems.append(f"{where}.kind {r['kind']!r} unknown")
        for key in ("tol_source", "pos_tol_source"):
            if key in r and r[key] not in TOL_SOURCES:
                problems.append(f"{where}.{key} {r[key]!r} unknown")
    return problems
