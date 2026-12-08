"""Parts library: list the predefined drawings and add a new part from its STEP model.

A known part needs nothing: a photo submitted without a drawing is matched against the library automatically.
A new part is added once, from its STEP model: each face with holes or openings is projected to a DXF drawing
(partvision.step_to_dxf) and written to the user parts library, where later photos are matched against it.
"""
import asyncio
import os
from pathlib import Path
import shutil
import tempfile
import threading
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel

from ... import drawing_library
from ...settings import Settings, get_settings
from .errors import APIError
from .schemas import ErrorResponse

router = APIRouter(prefix="/library", tags=["parts library"])
STEP_EXTENSIONS = (".step", ".stp")
CHUNK = 1024 * 1024
_add_lock = threading.Lock()  # one library change at a time (name checks + writes)


class LibraryDrawing(BaseModel):
    file: str
    part: str
    view: str | None = None
    source: Literal["builtin", "added"]
    has_step_model: bool = False


class LibraryListResponse(BaseModel):
    drawings: list[LibraryDrawing]


class AddedView(BaseModel):
    file: str
    view: str
    face: str
    holes: int
    openings: int
    outline_mm: list[float]


class SkippedView(BaseModel):
    view: str
    face: str
    reason: str


class AddPartResponse(BaseModel):
    part: str
    added: list[AddedView]
    skipped: list[SkippedView]
    step_units: list[str] = []


def _part_and_view(path: Path) -> tuple[str, str | None]:
    stem = path.stem
    if "__" in stem:
        part, view = stem.rsplit("__", 1)
        if view in drawing_library.STEP_VIEWS:
            return part, view
    return stem, None


@router.get("/parts", response_model=LibraryListResponse, summary="List the parts library drawings")
def list_parts(settings: Settings = Depends(get_settings)) -> LibraryListResponse:
    user_dir = settings.user_parts_library().resolve() if settings.user_parts_library().exists() else None
    out = []
    for path in drawing_library.list_drawings(settings.library_dirs()):
        part, view = _part_and_view(path)
        source = "added" if user_dir is not None and path.parent == user_dir else "builtin"
        has_step = any((path.parent / f"{part}{ext}").is_file() for ext in STEP_EXTENSIONS)
        out.append(LibraryDrawing(file=path.name, part=part, view=view, source=source, has_step_model=has_step))
    return LibraryListResponse(drawings=out)


@router.post(
    "/parts",
    response_model=AddPartResponse,
    summary="Add a new part to the parts library from its STEP model",
    responses={
        409: {"model": ErrorResponse, "description": "A part with this name exists (PART_EXISTS), or every "
                                                     "inspectable face is already in the library (ALREADY_IN_LIBRARY)."},
        413: {"model": ErrorResponse, "description": "The STEP file is too large."},
        415: {"model": ErrorResponse, "description": "Not a .step / .stp file."},
        422: {"model": ErrorResponse, "description": "Invalid name, conversion failed or no inspectable face."},
        503: {"model": ErrorResponse, "description": "The optional STEP conversion dependency is not installed."},
        504: {"model": ErrorResponse, "description": "Conversion timed out."},
    },
)
async def add_part(
    step: UploadFile = File(..., description="The part's STEP model (.step / .stp)."),
    name: str = Form(..., description="Part name: letters, digits, '_', '-', '.' (max 64)."),
    settings: Settings = Depends(get_settings),
) -> AddPartResponse:
    name = name.strip()
    if not drawing_library.PART_NAME.fullmatch(name) or ".." in name or "__" in name:
        raise APIError(422, "INVALID_PART_NAME",
                       "The part name must be 1-64 letters, digits, '_', '-' or '.', without '__' or '..'.")
    extension = Path((step.filename or "").replace("\\", "/")).suffix.lower()
    if extension not in STEP_EXTENSIONS:
        raise APIError(415, "UNSUPPORTED_FILE_TYPE", "Upload the part's 3D model as a .step or .stp file.")
    library_dir = settings.user_parts_library()
    existing = drawing_library.list_drawings(settings.library_dirs())
    if any(_part_and_view(p)[0].lower() == name.lower() for p in existing):
        raise APIError(409, "PART_EXISTS", f"The parts library already has a part named '{name}'.")

    work = Path(tempfile.mkdtemp(prefix="pqc-step-"))
    try:
        step_path = work / f"model{extension}"
        size = 0
        with step_path.open("wb") as target:
            while chunk := await step.read(CHUNK):
                size += len(chunk)
                if size > settings.max_step_upload_bytes:
                    raise APIError(413, "FILE_TOO_LARGE", "The STEP file exceeds its configured size limit.")
                target.write(chunk)
        with step_path.open("rb") as source:
            head = source.read(64).lstrip()
        if size == 0 or not head.upper().startswith(b"ISO-10303-21"):
            raise APIError(422, "INVALID_FILE_CONTENT", "The file is not a STEP (ISO 10303-21) model.")

        cancel = threading.Event()
        try:
            message = await asyncio.to_thread(
                drawing_library.run_child, drawing_library.step_views_child_entry,
                (str(step_path), str(work / "cache"), [str(p) for p in existing]),
                settings.step_conversion_timeout_seconds, cancel, name="partvision-step-views")
        except asyncio.CancelledError:
            cancel.set()
            raise
        if not message.get("ok"):
            error = str(message.get("error") or "conversion failed")
            if message.get("code") == "DEPENDENCY_MISSING":
                raise APIError(503, "STEP_DEPENDENCY_UNAVAILABLE",
                               "STEP conversion needs the optional Open CASCADE package (requirements-step.txt).")
            if error == "timed out":
                raise APIError(504, "STEP_CONVERSION_TIMEOUT", "The STEP conversion exceeded its time limit.")
            raise APIError(422, "STEP_CONVERSION_FAILED", f"The STEP model could not be converted: {error}")

        views = message.get("views") or []
        added, skipped = drawing_library.choose_views(views)
        skipped_out = [SkippedView(view=s["view"], face=drawing_library.VIEW_LABELS[s["view"]], reason=s["reason"])
                       for s in skipped]
        if not added:
            if any("already in the library" in s["reason"] for s in skipped):
                raise APIError(409, "ALREADY_IN_LIBRARY",
                               "Every inspectable face of this model is already in the parts library: "
                               + "; ".join(f"{s.face}: {s.reason}" for s in skipped_out))
            raise APIError(422, "NO_INSPECTABLE_VIEW",
                           "No face of this model has holes or openings to inspect: "
                           + "; ".join(f"{s.face}: {s.reason}" for s in skipped_out))

        written = await asyncio.to_thread(_write_part, library_dir, name, step_path, extension, added)
        return AddPartResponse(
            part=name,
            added=[AddedView(file=f, view=v["view"], face=drawing_library.VIEW_LABELS[v["view"]], holes=v["holes"],
                             openings=v["openings"], outline_mm=v["outline_mm"]) for f, v in zip(written, added)],
            skipped=skipped_out,
            step_units=next((v.get("units") for v in views if v.get("units")), []),
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _write_part(library_dir: Path, name: str, step_path: Path, extension: str, views: list[dict]) -> list[str]:
    """Write NAME__VIEW.dxf (+ a provenance sidecar) per view and NAME.step, atomically per file."""
    import json

    with _add_lock:
        library_dir.mkdir(parents=True, exist_ok=True)
        if any(p.name.lower().startswith(name.lower() + "__") or p.stem.lower() == name.lower()
               for p in library_dir.iterdir()):
            raise APIError(409, "PART_EXISTS", f"The parts library already has a part named '{name}'.")
        written = []
        try:
            for v in views:
                target = library_dir / f"{name}__{v['view']}.dxf"
                _atomic_copy(Path(v["dxf"]), target)
                written.append(target.name)
                sidecar = library_dir / f"{name}__{v['view']}{drawing_library.SIDECAR_SUFFIX}"
                tmp = sidecar.with_suffix(".tmp")
                tmp.write_text(json.dumps({"part": name, "source_step": f"{name}{extension}",
                                           "view": drawing_library.VIEW_LABELS[v["view"]]}, indent=1))
                os.replace(tmp, sidecar)
            _atomic_copy(step_path, library_dir / f"{name}{extension}")
        except OSError as exc:
            for f in written:
                for path in (library_dir / f, library_dir / f.replace(".dxf", drawing_library.SIDECAR_SUFFIX)):
                    path.unlink(missing_ok=True)
            raise APIError(500, "STORAGE_FAILURE", "The new part could not be written to the parts library.") from exc
        return written


def _atomic_copy(source: Path, target: Path) -> None:
    tmp = target.with_name(f".{target.name}.tmp")
    shutil.copyfile(source, tmp)
    os.replace(tmp, target)
