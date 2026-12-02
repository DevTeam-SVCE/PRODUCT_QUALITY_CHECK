"""Live reference-frame capture sessions over HTTP (/api/v1/capture/...)."""
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

import synth  # noqa: E402

from backend.partvision_backend import capture_sessions  # noqa: E402
from backend.partvision_backend.capture_sessions import CaptureSessionManager  # noqa: E402
from backend.partvision_backend.main import app  # noqa: E402


FRAME_JPEG = cv2.imencode(".jpg", synth.Camera().render(synth.make_world()), [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
EMPTY_JPEG = cv2.imencode(".jpg", np.full((1080, 1920, 3), 40, np.uint8))[1].tobytes()


class CaptureSessionApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pqc_capture_")
        self.manager = CaptureSessionManager(Path(self.tmp) / "sessions", lens_dir=Path(self.tmp) / "lens")
        patcher = mock.patch.object(capture_sessions, "_manager", self.manager)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.client = TestClient(app)

    def _open(self):
        r = self.client.post("/api/v1/capture/sessions")
        self.assertEqual(r.status_code, 201)
        return r.json()["session_id"]

    def _feed(self, sid, data, n):
        out = []
        for _ in range(n):
            r = self.client.post(f"/api/v1/capture/sessions/{sid}/frames", content=data,
                                 headers={"Content-Type": "image/jpeg"})
            self.assertEqual(r.status_code, 200, r.text)
            out.append(r.json())
            time.sleep(0.06)
        return out

    def test_steady_frame_captures_once_then_holds_duplicate_lock(self):
        sid = self._open()
        sts = self._feed(sid, FRAME_JPEG, 20)
        caps = [s["captured"] for s in sts if s["captured"]]
        self.assertEqual(len(caps), 1, [s["state"] for s in sts])
        self.assertNotEqual(sts[0]["state"], "captured")          # never on the first frame
        self.assertEqual(sts[-1]["state"], "captured")
        cap = caps[0]
        self.assertGreater(cap["mm_per_px"], 0)
        self.assertFalse(cap["manual"])
        img = self.client.get(cap["rectified_url"])
        self.assertEqual(img.status_code, 200)
        self.assertEqual(img.headers["content-type"], "image/png")
        calib = self.client.get(cap["calibration_url"]).json()
        self.assertAlmostEqual(calib["mm_per_px"], cap["mm_per_px"])

        self.assertEqual(self.client.post(f"/api/v1/capture/sessions/{sid}/retake").json(), {"ok": True})
        again = [s["captured"] for s in self._feed(sid, FRAME_JPEG, 12) if s["captured"]]
        self.assertEqual(len(again), 1)

    def test_capture_evidence_verifies_the_exact_rectified_image_after_close(self):
        import hashlib

        sid = self._open()
        cap = [s["captured"] for s in self._feed(sid, FRAME_JPEG, 20) if s["captured"]][0]
        rectified = self.client.get(cap["rectified_url"]).content
        digest = hashlib.sha256(rectified).hexdigest()
        self.client.post(f"/api/v1/capture/sessions/{sid}/close")       # the browser closes it after accepting
        ev, reason = self.manager.verify_capture(sid, cap["capture_id"], digest)
        self.assertEqual(reason, "")
        self.assertAlmostEqual(ev.mm_per_px, cap["mm_per_px"])
        self.assertFalse(ev.lens_calibrated)                              # no lens calibration in this test
        ev, reason = self.manager.verify_capture(sid, cap["capture_id"], hashlib.sha256(b"other").hexdigest())
        self.assertIsNone(ev)
        self.assertIn("not that capture", reason)
        self.assertIsNone(self.manager.verify_capture(sid, "unknown", digest)[0])

    def test_no_reference_frame_never_captures(self):
        sid = self._open()
        sts = self._feed(sid, EMPTY_JPEG, 8)
        self.assertTrue(all(s["captured"] is None for s in sts))
        self.assertEqual({s["state"] for s in sts}, {"search"})
        # manual capture also needs the frame's corners
        self.client.post(f"/api/v1/capture/sessions/{sid}/capture")
        self.assertIsNone(self._feed(sid, EMPTY_JPEG, 1)[0]["captured"])

    def test_errors_and_close(self):
        sid = self._open()
        bad = self.client.post(f"/api/v1/capture/sessions/{sid}/frames", content=b"not an image")
        self.assertEqual((bad.status_code, bad.json()["error_code"]), (400, "INVALID_FRAME"))
        empty = self.client.post(f"/api/v1/capture/sessions/{sid}/frames", content=b"")
        self.assertEqual(empty.json()["error_code"], "EMPTY_FRAME")
        missing = self.client.get(f"/api/v1/capture/sessions/{sid}/captures/nope/rectified")
        self.assertEqual(missing.json()["error_code"], "CAPTURE_NOT_FOUND")
        self.assertEqual(self.client.post(f"/api/v1/capture/sessions/{sid}/close").status_code, 200)
        self.assertFalse((Path(self.tmp) / "sessions" / sid).exists())
        gone = self.client.post(f"/api/v1/capture/sessions/{sid}/frames", content=FRAME_JPEG)
        self.assertEqual((gone.status_code, gone.json()["error_code"]), (404, "CAPTURE_SESSION_NOT_FOUND"))

    def test_idle_sessions_expire(self):
        sid = self._open()
        self.manager.expire(now=time.monotonic() + capture_sessions.SESSION_IDLE_TIMEOUT_S + 1)
        self.assertEqual(self.client.post(f"/api/v1/capture/sessions/{sid}/retake").status_code, 404)
        self.assertFalse((Path(self.tmp) / "sessions" / sid).exists())

    def _capture(self, **session_options):
        r = self.client.post("/api/v1/capture/sessions", json=session_options or None)
        self.assertEqual(r.status_code, 201, r.text)
        sid = r.json()["session_id"]
        caps = [s["captured"] for s in self._feed(sid, FRAME_JPEG, 20) if s["captured"]]
        self.assertEqual(len(caps), 1)
        return r.json(), caps[0]

    def test_part_height_scales_the_measured_face(self):
        flat_session, flat = self._capture()
        self.assertEqual(flat_session["part_height_mm"], 0.0)
        self.assertEqual(flat["scale_plane"], "reference frame plane")
        raised_session, raised = self._capture(part_height_mm=20.0)
        self.assertEqual(raised_session["part_height_mm"], 20.0)
        self.assertEqual(raised["part_height_mm"], 20.0)
        # a face 20 mm above the sheet is nearer the camera: fewer mm per px than the sheet plane, by (Z - h) / Z
        self.assertLess(raised["mm_per_px"], raised["mm_per_px_reference_plane"])
        self.assertAlmostEqual(raised["mm_per_px_reference_plane"], flat["mm_per_px"], places=3)
        bad = self.client.post("/api/v1/capture/sessions", json={"part_height_mm": -1})
        self.assertEqual(bad.status_code, 422)

    def test_lens_calibration_from_chessboard_photos_is_used_by_new_sessions(self):
        self.assertEqual(self.client.get("/api/v1/capture/lens-calibration").json(), {"calibrated": False,
                                                                                      "source": None})
        cam = synth.Camera()
        photos = [("photos", (f"c{i}.jpg", _chessboard_photo(cam, pose), "image/jpeg"))
                  for i, pose in enumerate(_CHESS_POSES)]
        r = self.client.post("/api/v1/capture/lens-calibration", files=photos,
                             data={"board": "9x6", "square_mm": "20"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["calibrated"])
        self.assertEqual(body["source"], "api")
        self.assertEqual(body["image_size"], [1920, 1080])
        self.assertLess(body["rms_px"], 1.0)
        intr = self.manager.load_lens()
        self.assertAlmostEqual(intr["K"][0, 0] / cam.K[0, 0], 1.0, delta=0.02)   # focal length within 2 %
        session, cap = self._capture()
        self.assertTrue(session["lens_calibrated"])
        self.assertTrue(cap["lens"].startswith("calibrated"), cap["lens"])
        self.assertFalse(self.client.post("/api/v1/capture/lens-calibration/reset").json()["calibrated"])

    def test_lens_calibration_rejects_too_few_boards(self):
        blank = [("photos", (f"b{i}.jpg", EMPTY_JPEG, "image/jpeg")) for i in range(8)]
        r = self.client.post("/api/v1/capture/lens-calibration", files=blank, data={"board": "9x6"})
        self.assertEqual((r.status_code, r.json()["error_code"]), (422, "TOO_FEW_CHESSBOARD_PHOTOS"))
        r = self.client.post("/api/v1/capture/lens-calibration", files=blank[:3], data={"board": "9x6"})
        self.assertEqual(r.json()["error_code"], "INVALID_PHOTO_COUNT")


def _centred(pose, board_mm=(200.0, 140.0), size=(1920, 1080)):
    """Shift the camera over the board until the board centre is at the image centre (tilted views stay inside)."""
    cam = synth.Camera(size)
    pose = dict(pose, cx=board_mm[0] / 2, cy=board_mm[1] / 2)
    for _ in range(20):
        Hm = cam.H_img_from_mm(**pose)
        c = Hm @ np.array([board_mm[0] / 2, board_mm[1] / 2, 1.0])
        err = c[:2] / c[2] - np.array([(size[0] - 1) / 2, (size[1] - 1) / 2])
        # moving the camera by d mm moves the board's image by about -(f / Z) d px
        step = err * pose["Z"] / cam.K[0, 0]
        pose["cx"] += float(step[0])
        pose["cy"] += float(step[1])
    return pose


_CHESS_POSES = [_centred(dict(Z=z, tilt_x=tx, tilt_y=ty, yaw=yw)) for z, tx, ty, yw in [
    (420, 0, 0, 0), (400, 18, 0, 5), (400, -18, 0, -5), (400, 0, 20, 10), (400, 0, -20, -10),
    (450, 12, 12, 30), (450, -12, -12, -30), (380, 15, -10, 15), (500, -10, 15, -20), (360, 8, 8, 0)]]


def _chessboard_photo(cam, pose, squares=(10, 7), square_mm=20.0, ppm=8):
    """A flat chessboard (10x7 squares = 9x6 inner corners) seen by the synthetic pinhole camera."""
    W, H = squares[0] * square_mm, squares[1] * square_mm
    margin = square_mm
    board = np.full((int((H + 2 * margin) * ppm), int((W + 2 * margin) * ppm)), 245, np.uint8)
    for j in range(squares[1]):
        for i in range(squares[0]):
            if (i + j) % 2 == 0:
                x0, y0 = int((margin + i * square_mm) * ppm), int((margin + j * square_mm) * ppm)
                board[y0:y0 + int(square_mm * ppm), x0:x0 + int(square_mm * ppm)] = 15
    mm_from_board = np.array([[1 / ppm, 0, -margin], [0, 1 / ppm, -margin], [0, 0, 1]])
    Hm = cam.H_img_from_mm(**pose) @ mm_from_board
    img = cv2.warpPerspective(board, Hm, cam.size, flags=cv2.INTER_AREA, borderValue=120)
    return cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_GRAY2BGR), [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


if __name__ == "__main__":
    unittest.main()
