"""One-to-one assignment of expected holes to detected holes.

Each drawing hole is first measured where the alignment puts it (checks.check_hole): a local search that treats
every hole on its own. Two things can go wrong with that, and this module corrects both with one global
assignment (Hungarian method, minimum total distance):
  * two drawing holes measured on the same physical hole: one detection cannot be two features, the hole whose
    claim is weaker becomes MISSING (unless another detection fits it);
  * a hole drilled further from its place than the local search reaches: reported MISSING, and the hole that IS
    there was reported as an extra (UNKNOWN). When the evidence supports it, the two are one MISPLACED feature.

Gates (a pairing is only possible when all hold):
  size      the detection's size is within the detection size tolerance of the drawn diameter
            (max(detect_size_mm, detection.size_frac x d))
  distance  the detection is nearer to this drawing hole than half the distance to the hole's nearest drawn
            neighbour (any feature centre), so it cannot be the neighbour's
  unique    for a pairing that changes the engine's result (MISSING -> misplaced), no other admissible pairing of
            the same hole or the same detection may be nearly as good (cost within assign.ambiguity_ratio): an
            ambiguous geometry is left as MISSING + extra rather than guessed
Positions are in drawing mm under the alignment. A MISSING hole took no part in the alignment fit, so its
distance to the detection is not absorbed by the fit.
"""
import math

import numpy as np

from .common import _k


def hungarian(cost):
    """Minimum-cost assignment of a rectangular cost matrix (rows <= cols after padding by the caller).
    Returns col index for each row. O(n^3) potentials method."""
    n, m = cost.shape
    INF = float("inf")
    u, v = [0.0] * (n + 1), [0.0] * (m + 1)
    p, way = [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [INF] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = cost[i0 - 1, j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    col = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            col[p[j] - 1] = j - 1
    return col


def assign(model, results, unknowns, det_size_mm, size_frac):
    """results: the drawing_features result dicts (holes carry nominal / measured / status); unknowns: the
    UNKNOWN detections (dicts with mm=(x, y), size_mm, shape, id). Returns dict(misplaced=[(hole id, unknown)],
    lost=[(hole id, taken by id)], ambiguous=[(hole id, [unknown ids])]) -- nothing is changed here."""
    ka = _k("assign")
    holes = [r for r in results if r.get("kind") == "hole" and isinstance(r.get("nominal"), dict)]
    if not holes:
        return dict(misplaced=[], lost=[], ambiguous=[])
    centres = np.array([[f["cx"], f["cy"]] for f in model["features"] if f.get("kind") in ("hole", "opening")])
    nom = {r["id"]: (float(r["nominal"]["x"]), float(r["nominal"]["y"]), float(r["nominal"]["d"])) for r in holes}

    def radius(hid):  # half the distance to the nearest other drawn feature centre
        x, y, _ = nom[hid]
        d = np.hypot(centres[:, 0] - x, centres[:, 1] - y)
        d = d[d > 1e-6]
        return 0.5 * float(d.min()) if len(d) else float("inf")

    # detections: the guided measurements (merged when two holes were measured on the same spot) + round extras
    dets = []
    for r in holes:
        m = r.get("measured")
        if r.get("status") == "MISSING" or not isinstance(m, dict) or m.get("x") is None:
            continue
        same = next((d for d in dets if d["guided"] and math.hypot(d["x"] - m["x"], d["y"] - m["y"])
                     <= 0.5 * min(nom[r["id"]][2], d["size"] or nom[r["id"]][2])), None)
        if same:
            same["claims"].append(r["id"])
        else:
            dets.append(dict(x=float(m["x"]), y=float(m["y"]), size=float(m.get("size") or nom[r["id"]][2]),
                             guided=True, claims=[r["id"]], unknown=None))
    for u in unknowns:
        if u.get("shape") == "round":
            dets.append(dict(x=float(u["mm"][0]), y=float(u["mm"][1]), size=float(u["size_mm"]), guided=False,
                             claims=[], unknown=u))
    ids = [r["id"] for r in holes]
    if not dets:
        return dict(misplaced=[], lost=[], ambiguous=[])

    big = 1e9
    C = np.full((len(ids), len(dets)), big)
    for i, hid in enumerate(ids):
        x, y, d = nom[hid]
        R = radius(hid)
        tol = max(det_size_mm, size_frac * d)
        for j, D in enumerate(dets):
            dist = math.hypot(D["x"] - x, D["y"] - y)
            if hid in D["claims"]:
                C[i, j] = dist  # its own measurement: already accepted by the local search
            elif abs(D["size"] - d) <= tol and dist <= R:
                C[i, j] = dist
    # unassigned option per hole: a dummy column costing its admissible radius (so a far pairing never beats it)
    n, m = C.shape
    dummy = np.full((n, n), big)
    for i, hid in enumerate(ids):
        dummy[i, i] = radius(hid) if math.isfinite(radius(hid)) else big / 2
    full = np.hstack([C, dummy])
    col = hungarian(full)
    out = dict(misplaced=[], lost=[], ambiguous=[])
    ratio = float(ka["ambiguity_ratio"])
    for i, hid in enumerate(ids):
        j = col[i]
        r = holes[i]
        own = next((jj for jj, D in enumerate(dets) if hid in D["claims"]), None)
        if own is not None and j != own:
            taker = next((ids[k] for k in range(n) if col[k] == own), None)
            if taker is not None:
                out["lost"].append((hid, taker))
            continue
        if r.get("status") != "MISSING" or j is None or j >= m or C[i, j] >= big:
            continue
        D = dets[j]
        if D["guided"]:
            continue  # a guided detection is another hole's own measurement
        # uniqueness: no other admissible pairing of this hole, or of this detection, nearly as good
        c0 = C[i, j]
        alt_det = [C[i, jj] for jj in range(m) if jj != j and C[i, jj] < big]
        alt_hole = [C[k, j] for k in range(n) if k != i and C[k, j] < big]
        if any(a <= ratio * c0 for a in alt_det + alt_hole):
            out["ambiguous"].append((hid, [D["unknown"]["id"]]))
            continue
        out["misplaced"].append((hid, D["unknown"], c0))
    return out
