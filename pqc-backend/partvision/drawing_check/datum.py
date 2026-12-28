"""Positional reference: where each feature should be, judged WITHOUT that feature, and how precisely.

Why: the alignment (align.refine / perspective_refine) is fitted to the measured hole centres, so a hole's
deviation from it is partly absorbed by the fit itself (leverage), and the old uncertainty was derived from the
same deviations it then judged (outline.py used 1.2 x the median hole deviation): with 0.5 mm scatter every
feature became "cannot decide". Here the two are separated.

Reference (datum strategy)
  datums   the part OUTLINE (each edge sample as a point-to-line constraint along its normal, all samples together
           counting as refine.outline_equiv_points independent points; left out when the outline was found to sit
           at another height, reg["outline_alignment"] = own) plus the other measured features: hole centres with a
           clean wall fit and plain-opening centres. Features on a recess floor (another height) are not datums;
           a round edge found by searching at the expected place is not a datum either (its position is not
           independent evidence).
  model    the alignment's own model: similarity (rotation, translation, scale; scale held when it is fixed) or,
           for a photo taken at an angle, a homography. Mirror is kept from the alignment.
  fit      weighted Gauss-Newton; weights = 1 / (each datum's own measurement variance), never the residuals.
  per feature  the reference is refitted without that feature (leave-one-out), so a misplaced feature cannot pull
           the reference towards itself. Datums whose leave-one-out deviation is an outlier (refine's rule:
           > max(datum_outlier_min_px, datum_outlier_medians x median)) are left out of every reference fit.

Uncertainty of a deviation (per axis, px), independent of the deviations
  sigma_centre   the feature's own centre precision: wall-fit scatter x sqrt(2 / rays used), with a floor
                 (position_reference.centre_floor_px: sub-pixel localisation, lighting asymmetry)
  sigma_ref      the reference's prediction error at the feature, propagated from the datums' precision through
                 the fit (covariance (J^T W J)^-1): large where the reference is poorly conditioned (few datums,
                 a homography constrained on one side), small where it is well determined
  u = k x sqrt(sigma_centre^2 + sigma_ref^2) / local px per mm, k = position_reference.coverage_k (2)

Consistency (reported, and used only to keep a misplacement from being CONFIRMED): the median of
|deviation| / sigma over the datums, divided by its expected value for 2-D normal errors (1.177). Far above 1, the
photo's mapping does not fit within the measurement precision (unmodelled perspective, lens distortion, a warped
or stepped face): a feature beyond its tolerance is then reported as possibly misplaced, not as a confirmed
defect. Features within their tolerance stay correct: scatter alone never makes every feature uncertain.
"""
import math

import numpy as np

from ..config import C
from .common import _k, _plain_openings
from .edges import _normals
from .transform import Proj

RAYLEIGH_MEDIAN = 1.1774  # median of |e| / sigma for a 2-D normal error with sigma per axis


def _cfg():
    return _k("position_reference")


# ---------------------------------------------------------------------------------------------- models

class _SimModel:
    """x = A p + t, A = s R(phi) M (M = mirror). Free: a, b (A = [[a, -b], [b, a]] M), tx, ty; or phi, tx, ty with a
    fixed scale."""

    def __init__(self, sim, fixed_scale):
        self.M = np.diag([1.0, -1.0]) if sim.mirror else np.eye(2)
        self.fixed = fixed_scale
        A = np.asarray(sim.A, float) @ self.M  # = s R
        a, b = A[0, 0], A[1, 0]
        t = np.asarray(sim.t, float)
        self.theta0 = np.array([math.atan2(b, a), *t]) if fixed_scale else np.array([a, b, *t])

    def __call__(self, th, p):
        if self.fixed:
            c, s = math.cos(th[0]), math.sin(th[0])
            A = self.fixed * np.array([[c, -s], [s, c]])
            t = th[1:3]
        else:
            A = np.array([[th[0], -th[1]], [th[1], th[0]]])
            t = th[2:4]
        return np.asarray(p, float) @ (A @ self.M).T + t


class _ProjModel:
    """Homography in normalised coordinates (drawing and image points centred and scaled), h33 = 1."""

    def __init__(self, H, p_ref, q_ref):
        self.cp, self.sp = p_ref.mean(0), max(float(np.sqrt(((p_ref - p_ref.mean(0)) ** 2).sum(1).mean())), 1e-9)
        self.cq, self.sq = q_ref.mean(0), max(float(np.sqrt(((q_ref - q_ref.mean(0)) ** 2).sum(1).mean())), 1e-9)
        Tp = np.array([[1 / self.sp, 0, -self.cp[0] / self.sp], [0, 1 / self.sp, -self.cp[1] / self.sp], [0, 0, 1]])
        Tq = np.array([[1 / self.sq, 0, -self.cq[0] / self.sq], [0, 1 / self.sq, -self.cq[1] / self.sq], [0, 0, 1]])
        Hn = Tq @ np.asarray(H, float) @ np.linalg.inv(Tp)
        Hn = Hn / Hn[2, 2]
        self.theta0 = Hn.ravel()[:8].copy()

    def __call__(self, th, p):
        Hn = np.r_[th, 1.0].reshape(3, 3)
        pn = (np.asarray(p, float) - self.cp) / self.sp
        v = np.c_[pn, np.ones(len(pn))] @ Hn.T
        return v[:, :2] / v[:, 2:3] * self.sq + self.cq


def _model_for(sim, fixed_scale, p_ref, q_ref):
    if isinstance(sim, Proj):
        return _ProjModel(sim.H, p_ref, q_ref), "homography (angled photo)"
    return _SimModel(sim, fixed_scale), ("similarity, fixed scale" if fixed_scale else "similarity")


# ---------------------------------------------------------------------------------------------- fit

def _residuals(model, th, P, Q, wd, Pl, Ql, Nl, wl):
    r = []
    if len(P):
        r.append(((model(th, P) - Q) * np.sqrt(wd)[:, None]).ravel())
    if len(Pl):
        r.append(np.sum((model(th, Pl) - Ql) * Nl, 1) * np.sqrt(wl))
    return np.concatenate(r) if r else np.zeros(0)


def _jac(f, th, h=1e-6):
    f0 = f(th)
    J = np.empty((len(f0), len(th)))
    for j in range(len(th)):
        step = h * max(1.0, abs(th[j]))
        d = th.copy()
        d[j] += step
        J[:, j] = (f(d) - f0) / step
    return f0, J


def _fit(model, P, Q, wd, Pl, Ql, Nl, wl, iters):
    """Weighted Gauss-Newton from the alignment's parameters. Returns (theta, covariance) or (None, None) when the
    datums do not determine the model (too few constraints)."""
    th = model.theta0.copy()
    n_par = len(th)
    if 2 * len(P) + len(Pl) < n_par + 1:
        return None, None
    f = lambda t: _residuals(model, t, P, Q, wd, Pl, Ql, Nl, wl)
    for _ in range(iters):
        r, J = _jac(f, th)
        JtJ = J.T @ J
        try:
            step = np.linalg.solve(JtJ + 1e-12 * np.trace(JtJ) * np.eye(n_par), -J.T @ r)
        except np.linalg.LinAlgError:
            return None, None
        th = th + step
        if np.max(np.abs(step) / np.maximum(1.0, np.abs(th))) < 1e-10:
            break
    _, J = _jac(f, th)
    JtJ = J.T @ J
    if np.linalg.cond(JtJ) > 1e14:
        return None, None
    return th, np.linalg.inv(JtJ)


def _predict(model, th, cov, p):
    """Predicted image point of drawing point p and its per-axis standard error (px)."""
    g_f = lambda t: model(t, p[None])[0]
    q0, G = _jac(g_f, th)
    C = G @ cov @ G.T
    return q0, math.sqrt(max(float(np.trace(C)) / 2.0, 0.0))


# ---------------------------------------------------------------------------------------------- reference

def centre_sigma_px(r, floor):
    """Per-axis precision of a measured centre from its own wall fit (scatter of the wall points around the fitted
    circle: the centre averages them, so it is scatter x sqrt(2 / rays)), never below the floor."""
    std, rays = r.get("fit_std"), r.get("fit_rays")
    if std is None or not np.isfinite(std):
        return float(_cfg()["unmeasured_centre_px"])
    rays = rays or C["analysis"]["hole_fit"]["rays"]
    return math.hypot(float(std) * math.sqrt(2.0 / max(rays, 4)), floor)


def compute(ctx, model, sim, res, outline, reg, fixed_scale, openings=None):
    """Leave-one-out reference positions. res: hole measurements (checks.check_hole); openings: {id: check_opening
    result} of the plain openings; outline: drawing_outline's result (q, off_o, found_o, dpts given by the caller).
    Returns (per_feature {id: dict}, summary dict)."""
    kc, kr = _cfg(), _k("refine")
    floor = float(kc["centre_floor_px"])
    recess = set(reg.get("features_inside_recess") or [])
    feats = {f["id"]: f for f in model["features"]}

    # every feature with a measured centre (holes and plain openings)
    cand = {}
    for f in model["features"]:
        if f["kind"] != "hole":
            continue
        r = res.get(f["id"], {})
        if "meas_x" in r and np.isfinite(r["meas_x"]):
            cand[f["id"]] = dict(p=(f["cx"], f["cy"]), q=(r["meas_x"], r["meas_y"]), sc=centre_sigma_px(r, floor),
                                 datum=bool(r.get("quality_ok")) and r.get("seen") != "round edge"
                                 and f["id"] not in recess)
    for f in _plain_openings(model):
        r = (openings or {}).get(f["id"], {})
        if "meas_x" in r and np.isfinite(r["meas_x"]):
            fs = float(r.get("fit_std_px") or 0.0)
            n = max(int(r.get("rays") or 40), 4)
            cand[f["id"]] = dict(p=(f["cx"], f["cy"]), q=(r["meas_x"], r["meas_y"]),
                                 sc=math.hypot(fs * math.sqrt(2.0 / n), floor),
                                 datum=r.get("iou", 0.0) >= _k("opening_check")["datum_min_iou"])

    # outline: point-to-line constraints along the normals of the projected drawing outline
    Pl = Ql = Nl = np.zeros((0, 2))
    wl = np.zeros(0)
    use_outline = not str(reg.get("outline_alignment", "")).startswith("own") and outline is not None
    sig_o = None
    if use_outline:
        q, off, found, dpts = outline["q"], outline["off_o"], outline["found_o"], outline["dpts"]
        if found.sum() >= kr["min_points"]:
            o = off[found]
            sig_o = max(float(kr["sigma_floor_px"]), 1.4826 * float(np.median(np.abs(o - np.median(o)))))
            nrm = _normals(q)
            Pl, Ql, Nl = dpts[found], (q + off[:, None] * nrm)[found], nrm[found]
            wl = np.full(len(Pl), kr["outline_equiv_points"] / len(Pl) / sig_o ** 2)
        else:
            use_outline = False

    p_ref = np.array([c["p"] for c in cand.values()] + list(Pl)).reshape(-1, 2)
    q_ref = np.array([c["q"] for c in cand.values()] + list(Ql)).reshape(-1, 2)
    if len(p_ref) < 3:
        return {}, dict(available=False, reason="too few datums for a positional reference")
    M, model_name = _model_for(sim, fixed_scale, p_ref, q_ref)
    iters = int(kc["gn_iters"])

    def fit_without(excluded):
        ids = [i for i, c in cand.items() if c["datum"] and i not in excluded]
        P = np.array([cand[i]["p"] for i in ids]).reshape(-1, 2)
        Q = np.array([cand[i]["q"] for i in ids]).reshape(-1, 2)
        wd = np.array([1.0 / cand[i]["sc"] ** 2 for i in ids])
        return _fit(M, P, Q, wd, Pl, Ql, Nl, wl, iters), len(ids)

    def loo(fid, excluded):
        (th, cov), n = fit_without(excluded | {fid})
        if th is None:
            return None
        c = cand[fid]
        qp, s_ref = _predict(M, th, cov, np.asarray(c["p"], float))
        e = np.asarray(c["q"], float) - qp
        return dict(qp=qp, e=e, s_ref=s_ref, n=n)

    # robust: datums whose leave-one-out deviation is an outlier are excluded from every reference fit
    outliers = set()
    for _ in range(3):
        dev = {i: loo(i, outliers) for i, c in cand.items() if c["datum"] and i not in outliers}
        e = {i: float(np.hypot(*d["e"])) for i, d in dev.items() if d is not None}
        if len(e) < kr["min_datums"]:
            break
        lim = max(float(kr["datum_outlier_min_px"]), float(kr["datum_outlier_medians"]) * float(np.median(list(e.values()))))
        new = {i for i, v in e.items() if v > lim}
        if not new:
            break
        outliers |= new

    k = float(kc["coverage_k"])
    out, z = {}, []
    for fid, c in cand.items():
        d = loo(fid, outliers)
        if d is None:
            continue
        f = feats[fid]
        ls = sim.local_scale(f["cx"], f["cy"])
        sig = math.hypot(c["sc"], d["s_ref"])
        dev_px = float(np.hypot(*d["e"]))
        out[fid] = dict(ref_x=float(d["qp"][0]), ref_y=float(d["qp"][1]), dev_px=dev_px, dev_mm=dev_px / ls,
                        sigma_centre_px=c["sc"], sigma_ref_px=d["s_ref"], u_mm=k * sig / ls,
                        datum=c["datum"], outlier=fid in outliers, n_datums=d["n"])
        if c["datum"] and fid not in outliers:
            z.append(dev_px / sig)
    ratio = float(np.median(z)) / RAYLEIGH_MEDIAN if len(z) >= kr["min_datums"] else None
    consistent = ratio is None or ratio <= float(kc["max_consistency_ratio"])
    summary = dict(
        available=bool(out), model=model_name, coverage_k=k, centre_floor_px=floor,
        datums=sorted(i for i, c in cand.items() if c["datum"] and i not in outliers),
        outlier_datums=sorted(outliers), outline_used=bool(use_outline), outline_points=int(len(Pl)),
        outline_sigma_px=sig_o, consistency_ratio=None if ratio is None else round(ratio, 2),
        consistent=bool(consistent), max_consistency_ratio=float(kc["max_consistency_ratio"]),
        rule=("each feature is compared with a reference fitted WITHOUT it (outline + other measured features, "
              "weighted by their own precision); uncertainty = k x sqrt(own centre precision^2 + reference "
              "prediction error^2), independent of the deviations"))
    if out:
        summary["median_uncertainty_mm"] = float(np.median([v["u_mm"] for v in out.values()]))
    return out, summary
