"""Automatic capture decision: per-frame gates on the A4 reference frame (visible, aligned, steady, sharp, lit)
and the state machine that triggers a capture. No I/O."""
import collections
import logging
import threading
import time

import cv2
import numpy as np

from . import refframe as rf

log = logging.getLogger("partvision.camera")

MSG = dict(
    search="Position the reference frame inside the camera view.",
    partial="Ensure the complete reference frame is visible.",
    closer="Move the camera closer to the reference frame.",
    occluded="Keep the edges of the reference frame uncovered.",
    angle="Adjust camera angle.",
    aspect="This rectangle is not A4. Use the 210 x 297 mm reference frame.",
    light="Improve the lighting.",
    steady="Hold steady.",
    blur="Image not sharp. Hold steady or refocus.",
    ready="Alignment verified. Capturing automatically.",
    capturing="Capturing...",
    captured="Captured. Place the next part, or press Retake.",
    detecting="Reference frame found. Hold steady.",
)



# ---------------------------------------------------------------------------------------- capture logic

def _gate(ok, msg=None, detail=""):
    return dict(ok=bool(ok), msg=None if ok else msg, detail=detail)


class CaptureController:
    """Per-frame decision: detect/track the frame, evaluate every capture condition, decide to capture.

    Thread use: process() runs on one thread; retake() / request_manual() / capture_done() /
    capture_failed() may be called from others."""

    GROUPS = dict(frame=("detected", "corners", "visible", "size", "aspect"),
                  alignment=("alignment", "perspective"),
                  stability=("lighting", "stability", "sharpness", "calibration"))

    def __init__(self, cfg, intrinsics=None):
        self.cfg = dict(cfg)
        self.ref = tuple(float(v) for v in cfg["reference_mm"])
        self.target_aspect = min(self.ref) / max(self.ref)
        self.intr = intrinsics
        self._lock = threading.Lock()
        self._requests = set()
        self.busy = False            # a capture is being finalised
        self.last_sig = None         # (quad, thumb) of the last capture: the duplicate-capture lock
        self.last_error = None       # (message, until_t)
        self._full = None            # cached float32 full-res gray of the current frame
        self.reset()

    # -- requests from other threads
    def retake(self):
        with self._lock:
            self._requests.add("retake")

    def request_manual(self):
        with self._lock:
            self._requests.add("manual")

    def capture_done(self, sig):
        with self._lock:
            self.busy, self.last_sig = False, sig

    def capture_failed(self, msg, t=None):
        with self._lock:
            self.busy = False
            self.last_error = (msg, (t or time.monotonic()) + 3.0)
        self.reset()

    def reset(self):
        self.track = None
        self.hits = 0
        self.misses = 0
        self.hist = collections.deque()
        self.prev_thumb = None
        self.last_quad = None

    # -- helpers
    def _model(self, W, H):
        return rf.camera_model(self.intr, W, H, self.cfg["assumed_diagonal_fov_deg"])

    def _detect(self, small, sf):
        cfg = self.cfg
        partial = False
        if self.track is not None:
            r = rf.refine_quad(sf, self.track, cfg["track_search_px"], min_inliers=cfg["min_edge_inliers"])
            if r is not None and self._plausible(r["quad"], small.shape):
                return r, False
        cands, partial = rf.find_candidates(small, cfg, self.ref)
        if self.track is not None and cands:  # prefer the candidate we were tracking
            cands.sort(key=lambda c: (np.abs(c["quad"] - self.track).max() > cfg["track_jump_px"], -c["score"]))
        for c in cands[:cfg["detect_try_candidates"]]:
            r = rf.refine_quad(sf, c["quad"], cfg["detect_search_px"][0], min_inliers=cfg["min_edge_inliers"])
            r = r and rf.refine_quad(sf, r["quad"], cfg["detect_search_px"][1], min_inliers=cfg["min_edge_inliers"])
            if r is not None and self._plausible(r["quad"], small.shape):
                r["touches"] = c["touches"]
                return r, partial
        return None, partial

    def _plausible(self, q, shape):
        g = rf.quad_geometry(q)
        H, W = shape[:2]
        return g["convex"] and g["area"] >= self.cfg["detect_min_area_frac"] * W * H and \
            abs(g["aspect"] / self.target_aspect - 1) <= self.cfg["detect_aspect_tol"] and \
            np.abs(g["angles"] - 90).max() <= self.cfg["detect_angle_tol_deg"]

    # -- main entry
    def process(self, frame, t):
        """Analyse one frame. Returns (status, job): job is a capture job when this frame is captured."""
        cfg = self.cfg
        H, W = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
        s = min(1.0, cfg["processing_px"] / max(W, H))
        small = cv2.resize(gray, (round(W * s), round(H * s)), interpolation=cv2.INTER_AREA) if s < 1 else gray
        sf = cv2.GaussianBlur(small, (3, 3), 0).astype(np.float32)
        self._full = None
        with self._lock:
            req, self._requests = self._requests, set()
            busy = self.busy
            err = self.last_error if self.last_error and self.last_error[1] > t else None
        if "retake" in req:
            self.last_sig = None
            self.reset()

        r, partial = self._detect(small, sf)
        st = dict(state="search", message=MSG["search"], hint="", gates={}, metrics={}, quad=None, scale=s,
                  frame_wh=[W, H], t=t)
        gates = st["gates"]
        if r is None:
            self.misses += 1
            was_near_border = self.last_quad is not None and self._margin(self.last_quad, small.shape) < \
                cfg["min_margin_frac"] * min(small.shape[:2])
            if self.misses >= 2:
                self.track, self.hits, self.prev_thumb = None, 0, None
                self.hist.clear()
            gates["detected"] = _gate(False, MSG["search"])
            if partial or (was_near_border and self.misses < cfg["partial_hint_frames"]):
                st.update(state="partial", message=MSG["partial"])
            return self._finish(st, err, busy, req), None

        q = r["quad"]
        jump = float(np.abs(q - self.track).max()) if self.track is not None else 0.0
        if self.track is None or jump > cfg["track_jump_px"]:
            self.hits = 0
            self.hist.clear()
            self.prev_thumb = None
        self.hits += 1
        self.misses = 0
        self.track = q
        self.last_quad = q
        qfull = rf.to_full(q, s)
        st["quad"] = qfull.tolist()
        g = rf.quad_geometry(q)
        thumb = rf.sheet_thumb(small, q, g["landscape"])
        motion = rf.thumb_change(thumb, self.prev_thumb, level=cfg["motion_pixel_level"])
        self.prev_thumb = thumb
        self.hist.append((t, q, motion))
        span = cfg["stable_ms"] / 1000.0
        while self.hist and t - self.hist[0][0] > 3 * span:
            self.hist.popleft()

        frame_ = self._frame_gates(r, q, qfull, g, small, s, W, H, gates)
        hint = self._alignment_gates(frame_["al"], frame_, gates, st)
        self._stability_gate(t, q, gates, st)
        self._light_sharp_gates(gray, thumb, qfull, frame_, W, H, gates, st)
        return self._decide(frame, q, s, st, thumb, gates, req, busy, err, hint)

    def _frame_gates(self, r, q, qfull, g, small, s, W, H, gates):
        """Gates on the frame itself: detected (confirmed), corners (none covered), visible (inside the view), size
        (big and fine enough), aspect (A4). Returns the frame's measures for the later gates."""
        cfg = self.cfg
        confirmed = self.hits >= cfg["confirm_frames"]
        gates["detected"] = _gate(confirmed, MSG["detecting"], "portrait" if not g["landscape"] else "landscape")
        occl = [i for i, o in enumerate(r["occluded"]) if o]
        gates["corners"] = _gate(not occl, MSG["occluded"],
                                 f"edge fit {max(r['rms']) / s:.2f} px" if not occl else f"{len(occl)} edge(s) covered")
        margin = self._margin(q, small.shape)
        visible = margin >= cfg["min_margin_frac"] * min(small.shape[:2]) and not r.get("touches")
        gates["visible"] = _gate(visible, MSG["partial"], f"margin {margin / s:.0f} px")
        K, dist, kind = self._model(W, H)
        qf = rf.undistort_points(qfull, K, dist)
        ppm = rf.native_px_per_mm(qf, self.ref)
        area_frac = g["area"] / (small.shape[0] * small.shape[1])
        gates["size"] = _gate(area_frac >= cfg["min_area_frac"] and ppm.min() >= cfg["min_px_per_mm"], MSG["closer"],
                              f"{area_frac:.0%} of view, {ppm.min():.2f} px/mm")
        al = rf.alignment(qf, K, self.ref, cfg)
        # A wrong aspect with square corners and no keystone is not tilt (PnP with the A4 model would explain it
        # as tilt): a different rectangle. With a visibly tilted view the aspect is judged once aligned.
        frontal = al["ratios"]["corner_angles"] <= 1 and al["ratios"]["keystone"] <= 1
        gates["aspect"] = _gate(al["aspect_ok"] or not frontal, MSG["aspect"],
                                f"aspect {al['aspect']:.4f} (A4 {self.target_aspect:.4f})")
        return dict(qf=qf, ppm=ppm, al=al, g=g, area_frac=area_frac, kind=kind)

    def _alignment_gates(self, al, fr, gates, st):
        """Camera alignment and perspective gates; the metrics shown in the UI. Returns the hint for a tilt."""
        g, area_frac, ppm, kind = fr["g"], fr["area_frac"], fr["ppm"], fr["kind"]
        hint = ""
        if not al["aligned"] and al["far_side"]:
            hint = f"The {al['far_side']} of the frame is farther from the camera ({al['tilt_deg']:.1f}° off)."
        gates["alignment"] = _gate(al["aligned"], MSG["angle"],
                                   f"tilt {al['tilt_deg']:.1f}°, corners ±{al['corner_angle_dev_deg']:.1f}°")
        gates["perspective"] = _gate(al["perspective_ok"], MSG["angle"], f"keystone {al['keystone']:.1%}")
        st["metrics"].update(tilt_deg=al["tilt_deg"], tilt_model=kind, corner_angle_dev_deg=al["corner_angle_dev_deg"],
                             keystone=al["keystone"], aspect=al["aspect"], alignment_score=al["score"],
                             area_frac=area_frac, px_per_mm=float(ppm.max()), mm_per_px=1.0 / float(ppm.max()),
                             distance_mm=al["distance_mm"], orientation="landscape" if g["landscape"] else "portrait")
        return hint

    def _stability_gate(self, t, q, gates, st):
        """Steady for stable_ms: corners and frame content hardly move (cheap: corners + thumbnails)."""
        cfg = self.cfg
        span = cfg["stable_ms"] / 1000.0
        # frames needed: stable_frames at camera rates; a slow source (phone browser) needs at least 3, and the
        # window then reaches back as far as those frames go (so it always spans >= stable_ms)
        dts = np.diff([h[0] for h in self.hist])
        need = min(cfg["stable_frames"], max(3, int(span / float(np.median(dts))) + 1)) if len(dts) else \
            cfg["stable_frames"]
        win = [h for h in self.hist if t - h[0] <= span + 1e-6]
        if len(win) < need:
            win = list(self.hist)[-need:]
        covered = bool(self.hist) and t - self.hist[0][0] >= span - 1e-3
        disp = max((float(np.abs(h[1] - q).max()) for h in win), default=0.0)
        mot = [h[2] for h in win if h[2] is not None]
        mmean = max((m[0] for m in mot), default=0.0)
        mfrac = max((m[1] for m in mot), default=0.0)
        steady = covered and len(win) >= need and disp <= cfg["max_corner_disp_px"] and \
            mmean <= cfg["max_content_motion"] and mfrac <= cfg["max_motion_frac"]
        held = (t - self.hist[0][0]) if self.hist else 0.0
        gates["stability"] = _gate(steady, MSG["steady"],
                                   f"corners {disp:.2f} px, held {min(held, span) * 1000:.0f}/{span * 1000:.0f} ms")
        st["metrics"].update(corner_disp_px=disp, content_motion=mmean, motion_frac=mfrac, stable_frames=len(win))


    def _light_sharp_gates(self, gray, thumb, qfull, fr, W, H, gates, st):
        """Lighting, sharpness and calibration gates: full resolution, only when everything cheaper already passes."""
        cfg = self.cfg
        qf, ppm, g = fr["qf"], fr["ppm"], fr["g"]
        cheap_ok = all(gates[k]["ok"] for k in ("detected", "corners", "visible", "size", "alignment", "perspective"))
        exp = rf.exposure(thumb)
        if cheap_ok:
            uniform = rf.illumination(thumb)[1]
            ew = rf.edge_width(self._gray_f(gray), qfull)
            lim = rf.edge_width_limit(cfg, W, H)
            contrast = ew["contrast"] if ew else 0.0
            light_ok = exp["median"] >= cfg["min_brightness"] and exp["clipped"] <= cfg["max_clipped_frac"] and \
                contrast >= cfg["min_edge_contrast"] and uniform >= cfg["min_uniformity"]
            why = "too dark" if exp["median"] < cfg["min_brightness"] else "glare / overexposed" \
                if exp["clipped"] > cfg["max_clipped_frac"] else "a shadow is falling on the sheet" \
                if uniform < cfg["min_uniformity"] else "low edge contrast" if not light_ok else ""
            gates["lighting"] = _gate(light_ok, MSG["light"], (f"{why}: " if why else "") +
                                      f"brightness {exp['median']:.0f}, edge contrast {contrast:.0f}")
            sharp_ok = ew is not None and ew["width_px"] <= lim
            gates["sharpness"] = _gate(sharp_ok, MSG["blur"],
                                       f"edge width {ew['width_px']:.1f} / {lim:.1f} px" if ew else "no edge profile")
            st["metrics"].update(edge_width_px=ew["width_px"] if ew else None, edge_width_limit_px=lim,
                                 sharpness_score=max(0.0, 1 - ew["width_px"] / lim) if ew else 0.0,
                                 edge_contrast=contrast, brightness=exp["median"], clipped=exp["clipped"],
                                 uniformity=uniform)
            Hm = cv2.getPerspectiveTransform(qf.astype(np.float32), rf.plane_points(g["landscape"], self.ref)[0]
                                             .astype(np.float32))
            gates["calibration"] = _gate(np.isfinite(Hm).all() and np.linalg.cond(Hm) < 1e9, MSG["search"],
                                         f"{1 / ppm.max():.4f} mm/px")
        else:
            for k in ("lighting", "sharpness", "calibration"):
                gates[k] = dict(ok=False, msg=None, detail="pending", pending=True)


    def _decide(self, frame, q, s, st, thumb, gates, req, busy, err, hint):
        """Capture now, wait, or say what to fix: (status, job or None)."""
        failing = [k for k in ("detected", "corners", "visible", "aspect", "alignment", "perspective", "size",
                               "lighting", "stability", "sharpness", "calibration") if not gates[k]["ok"]]
        manual = "manual" in req
        same = self._same_as_last(q, thumb)
        if not failing and not same and not busy:
            st.update(state="ready", message=MSG["ready"])
            return self._finish(st, err, busy, req), self._job(frame, q, s, st, thumb, manual=False, failing=[])
        if manual and not busy and all(gates[k]["ok"] for k in ("corners", "visible")):
            st.update(state="capturing", message=MSG["capturing"])
            return self._finish(st, err, busy, req), self._job(frame, q, s, st, thumb, manual=True, failing=failing)
        if not failing and busy:
            st.update(state="capturing", message=MSG["capturing"])
        elif not failing and same:
            st.update(state="captured", message=MSG["captured"])
        elif failing:
            k = failing[0]
            st.update(state={"detected": "detecting", "visible": "partial", "alignment": "adjust",
                             "perspective": "adjust", "stability": "steady", "sharpness": "steady"}.get(k, "adjust"),
                      message=gates[k]["msg"] or MSG["steady"], hint=hint if k in ("alignment", "perspective") else
                      gates[k]["detail"] if k in ("lighting", "size", "aspect") else "")
            if same and k in ("stability", "sharpness", "detected"):
                st.update(state="captured", message=MSG["captured"], hint="")
        return self._finish(st, err, busy, req), None

    def _gray_f(self, gray):
        if self._full is None:
            self._full = gray.astype(np.float32)
        return self._full

    @staticmethod
    def _margin(q, shape):
        H, W = shape[:2]
        return float(min(q[:, 0].min(), q[:, 1].min(), W - 1 - q[:, 0].max(), H - 1 - q[:, 1].max()))

    def _same_as_last(self, q, thumb):
        """The duplicate-capture lock: the scene still matches the last capture (frame not moved, inside of
        the frame unchanged). Moving the camera/frame or changing the part releases it."""
        if self.last_sig is None:
            return False
        if not self.cfg["auto_rearm"]:
            return True
        lq, lt = self.last_sig
        if lq.shape != q.shape or float(np.abs(lq - q).max()) > self.cfg["rearm_corner_px"]:
            return False
        ch = rf.thumb_change(thumb, lt, level=self.cfg["rearm_pixel_level"])
        return ch is not None and ch[1] <= self.cfg["rearm_changed_frac"]

    def _job(self, frame, q, s, st, thumb, manual, failing):
        with self._lock:
            self.busy = True
        return dict(frame=frame, quad_small=q.copy(), scale=s, metrics=dict(st["metrics"]), t=st["t"],
                    sig=(q.copy(), thumb.copy()), manual=manual, failing=failing,
                    stability=dict(corner_disp_px=st["metrics"].get("corner_disp_px"),
                                   frames=st["metrics"].get("stable_frames"), window_ms=self.cfg["stable_ms"]))

    def _finish(self, st, err, busy, req):
        if busy and st.get("quad") is not None:
            st.update(state="capturing", message=MSG["capturing"], hint="")
        if err:
            st["error"] = err[0]
        groups = {}
        for name, keys in self.GROUPS.items():
            gs = [st["gates"][k] for k in keys if k in st["gates"]]
            if not gs or not st["gates"].get("detected", {}).get("ok", False) and name != "frame":
                groups[name] = dict(status="idle", detail="")
            elif all(x["ok"] for x in gs):
                groups[name] = dict(status="ok", detail=" · ".join(x["detail"] for x in gs[:2] if x["detail"]))
            else:
                bad = next(x for x in gs if not x["ok"])
                groups[name] = dict(status="pending" if bad.get("pending") else "fail", detail=bad["detail"])
        st["groups"] = groups
        return st
