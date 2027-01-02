"""Parallax correction for features below the measured face, from a capture's camera geometry.

The drawing is aligned on the face the camera sees. A hole on a recess floor lies D mm lower, so in a photo taken
from a finite distance it appears shifted toward the camera axis (parallax): 1.8-3.5 mm for H17 of circular_top on
the tablet captures. Without the geometry that shift cannot be told from a misplacement, and the feature's position
is "not checkable". With a capture (the rectified image's calibration sidecar) and two measured heights it can be
computed:

    face height   h  of the measured face above the A4 sheet      (parts-library sidecar "height_mm", or the
                                                                   capture's part height)
    floor depth   D  of the feature below that face               (sidecar "feature_depth_mm": {"H17": D}, or a
                                                                   number for every feature inside a recess)

Camera pose: the sheet homography (undistorted image <- sheet mm) and the camera matrix K give R, t (planar pose).
For a drawing feature, its place on the face (the alignment's position, rectified px) is back-projected onto the
plane z = h, moved down to z = h - D and projected again: that is where the feature must appear if it is where the
drawing puts it. The measured centre is compared with that point, in mm on the floor plane.

Uncertainty (expanded, independent of the deviation): the feature's own positional uncertainty (leave-one-out
reference) combined with the uncertainty of the correction itself -- a fraction of the shift for the camera model
(the focal length and principal point are ASSUMED when the lens is not calibrated) and the depth's measurement
uncertainty scaled by shift / D. A pose that does not reproject the sheet's corners is not used.
"""
import math

import numpy as np

from ..config import C


def _k():
    return C["drawing_check"]["parallax_correction"]


def feature_depth_mm(meta, fid, on_recess):
    """Depth of feature fid below the measured face (mm) from the part metadata, or None."""
    d = (meta or {}).get("feature_depth_mm")
    if d is None:
        return None
    if isinstance(d, (int, float)) and not isinstance(d, bool):
        return float(d) if fid in on_recess else None
    if isinstance(d, dict) and fid in d:
        return float(d[fid])
    return None


def face_height_mm(meta, calib):
    """(height of the measured face above the sheet in mm, source) or (None, None)."""
    if meta and meta.get("height_mm") is not None:
        return float(meta["height_mm"]), "parts library (height_mm)"
    h = ((calib or {}).get("part_plane") or {}).get("height_mm")
    if h:
        return float(h), "capture (part height)"
    return None, None


class CameraGeometry:
    """Camera pose over the sheet from a capture's calibration sidecar; maps rectified px <-> sheet-frame mm 3-D."""

    def __init__(self, calib):
        cam, hom = calib["camera"], calib["homography"]
        self.K = np.asarray(cam["camera_matrix"], float)
        self.lens_calibrated = str(cam.get("model") or "").startswith("calibrated")
        self.H_rect = np.asarray(hom["rectified_from_image"], float)
        H_img_mm = np.linalg.inv(np.asarray(hom["mm_from_image"], float))
        B = np.linalg.inv(self.K) @ H_img_mm
        lam = 2.0 / (np.linalg.norm(B[:, 0]) + np.linalg.norm(B[:, 1]))
        r1, r2, t = lam * B[:, 0], lam * B[:, 1], lam * B[:, 2]
        if t[2] < 0:
            r1, r2, t = -r1, -r2, -t
        U, _, Vt = np.linalg.svd(np.c_[r1, r2, np.cross(r1, r2)])
        self.R = U @ Vt
        self.t = t
        self.C = -self.R.T @ self.t                  # camera centre in sheet coordinates (mm)
        self.up = 1.0 if self.C[2] > 0 else -1.0     # the sheet normal toward the camera
        self.distance_mm = abs(float(self.C[2]))
        # check: the pose reproduces the sheet's corners (undistorted px) -- planar pose, so it should
        corners = calib.get("corners") or {}
        mm, px = corners.get("mm"), corners.get("undistorted_px")
        self.reprojection_px = None
        if mm and px:
            P = np.c_[np.asarray(mm, float), np.zeros(len(mm))]
            q = np.array([self._img(p) for p in P])
            self.reprojection_px = float(np.max(np.linalg.norm(q - np.asarray(px, float), axis=1)))

    def _img(self, X):
        v = self.K @ (self.R @ np.asarray(X, float) + self.t)
        return v[:2] / v[2]

    def project(self, X):
        """Sheet-frame point (mm, z toward the camera) -> rectified px."""
        v = self.K @ (self.R @ np.asarray(X, float) + self.t)
        w = self.H_rect @ v
        return w[:2] / w[2]

    def backproject(self, p_rect, height_mm):
        """Rectified px -> the sheet-frame point on the plane `height_mm` above the sheet (toward the camera)."""
        img = np.linalg.inv(self.H_rect) @ np.array([p_rect[0], p_rect[1], 1.0])
        d = self.R.T @ (np.linalg.inv(self.K) @ img)
        z = self.up * height_mm
        s = (z - self.C[2]) / d[2]
        return self.C + s * d

    def depth_along_axis(self, X):
        return float((self.R @ np.asarray(X, float) + self.t)[2])


def geometry(calib):
    """CameraGeometry of a capture, or (None, reason) when it cannot be used."""
    if not calib or not calib.get("camera") or not calib.get("homography"):
        return None, "no capture calibration (only a tablet capture carries the camera geometry)"
    try:
        g = CameraGeometry(calib)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None, "the capture calibration has no usable camera geometry"
    if g.reprojection_px is not None and g.reprojection_px > float(_k()["max_reprojection_px"]):
        return None, f"the camera pose does not reproduce the sheet corners ({g.reprojection_px:.1f} px)"
    return g, None


def correct(g, p_face_px, p_meas_px, h_face, depth, u_ref_mm):
    """Parallax-corrected position of one feature. p_face_px: where the alignment puts it on the face (rectified
    px); p_meas_px: its measured centre; u_ref_mm: the feature's positional uncertainty, already expanded (at
    coverage). Returns a dict (expected px, deviation mm, shift mm, uncertainty mm)."""
    k = _k()
    h_floor = h_face - depth
    P_face = g.backproject(p_face_px, h_face)
    P_floor = P_face - np.array([0.0, 0.0, g.up * depth])
    p_exp = g.project(P_floor)
    P_meas = g.backproject(p_meas_px, h_floor)
    P_seen = g.backproject(p_face_px, h_floor)       # where the uncorrected comparison would put it, on the floor
    dev = P_meas[:2] - P_floor[:2]
    shift = P_seen[:2] - P_floor[:2]
    shift_mm = float(np.hypot(*shift))
    rel = float(k["rel_uncertainty_calibrated_lens"] if g.lens_calibrated else k["rel_uncertainty_assumed_lens"])
    u_model = shift_mm * rel
    u_depth = shift_mm * float(k["depth_uncertainty_mm"]) / depth if depth > 0 else 0.0
    u = math.sqrt(u_ref_mm ** 2 + u_model ** 2 + u_depth ** 2)
    return dict(expected_px=[float(p_exp[0]), float(p_exp[1])], dev_mm=float(np.hypot(*dev)),
                dev_xy_mm=[float(dev[0]), float(dev[1])], shift_mm=shift_mm, u_mm=u, u_model_mm=u_model,
                u_depth_mm=u_depth, u_ref_mm=u_ref_mm, floor_height_mm=h_floor, depth_mm=depth,
                camera_distance_mm=g.distance_mm, lens_calibrated=g.lens_calibrated,
                pose_reprojection_px=g.reprojection_px)
