"""Live reference-frame capture: the standalone camera app's automatic capture, as HTTP endpoints.

    POST /api/v1/capture/sessions                                  open a session ({"part_height_mm": h}, optional)
    POST /api/v1/capture/sessions/{id}/frames                      one camera frame (JPEG/PNG body) -> status
    POST /api/v1/capture/sessions/{id}/retake                      allow capturing the same scene again
    POST /api/v1/capture/sessions/{id}/capture                     manual capture (applied to the next frame)
    POST /api/v1/capture/sessions/{id}/close                       close the session, delete its files
    GET  /api/v1/capture/sessions/{id}/captures/{cid}/{file}       rectified | original | detection | calibration
    GET  /api/v1/capture/lens-calibration                          active lens calibration
    POST /api/v1/capture/lens-calibration                          make one from chessboard photos (multipart)
    POST /api/v1/capture/lens-calibration/reset                    remove the one made through the API

A client posts frames one after another (the next after the previous answer). Each answer says what to fix
("Move the camera closer…", "Hold steady.") and, when every check passes, contains the capture: a
perspective-corrected image and its mm per pixel, ready for POST /api/v1/inspections (options.mm_per_px).
"""
from typing import Literal

from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from ...capture_sessions import (
    MAX_CALIBRATION_PHOTOS,
    MAX_FRAME_BYTES,
    MAX_PART_HEIGHT_MM,
    CaptureSessionError,
    get_capture_manager,
)
from .errors import APIError


router = APIRouter(prefix="/capture", tags=["capture"])

_FILES = {
    "rectified": ("rectified", "image/png"),
    "original": ("original", "image/png"),
    "detection": ("detection", "image/jpeg"),
    "calibration": ("calibration", "application/json"),
}


def _api(err: CaptureSessionError) -> APIError:
    return APIError(err.status_code, err.error_code, err.message)


async def _call(fn, *args):
    try:
        return await run_in_threadpool(fn, *args)
    except CaptureSessionError as e:
        raise _api(e) from e


async def _read_frame(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_FRAME_BYTES:
        raise APIError(413, "FRAME_TOO_LARGE", "The frame exceeds the allowed size.")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_FRAME_BYTES:
            raise APIError(413, "FRAME_TOO_LARGE", "The frame exceeds the allowed size.")
        chunks.append(chunk)
    return b"".join(chunks)


class CaptureSessionOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part_height_mm: float = Field(default=0.0, ge=0.0, le=MAX_PART_HEIGHT_MM,
                                  description="Height of the measured face above the A4 sheet (mm).")


@router.post("/sessions", status_code=201)
async def open_capture_session(options: CaptureSessionOptions | None = None):
    options = options or CaptureSessionOptions()
    session = await _call(get_capture_manager().create, options.part_height_mm)
    return {
        "session_id": session.session_id,
        "reference_mm": list(session.cfg["reference_mm"]),
        "part_height_mm": session.part_height_mm,
        "lens_calibrated": session.intr is not None,
        "frames_url": f"/api/v1/capture/sessions/{session.session_id}/frames",
    }


@router.post("/sessions/{session_id}/frames")
async def post_capture_frame(session_id: str, request: Request):
    data = await _read_frame(request)
    return await _call(get_capture_manager().process_frame, session_id, data)


@router.post("/sessions/{session_id}/retake")
async def retake_capture(session_id: str):
    await _call(get_capture_manager().retake, session_id)
    return {"ok": True}


@router.post("/sessions/{session_id}/capture")
async def request_manual_capture(session_id: str):
    await _call(get_capture_manager().request_manual, session_id)
    return {"ok": True}


@router.post("/sessions/{session_id}/close")
async def close_capture_session(session_id: str):
    await _call(get_capture_manager().close, session_id)
    return {"ok": True}


@router.get("/sessions/{session_id}/captures/{capture_id}/{file}")
async def get_capture_file(
    session_id: str,
    capture_id: str,
    file: Literal["rectified", "original", "detection", "calibration"],
):
    key, media_type = _FILES[file]
    path = await _call(get_capture_manager().capture_file, session_id, capture_id, key)
    return FileResponse(path, media_type=media_type, filename=path.name)


@router.get("/lens-calibration")
async def get_lens_calibration():
    return await _call(get_capture_manager().lens_status)


@router.post("/lens-calibration")
async def make_lens_calibration(
    photos: list[UploadFile] = File(..., description="Chessboard photos from the capture camera stream."),
    board: str = Form("9x6", description="Inner corners COLSxROWS (a 10x7-square board is 9x6)."),
    square_mm: float = Form(25.0, gt=0, le=500),
):
    if len(photos) > MAX_CALIBRATION_PHOTOS:
        raise APIError(422, "INVALID_PHOTO_COUNT", f"Send at most {MAX_CALIBRATION_PHOTOS} photos.")
    images = []
    for photo in photos:
        data = await photo.read(MAX_FRAME_BYTES + 1)
        if len(data) > MAX_FRAME_BYTES:
            raise APIError(413, "FRAME_TOO_LARGE", "A calibration photo exceeds the allowed size.")
        images.append(data)
    return await _call(get_capture_manager().calibrate_lens, images, board, square_mm)


@router.post("/lens-calibration/reset")
async def reset_lens_calibration():
    return await _call(get_capture_manager().reset_lens)
