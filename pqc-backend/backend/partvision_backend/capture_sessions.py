"""Live reference-frame capture sessions for the HTTP API.

The live capture checks (partvision.capture_logic.CaptureController) need memory between frames: the frame
must be confirmed over several frames, held steady for `stable_ms`, and the same scene must not be captured
twice. HTTP requests are independent, so this module keeps one CaptureController per session in memory and
feeds it the frames a client posts, exactly as partvision/camera.py does for its camera thread. Captures are
finalised with partvision.capture_save.finalize_capture (rectified image + mm/px calibration), unchanged.

Accuracy inputs, as in the standalone camera app:
  lens calibration   camera matrix + distortion (calibrate_camera.py format). Made from chessboard frames posted to
                     POST /api/v1/capture/lens-calibration (stored in the data dir), else PQC_CAMERA_INTRINSICS.
                     Without it: no lens-distortion correction and an assumed field of view.
  part height        height of the measured face above the A4 sheet (camera.part_height_mm): corrects the scale
                     of that face for its distance to the camera. Per session.

State lives in this process: run the API with a single worker process while capture sessions are used.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from partvision import config as pv_config
from partvision import refframe as rf
from partvision.capture_logic import MSG, CaptureController
from partvision.capture_save import finalize_capture, jsonable as _jsonable

from .settings import get_settings


log = logging.getLogger(__name__)

SESSION_IDLE_TIMEOUT_S = 300.0      # a session nobody posts to for this long is closed and its files removed
MAX_SESSIONS = 8
MAX_FRAME_BYTES = 8 * 1024 * 1024    # one encoded camera frame
MAX_FRAME_PIXELS = 20_000_000
MAX_PART_HEIGHT_MM = 300.0
LENS_FILE = "camera_intrinsics.json"
MIN_CALIBRATION_PHOTOS = 8
MAX_CALIBRATION_PHOTOS = 40
_HELD = re.compile(r"held (\d+)/(\d+)")
EVIDENCE_TTL_S = 4 * 3600.0         # how long a capture can still be submitted as verified scale evidence
MAX_EVIDENCE = 512


class CaptureSessionError(Exception):
    def __init__(self, status_code: int, error_code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


@dataclass
class CaptureSession:
    session_id: str
    controller: CaptureController
    cfg: dict
    save_dir: Path
    created: float
    last_used: float
    lock: threading.Lock = field(default_factory=threading.Lock)
    intr: dict | None = None
    part_height_mm: float = 0.0
    frames: int = 0
    captures: dict = field(default_factory=dict)    # capture id -> finalize_capture result
    last_capture: dict | None = None                # public summary of the newest capture


def _camera_cfg() -> dict:
    """The live-capture settings exactly as the standalone camera app uses them (config.py "camera")."""
    return dict(pv_config.make()["camera"])


def _jsonify(value):
    if isinstance(value, dict):
        return {str(k): _jsonify(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonify(v) for v in value]
    if isinstance(value, (np.ndarray, np.generic, set)):
        return _jsonify(_jsonable(value))
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def _hold(st: dict) -> float:
    """Progress of the "hold steady" window, 0..1 (same rule as the camera app's UI)."""
    if st.get("state") in ("ready", "capturing", "captured"):
        return 1.0
    if st.get("state") != "steady":
        return 0.0
    m = _HELD.search(((st.get("gates") or {}).get("stability") or {}).get("detail") or "")
    return min(1.0, int(m.group(1)) / int(m.group(2))) if m and int(m.group(2)) else 0.0


def _capture_summary(session_id: str, res: dict) -> dict:
    m = res["meta"]
    cid = res["id"]
    return dict(
        capture_id=cid,
        session_id=session_id,
        timestamp=m["capture"]["timestamp"],
        manual=m["capture"]["manual"],
        failing_checks_at_capture=list(m["capture"]["failing_checks_at_capture"]),
        mm_per_px=m["mm_per_px"],
        px_per_mm=m["pixel_to_mm"]["px_per_mm_x"],
        rectified_wh=list(m["rectified"]["size_wh"]),
        orientation=m["reference_frame"]["orientation"],
        tilt_deg=m["quality"]["tilt_deg"],
        alignment_score=m["quality"]["alignment_score"],
        sharpness_score=m["quality"]["sharpness_score"],
        finalize_ms=m["timing"]["finalize_ms"],
        lens=m["camera"]["model"],
        part_height_mm=(m.get("part_plane") or {}).get("height_mm", 0.0),
        scale_plane="measured face (part height corrected)" if m.get("part_plane") else "reference frame plane",
        mm_per_px_reference_plane=m["pixel_to_mm"]["mm_per_px_x"],
        rectified_url=f"/api/v1/capture/sessions/{session_id}/captures/{cid}/rectified",
        original_url=f"/api/v1/capture/sessions/{session_id}/captures/{cid}/original",
        detection_url=f"/api/v1/capture/sessions/{session_id}/captures/{cid}/detection",
        calibration_url=f"/api/v1/capture/sessions/{session_id}/captures/{cid}/calibration",
    )


@dataclass(frozen=True)
class CaptureEvidence:
    """What the backend itself measured for one capture: kept (in memory) after its session closes, so an
    inspection can prove its image is that capture's rectified image and use the capture's scale."""
    session_id: str
    capture_id: str
    rectified_sha256: str
    mm_per_px: float
    lens_calibrated: bool
    lens: str
    part_height_mm: float
    manual: bool
    failing_checks_at_capture: tuple
    tilt_deg: float | None
    created: float
    calibration: dict | None = None  # the capture's own calibration sidecar (camera matrix, homographies, distance):
                                     # handed to the engine for the parallax correction, never taken from a client

    def as_dict(self) -> dict:
        return dict(session_id=self.session_id, capture_id=self.capture_id, mm_per_px=self.mm_per_px,
                    lens_calibrated=self.lens_calibrated, lens=self.lens, part_height_mm=self.part_height_mm,
                    manual=self.manual, failing_checks_at_capture=list(self.failing_checks_at_capture),
                    tilt_deg=self.tilt_deg)


def _sha256_file(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class CaptureSessionManager:
    def __init__(self, root: Path | None = None, lens_dir: Path | None = None, lens_fallback: Path | None = None):
        settings = None if root and lens_dir else get_settings()
        self._root = Path(root) if root else Path(settings.data_dir) / "capture_sessions"
        self._lens_dir = Path(lens_dir) if lens_dir else Path(settings.data_dir)
        self._lens_fallback = lens_fallback if lens_fallback is not None or settings is None \
            else settings.camera_intrinsics_path
        self._sessions: dict[str, CaptureSession] = {}
        self._lock = threading.Lock()
        self._evidence: dict[tuple[str, str], CaptureEvidence] = {}

    # -- lens calibration
    def _lens_paths(self):
        made = self._lens_dir / LENS_FILE
        if made.is_file():
            return made, "api"
        if self._lens_fallback:
            return Path(self._lens_fallback), "PQC_CAMERA_INTRINSICS"
        return None, None

    def load_lens(self) -> dict | None:
        path, _ = self._lens_paths()
        if path is None:
            return None
        try:
            return rf.load_intrinsics(str(path))
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise CaptureSessionError(500, "LENS_CALIBRATION_INVALID",
                                      f"The lens calibration file cannot be read ({type(e).__name__}).") from e

    def lens_status(self) -> dict:
        path, source = self._lens_paths()
        if path is None:
            return dict(calibrated=False, source=None)
        intr = self.load_lens()
        try:
            with open(path) as f:
                extra = json.load(f)
        except (OSError, ValueError):
            extra = {}
        return dict(calibrated=True, source=source, image_size=list(intr["size"]), rms_px=intr.get("rms"),
                    photos=extra.get("photos"), board=extra.get("board"), created_at=extra.get("created_at"))

    def calibrate_lens(self, images: list[bytes], board: str, square_mm: float) -> dict:
        """Lens calibration from chessboard photos taken with the capture camera stream (same method and output
        as calibrate_camera.py). Saved as the active calibration for new capture sessions."""
        import datetime as _dt
        try:
            cols, rows = (int(v) for v in board.lower().split("x"))
        except ValueError:
            raise CaptureSessionError(422, "INVALID_BOARD", "board must be inner corners as COLSxROWS, e.g. 9x6.")
        if not (2 <= cols <= 50 and 2 <= rows <= 50) or not (0 < square_mm <= 500):
            raise CaptureSessionError(422, "INVALID_BOARD", "Board size or square size is out of range.")
        if not MIN_CALIBRATION_PHOTOS <= len(images) <= MAX_CALIBRATION_PHOTOS:
            raise CaptureSessionError(422, "INVALID_PHOTO_COUNT", f"Send {MIN_CALIBRATION_PHOTOS}-"
                                      f"{MAX_CALIBRATION_PHOTOS} chessboard photos (15-25 recommended).")
        obj = np.zeros((rows * cols, 3), np.float32)
        obj[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square_mm
        objs, pts, size, per_photo = [], [], None, []
        for i, data in enumerate(images):
            g = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE) if data else None
            if g is None:
                per_photo.append(dict(index=i, ok=False, reason="not a readable image"))
                continue
            if size and (g.shape[1], g.shape[0]) != size:
                per_photo.append(dict(index=i, ok=False, reason=f"{g.shape[1]}x{g.shape[0]} differs from "
                                                                f"{size[0]}x{size[1]}"))
                continue
            size = size or (g.shape[1], g.shape[0])
            ok, c = cv2.findChessboardCornersSB(g, (cols, rows),
                                                flags=cv2.CALIB_CB_NORMALIZE_IMAGE | cv2.CALIB_CB_ACCURACY)
            per_photo.append(dict(index=i, ok=bool(ok), reason=None if ok else "chessboard not found"))
            if ok:
                objs.append(obj)
                pts.append(c.astype(np.float32))
        if len(objs) < MIN_CALIBRATION_PHOTOS:
            raise CaptureSessionError(422, "TOO_FEW_CHESSBOARD_PHOTOS",
                                      f"The chessboard was found in only {len(objs)} photos; at least "
                                      f"{MIN_CALIBRATION_PHOTOS} are needed (check the board size: inner corners).")
        rms, K, dist, _, _ = cv2.calibrateCamera(objs, pts, size, None, None)
        data = dict(camera_matrix=K.tolist(), dist_coeffs=dist.ravel().tolist(), image_size=list(size), rms=rms,
                    photos=len(objs), board=f"{cols}x{rows}", square_mm=square_mm,
                    created_at=_dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"))
        os.makedirs(self._lens_dir, exist_ok=True)
        tmp = self._lens_dir / (LENS_FILE + ".tmp")
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, self._lens_dir / LENS_FILE)
        log.info("lens calibration from %d photos: RMS %.3f px (%dx%d)", len(objs), rms, *size)
        return dict(self.lens_status(), per_photo=per_photo,
                    warning="RMS above 1 px: retake blurred photos or check the board size" if rms > 1.0 else None)

    def reset_lens(self) -> dict:
        try:
            os.remove(self._lens_dir / LENS_FILE)
        except FileNotFoundError:
            pass
        return self.lens_status()

    # -- lifecycle
    def create(self, part_height_mm: float = 0.0) -> CaptureSession:
        if not (0.0 <= float(part_height_mm) <= MAX_PART_HEIGHT_MM) or not np.isfinite(part_height_mm):
            raise CaptureSessionError(422, "INVALID_PART_HEIGHT",
                                      f"part_height_mm must be between 0 and {MAX_PART_HEIGHT_MM:g}.")
        intr = self.load_lens()
        self.expire()
        with self._lock:
            if len(self._sessions) >= MAX_SESSIONS:
                raise CaptureSessionError(429, "TOO_MANY_CAPTURE_SESSIONS",
                                          "Too many capture sessions are open. Close one and try again.")
            sid = uuid.uuid4().hex
            save_dir = self._root / sid
            os.makedirs(save_dir, mode=0o700, exist_ok=False)
            cfg = _camera_cfg()
            cfg["part_height_mm"] = float(part_height_mm)
            now = time.monotonic()
            session = CaptureSession(sid, CaptureController(cfg, intr), cfg, save_dir, now, now,
                                     intr=intr, part_height_mm=float(part_height_mm))
            self._sessions[sid] = session
        log.info("capture session %s opened", sid)
        return session

    def get(self, session_id: str) -> CaptureSession:
        self.expire()
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None:
            raise CaptureSessionError(404, "CAPTURE_SESSION_NOT_FOUND",
                                      "The capture session was not found or has expired.")
        session.last_used = time.monotonic()
        return session

    def close(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is None:
            raise CaptureSessionError(404, "CAPTURE_SESSION_NOT_FOUND",
                                      "The capture session was not found or has expired.")
        self._discard(session)

    def expire(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            old = [s for s in self._sessions.values() if now - s.last_used > SESSION_IDLE_TIMEOUT_S]
            for s in old:
                del self._sessions[s.session_id]
        for s in old:
            log.info("capture session %s expired", s.session_id)
            self._discard(s)

    def close_all(self) -> None:
        with self._lock:
            sessions, self._sessions = list(self._sessions.values()), {}
        for s in sessions:
            self._discard(s)

    @staticmethod
    def _discard(session: CaptureSession) -> None:
        with session.lock:
            shutil.rmtree(session.save_dir, ignore_errors=True)
        log.info("capture session %s closed", session.session_id)

    # -- frames
    def process_frame(self, session_id: str, data: bytes) -> dict:
        """Run the live capture checks on one frame. Captures (and finalises) when they all pass."""
        session = self.get(session_id)
        frame = _decode(data)
        with session.lock:
            t = time.monotonic()
            t0 = t
            ctl = session.controller
            try:
                st, job = ctl.process(frame, t)
            except Exception as e:  # noqa: BLE001  (a bad frame must never break the session; as camera.py)
                log.exception("frame processing failed")
                ctl.reset()
                st, job = dict(state="search", message=MSG["search"], hint="", error=f"processing error: {e}",
                               gates={}, groups={}, metrics={}, quad=None, frame_wh=[frame.shape[1],
                                                                                     frame.shape[0]]), None
            captured = None
            if job is not None:
                try:
                    res = finalize_capture(job, session.cfg, session.intr, str(session.save_dir), "web camera")
                except Exception as e:  # noqa: BLE001  (as camera.py: report it and return to live alignment)
                    log.warning("capture failed: %s", e)
                    ctl.capture_failed(f"Capture failed ({e}). Returning to live alignment.")
                    st = dict(st, state="adjust", message=MSG["steady"],
                              error=f"Capture failed ({e}). Returning to live alignment.")
                else:
                    ctl.capture_done(job["sig"])
                    session.captures[res["id"]] = res
                    captured = _capture_summary(session.session_id, res)
                    self._remember(session, captured, res)
                    session.last_capture = captured
                    st = dict(st, state="captured", message=MSG["captured"], hint="")
                    log.info("session %s captured %s (%.4f mm/px)", session.session_id, res["id"],
                             captured["mm_per_px"])
            session.frames += 1
            return _jsonify(dict(
                session_id=session.session_id,
                frame_index=session.frames,
                state=st.get("state"),
                message=st.get("message") or "",
                hint=st.get("hint") or "",
                error=st.get("error"),
                hold=_hold(st),
                quad=st.get("quad"),
                frame_wh=st.get("frame_wh"),
                gates=st.get("gates") or {},
                groups=st.get("groups") or {},
                metrics=st.get("metrics") or {},
                captured=captured,
                last_capture=session.last_capture,
                processing_ms=round((time.monotonic() - t0) * 1000, 1),
            ))

    # -- capture evidence (scale source verification for inspections)
    def _remember(self, session: CaptureSession, captured: dict, res: dict) -> None:
        try:
            digest = _sha256_file(res["rectified"])
        except OSError:
            log.exception("capture %s: rectified image could not be hashed", captured["capture_id"])
            return
        ev = CaptureEvidence(
            session_id=session.session_id, capture_id=captured["capture_id"], rectified_sha256=digest,
            mm_per_px=float(captured["mm_per_px"]), lens_calibrated=session.intr is not None,
            lens=str(captured.get("lens")), part_height_mm=float(captured.get("part_height_mm") or 0.0),
            manual=bool(captured.get("manual")),
            failing_checks_at_capture=tuple(captured.get("failing_checks_at_capture") or ()),
            tilt_deg=captured.get("tilt_deg"), created=time.monotonic(),
            calibration=json.loads(json.dumps(res.get("meta"), default=_jsonable)) if res.get("meta") else None)
        with self._lock:
            self._evidence[(ev.session_id, ev.capture_id)] = ev
            now = time.monotonic()
            for key in [k for k, v in self._evidence.items() if now - v.created > EVIDENCE_TTL_S]:
                del self._evidence[key]
            while len(self._evidence) > MAX_EVIDENCE:
                del self._evidence[min(self._evidence, key=lambda k: self._evidence[k].created)]

    def verify_capture(self, session_id: str, capture_id: str, image_sha256: str) -> tuple[CaptureEvidence | None, str]:
        """(evidence, "") when image_sha256 is exactly that capture's rectified image, else (None, reason)."""
        with self._lock:
            ev = self._evidence.get((session_id, capture_id))
        if ev is None or time.monotonic() - ev.created > EVIDENCE_TTL_S:
            return None, "capture not known to this backend (expired, or the backend restarted)"
        if ev.rectified_sha256 != image_sha256:
            return None, "the uploaded image is not that capture's rectified image"
        return ev, ""

    def retake(self, session_id: str) -> None:
        session = self.get(session_id)
        session.last_capture = None
        session.controller.retake()

    def request_manual(self, session_id: str) -> None:
        self.get(session_id).controller.request_manual()

    def capture_file(self, session_id: str, capture_id: str, kind: str) -> Path:
        session = self.get(session_id)
        res = session.captures.get(capture_id)
        if res is None:
            raise CaptureSessionError(404, "CAPTURE_NOT_FOUND", "The requested capture was not found.")
        path = Path(res[kind]).resolve()
        if not path.is_file() or session.save_dir.resolve() not in path.parents:
            raise CaptureSessionError(404, "CAPTURE_NOT_FOUND", "The requested capture file was not found.")
        return path


def _decode(data: bytes) -> np.ndarray:
    if not data:
        raise CaptureSessionError(400, "EMPTY_FRAME", "The request body must contain one JPEG or PNG frame.")
    if len(data) > MAX_FRAME_BYTES:
        raise CaptureSessionError(413, "FRAME_TOO_LARGE", "The frame exceeds the allowed size.")
    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise CaptureSessionError(400, "INVALID_FRAME", "The frame is not a readable JPEG or PNG image.")
    if frame.shape[0] * frame.shape[1] > MAX_FRAME_PIXELS:
        raise CaptureSessionError(413, "FRAME_TOO_LARGE", "The frame has too many pixels.")
    return frame


_manager: CaptureSessionManager | None = None
_manager_lock = threading.Lock()


def get_capture_manager() -> CaptureSessionManager:
    global _manager
    with _manager_lock:
        if _manager is None:
            _manager = CaptureSessionManager()
        return _manager
