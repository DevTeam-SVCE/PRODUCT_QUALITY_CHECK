"""Inspection services used by the submission route (api/v1/inspections.py), kept apart from HTTP handling:

  select_drawing()   which drawing an inspection is compared with: the uploaded one (run from the parts library
                     when byte-identical to a library drawing, so its approved tolerances apply), or, with no drawing
                     and profile auto, the library drawing the photo is identified as (drawing_library)
  decide_verdict()   the QC verdict (partvision/qc.py) of a finished engine run, with the scale actually used

The route keeps the transaction / file-cleanup choreography; these functions hold no HTTP or DB state.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from . import drawing_library, qc


@dataclass
class DrawingSelection:
    drawing_upload: Any | None              # the stored SOURCE_DRAWING (upload or library copy), None = photo-only
    engine_drawing_path: Path | None        # the file the engine reads (a library file keeps its sidecar)
    identification: dict | None             # drawing_library summary, or None when nothing was looked up
    stored: list = field(default_factory=list)   # files written here (the caller cleans them up on failure)

    @property
    def has_drawing(self) -> bool:
        return self.drawing_upload is not None

    def public_identification(self) -> dict | None:
        return drawing_library.public_identification(self.identification)


async def select_drawing(*, library_dirs, profile: str, image_path: Path, drawing_upload, identification_timeout: float,
                         store_library_drawing: Callable[[Path], Awaitable[Any]],
                         chosen_drawing: Path | None = None) -> DrawingSelection:
    """Decide the drawing of one inspection. store_library_drawing(path) stores a library drawing as the
    inspection's SOURCE_DRAWING and returns the stored upload. chosen_drawing: a library drawing the user selected
    (options.library_drawing, already resolved in the library): used as is, no automatic identification."""
    library = await asyncio.to_thread(drawing_library.list_drawings, library_dirs)
    selection = DrawingSelection(drawing_upload, drawing_upload.path if drawing_upload else None, None)
    if chosen_drawing is not None:
        stored = await store_library_drawing(chosen_drawing)
        selection.stored.append(stored)
        selection.drawing_upload = stored
        selection.engine_drawing_path = chosen_drawing
        selection.identification = {"attempted": False, "method": "user_selected", "status": "selected",
                                    "library_size": len(library), "name": chosen_drawing.name,
                                    "product_model": drawing_library.product_model(chosen_drawing.name)}
    elif drawing_upload is None and profile == "auto" and library:
        ident = await drawing_library.identify_drawing(image_path, library, timeout_seconds=identification_timeout)
        selection.identification = ident
        if ident["drawing"] is not None:
            stored = await store_library_drawing(ident["drawing"])
            selection.stored.append(stored)
            selection.drawing_upload = stored
            selection.engine_drawing_path = ident["drawing"]
    elif drawing_upload is not None and library:
        match = await asyncio.to_thread(drawing_library.find_by_sha256, library, drawing_upload.sha256)
        if match is not None:
            selection.engine_drawing_path = match
            selection.identification = {"attempted": False, "method": "uploaded_library_drawing",
                                        "library_size": len(library), "name": match.name,
                                        "product_model": drawing_library.product_model(match.name)}
    return selection


def decide_verdict(report: dict, selection: DrawingSelection, scale_info: dict) -> tuple[dict, dict]:
    """(verdict, scale) of a completed engine run (partvision.qc rules, shared with the CLI)."""
    scale = qc.finish_scale(scale_info, report)
    verdict = qc.evaluate(report, has_drawing=selection.has_drawing, scale=scale,
                          identification=selection.public_identification())
    ident = selection.identification
    if ident and ident.get("method") == "automatic_identification" and ident.get("drawing") is None:
        verdict["reasons"].append(
            "no drawing uploaded and the part was not identified in the drawing library "
            f"({ident.get('reason') or 'no match'}); attach the drawing to check it")
    return verdict, scale
