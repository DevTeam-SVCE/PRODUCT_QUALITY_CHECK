"""Finishing a capture: lens correction, full-resolution corner refinement and re-check, homography, the rectified
image and its calibration sidecar (IMAGE_STEM.calib.json)."""
import datetime as _dt
import json
import logging
import os
import time

import cv2
import numpy as np

from . import refframe as rf

log = logging.getLogger("partvision.camera")

# ------------------------------------------------------------------------------------------- capture

def _jsonable(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(type(o))


jsonable = _jsonable  # public name (the backend serialises capture results with it)


def finalize_capture(job, cfg, intr, save_dir, source_desc=""):
    """Full-resolution processing of the captured frame. Writes, in save_dir/<id>/:
        <id>_original.png            the frame exactly as captured
        <id>_rectified.png           perspective-corrected inside of the frame (input to the pipeline)
        <id>_rectified.calib.json    calibration metadata (read automatically by analyse_part / inspect_all)
        <id>_detection.jpg           the frame with the detected corners
    Raises RuntimeError when the full-resolution re-check fails (the caller returns to live mode)."""
    t0 = time.monotonic()
    ref = tuple(float(v) for v in cfg["reference_mm"])
    frame = job["frame"]
    H, W = frame.shape[:2]
    K, dist, kind = rf.camera_model(intr, W, H, cfg["assumed_diagonal_fov_deg"])
    s = job["scale"]
    q_dist0 = rf.to_full(job["quad_small"], s)
    if dist is not None:
        frame_u = cv2.undistort(frame, K, dist)
        q0 = rf.undistort_points(q_dist0, K, dist)
    else:
        frame_u, q0 = frame, q_dist0
    gray_u = cv2.cvtColor(frame_u, cv2.COLOR_BGR2GRAY)
    gf = cv2.GaussianBlur(gray_u, (3, 3), 0).astype(np.float32)
    reach = cfg["full_search_proc_px"] / s + cfg["full_search_px"]  # tracked corner error, in full-resolution px
    r = rf.refine_quad(gf, q0, reach, n=cfg["full_profiles"][0], min_inliers=cfg["min_edge_inliers"])
    r = r and rf.refine_quad(gf, r["quad"], cfg["full_search_px"], n=cfg["full_profiles"][1],
                             min_inliers=cfg["min_edge_inliers"])
    if r is None:
        raise RuntimeError("full-resolution edge refinement failed")
    q = r["quad"]
    if np.abs(q - q0).max() > reach:
        raise RuntimeError("full-resolution corners disagree with the tracked frame")
    al = rf.alignment(q, K, ref, cfg)
    ew = rf.edge_width(gray_u.astype(np.float32), q)
    lim = rf.edge_width_limit(cfg, W, H)
    if not job["manual"]:
        bad = [n for n, ok in (("alignment", al["aligned"]), ("perspective", al["perspective_ok"]),
                               ("aspect", al["aspect_ok"]), ("sharpness", ew is not None and ew["width_px"] <= lim))
               if not ok]
        if bad:
            raise RuntimeError("full-resolution re-check failed: " + ", ".join(bad))
    rect = rf.rectify(frame_u, q, ref, cfg["rectify_px_per_mm"], cfg["rectify_inset_mm"])
    if rect["corner_check_px"] > 0.01 or rect["cond"] > 1e9:
        raise RuntimeError("homography is degenerate")
    # even out the paper's brightness (a shadow over the sheet otherwise merges with the part in the
    # inspection's threshold); brightness only, geometry untouched. The uncorrected image is kept too.
    raw_rect = rect["image"]
    surf, uniformity = rf.illumination(cv2.cvtColor(raw_rect, cv2.COLOR_BGR2GRAY))
    illum = dict(uniformity_before=uniformity, corrected=bool(cfg.get("flatten_illumination", True)))
    if illum["corrected"]:
        rect["image"] = rf.flatten(raw_rect, surf, level=cfg["flatten_level"])
        illum["uniformity_after"] = rf.illumination(cv2.cvtColor(rect["image"], cv2.COLOR_BGR2GRAY))[1]
    ppm = rect["px_per_mm"]
    mm_plane = 1.0 / ppm
    h_part = float(cfg.get("part_height_mm") or 0.0)
    Z = al["distance_mm"]
    part_plane = None
    if h_part > 0 and Z and Z > h_part:
        f = (Z - h_part) / Z
        part_plane = dict(height_mm=h_part, camera_distance_mm=Z, scale_factor=f, mm_per_px=mm_plane * f,
                          distance_source="calibrated intrinsics" if dist is not None or intr else
                          "approximate (assumed field of view)")
    stamp = _dt.datetime.now().astimezone()
    cid = "cap_" + stamp.strftime("%Y%m%d_%H%M%S_") + f"{stamp.microsecond // 1000:03d}"
    d = os.path.join(save_dir, cid)
    os.makedirs(d, exist_ok=True)
    p_orig, p_rect = os.path.join(d, cid + "_original.png"), os.path.join(d, cid + "_rectified.png")
    p_meta, p_det = os.path.join(d, cid + "_rectified.calib.json"), os.path.join(d, cid + "_detection.jpg")
    if illum["corrected"]:
        p_raw = os.path.join(d, cid + "_rectified_uncorrected.png")
        cv2.imwrite(p_raw, raw_rect, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        illum["uncorrected_file"] = os.path.basename(p_raw)
    png = [cv2.IMWRITE_PNG_COMPRESSION, 1]  # lossless; fast level (the capture is on the critical path)
    if not (cv2.imwrite(p_orig, frame, png) and cv2.imwrite(p_rect, rect["image"], png)):
        raise RuntimeError(f"cannot write images to {d}")
    q_orig = rf.distort_points(q, K, dist)
    det = frame.copy()
    cv2.polylines(det, [np.round(q_orig * 4).astype(np.int32)], True, (60, 200, 90), max(2, W // 640), cv2.LINE_AA, 2)
    for p in q_orig:
        cv2.circle(det, (int(round(p[0] * 4)), int(round(p[1] * 4))), 4 * max(6, W // 200), (60, 200, 90), max(2, W // 640),
                   cv2.LINE_AA, 2)
    cv2.imwrite(p_det, det, [cv2.IMWRITE_JPEG_QUALITY, 88])
    obj, (wmm, hmm) = rf.plane_points(al["landscape"], ref)
    native = rf.native_px_per_mm(q, ref)
    inset = float(cfg["rectify_inset_mm"])
    notes = ["Measurements are valid on the plane of the reference frame. A face above that plane appears larger "
             "by Z/(Z-h) (Z: camera distance, h: height); set camera.part_height_mm to correct the scale for the "
             "measured face. The homography does not remove parallax of features at other heights.",
             "Rectified pixels are square: the same mm per px horizontally and vertically."]
    if dist is None:
        notes.append("No lens calibration: lens distortion is not corrected and the tilt/distance estimates use an "
                     "assumed field of view (calibrate_camera.py makes both exact).")
    meta = dict(
        format="partvision.refframe/1",
        capture=dict(id=cid, timestamp=stamp.isoformat(timespec="milliseconds"), source=source_desc,
                     frame_size_wh=[W, H], manual=bool(job["manual"]), failing_checks_at_capture=job["failing"]),
        reference_frame=dict(width_mm=min(ref), height_mm=max(ref),
                             orientation="landscape" if al["landscape"] else "portrait",
                             plane_size_mm=[wmm, hmm], aspect_expected=min(ref) / max(ref),
                             aspect_measured=al["aspect"]),
        corners=dict(order="TL, TR, BR, BL (clockwise on screen)", mm=obj, original_px=q_orig, undistorted_px=q),
        homography=dict(mm_from_image=rect["H_mm_from_img"], rectified_from_image=rect["H_rect_from_img"],
                        usage="[x, y, w] = H @ [u, v, 1] with (u, v) in undistorted image px; result = (x/w, y/w)"),
        camera=dict(model=kind, camera_matrix=K, dist_coeffs=dist, intrinsics_file=intr["path"] if intr else None,
                    intrinsics_rms_px=intr.get("rms") if intr else None,
                    assumed_diagonal_fov_deg=None if intr else cfg["assumed_diagonal_fov_deg"]),
        rectified=dict(file=os.path.basename(p_rect), size_wh=list(rect["size_wh"]), px_per_mm=ppm, inset_mm=inset,
                       origin_mm=[inset, inset], covers_mm=[[inset, inset], [wmm - inset, hmm - inset]]),
        pixel_to_mm=dict(mm_per_px_x=mm_plane, mm_per_px_y=mm_plane, px_per_mm_x=ppm, px_per_mm_y=ppm,
                         native_px_per_mm_in_photo=dict(min=float(native.min()), max=float(native.max())),
                         plane="reference frame plane"),
        part_plane=part_plane,
        mm_per_px=part_plane["mm_per_px"] if part_plane else mm_plane,
        quality=dict(alignment_score=al["score"], tilt_deg=al["tilt_deg"], tilt_estimate=kind,
                     camera_distance_mm=Z, far_side=al["far_side"], corner_angles_deg=al["corner_angles_deg"],
                     corner_angle_max_dev_deg=al["corner_angle_dev_deg"], keystone=al["keystone"],
                     aspect_error=al["aspect_error"], pnp_reprojection_px=al["pnp_reprojection_px"],
                     sharpness_score=max(0.0, 1 - ew["width_px"] / lim) if ew else 0.0,
                     edge_width_px=ew["width_px"] if ew else None, edge_width_per_side_px=ew["per_side_px"] if ew else None,
                     edge_width_limit_px=lim, edge_contrast=ew["contrast"] if ew else None,
                     edge_fit_rms_px=r["rms"], edge_inliers=r["inliers"], stability=job["stability"],
                     thresholds={k: cfg[k] for k in ("max_tilt_deg", "max_corner_angle_dev_deg", "max_keystone",
                                                     "aspect_tol", "max_corner_disp_px", "stable_ms")}),
        illumination=illum,
        timing=dict(finalize_ms=None),
        notes=notes,
    )
    meta["timing"]["finalize_ms"] = round((time.monotonic() - t0) * 1000, 1)
    with open(p_meta, "w") as f:
        json.dump(meta, f, indent=1, default=_jsonable)
    return dict(id=cid, dir=d, original=p_orig, rectified=p_rect, calibration=p_meta, detection=p_det, meta=meta)
