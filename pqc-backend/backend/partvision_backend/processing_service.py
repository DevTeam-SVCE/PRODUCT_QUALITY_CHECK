"""Request-oriented PartVision execution without queue or database responsibilities."""
import asyncio
from dataclasses import dataclass
from enum import Enum
import hashlib
import json
import logging
import math
import multiprocessing
import os
from pathlib import Path
import pickle
import re
import stat
import tempfile
import threading
import time
from typing import Mapping

from partvision.step_to_dxf import StepConversionError

from . import qc


log = logging.getLogger(__name__)
MAX_CHILD_MESSAGE_BYTES = 64 * 1024
ARTIFACTS = {
    "inspection_annotated.png": ("ANNOTATED_IMAGE", "image/png"),
    "inspection_measurements.csv": ("MEASUREMENTS_CSV", "text/csv"),
    "inspection_report.json": ("REPORT_JSON", "application/json"),
}
ENGINE_OPTIONS = frozenset({
    "profile", "shape", "known_mm", "bore_mm", "pockets", "hole_polarity", "segmentation", "tol",
    "pos_tol", "detect_pos_tol", "detect_size_tol", "mm_per_px", "ignore_calib", "calib_fixed_scale", "mirror",
})


class ProcessingFailureCode(str, Enum):
    INVALID_INPUT = "INVALID_INSPECTION_INPUT"
    DEPENDENCY_MISSING = "DEPENDENCY_MISSING"
    STEP_CONVERSION_FAILED = "STEP_CONVERSION_FAILED"
    ENGINE_REJECTED_INPUT = "ENGINE_REJECTED_INPUT"
    ENGINE_FAILURE = "ENGINE_FAILURE"
    PROCESSING_TIMEOUT = "PROCESSING_TIMEOUT"
    PROCESS_CANCELLED = "PROCESSING_CANCELLED"
    CHILD_PROCESS_FAILED = "CHILD_PROCESS_FAILED"
    MALFORMED_CHILD_RESULT = "MALFORMED_CHILD_RESULT"
    INVALID_ARTIFACT = "INVALID_GENERATED_ARTIFACT"
    STORAGE_FAILURE = "PROCESSING_STORAGE_FAILURE"


@dataclass(frozen=True)
class ProcessingFailure:
    code: ProcessingFailureCode
    message: str
    diagnostic: str | None = None


@dataclass(frozen=True)
class GeneratedArtifact:
    name: str
    kind: str
    media_type: str
    path: Path
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class ProcessingSuccess:
    report: dict
    profile: str | None
    result_status: str | None
    summary: dict
    measurements: list[dict]
    artifacts: tuple[GeneratedArtifact, ...]
    staging_dir: Path


ProcessingOutcome = ProcessingSuccess | ProcessingFailure


class _MalformedChildResult(Exception):
    pass


class _InvalidGeneratedArtifact(Exception):
    pass


def _send_child_result(connection, result: dict) -> None:
    try:
        connection.send(result)
    except (BrokenPipeError, EOFError, OSError):
        log.warning("Engine child could not return its bounded result message.")
    finally:
        connection.close()


def assess_alignment(image_path: str, drawing_path: str, data: dict) -> dict:
    """Is the drawing reliably aligned onto this photo? Uses the engine's own drawing-match acceptance rule
    (partvision.matching: match score, share of the drawing's features found, share of the part's holes the
    drawing explains; thresholds in config "matching", established on the matching benchmark) instead of new
    thresholds. Never raises: a failed assessment is reported as not reliable."""
    try:
        from partvision import drawing as dwg
        from partvision import matching

        return matching.assess_alignment(image_path, data, dwg.load(drawing_path)[0])
    except BaseException as exc:  # noqa: BLE001 - the inspection must not fail because the assessment did
        return {"evaluated": False, "reliable": False, "error": f"{type(exc).__name__}: {exc}"[:300]}


def engine_child_entry(
    image_path: str,
    drawing_path: str | None,
    options: dict,
    output_dir: str,
    connection,
) -> None:
    """Spawn target: run the existing engine and send only a small artifact-name envelope."""
    try:
        from partvision.api import inspect

        report = inspect(image_path, drawing=drawing_path, **options)
        if drawing_path is not None and isinstance(report.data.get("drawing"), dict):
            # report.write() serialises the engine context, so the assessment goes into ctx.data
            report.ctx.data["alignment_assessment"] = assess_alignment(image_path, drawing_path, report.data)
        from partvision import report_contract

        problems = report_contract.check(report.data)
        if problems:  # recorded, not fatal: the QC rules treat missing evidence as not verified
            report.ctx.data["report_contract_problems"] = problems[:50]
        paths = report.write(output_dir, name="inspection")
        result = {
            "ok": True,
            "artifacts": [Path(path).name for path in paths.values() if path],
        }
    except StepConversionError as exc:
        dependency_missing = isinstance(exc.__cause__, (ImportError, OSError))
        result = {
            "ok": False,
            "code": (
                ProcessingFailureCode.DEPENDENCY_MISSING.value
                if dependency_missing
                else ProcessingFailureCode.STEP_CONVERSION_FAILED.value
            ),
            "message": (
                "The optional STEP conversion dependency is unavailable."
                if dependency_missing
                else "The STEP drawing could not be converted."
            ),
            "diagnostic": str(exc)[:500],
            "retryable": False,
        }
    except SystemExit as exc:
        result = {
            "ok": False,
            "code": ProcessingFailureCode.ENGINE_REJECTED_INPUT.value,
            "message": "The inspection engine could not process the submitted input.",
            "diagnostic": str(exc)[:500],
            "retryable": False,
        }
    except ImportError as exc:
        result = {
            "ok": False,
            "code": ProcessingFailureCode.DEPENDENCY_MISSING.value,
            "message": "A required inspection dependency is not installed.",
            "diagnostic": str(exc)[:500],
            "retryable": False,
        }
    except (ValueError, TypeError) as exc:
        result = {
            "ok": False,
            "code": ProcessingFailureCode.INVALID_INPUT.value,
            "message": "The inspection options or source files could not be processed.",
            "diagnostic": str(exc)[:500],
            "retryable": False,
        }
    except BaseException as exc:
        result = {
            "ok": False,
            "code": ProcessingFailureCode.ENGINE_FAILURE.value,
            "message": "The inspection engine failed to process this inspection.",
            "diagnostic": f"{type(exc).__name__}: {exc}"[:500],
            "retryable": False,
        }
    _send_child_result(connection, result)


_WINDOWS_PATH = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/]|\\\\\?[\\/][A-Za-z]:[\\/]|\\\\[^\\/\s]+[\\/][^\\/\s]+[\\/])"
    r"[^\s\"'<>|,;]*"
)
_POSIX_PATH = re.compile(r"(?<![\w:])/(?:[^/\s\"'<>|,;]+/)*[^/\s\"'<>|,;]+")
_PATH_FIELDS = {
    "storage_key", "generated_dxf", "source_path", "source_file_path", "path", "debug_path",
    "outdir", "cache_dir", "cache_path", "generated_path",
}


def _redact_path_match(match: re.Match) -> str:
    value = match.group(0)
    if value.startswith("/") and match.start() >= 2 and match.string[match.start() - 2:match.start()] == "://":
        return value
    trailing = ""
    while value.endswith((")", "]", "}", ".")):
        trailing = value[-1] + trailing
        value = value[:-1]
    return "[internal path]" + trailing


def clean_report(value):
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered in _PATH_FIELDS or lowered.endswith("_path") or lowered.endswith("_dir"):
                continue
            if lowered == "file" and isinstance(item, str):
                cleaned[key] = item.replace("\\", "/").rsplit("/", 1)[-1]
            else:
                cleaned[key] = clean_report(item)
        return cleaned
    if isinstance(value, list):
        return [clean_report(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, str):
        value = _WINDOWS_PATH.sub(_redact_path_match, value)
        return _POSIX_PATH.sub(_redact_path_match, value)
    return value


def measurement_rows(report: dict, _inspection_id=None, qc_features: list[dict] | None = None) -> list[dict]:
    """One row per engine drawing result. Values are the engine's own (drawing mm); qc_features (qc.evaluate)
    adds the backend's per-feature QC status. Nothing is derived or converted here."""
    drawing = report.get("drawing")
    results = drawing.get("results", []) if isinstance(drawing, dict) else []
    if not isinstance(results, list):
        raise ValueError("The engine drawing results have an invalid structure.")
    output = []
    qc_by_id = {f.get("feature_id"): f for f in (qc_features or []) if isinstance(f, dict)}

    def finite_number(value):
        return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None

    for result in results:
        if not isinstance(result, dict):
            continue
        feature_id = result.get("id") or result.get("feature_id")
        status = result.get("status")
        if not isinstance(feature_id, str) or not feature_id or not isinstance(status, str) or not status:
            continue
        nominal = result.get("nominal") if isinstance(result.get("nominal"), dict) else {}
        measured = result.get("measured") if isinstance(result.get("measured"), dict) else {}
        qc_feature = qc_by_id.get(feature_id, {})
        details = clean_report(result)
        details["size_tolerance_source"] = qc.tolerance_source(result.get("tol_source"))
        details["position_tolerance_source"] = qc.tolerance_source(result.get("pos_tol_source"))
        if qc_feature:
            details["tolerance_source"] = qc_feature.get("tolerance_source")
            details["qc_status"] = qc_feature.get("qc_status")
            details["qc_reason"] = qc_feature.get("reason")
        dimension_check = result.get("dimension_check")
        output.append({
            "feature_id": feature_id[:64],
            "kind": result.get("kind"),
            "status": status[:32],
            "nominal_size": finite_number(nominal.get("d")),
            "measured_size": finite_number(measured.get("size")),
            "nominal_x": finite_number(nominal.get("x")),
            "nominal_y": finite_number(nominal.get("y")),
            "measured_x": finite_number(measured.get("x")),
            "measured_y": finite_number(measured.get("y")),
            "dimension_check": dimension_check[:64] if isinstance(dimension_check, str) else None,
            "position_dev_mm": finite_number(result.get("position_dev_mm")),
            "diameter_dev_mm": finite_number(result.get("diameter_dev_mm")),
            "tol_mm": finite_number(result.get("tol_mm")),
            "pos_tol_mm": finite_number(result.get("pos_tol_mm")),
            "tol_source": qc_feature.get("tolerance_source"),
            "qc_status": qc_feature.get("qc_status"),
            "details": details,
        })
    return output


def save_sanitized_report(staging_dir: Path, report: dict) -> Path:
    path = staging_dir / "inspection_report.json"
    temporary = staging_dir / f".inspection_report.{os.urandom(8).hex()}.tmp"
    with temporary.open("x", encoding="utf-8") as destination:
        json.dump(report, destination, ensure_ascii=False, allow_nan=False)
        destination.flush()
        os.fsync(destination.fileno())
    os.replace(temporary, path)
    return path


def terminate_and_reap_process(process, terminate_grace: float = 2.0, kill_grace: float = 5.0) -> bool:
    """Escalate termination and wait until the child is confirmed exited."""
    if process.is_alive():
        try:
            process.terminate()
        except (OSError, ValueError):
            log.exception("Could not terminate the inspection child.")
        process.join(timeout=terminate_grace)
    if process.is_alive():
        try:
            process.kill()
        except (AttributeError, OSError, ValueError):
            log.exception("Could not kill the inspection child after terminate timeout.")
        process.join(timeout=kill_grace)
    if process.is_alive():
        log.error("Inspection child did not exit after kill; waiting to avoid orphaning it.")
        process.join()
    return not process.is_alive()


def _safe_input_path(value: str | os.PathLike, label: str) -> Path:
    path = Path(value)
    try:
        info = path.lstat()
    except OSError as exc:
        raise ValueError(f"The {label} file is unavailable.") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise ValueError(f"The {label} path must be a regular file.")
    return path.resolve(strict=True)


def _validate_options(options: Mapping[str, object], drawing_path: Path | None) -> dict:
    from .api.v1.schemas import InspectionOptions

    if not isinstance(options, Mapping):
        raise ValueError("Inspection options must be a mapping.")
    supplied = dict(options)
    if set(supplied) - ENGINE_OPTIONS:
        raise ValueError("Inspection options contain unsupported values.")
    parsed = InspectionOptions.model_validate(supplied)
    result = parsed.model_dump(exclude_unset=True)
    if result.get("profile") == "drawing" and drawing_path is None:
        raise ValueError("A drawing is required for the drawing profile.")
    return result


def _safe_source_name(name: str | None, path: Path) -> str:
    value = (name or path.name).replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(char for char in value if char.isprintable() and char not in "\r\n")[:255] or path.name


def _validate_child_message(message) -> dict:
    if not isinstance(message, dict) or type(message.get("ok")) is not bool:
        raise _MalformedChildResult
    if message["ok"]:
        names = message.get("artifacts")
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            raise _MalformedChildResult
        if len(names) != len(set(names)) or any(name not in ARTIFACTS for name in names):
            raise _MalformedChildResult
        if "inspection_report.json" not in names:
            raise _MalformedChildResult
    else:
        if not isinstance(message.get("code"), str) or not isinstance(message.get("message"), str):
            raise _MalformedChildResult
        if len(message["message"]) > 500:
            raise _MalformedChildResult
        if message.get("diagnostic") is not None and (
            not isinstance(message["diagnostic"], str) or len(message["diagnostic"]) > 500
        ):
            raise _MalformedChildResult
    return message


def _receive_child_message(connection) -> dict:
    try:
        raw = connection.recv_bytes(MAX_CHILD_MESSAGE_BYTES)
        message = pickle.loads(raw)
    except (EOFError, OSError, pickle.PickleError, ValueError, TypeError) as exc:
        raise _MalformedChildResult from exc
    return _validate_child_message(message)


def _remove_owned_staging_dir(staging_dir: Path) -> None:
    try:
        if staging_dir.is_symlink():
            log.error("Preserving symlinked processing staging directory %s", staging_dir)
            return
        if not staging_dir.exists():
            return
        if not staging_dir.is_dir():
            log.error("Preserving non-directory processing staging object %s", staging_dir)
            return
        for item in staging_dir.iterdir():
            if item.is_symlink() or not item.is_file():
                log.error("Preserving unexpected object in failed processing staging directory %s", staging_dir)
                return
            item.unlink()
        staging_dir.rmdir()
    except OSError:
        log.exception("Could not clean failed processing staging directory.")


def cleanup_processing_staging(staging_dir: Path) -> None:
    """Remove a completed request's private staging directory after artifact publication."""
    _remove_owned_staging_dir(Path(staging_dir))


def _artifact_metadata(staging_dir: Path, names: list[str], max_artifact_bytes: int) -> tuple[GeneratedArtifact, ...]:
    resolved_dir = staging_dir.resolve(strict=True)
    total_size = 0
    artifacts = []
    for name in names:
        path = staging_dir / name
        try:
            info = path.lstat()
            resolved_path = path.resolve(strict=True)
        except OSError as exc:
            raise _InvalidGeneratedArtifact(f"Generated artifact {name} is unavailable.") from exc
        if not stat.S_ISREG(info.st_mode) or resolved_path.parent != resolved_dir:
            raise _InvalidGeneratedArtifact(
                f"Generated artifact {name} is not a regular file in the staging directory."
            )
        if info.st_size <= 0 or info.st_size > max_artifact_bytes:
            raise _InvalidGeneratedArtifact(f"Generated artifact {name} exceeds its allowed size.")
        total_size += info.st_size
        if total_size > max_artifact_bytes:
            raise _InvalidGeneratedArtifact("Generated artifacts exceed the total allowed size.")
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        kind, media_type = ARTIFACTS[name]
        artifacts.append(GeneratedArtifact(name, kind, media_type, path, info.st_size, digest.hexdigest()))
    return tuple(artifacts)


def _process_spawned(
    image_path: Path,
    drawing_path: Path | None,
    options: dict,
    staging_root: Path,
    timeout_seconds: float,
    max_artifact_bytes: int,
    source_image_name: str | None,
    source_drawing_name: str | None,
    cancel_event: threading.Event,
    *,
    report_extra: dict | None = None,
    child_target=engine_child_entry,
    terminate_grace: float = 2.0,
    kill_grace: float = 5.0,
    poll_interval: float = 0.025,
) -> ProcessingOutcome:
    staging_dir = None
    process = None
    receive_connection = send_connection = None
    process_started = False
    succeeded = False
    try:
        context = multiprocessing.get_context("spawn")
        staging_dir = Path(tempfile.mkdtemp(prefix="partvision-processing-", dir=staging_root))
        receive_connection, send_connection = context.Pipe(duplex=False)
        process = context.Process(
            target=child_target,
            args=(str(image_path), str(drawing_path) if drawing_path else None, options,
                  str(staging_dir), send_connection),
            name="partvision-inspection",
        )
        deadline = time.monotonic() + timeout_seconds
        process.start()
        process_started = True
        send_connection.close()
        send_connection = None

        child_message = None
        malformed = False
        while process.is_alive():
            if cancel_event.is_set():
                terminate_and_reap_process(process, terminate_grace, kill_grace)
                return ProcessingFailure(
                    ProcessingFailureCode.PROCESS_CANCELLED,
                    "The inspection request was cancelled.",
                )
            if child_message is None and not malformed and receive_connection.poll():
                try:
                    child_message = _receive_child_message(receive_connection)
                except _MalformedChildResult:
                    malformed = True
                    terminate_and_reap_process(process, terminate_grace, kill_grace)
                    return ProcessingFailure(
                        ProcessingFailureCode.MALFORMED_CHILD_RESULT,
                        "The inspection process returned an invalid result.",
                    )
            if time.monotonic() >= deadline:
                terminate_and_reap_process(process, terminate_grace, kill_grace)
                return ProcessingFailure(
                    ProcessingFailureCode.PROCESSING_TIMEOUT,
                    "Inspection processing exceeded the configured time limit.",
                )
            time.sleep(min(poll_interval, max(0.001, deadline - time.monotonic())))

        process.join()
        if process.exitcode != 0:
            return ProcessingFailure(
                ProcessingFailureCode.CHILD_PROCESS_FAILED,
                "The inspection process exited unexpectedly.",
                f"child_exit_code={process.exitcode}",
            )
        if child_message is None and receive_connection.poll():
            try:
                child_message = _receive_child_message(receive_connection)
            except _MalformedChildResult:
                return ProcessingFailure(
                    ProcessingFailureCode.MALFORMED_CHILD_RESULT,
                    "The inspection process returned an invalid result.",
                )
        if child_message is None:
            return ProcessingFailure(
                ProcessingFailureCode.CHILD_PROCESS_FAILED,
                "The inspection process exited without returning a result.",
                f"child_exit_code={process.exitcode}",
            )
        if not child_message["ok"]:
            code = next(
                (item for item in ProcessingFailureCode if item.value == child_message["code"]),
                ProcessingFailureCode.ENGINE_FAILURE,
            )
            return ProcessingFailure(code, child_message["message"], child_message.get("diagnostic"))

        artifacts = _artifact_metadata(staging_dir, child_message["artifacts"], max_artifact_bytes)
        report_artifact = next(item for item in artifacts if item.name == "inspection_report.json")
        report_bytes = report_artifact.path.read_bytes()
        try:
            report = json.loads(report_bytes)
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
            raise ValueError("The engine report is malformed.") from exc
        if not isinstance(report, dict):
            raise ValueError("The engine report must be a JSON object.")
        report = clean_report(report)
        image_name = _safe_source_name(source_image_name, image_path)
        report["source_files"] = {"image": image_name}
        if drawing_path is not None:
            drawing_name = _safe_source_name(source_drawing_name, drawing_path)
            report["source_files"]["drawing"] = drawing_name
            if isinstance(report.get("drawing"), dict):
                report["drawing"]["file"] = drawing_name
        if report_extra:
            report.update(clean_report(report_extra))
        save_sanitized_report(staging_dir, report)
        artifacts = _artifact_metadata(staging_dir, child_message["artifacts"], max_artifact_bytes)
        drawing_report = report.get("drawing")
        counts = drawing_report.get("status_counts") if isinstance(drawing_report, dict) else None
        summary = counts if isinstance(counts, dict) else {
            "warnings_count": len(report.get("warnings", [])) if isinstance(report.get("warnings"), list) else 0
        }
        succeeded = True
        return ProcessingSuccess(
            report=report,
            profile=report.get("profile") if isinstance(report.get("profile"), str) else None,
            # The overall QC verdict is computed by the backend (qc.py) after the scale source is known; an
            # engine-provided result_status is never trusted.
            result_status=None,
            summary=summary,
            measurements=measurement_rows(report),
            artifacts=artifacts,
            staging_dir=staging_dir,
        )
    except _InvalidGeneratedArtifact as exc:
        return ProcessingFailure(
            ProcessingFailureCode.INVALID_ARTIFACT,
            "The inspection engine produced an invalid artifact.",
            str(exc)[:500],
        )
    except (OSError, ValueError, TypeError) as exc:
        return ProcessingFailure(
            ProcessingFailureCode.STORAGE_FAILURE,
            "Inspection results or temporary files could not be safely processed.",
            str(exc)[:500],
        )
    except BaseException:
        log.exception("Request-oriented inspection processing failed unexpectedly.")
        return ProcessingFailure(
            ProcessingFailureCode.ENGINE_FAILURE,
            "The inspection could not be processed.",
        )
    finally:
        if process_started and process is not None:
            if process.is_alive():
                terminate_and_reap_process(process, terminate_grace, kill_grace)
            try:
                process.close()
            except (ValueError, OSError):
                log.exception("Could not release the inspection child process handle.")
        for connection in (send_connection, receive_connection):
            if connection is not None:
                try:
                    connection.close()
                except OSError:
                    log.exception("Could not close an inspection child pipe.")
        if staging_dir is not None and not succeeded:
            _remove_owned_staging_dir(staging_dir)


async def process_inspection(
    image_path: str | os.PathLike,
    drawing_path: str | os.PathLike | None,
    options: Mapping[str, object],
    staging_root: str | os.PathLike,
    *,
    timeout_seconds: float,
    max_artifact_bytes: int = 100 * 1024 * 1024,
    source_image_name: str | None = None,
    source_drawing_name: str | None = None,
    report_extra: dict | None = None,
    capture_calibration: dict | None = None,
) -> ProcessingOutcome:
    """Run one inspection in a spawned child without blocking the asyncio event loop.

    capture_calibration: the verified capture's own calibration sidecar (capture_sessions.CaptureEvidence), given
    to the engine as a temporary IMAGE.calib.json (engine option "calib", which clients cannot set): its camera
    geometry corrects the parallax of features below the measured face (partvision/drawing_check/parallax.py).

    The caller owns a successful outcome's staging directory and must publish or remove it.
    No database connections or persistence are performed by this service.
    """
    cancel_event = threading.Event()
    try:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive.")
        if max_artifact_bytes <= 0:
            raise ValueError("max_artifact_bytes must be positive.")
        image = _safe_input_path(image_path, "image")
        drawing = _safe_input_path(drawing_path, "drawing") if drawing_path is not None else None
        engine_options = _validate_options(options, drawing)
        root = Path(staging_root)
        if root.is_symlink() or not root.is_dir():
            raise ValueError("staging_root must be an existing safe directory.")
        root = root.resolve(strict=True)
    except (OSError, ValueError, TypeError) as exc:
        return ProcessingFailure(ProcessingFailureCode.INVALID_INPUT, str(exc)[:500])
    calib_file = None
    if capture_calibration:
        try:
            fd, calib_name = tempfile.mkstemp(prefix="capture-", suffix=".calib.json", dir=root)
            with os.fdopen(fd, "w") as fh:
                json.dump(capture_calibration, fh)
            calib_file = Path(calib_name)
            engine_options = dict(engine_options, calib=str(calib_file))
        except (OSError, TypeError, ValueError):
            log.exception("The capture calibration could not be staged; inspecting without it.")
            if calib_file is not None:
                calib_file.unlink(missing_ok=True)
            calib_file = None

    task = asyncio.create_task(asyncio.to_thread(
        _process_spawned,
        image,
        drawing,
        engine_options,
        root,
        timeout_seconds,
        max_artifact_bytes,
        source_image_name,
        source_drawing_name,
        cancel_event,
        **({"report_extra": report_extra} if report_extra else {}),
    ))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        cancel_event.set()
        try:
            outcome = await asyncio.shield(task)
        except Exception:
            log.exception("Inspection service cleanup failed after request cancellation.")
        else:
            if isinstance(outcome, ProcessingSuccess):
                cleanup_processing_staging(outcome.staging_dir)
        raise
    finally:
        if calib_file is not None:
            calib_file.unlink(missing_ok=True)
