"""Camera reader: the newest frame from a webcam, stream, video file, still image or the phone page (PushSource)."""
import contextlib
import logging
import os
import threading
import time

import cv2
import numpy as np

log = logging.getLogger("partvision.camera")

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp")


# --------------------------------------------------------------------------------------------- camera

def parse_source(src):
    """Camera index ('0'), stream URL (IP-camera app on a phone: http://PHONE:8080/video, rtsp://...),
    video file, or a still image (repeated as a stream; for trying the app without a camera)."""
    if isinstance(src, int) or (isinstance(src, str) and src.isdigit()):
        return "device", int(src)
    if isinstance(src, str) and os.path.isfile(src) and src.lower().endswith(IMAGE_EXTS):
        return "image", src
    if isinstance(src, str) and os.path.isfile(src):
        return "video", src
    return "stream", src


class CameraSource(threading.Thread):
    """Reads frames continuously and keeps only the newest. Reconnects after a disconnect."""

    def __init__(self, source, width=1920, height=1080, fps=30):
        super().__init__(daemon=True, name="camera")
        self.kind, self.target = parse_source(source)
        self.desc = str(source)
        self.req = (int(width), int(height), float(fps))
        from .config import C
        self.max_read_failures = int(C["camera"]["max_read_failures"])  # a live camera that keeps failing is gone
        self.cond = threading.Condition()
        self.frame, self.t, self.seq = None, 0.0, 0
        self.connected, self.error = False, None
        self.size = None
        self.fps = 0.0
        self._halt = threading.Event()  # not _stop: that name is threading.Thread's own (join() calls it)

    def stop(self):
        self._halt.set()

    def _open(self):
        if self.kind == "image":
            img = cv2.imread(self.target)
            if img is None:
                raise IOError(f"cannot read image {self.target}")
            return img
        cap = cv2.VideoCapture(self.target)
        if not cap.isOpened():
            raise IOError(f"cannot open camera source {self.desc}")
        if self.kind == "device":
            w, h, fps = self.req
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
            cap.set(cv2.CAP_PROP_FPS, fps)
        with contextlib.suppress(Exception):
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def _publish(self, frame):
        now = time.monotonic()
        with self.cond:
            if self.t:
                self.fps = 0.9 * self.fps + 0.1 / max(now - self.t, 1e-3) if self.fps else 1 / max(now - self.t, 1e-3)
            self.frame, self.t, self.seq = frame, now, self.seq + 1
            self.size = (frame.shape[1], frame.shape[0])
            self.connected, self.error = True, None
            self.cond.notify_all()

    def _disconnected(self, err):
        with self.cond:
            if self.connected or self.error != err:
                log.warning("camera: %s", err)
            self.connected, self.error = False, err
            self.cond.notify_all()

    def run(self):
        while not self._halt.is_set():
            try:
                cap = self._open()
            except Exception as e:  # noqa: BLE001
                self._disconnected(str(e))
                self._halt.wait(1.0)
                continue
            if self.kind == "image":
                period = 1.0 / max(self.req[2], 1)
                while not self._halt.is_set():
                    self._publish(cap.copy())
                    self._halt.wait(period)
                return
            fails = 0
            period = 1.0 / (cap.get(cv2.CAP_PROP_FPS) or 30.0) if self.kind == "video" else 0.0
            while not self._halt.is_set():
                t0 = time.monotonic()
                ok, frame = cap.read()
                if not ok or frame is None:
                    if self.kind == "video":
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    fails += 1
                    if fails >= self.max_read_failures:
                        break
                    self._halt.wait(0.02)
                    continue
                fails = 0
                self._publish(frame)
                if period:
                    self._halt.wait(max(0.0, period - (time.monotonic() - t0)))
            cap.release()
            if not self._halt.is_set():
                self._disconnected("camera stopped sending frames; reconnecting")
                self._halt.wait(1.0)

    def wait_frame(self, after_seq, timeout=1.0):
        """Newest frame with seq > after_seq, or None on timeout / while disconnected."""
        with self.cond:
            if self.seq <= after_seq:
                self.cond.wait(timeout)
            if self.seq <= after_seq or not self.connected:
                return None
            return self.seq, self.t, self.frame


class PushSource(CameraSource):
    """The phone's own camera, read by its web browser (no app): the phone page (/phone) posts JPEG frames, which
    push() publishes like a camera frame. Disconnected when no frame arrived for `timeout` seconds."""

    def __init__(self, timeout=2.0):
        super().__init__("phone")
        self.kind, self.desc, self.timeout = "phone", "phone browser camera", timeout
        self.error = "Waiting for the phone: open the /phone page in the phone's browser."

    def push(self, data):
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("not a JPEG/PNG image")
        self._publish(frame)

    def run(self):
        while not self._halt.wait(0.5):
            if self.connected and time.monotonic() - self.t > self.timeout:
                self._disconnected("The phone stopped sending frames: keep the /phone page open and the screen on.")
