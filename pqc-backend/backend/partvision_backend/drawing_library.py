"""Predefined drawings (the parts library) and automatic photo -> drawing identification.

The library is a folder of DXF / JSON drawings (settings.drawing_library_dir, default pqc-backend/dxf_files).
A drawing may have a NAME.part.json sidecar with part metadata and the tolerances approved for that part
(partvision.drawing.apply_library_tolerances); a library drawing is therefore always run from its library path,
never from an upload copy, so the engine finds its sidecar.

Identification uses the engine's own matcher (partvision.matching.match: shape screen, full drawing check per
candidate, acceptance thresholds from config "matching") in a spawned child with a time limit, like inspections.
"""
import asyncio
import hashlib
import logging
import math
import multiprocessing
import os
from pathlib import Path
import pickle
import re
import threading
import time

log = logging.getLogger(__name__)

LIBRARY_EXTENSIONS = (".dxf", ".json")
SIDECAR_SUFFIX = ".part.json"
MAX_IDENTIFY_MESSAGE_BYTES = 64 * 1024


def list_drawings(library_dirs) -> list[Path]:
    """Library drawings (regular files, no symlinks, no sidecars) of one folder or several, sorted per folder.
    Unset or missing folders are skipped."""
    if library_dirs is None:
        return []
    if isinstance(library_dirs, (str, os.PathLike)):
        return _list_folder(Path(library_dirs))
    out = []
    for folder in library_dirs:
        if folder is not None:
            out += [p for p in _list_folder(Path(folder)) if p not in out]
    return out


def _list_folder(root: Path) -> list[Path]:
    try:
        if root.is_symlink() or not root.is_dir():
            return []
        out = []
        for item in sorted(root.iterdir()):
            name = item.name.lower()
            if name.endswith(SIDECAR_SUFFIX) or item.suffix.lower() not in LIBRARY_EXTENSIONS:
                continue
            if item.is_symlink() or not item.is_file():
                continue
            out.append(item.resolve(strict=True))
        return out
    except OSError:
        log.exception("Could not list the drawing library %s", root)
        return []


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_by_sha256(drawings: list[Path], sha256: str) -> Path | None:
    """The library drawing byte-identical to an uploaded drawing, so the upload gets the library's metadata."""
    for path in drawings:
        try:
            if file_sha256(path) == sha256:
                return path
        except OSError:
            continue
    return None


def identify_child_entry(image_path: str, drawing_paths: list[str], connection) -> None:
    """Spawn target: match the photo against the library drawings; send a small summary."""
    try:
        from partvision import drawing as dwg
        from partvision import matching

        def quiet(*_args, **_kwargs):
            return None

        models = dwg.load_library(drawing_paths, None, log=quiet)
        if not models:
            result = {"ok": True, "drawing": None, "reason": "no loadable library drawing", "candidates": [],
                      "status": "not_identified"}
        else:
            m = matching.match(image_path, models, log=quiet)
            runner = m.runner_up
            result = {
                "ok": True,
                "drawing": m.winner.drawing if m.winner else None,
                "status": m.status,
                "reason": m.reason or ("ambiguous" if m.ambiguous else None),
                "score": float(m.winner.score) if m.winner else (float(m.best.score) if m.best else None),
                "margin": float(m.margin) if m.margin is not None else None,
                "runner_up": ({"drawing": os.path.basename(runner.drawing), "score": round(float(runner.score), 4),
                               "accepted": matching.accepted(runner)} if runner is not None else None),
                "candidates": [{"drawing": os.path.basename(c.drawing), "score": round(float(c.score), 4),
                                "accepted": matching.accepted(c)} for c in m.candidates[:10]],
                "skipped_by_shape_screen": [os.path.basename(d) for d in m.skipped],
            }
    except BaseException as exc:  # noqa: BLE001 - identification failure must never fail the inspection
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    try:
        connection.send(result)
    except (BrokenPipeError, EOFError, OSError):
        pass
    finally:
        connection.close()


def _identify_spawned(image_path: Path, drawings: list[Path], timeout_seconds: float,
                      cancel_event: threading.Event, *, child_target=identify_child_entry) -> dict:
    return run_child(child_target, (str(image_path), [str(d) for d in drawings]), timeout_seconds, cancel_event,
                     name="partvision-identify")


def run_child(child_target, args: tuple, timeout_seconds: float, cancel_event: threading.Event, *,
              name: str = "partvision-child", max_message_bytes: int = MAX_IDENTIFY_MESSAGE_BYTES) -> dict:
    """Run child_target(*args, connection) in a spawned process with a time limit; return its dict message, or
    {"ok": False, "error": ...}. The child must send one dict with a boolean "ok"."""
    from .processing_service import terminate_and_reap_process

    context = multiprocessing.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(target=child_target, args=(*args, send), name=name)
    message = None
    try:
        process.start()
        send.close()
        send = None
        deadline = time.monotonic() + timeout_seconds
        while process.is_alive() or receive.poll():
            if cancel_event.is_set():
                return {"ok": False, "error": "cancelled"}
            if receive.poll():
                try:
                    message = pickle.loads(receive.recv_bytes(max_message_bytes))
                except (EOFError, OSError, pickle.PickleError, ValueError, TypeError):
                    return {"ok": False, "error": "malformed child result"}
                break
            if time.monotonic() >= deadline:
                return {"ok": False, "error": "timed out"}
            time.sleep(0.05)
        if not isinstance(message, dict) or not isinstance(message.get("ok"), bool):
            return {"ok": False, "error": "the child process returned no result"}
        return message
    finally:
        if process.is_alive():
            terminate_and_reap_process(process)
        try:
            process.join(timeout=5)
            process.close()
        except (ValueError, OSError, AssertionError):
            pass
        for conn in (send, receive):
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass


async def identify_drawing(image_path: Path, drawings: list[Path], *, timeout_seconds: float) -> dict:
    """Which library drawing shows this part? Never raises. Returns
    {"attempted", "method", "library_size", "drawing" (Path | None), "name", "score", "margin", "reason", "candidates"}."""
    summary = {"attempted": True, "method": "automatic_identification", "library_size": len(drawings),
               "drawing": None, "name": None, "status": "not_identified", "score": None, "margin": None,
               "reason": None, "runner_up": None, "candidates": [], "skipped_by_shape_screen": [],
               "product_model": None}
    if not drawings:
        summary.update(attempted=False, reason="the drawing library is empty")
        return summary
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        timeout_seconds = 300
    cancel_event = threading.Event()
    task = asyncio.create_task(asyncio.to_thread(_identify_spawned, Path(image_path), drawings, timeout_seconds,
                                                 cancel_event))
    try:
        message = await asyncio.shield(task)
    except asyncio.CancelledError:
        cancel_event.set()
        raise
    except Exception as exc:  # noqa: BLE001 - e.g. the child could not be started
        log.exception("Drawing identification could not run")
        message = {"ok": False, "error": f"{type(exc).__name__}"}
    if not message.get("ok"):
        summary["reason"] = f"identification failed: {message.get('error')}"
        return summary
    allowed = {str(d): d for d in drawings}
    winner = message.get("drawing")
    if winner is not None and winner not in allowed:  # only ever a drawing we offered
        summary["reason"] = "identification returned an unknown drawing"
        return summary
    status = message.get("status") if message.get("status") in ("identified", "ambiguous", "not_identified") \
        else ("identified" if winner else "not_identified")
    summary.update(
        drawing=allowed.get(winner) if winner else None,
        name=Path(winner).name if winner else None,
        status=status,
        score=message.get("score"),
        margin=message.get("margin"),
        reason=message.get("reason"),
        runner_up=message.get("runner_up"),
        candidates=message.get("candidates") or [],
        skipped_by_shape_screen=message.get("skipped_by_shape_screen") or [],
        product_model=product_model(winner) if winner else None,
    )
    runner = summary["runner_up"] or {}
    if status == "ambiguous" and runner.get("drawing"):
        same = product_model(runner["drawing"])
        summary["ambiguous_between_products"] = not (same and summary["product_model"]
                                                     and same["model"] == summary["product_model"]["model"])
    return summary


def product_model(drawing) -> dict | None:
    """Product model and face of a library drawing (partvision/products.py, product_models.json); never raises."""
    try:
        from partvision import products

        return products.product_of(drawing)
    except Exception:  # noqa: BLE001 - a broken mapping file must not fail an inspection
        log.exception("Could not read the product model mapping")
        return None


def public_identification(summary: dict | None) -> dict | None:
    """JSON-safe copy without filesystem paths, for the report and the API."""
    if not summary:
        return None
    out = {k: v for k, v in summary.items() if k != "drawing"}
    out["matched"] = summary.get("name") is not None
    if out.get("name") and "product_model" not in out:
        out["product_model"] = product_model(out["name"])
    return out


# --- new parts from a STEP model ---------------------------------------------------------------------------------
# The six axis views of a STEP model: name -> (view_direction, up) for partvision.step_to_dxf. The name is the
# face that is seen: view_direction +Z shows the +Z face (verified on a part countersunk on its +Z face).
STEP_VIEWS = {
    "pz": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)), "mz": ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    "py": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), "my": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "px": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)), "mx": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
}
VIEW_LABELS = {"pz": "+Z face", "mz": "-Z face", "py": "+Y face", "my": "-Y face", "px": "+X face", "mx": "-X face"}
PART_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def model_signature(model) -> list:
    """Geometry fingerprint of a drawing model, independent of mirroring/rotation: [outline size (sorted),
    sorted hole diameters, sorted opening sizes] in mm. Compared with same_geometry (tolerant)."""
    import numpy as np

    pts = model["outline"]["pts"]
    size = sorted((round(float(np.ptp(pts[:, 0])), 3), round(float(np.ptp(pts[:, 1])), 3)))
    holes = sorted(round(float(f["d"]), 3) for f in model["features"] if f["kind"] == "hole")
    openings = sorted(sorted((round(float(f.get("length", 0)), 3), round(float(f.get("width", 0)), 3)))
                      for f in model["features"] if f["kind"] == "opening")
    return [size, holes, openings]


def same_geometry(a, b, *, size_mm=0.3, hole_mm=0.15, opening_mm=0.4) -> bool:
    """Same face: outline within size_mm, the same holes within hole_mm, the same openings within opening_mm."""
    (sa, ha, oa), (sb, hb, ob) = a, b
    return (all(abs(x - y) <= size_mm for x, y in zip(sa, sb))
            and len(ha) == len(hb) and all(abs(x - y) <= hole_mm for x, y in zip(ha, hb))
            and len(oa) == len(ob) and all(abs(x - y) <= opening_mm for p, q in zip(oa, ob) for x, y in zip(p, q)))


def step_views_child_entry(step_path: str, cache_dir: str, library_paths: list[str], connection) -> None:
    """Spawn target: project the STEP model along the six axes; describe each view and the existing library."""
    try:
        from partvision import drawing as dwg
        from partvision.step_to_dxf import StepConversionError, convert_step_to_dxf

        known = {}
        for path in library_paths:
            try:
                known[path] = model_signature(dwg.load(path)[0])
            except (SystemExit, Exception):  # noqa: BLE001 - an unreadable library drawing just can't match
                continue
        views = []
        for name, (direction, up) in STEP_VIEWS.items():
            try:
                conversion = convert_step_to_dxf(step_path, view_direction=direction, view_up=up, cache_dir=cache_dir)
                model = dwg.load(conversion.dxf_path)[0]
            except StepConversionError:
                raise
            except SystemExit as exc:  # the projection is not an inspectable drawing (e.g. no closed outline)
                views.append({"view": name, "error": str(exc)[:200]})
                continue
            holes = sum(f["kind"] == "hole" for f in model["features"])
            openings = sum(f["kind"] == "opening" for f in model["features"])
            sig = model_signature(model)
            views.append({"view": name, "dxf": conversion.dxf_path, "holes": holes, "openings": openings,
                          "outline_mm": [round(x, 2) for x in sig[0]], "signature": sig,
                          "same_as": next((os.path.basename(p) for p, s in known.items() if same_geometry(s, sig)),
                                          None),
                          "units": list(conversion.source_length_units)})
        result = {"ok": True, "views": views}
    except ImportError as exc:
        result = {"ok": False, "code": "DEPENDENCY_MISSING", "error": str(exc)[:300]}
    except SystemExit as exc:  # StepConversionError
        cause = exc.__cause__
        code = "DEPENDENCY_MISSING" if isinstance(cause, (ImportError, OSError)) else "STEP_CONVERSION_FAILED"
        result = {"ok": False, "code": code, "error": str(exc)[:300]}
    except BaseException as exc:  # noqa: BLE001
        result = {"ok": False, "code": "STEP_CONVERSION_FAILED", "error": f"{type(exc).__name__}: {exc}"[:300]}
    try:
        connection.send(result)
    except (BrokenPipeError, EOFError, OSError):
        pass
    finally:
        connection.close()


def choose_views(views: list[dict]) -> tuple[list[dict], list[dict]]:
    """Views worth adding: inspectable (a hole or an opening), not a duplicate of another view (mirror image of the
    opposite face) and not already in the library. Returns (added, skipped with a reason)."""
    added, skipped = [], []
    for v in views:
        if v.get("error"):
            skipped.append({"view": v["view"], "reason": f"not an inspectable drawing ({v['error']})"})
        elif not (v["holes"] or v["openings"]):
            skipped.append({"view": v["view"], "reason": "no holes or openings on this face (nothing to check)"})
        elif v["same_as"]:
            skipped.append({"view": v["view"], "reason": f"already in the library as {v['same_as']}"})
        elif any(same_geometry(a["signature"], v["signature"]) for a in added):
            skipped.append({"view": v["view"], "reason": "same geometry as another view of this model"})
        else:
            added.append(v)
    return added, skipped
