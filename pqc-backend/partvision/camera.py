"""Live acquisition with an A4 reference frame: the app that wires the camera reader (camera_source.py), the
capture decision (capture_logic.py), saving (capture_save.py) and the hand-off to the inspection pipeline.

    camera (thread) --latest frame--> CaptureController.process (processing thread) --capture job--> worker:
        finalize_capture: lens correction, full-resolution corner refinement, re-check, homography,
                          rectified image + calibration sidecar  -->  run_inspection (batch.py / cli.py)

Only the newest camera frame is processed (older ones are dropped), so the preview and the capture decision
never lag behind the camera. Detection runs at `processing_px`; the expensive full-resolution steps run only
when the cheap gates pass, and once more on the captured frame.
"""
import collections
import contextlib
import json
import logging
import os
import threading
import time

import cv2
import numpy as np

# the parts, each in its own module; their names stay importable from here
from .camera_source import IMAGE_EXTS, CameraSource, PushSource, parse_source  # noqa: F401
from .capture_logic import MSG, CaptureController, _gate  # noqa: F401
from .capture_save import _jsonable, finalize_capture  # noqa: F401

log = logging.getLogger("partvision.camera")


# ----------------------------------------------------------------------------------------- inspection

def run_inspection(rectified, out_dir, drawings=(), drawing=None, tol=None, config_path=None):
    """Hand the rectified image to the existing pipeline. Its calibration sidecar supplies --mm-per-px.
    drawing: check against one drawing; drawings: folders/files matched automatically (inspect_all);
    neither: drawing-free analysis. Returns a short JSON-safe summary."""
    from . import api, batch
    from . import config as _config
    os.makedirs(out_dir, exist_ok=True)
    cfg = _config.make(config_path)
    stem = os.path.splitext(os.path.basename(rectified))[0]
    image = os.path.join(out_dir, stem + ".png")
    logf = os.path.join(out_dir, "pipeline.log")
    t0 = time.monotonic()
    with open(logf, "w") as f, contextlib.redirect_stdout(f):
        try:
            if drawings and not drawing:
                s = batch.run([rectified], list(drawings), out_dir, tol=tol, config=cfg, keep=True)[0]
                mode = "batch"
            else:  # one drawing, or none: the drawing-free analysis
                rep = api.inspect(rectified, drawing, config=cfg, tol=tol)
                paths = rep.write(out_dir, name=stem, out_image=image)
                print("\n".join(rep.console_lines()))
                print("\nwrote " + "\n      ".join(p for p in (paths["image"], paths["csv"], paths["json"]) if p))
                mode = "drawing" if drawing else "analysis"
        except SystemExit as e:
            if e.code not in (0, None):
                return dict(ok=False, error=str(e), log=logf)
    res = dict(ok=True, mode=mode, image=image, log=logf, seconds=round(time.monotonic() - t0, 2))
    if mode == "batch":
        res.update(drawing=os.path.basename(s["drawing"]) if s.get("drawing") else None, score=s.get("score"),
                   status_counts=s.get("status_counts"), detected=s.get("detected"),
                   verdict=(s.get("verification") or {}).get("verdict"))
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            if s.get("drawing"):
                with open(os.path.join(out_dir, "data", f"{stem}_drawing_check_report.json")) as f:
                    res["size_check"] = json.load(f)["calibration"]["scale_check"]
        res["report"] = os.path.join(out_dir, "data", f"{stem}_drawing_check_report.json") if s.get("drawing") else \
            os.path.join(out_dir, "data", f"{stem}_analysis_report.json")
    else:
        res["report"] = os.path.join(out_dir, f"{stem}_report.json")
        with contextlib.suppress(OSError, ValueError, KeyError):
            with open(res["report"]) as f:
                rep = json.load(f)
            if "drawing" in rep:
                res.update(drawing=os.path.basename(rep["drawing"]["file"]), status_counts=rep["drawing"]["status_counts"])
            res["warnings"] = len(rep.get("warnings", []))
    if not os.path.exists(res["image"]):
        res["image"] = None
    return res


# ----------------------------------------------------------------------------------------- application

PALETTE = dict(neutral=(235, 235, 235), adjust=(40, 170, 255), ok=(110, 205, 70), captured=(110, 205, 70))


def render_preview(frame, st, preview_px):
    """Live preview: the frame, everything outside the reference frame dimmed, its boundary and corner marks.
    All text is in the web UI, not burnt into the video."""
    H, W = frame.shape[:2]
    k = min(1.0, preview_px / max(W, H))
    img = cv2.resize(frame, (round(W * k), round(H * k)), interpolation=cv2.INTER_AREA) if k < 1 else frame.copy()
    if st.get("quad") is None:
        return img
    q = np.asarray(st["quad"]) * k
    col = PALETTE["ok"] if st["state"] in ("ready", "capturing", "captured") else \
        PALETTE["neutral"] if st["state"] in ("detecting", "search") else PALETTE["adjust"]
    mask = np.zeros(img.shape[:2], np.uint8)
    cv2.fillConvexPoly(mask, np.round(q * 16).astype(np.int32), 255, cv2.LINE_AA, 4)
    dim = cv2.convertScaleAbs(img, alpha=0.55)
    img = np.where(mask[..., None] > 127, img, dim)
    sh = 4
    cv2.polylines(img, [np.round(q * (1 << sh)).astype(np.int32)], True, col, 2, cv2.LINE_AA, sh)
    L = max(14.0, 0.06 * min(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[1])))
    for i in range(4):
        p = q[i]
        for nb in (q[i - 1], q[(i + 1) % 4]):
            e = p + (nb - p) / np.linalg.norm(nb - p) * L
            cv2.line(img, tuple(int(v) for v in np.round(p * (1 << sh))), tuple(int(v) for v in np.round(e * (1 << sh))),
                     col, 5, cv2.LINE_AA, sh)
    return img


def _placeholder(text, wh=(960, 540)):
    img = np.full((wh[1], wh[0], 3), 28, np.uint8)
    cv2.putText(img, text, (40, wh[1] // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (170, 170, 170), 2, cv2.LINE_AA)
    return img


class CameraApp:
    """Wires camera -> controller -> preview/status, and capture jobs -> finalize -> inspection."""

    def __init__(self, source, cfg, intr=None, save_dir="captures", inspect=None):
        self.cfg = dict(cfg)
        self.intr = intr
        self.save_dir = os.path.abspath(save_dir)
        self.inspect = inspect  # None (capture only) or kwargs for run_inspection
        self.cam = PushSource() if str(source) == "phone" else CameraSource(source, cfg["width"], cfg["height"], cfg["fps"])
        self.ctl = CaptureController(cfg, intr)
        self.cond = threading.Condition()
        self.jpeg, self.jseq = None, 0
        self.processed_seq = 0  # camera seq of the newest processed frame (the phone waits for its own)
        self.status = dict(state="starting", message="Starting camera...")
        self.last_capture = None
        self.proc_ms = 0.0
        self._jobs = collections.deque()
        self._job_ev = threading.Event()
        self._insp_jobs = collections.deque()
        self._insp_ev = threading.Event()
        self._stop = threading.Event()

    def start(self):
        os.makedirs(self.save_dir, exist_ok=True)
        self.cam.start()
        self._threads = [threading.Thread(target=t, daemon=True, name=n) for t, n in
                         ((self._process_loop, "process"), (self._worker, "capture"), (self._inspector, "inspection"))]
        for t in self._threads:
            t.start()

    def stop(self, timeout=None):
        """Stop and wait for the camera and worker threads. Waiting matters: a thread still inside OpenCV while
        Python shuts down aborts the process ("terminate called without an active exception", exit code 134).
        timeout: seconds to wait per thread (default config camera.stop_timeout_s); a running inspection
        finishes first."""
        self._stop.set()
        self.cam.stop()
        self._job_ev.set()
        self._insp_ev.set()
        timeout = float(self.cfg.get("stop_timeout_s", 30.0)) if timeout is None else timeout
        for t in [self.cam] + getattr(self, "_threads", []):
            if t.is_alive() and t is not threading.current_thread():
                t.join(timeout)

    def _publish(self, img, st, seq=None):
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(self.cfg["preview_jpeg_quality"])])
        with self.cond:
            if ok:
                self.jpeg, self.jseq = buf.tobytes(), self.jseq + 1
            self.status = st
            if seq is not None:
                self.processed_seq = seq
            self.cond.notify_all()

    def _process_loop(self):
        seq = 0
        while not self._stop.is_set():
            item = self.cam.wait_frame(seq, timeout=1.0)
            if item is None:
                if not self.cam.connected:
                    self.ctl.reset()
                    phone = self.cam.kind == "phone"
                    self._publish(_placeholder("Waiting for the phone camera..." if phone else
                                               "Camera not connected. Retrying..."),
                                  self._decorate(dict(state="disconnected", message="Waiting for the phone camera."
                                                      if phone else "Camera not connected.",
                                                      hint=self.cam.error or "", gates={}, groups={}, metrics={})))
                continue
            seq, t, frame = item
            t0 = time.monotonic()
            try:
                st, job = self.ctl.process(frame, t)
            except Exception as e:  # noqa: BLE001  (a bad frame must never stop the live view)
                log.exception("frame processing failed")
                self.ctl.reset()
                st, job = dict(state="search", message=MSG["search"], hint="", error=f"processing error: {e}",
                               gates={}, groups={}, metrics={}), None
            if job is not None:
                job["source"] = self.cam.desc
                self._jobs.append(job)
                self._job_ev.set()
            self.proc_ms = 0.9 * self.proc_ms + 0.1 * (time.monotonic() - t0) * 1000
            try:
                img = render_preview(frame, st, self.cfg["preview_px"])
            except Exception:  # noqa: BLE001
                img = frame
            self._publish(img, self._decorate(st), seq)

    def _decorate(self, st):
        st = dict(st)
        st.pop("t", None)
        st["camera"] = dict(connected=self.cam.connected, source=self.cam.desc, size=self.cam.size,
                            fps=round(self.cam.fps, 1), processing_ms=round(self.proc_ms, 1),
                            lens="calibrated" if self.intr else "uncalibrated")
        st["capture"] = self.last_capture
        return st

    def _worker(self):
        while not self._stop.is_set():
            self._job_ev.wait(1.0)
            self._job_ev.clear()
            while self._jobs:
                job = self._jobs.popleft()
                try:
                    res = finalize_capture(job, self.cfg, self.intr, self.save_dir, job.get("source", ""))
                except Exception as e:  # noqa: BLE001
                    log.warning("capture failed: %s", e)
                    self.ctl.capture_failed(f"Capture failed ({e}). Returning to live alignment.")
                    continue
                self.ctl.capture_done(job["sig"])
                m = res["meta"]
                cap = dict(id=res["id"], timestamp=m["capture"]["timestamp"], manual=m["capture"]["manual"],
                           files={k: os.path.relpath(res[k], self.save_dir) for k in
                                  ("original", "rectified", "calibration", "detection")},
                           mm_per_px=m["mm_per_px"], px_per_mm=m["pixel_to_mm"]["px_per_mm_x"],
                           rectified_wh=m["rectified"]["size_wh"], orientation=m["reference_frame"]["orientation"],
                           tilt_deg=m["quality"]["tilt_deg"], tilt_estimate=m["camera"]["model"],
                           alignment_score=m["quality"]["alignment_score"],
                           sharpness_score=m["quality"]["sharpness_score"], finalize_ms=m["timing"]["finalize_ms"],
                           latency_ms=round((time.monotonic() - job["t"]) * 1000), inspection=None)
                log.info("captured %s (%.4f mm/px) in %d ms", res["id"], cap["mm_per_px"], cap["latency_ms"])
                if self.inspect is not None:
                    cap["inspection"] = dict(state="queued" if self._insp_jobs else "running")
                    self._insp_jobs.append((cap, res))
                    self._insp_ev.set()
                self.last_capture = cap

    def _inspector(self):
        """Inspections run here, one at a time, so a slow inspection (tens of seconds) never delays the next
        capture: captures are saved at once and their inspections queue."""
        while not self._stop.is_set():
            self._insp_ev.wait(1.0)
            self._insp_ev.clear()
            while self._insp_jobs:
                cap, res = self._insp_jobs.popleft()
                if self.last_capture is not None and self.last_capture["id"] == cap["id"]:
                    self.last_capture = dict(self.last_capture, inspection=dict(state="running"))
                try:
                    r = run_inspection(res["rectified"], os.path.join(res["dir"], "inspection"), **self.inspect)
                except Exception as e:  # noqa: BLE001
                    log.exception("inspection failed")
                    r = dict(ok=False, error=str(e))
                for k in ("image", "report", "log"):
                    if r.get(k):
                        r[k] = os.path.relpath(r[k], self.save_dir)
                r["state"] = "done" if r.get("ok") else "failed"
                log.info("inspection of %s: %s", cap["id"], r.get("drawing") or r.get("error") or r["state"])
                if self.last_capture is not None and self.last_capture["id"] == cap["id"]:
                    self.last_capture = dict(self.last_capture, inspection=r)

    def retake(self):
        self.last_capture = None
        self.ctl.retake()

    def manual_capture(self):
        self.ctl.request_manual()
