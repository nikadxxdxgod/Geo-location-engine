# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "pillow", "pillow-heif"]
# ///
"""From which wall was this window view taken? Building corners in the photo + OSM outlines -> building, spot, floor.

For photos from a window, balcony or roof when the neighbourhood is known (a few hundred metres) and you can
tell which OSM building is which in the photo. Every wall of every building around is tried as the camera
position; heading, focal length, pitch, roll and eye height are solved at each spot, and buildings are ranked
by how well the corners land where they are in the photo.

geo-sleuth's pose.py needs the height of every point and a start position; here neither is needed: a wall edge
counts with its pixel column alone, and roof heights are estimated from building:levels.

  straighten   rotate a tilted photo upright (measure pixels on the result)
  corners      list building corners (NW, N, NE …) around a point, to name them in the spec
  solve        rank buildings, spots on their walls, heading, floor
  selftest     solve made-up city blocks with a known answer

Steps:
  1. window_pose.py straighten photo.jpg --vertical 800,300:700,900 --out upright.jpg
     (--vertical: two points on an edge that is vertical in reality, repeatable; or --roll DEG)
  2. osm_local geom '["building"]' --bbox s,w,n,e --out buildings.geojson
  3. window_pose.py corners buildings.geojson --at <lat>,<lon> --radius 150
  4. write spec.json, then
     window_pose.py solve spec.json --buildings buildings.geojson --at <lat>,<lon> --radius 250 --draw check.jpg

spec.json:
{
  "photo": "upright.jpg",
  "points": [
    {"name": "A roof", "corner": "<building id>:SE", "x": 700, "y": 1010, "roof": true},
    {"name": "B edge", "corner": "<building id>:NW", "x": 420},
    {"name": "spire",  "ll": [<lat>, <lon>], "x": 1210, "y": 300, "h": 62}
  ]
}
- photo: path relative to the spec, or "image_size": [W, H]. x, y: pixels of that upright photo.
- x alone: a vertical edge ("row": y where you measured it, when the camera looks clearly up or down).
- x and y: needs a height: "roof": true (height from levels, adjusted by the fit), "ground": true, or "h": metres
  above the ground. The ground is taken as flat: on a slope give "h" relative to the ground at the camera.
- optional per point: "sigma" (px, default 0.6 % of the photo width).
At least 4 points, spread over the frame; 5–7 at different distances separate buildings much better.

The result is as good as the identification of the corners: a wrong corner gives a wrong wall. Read the
drop-one test, and confirm with Street View (the neighbours' walls) before reporting a building.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

DIAG35 = math.hypot(36, 24)
DIRS = {"N": (0, 1), "NE": (1, 1), "E": (1, 0), "SE": (1, -1), "S": (0, -1), "SW": (-1, -1), "W": (-1, 0), "NW": (-1, 1)}
NOT_HOMES = {"garage", "garages", "shed", "roof", "kiosk", "carport", "hut", "greenhouse", "container", "ruins"}
BLOCKED_COST = 4.0      # added to chi2 for every corner that another building hides
EYE = 1.5               # eye above the floor, m


# ---------------------------------------------------------------- buildings

class Frame:
    def __init__(self, lat: float, lon: float):
        self.lat, self.lon = lat, lon
        self.kx, self.ky = 111320.0 * math.cos(math.radians(lat)), 111130.0

    def en(self, lat: float, lon: float) -> tuple[float, float]:
        return (lon - self.lon) * self.kx, (lat - self.lat) * self.ky

    def ll(self, e: float, n: float) -> tuple[float, float]:
        return self.lat + n / self.ky, self.lon + e / self.kx


def number(v) -> float | None:
    try:
        return float(str(v).replace("m", "").split(";")[0].strip())
    except ValueError:
        return None


def load_buildings(path: Path, fr: Frame, storey: float) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i, f in enumerate(json.loads(path.read_text(encoding="utf-8")).get("features") or [], 1):
        g, t = f.get("geometry") or {}, f.get("properties") or {}
        if g.get("type") == "Polygon":
            rings = [g["coordinates"][0]]
        elif g.get("type") == "MultiPolygon":
            rings = [p[0] for p in g["coordinates"]]
        else:
            continue
        bid = str(f.get("id") or t.get("@id") or t.get("id") or f"#{i}")
        for k, ring in enumerate(rings):
            xy = np.array([fr.en(p[1], p[0]) for p in ring])
            if len(xy) > 1 and np.allclose(xy[0], xy[-1]):
                xy = xy[:-1]
            if len(xy) < 3:
                continue
            x, y = xy[:, 0], xy[:, 1]
            area = float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)) / 2
            if area < 0:                 # counter-clockwise: the outward normal is to the right of each edge
                xy = xy[::-1]
            levels, height = number(t.get("building:levels")), number(t.get("height"))
            if height is None and levels:
                height = levels * storey + 1.0
            addr = " ".join(str(t[k2]) for k2 in ("addr:street", "addr:housenumber") if t.get(k2))
            out[bid if k == 0 else f"{bid}/{k}"] = {
                "xy": xy, "area": abs(area), "levels": levels, "height": height, "kind": str(t.get("building", "")),
                "label": str(t.get("name") or addr or bid)}
    if not out:
        sys.exit(f"{path}: no building polygons")
    return out


def corners_of(b: dict) -> dict[str, tuple[float, float]]:
    """Outermost vertex in each of eight directions (several names can be the same vertex)."""
    return {k: tuple(b["xy"][int(np.argmax(b["xy"] @ np.array(d, float)))]) for k, d in DIRS.items()}


# ---------------------------------------------------------------- photo

def open_photo(path: Path):
    from PIL import Image, ImageOps
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except Exception:
        pass
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def cmd_straighten(a) -> int:
    from PIL import Image
    im = open_photo(a.photo)
    if a.roll is not None:
        rolls = [a.roll]
    elif a.vertical:
        rolls = []
        for s in a.vertical:
            p, q = ([float(v) for v in part.split(",")] for part in s.split(":"))
            if p[1] > q[1]:
                p, q = q, p                       # p is the upper point
            rolls.append(math.degrees(math.atan2(p[0] - q[0], q[1] - p[1])))   # top leans right = positive
    else:
        sys.exit("Give --vertical x1,y1:x2,y2 (an edge that is vertical in reality) or --roll DEG")
    roll = sum(rolls) / len(rolls)
    im.rotate(roll, resample=Image.BICUBIC, expand=True).save(a.out, quality=93)
    with open_photo(a.out) as up:
        size = list(up.size)
    a.out.with_suffix(".json").write_text(json.dumps({"source": a.photo.name, "source_size": list(im.size),
                                                      "rotated_ccw_deg": round(roll, 2), "size": size}), encoding="utf-8")
    spread = f" (edges gave {', '.join(f'{r:.1f}' for r in rolls)})" if len(rolls) > 1 else ""
    print(f"rotated {roll:.1f}° counter-clockwise{spread}, {size[0]}×{size[1]} -> {a.out}")
    return 0


def cmd_corners(a) -> int:
    lat, lon = (float(v) for v in a.at.split(","))
    fr = Frame(lat, lon)
    blds = load_buildings(a.buildings, fr, a.storey)
    rows = []
    for bid, b in blds.items():
        d = float(np.min(np.hypot(b["xy"][:, 0], b["xy"][:, 1])))
        if d <= a.radius and b["area"] >= a.min_area:
            rows.append((d, bid, b))
    rows.sort(key=lambda r: r[0])
    out = {}
    for d, bid, b in rows:
        c = {k: [round(v, 6) for v in fr.ll(*xy)] for k, xy in corners_of(b).items()}
        out[bid] = {"label": b["label"], "kind": b["kind"], "levels": b["levels"], "corners": c}
        lv = f"{b['levels']:g} levels" if b["levels"] else "levels ?"
        print(f"{bid:<18} {d:4.0f} m  {lv:<10} {b['kind']:<12} {b['label']}")
        print("    " + "  ".join(f"{k} {v[0]:.5f},{v[1]:.5f}" for k, v in c.items() if len(k) == 2))
    if a.out:
        a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"-> {a.out}")
    print(f"{len(rows)} buildings within {a.radius:g} m. In the spec: \"corner\": \"<id>:NW\" (also N, E, S, W).")
    return 0


# ---------------------------------------------------------------- solving

class Points:
    """Observed points: pixel columns (and rows), position, height rule."""
    def __init__(self, spec: dict, blds: dict, fr: Frame, size: tuple[int, int], storey: float):
        self.W, self.H = size
        pts = spec.get("points") or []
        self.name, self.en, self.x, self.y, self.row, self.sig, self.bid, self.h = [], [], [], [], [], [], [], []
        self.roofs: dict[str, tuple[float, float]] = {}      # building -> (height, sigma), solved by the fit
        self.roof_of: list[str | None] = []
        for i, p in enumerate(pts, 1):
            name = str(p.get("name") or f"#{i}")
            bid = None
            if p.get("corner"):
                bid, _, c = str(p["corner"]).rpartition(":")
                if bid not in blds:
                    sys.exit(f"point {name}: building {bid!r} is not in --buildings (see `corners`)")
                if c.upper() not in DIRS:
                    sys.exit(f"point {name}: corner must be one of {', '.join(DIRS)}")
                en = corners_of(blds[bid])[c.upper()]
            elif p.get("ll"):
                en = fr.en(*p["ll"])
            else:
                sys.exit(f"point {name}: give \"corner\" or \"ll\"")
            if "x" not in p:
                sys.exit(f"point {name}: give \"x\"")
            h = 0.0 if p.get("ground") else p.get("h")
            roof = None
            if h is None and p.get("roof"):
                roof = bid or name
                known = blds[bid]["height"] if bid else None
                self.roofs[roof] = (known, 0.08 * known + 1.0) if known else (6 * storey, 15.0)
            if p.get("y") is not None and h is None and not roof:
                sys.exit(f"point {name}: y needs a height: \"roof\": true, \"ground\": true or \"h\"; or drop y")
            self.name.append(name); self.en.append(en); self.x.append(float(p["x"]))
            self.y.append(None if p.get("y") is None else float(p["y"]))
            self.row.append(float(p.get("row", self.H / 2)))
            self.sig.append(float(p.get("sigma") or max(4.0, 0.006 * self.W)))
            self.bid.append(bid); self.h.append(None if h is None else float(h)); self.roof_of.append(roof)
        self.en = np.array(self.en, float).reshape(-1, 2)
        self.x, self.sig = np.array(self.x), np.array(self.sig)
        if len(pts) < 4 or len({tuple(np.round(v, 1)) for v in self.en}) < 4:
            sys.exit(f"{len(pts)} points: at least 4 different corners are needed (5–7 are better)")

    def keep(self, idx: list[int]) -> "Points":
        q = object.__new__(Points)
        q.W, q.H = self.W, self.H
        for k in ("name", "y", "row", "bid", "h", "roof_of"):
            setattr(q, k, [getattr(self, k)[i] for i in idx])
        q.en, q.x, q.sig = self.en[idx], self.x[idx], self.sig[idx]
        used = {r for r in q.roof_of if r}
        q.roofs = {r: v for r, v in self.roofs.items() if r in used}
        return q


class Settings:
    def __init__(self, a, diag: float):
        lo, _, hi = a.focal35.partition(":")
        self.f_lo, self.f_hi = float(lo) * diag / DIAG35, float(hi or lo) * diag / DIAG35
        self.map_err, self.storey = a.map_err, a.storey
        self.roll_sigma = math.radians(a.roll_sigma)


def basis(yaw: float, pitch: float, roll: float):
    sy, cy, sp, cp = math.sin(yaw), math.cos(yaw), math.sin(pitch), math.cos(pitch)
    fwd = np.array([sy * cp, cy * cp, sp])
    r0 = np.array([cy, -sy, 0.0])
    u0 = np.array([-sy * sp, -cy * sp, cp])
    c, s = math.cos(roll), math.sin(roll)
    return fwd, r0 * c + u0 * s, u0 * c - r0 * s


def wall_spots(blds: dict, fr_radius: float, step: float, min_area: float, only: set[str] | None):
    """Points every `step` metres along the outer walls, 0.7 m in front of the wall."""
    pos, nrm, ids = [], [], []
    for bid, b in blds.items():
        if only is not None:
            if bid not in only:
                continue
        elif b["area"] < min_area or b["kind"] in NOT_HOMES or (b["levels"] is not None and b["levels"] < 2):
            continue
        p, q = b["xy"], np.roll(b["xy"], -1, axis=0)
        for u, v in zip(p, q):
            d = v - u
            L = float(np.hypot(*d))
            if L < 1.0:
                continue
            n = np.array([d[1], -d[0]]) / L
            k = max(1, int(round(L / step)))
            for i in range(k):
                s = u + d * (i + 0.5) / k + 0.7 * n
                if math.hypot(*s) <= fr_radius:
                    pos.append(s); nrm.append(n); ids.append(bid)
    return np.array(pos).reshape(-1, 2), np.array(nrm).reshape(-1, 2), ids


def coarse(pos: np.ndarray, nrm: np.ndarray, P: Points, S: Settings):
    """Heading and focal length per spot from pixel columns alone (level camera). Returns cost, yaw, f."""
    d = P.en[None, :, :] - pos[:, None, :]                       # spots × points × 2
    dist = np.maximum(np.hypot(d[..., 0], d[..., 1]), 1.0)
    az = np.arctan2(d[..., 0], d[..., 1])
    cosn = (d[..., 0] * nrm[:, None, 0] + d[..., 1] * nrm[:, None, 1]) / dist
    behind = (cosn < -0.07).any(axis=1)                          # a corner on the inner side of the wall
    best = np.full(len(pos), np.inf); byaw = np.zeros(len(pos)); bf = np.zeros(len(pos))
    for f in np.geomspace(S.f_lo, S.f_hi, 24 if S.f_hi > S.f_lo else 1):
        ang = np.arctan((P.x - P.W / 2) / f)
        sec2 = 1 + ((P.x - P.W / 2) / f) ** 2                    # d(x)/d(angle) = f·sec²
        w = 1.0 / ((P.sig / (f * sec2)) ** 2 + (S.map_err / dist) ** 2)
        h = az - ang[None, :]
        yaw = np.arctan2((w * np.sin(h)).sum(1), (w * np.cos(h)).sum(1))
        r = np.angle(np.exp(1j * (h - yaw[:, None])))
        cost = (w * r * r).sum(1)
        m = cost < best
        best[m], byaw[m], bf[m] = cost[m], yaw[m], f
    best[behind] = np.inf
    return best, byaw, bf


def fine(pos, P: Points, S: Settings, yaw0: float, f0: float, top: float | None):
    """Full fit at one spot: eye height, heading, pitch, roll, focal length, roof heights."""
    from scipy.optimize import least_squares
    d = P.en - pos
    dist = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1.0)
    az = np.arctan2(d[:, 0], d[:, 1])
    roofs = list(P.roofs)
    rh0 = np.array([P.roofs[r][0] for r in roofs]); rs = np.array([P.roofs[r][1] for r in roofs])
    has_y = any(y is not None for y in P.y)
    cx, cy = P.W / 2, P.H / 2

    def residuals(q):
        z, yaw, pitch, roll, lf = q[:5]
        f = math.exp(lf)
        fwd, right, up = basis(yaw, pitch, roll)
        out = []
        for i in range(len(P.x)):
            map_px = f * S.map_err / dist[i]
            if P.y[i] is None:           # vertical edge: azimuth of the pixel ray against the corner's azimuth
                ray = fwd + right * ((P.x[i] - cx) / f) + up * (-(P.row[i] - cy) / f)
                da = math.atan2(ray[0], ray[1]) - az[i]
                da = (da + math.pi) % (2 * math.pi) - math.pi
                sec2 = 1 + ((P.x[i] - cx) / f) ** 2
                out.append(da * f * sec2 / math.hypot(P.sig[i], map_px * sec2))
            else:
                h = P.h[i] if P.h[i] is not None else q[5 + roofs.index(P.roof_of[i])]
                v = np.array([d[i, 0], d[i, 1], h - z])
                w = v @ fwd
                if w < 0.5:
                    out += [50.0, 50.0]
                    continue
                u, t = cx + f * (v @ right) / w, cy - f * (v @ up) / w
                out.append((u - P.x[i]) / math.hypot(P.sig[i], map_px))
                # the row suffers when the distance is wrong: depression × map error
                out.append((t - P.y[i]) / math.hypot(P.sig[i], map_px * abs(h - z) / dist[i]))
        out += list((q[5:] - rh0) / rs)
        out += [pitch / math.radians(15), roll / S.roll_sigma]
        out.append(max(0.0, 1.5 - z) / 0.5)
        out.append(max(0.0, z - top) / 1.5 if top else max(0.0, z - 120) / 10)
        f_out = max(0.0, math.log(S.f_lo) - lf, lf - math.log(S.f_hi))
        out.append(f_out / 0.05)
        if not has_y:
            out.append((z - 20) / 20)    # nothing tells the height: keep it finite
        return np.array(out)

    z0 = float(rh0.mean()) if roofs else 20.0
    if top:
        z0 = min(z0, top - 1)
    s = least_squares(residuals, np.concatenate([[z0, yaw0, 0.0, 0.0, math.log(f0)], rh0]), max_nfev=80)
    try:
        sd = np.sqrt(np.maximum(0.0, np.diag(np.linalg.pinv(s.jac.T @ s.jac))))
    except np.linalg.LinAlgError:
        sd = np.full(len(s.x), np.nan)
    z, yaw, pitch, roll, lf = s.x[:5]
    # where the model puts every point in the photo
    f = math.exp(lf)
    fwd, right, up = basis(yaw, pitch, roll)
    calc = []
    for i in range(len(P.x)):
        h = P.h[i] if P.h[i] is not None else s.x[5 + roofs.index(P.roof_of[i])] if P.roof_of[i] else z
        if P.y[i] is None:               # the edge's column at the measured row
            k = (cy - P.row[i]) / f
            az_dir = np.array([math.sin(az[i]), math.cos(az[i])])
            # ray(x) = fwd + k·up + t·right must point along az: cross product = 0
            b0, b1 = fwd[:2] + up[:2] * k, right[:2]
            den = b1[0] * az_dir[1] - b1[1] * az_dir[0]
            t = -(b0[0] * az_dir[1] - b0[1] * az_dir[0]) / den if abs(den) > 1e-9 else float("nan")
            calc.append((cx + f * t, None))
        else:
            v = np.array([d[i, 0], d[i, 1], h - z]); w = v @ fwd
            calc.append((cx + f * (v @ right) / w, cy - f * (v @ up) / w) if w > 0.5 else (float("nan"), float("nan")))
    return {"chi2": float(2 * s.cost), "z": float(z), "z_sd": float(sd[0]) if has_y else None, "yaw": float(yaw),
            "pitch": float(pitch), "roll": float(roll), "f": f, "calc": calc,
            "roofs": {r: float(v) for r, v in zip(roofs, s.x[5:])}}


def crossings(a: np.ndarray, b: np.ndarray, poly: np.ndarray) -> list[float]:
    """Parameters t in (0,1) where segment a→b crosses the polygon's edges."""
    p, q = poly, np.roll(poly, -1, axis=0)
    r, s = b - a, q - p
    den = r[0] * s[:, 1] - r[1] * s[:, 0]
    ok = np.abs(den) > 1e-9
    w = p - a
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (w[:, 0] * s[:, 1] - w[:, 1] * s[:, 0]) / den
        u = (w[:, 0] * r[1] - w[:, 1] * r[0]) / den
    return [float(v) for v in t[ok & (t > 0) & (t < 1) & (u >= 0) & (u <= 1)]]


def hidden(pos, own: str, z: float, P: Points, roofs: dict, blds: dict) -> list[str]:
    """Names of points that a building of known height (or the camera's own building) hides from this spot."""
    out = []
    for i, name in enumerate(P.name):
        target = P.en[i]
        L = float(np.hypot(*(target - pos)))
        if L < 3:
            continue
        end = target - (target - pos) * (1.0 / L)        # stop 1 m short of the corner
        bid = P.bid[i]
        h = P.h[i] if P.h[i] is not None else roofs.get(P.roof_of[i] or "", None)
        if h is None:
            h = (blds[bid]["height"] if bid else None) or z
        lo, hi = np.minimum(pos, end), np.maximum(pos, end)
        for oid, b in blds.items():
            if b["height"] is None and oid != own:
                continue
            if (b["xy"].max(0) < lo).any() or (b["xy"].min(0) > hi).any():
                continue
            ts = crossings(pos, end, b["xy"])
            if not ts:
                continue
            top = 1e9 if oid == own else b["height"]
            if any(z + (h - z) * t < top - 3.0 for t in ts):
                out.append(name)
                break
    return out


def evaluate(pos, bid, P, S, blds, yaw, f):
    b = blds[bid]
    top = b["height"] + 2.0 if b["height"] else None
    r = fine(pos, P, S, yaw, f, top)
    r["hidden"] = hidden(pos, bid, r["z"], P, r["roofs"], blds)
    r["score"] = r["chi2"] + BLOCKED_COST * len(r["hidden"])
    r["pos"], r["bid"] = pos, bid
    return r


def search(pos, nrm, ids, P, S, blds, refine: int):
    cost, yaw, f = coarse(pos, nrm, P, S)
    order = [int(i) for i in np.argsort(cost) if np.isfinite(cost[i])]
    pick, per = [], {}
    for rank, i in enumerate(order):                     # best spots overall + the best few of every building
        n = per.get(ids[i], 0)
        if rank < refine or n < 3:
            pick.append(i)
            per[ids[i]] = n + 1
        if len(pick) >= 2 * refine:
            break
    res = [evaluate(pos[i], ids[i], P, S, blds, yaw[i], f[i]) for i in pick]
    res.sort(key=lambda r: r["score"])
    return res


def cmd_solve(a) -> int:
    spec = json.loads(a.spec.read_text(encoding="utf-8"))
    photo = (a.spec.parent / spec["photo"]) if spec.get("photo") else None
    if photo:
        with open_photo(photo) as im:
            size = im.size
    elif spec.get("image_size"):
        size = tuple(int(v) for v in spec["image_size"])
    else:
        sys.exit("spec: give \"photo\" or \"image_size\"")
    src = size
    side = photo.with_suffix(".json") if photo else None
    if side and side.is_file():                          # written by straighten: the focal length follows the original
        src = json.loads(side.read_text(encoding="utf-8")).get("source_size") or size
    lat, lon = (float(v) for v in a.at.split(","))
    fr = Frame(lat, lon)
    blds = load_buildings(a.buildings, fr, a.storey)
    P = Points(spec, blds, fr, size, a.storey)
    diag = math.hypot(*src)
    S = Settings(a, diag)
    only = set(a.only) if a.only else None
    if only and not only <= set(blds):
        sys.exit(f"--only: not in --buildings: {', '.join(sorted(only - set(blds)))}")
    pos, nrm, ids = wall_spots(blds, a.radius, a.step, a.min_area, only)
    if not len(pos):
        sys.exit("No building walls within --radius")
    res = search(pos, nrm, ids, P, S, blds, a.refine)
    if not res:
        sys.exit("No wall has all the points in front of it: check the corners, --at and --radius")
    best = res[0]
    by: dict[str, dict] = {}
    for r in res:
        by.setdefault(r["bid"], r)
    rows = sorted(by.values(), key=lambda r: r["score"])
    n_obs = sum(1 if y is None else 2 for y in P.y)
    spots = [r for r in res if r["score"] - best["score"] < 6.0]
    radius = max(float(np.hypot(*(r["pos"] - best["pos"]))) for r in spots) + a.map_err

    # drop-one test: does another building win without one of the points?
    drop = []
    if len(P.x) >= 5:
        head = []                                        # the best three spots of the best six buildings
        for lead in rows[:6]:
            head += [(r["pos"], r["bid"], r["yaw"], r["f"]) for r in res if r["bid"] == lead["bid"]][:3]
        for k in range(len(P.x)):
            Q = P.keep([i for i in range(len(P.x)) if i != k])
            e = sorted((evaluate(p, b, Q, S, blds, y, f) for p, b, y, f in head), key=lambda r: r["score"])
            drop.append({"dropped": P.name[k], "best": e[0]["bid"], "chi2": round(e[0]["score"], 1),
                         "same": e[0]["bid"] == best["bid"]})

    def describe(r):
        la, lo = fr.ll(*r["pos"])
        fl = None
        if r["z_sd"] is not None:
            b = blds[r["bid"]]
            cap = b["levels"] or 200
            mid, half = 1 + (r["z"] - EYE) / a.storey, max(1.0, 1.5 * r["z_sd"] / a.storey)
            fl = [int(max(1, min(cap, round(v)))) for v in (mid - half, mid, mid + half)]
        return {"building": r["bid"], "label": blds[r["bid"]]["label"], "at": [round(la, 6), round(lo, 6)],
                "score": round(r["score"], 1), "chi2": round(r["chi2"], 1), "hidden": r["hidden"],
                "heading": round(math.degrees(r["yaw"]) % 360, 1), "pitch": round(math.degrees(r["pitch"]), 1),
                "roll": round(math.degrees(r["roll"]), 1), "focal35": round(r["f"] * DIAG35 / diag, 1),
                "hfov": round(2 * math.degrees(math.atan(size[0] / 2 / r["f"])), 1),
                "eye_height_m": round(r["z"], 1) if r["z_sd"] is not None else None, "floor_low_mid_high": fl}

    table = [describe(r) for r in rows[:a.top]]
    for t in table:
        dx = t["score"] - table[0]["score"]
        t["verdict"] = "best" if dx == 0 else "fits too" if dx < 4 else "possible" if dx < 9 else "worse"
    check = [{"name": P.name[i], "photo": [P.x[i], P.y[i]], "model": [None if v is None else round(v) for v in best["calc"][i]]}
             for i in range(len(P.x))]
    out = {"buildings": table, "radius_m": round(radius, 1), "points": check, "drop_one": drop,
           "observations": n_obs, "spots_tried": len(pos)}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"{len(P.x)} points ({n_obs} observations), {len(pos)} wall spots on {len(set(ids))} buildings")
    print(f"{'verdict':<9}{'score':>7}  {'at':<20} {'heading':>7} {'35mm':>5}  {'floor':<9} building")
    for t in table:
        fl = t["floor_low_mid_high"]
        print(f"{t['verdict']:<9}{t['score']:>7.1f}  {t['at'][0]:.5f},{t['at'][1]:.5f}  {t['heading']:>7.1f} {t['focal35']:>5.0f}  "
              f"{(f'{fl[1]} ({fl[0]}-{fl[2]})' if fl else '-'):<9} {t['building']} {t['label'] if t['label'] != t['building'] else ''}"
              + (f"  [hidden: {', '.join(t['hidden'])}]" if t["hidden"] else ""))
    print(f"best spot ±{radius:.0f} m along the walls that fit equally well")
    for c in check:
        o, m = c["photo"], c["model"]
        print(f"  {c['name']:<16} photo {o[0]:.0f},{'-' if o[1] is None else f'{o[1]:.0f}'}   model {m[0]},{'-' if m[1] is None else m[1]}")
    bad = [x for x in drop if not x["same"]]
    if len(P.x) < 5:
        print("drop-one test: needs 5 points")
    elif bad:
        print("drop-one test: FRAGILE, another building wins without: " + ", ".join(f"{x['dropped']} -> {x['best']}" for x in bad))
    else:
        print(f"drop-one test: the same building wins without any one of the {len(P.x)} points")
    if best["score"] > 2.5 * n_obs:
        print("WARNING: even the best wall fits badly: a corner is probably misidentified, or the camera is outside --radius")
    rivals = [t for t in table[1:] if t["verdict"] in ("fits too", "possible")]
    if rivals:
        print(f"{len(rivals)} other building(s) not ruled out: add corners at other distances, or compare in Street View")
    print(f"-> {a.out}")
    if a.draw:
        if not photo:
            sys.exit("--draw needs \"photo\" in the spec")
        draw(photo, P, best, a.draw)
        print(f"-> {a.draw} (yellow = measured, cyan = model)")
    return 0


def draw(photo: Path, P: Points, best: dict, out: Path) -> None:
    from PIL import ImageDraw, ImageFont
    im = open_photo(photo)
    g = ImageDraw.Draw(im)
    w = max(2, im.width // 600)
    try:
        font = ImageFont.load_default(size=max(14, im.width // 70))
    except TypeError:
        font = ImageFont.load_default()
    for i, name in enumerate(P.name):
        (mx, my), x, y = best["calc"][i], P.x[i], P.y[i]
        for px, py, col in ((x, y, "#ffdd33"), (mx, my, "#00e5ff")):
            if px != px:
                continue
            c = P.row[i] if py is None else py
            half = im.height // 12 if py is None else im.height // 60
            g.line([(px, c - half), (px, c + half)], fill=col, width=w)
            if py is not None:
                g.line([(px - half, c), (px + half, c)], fill=col, width=w)
        g.text((x + 3 * w, (P.row[i] if y is None else y) - im.height // 30), name, fill="#ffdd33", font=font,
               stroke_width=2, stroke_fill="black")
    im.save(out, quality=90)


# ---------------------------------------------------------------- selftest

def made_up_city(rng) -> dict:
    feats = []
    for i in range(6):
        for j in range(6):
            w, h = rng.uniform(14, 45), rng.uniform(12, 22)
            if rng.random() < 0.4:
                w, h = h, w
            e, n = (i - 2.5) * 62 + rng.uniform(-8, 8), (j - 2.5) * 58 + rng.uniform(-8, 8)
            lv = int(rng.choice([5, 9, 9, 9, 12, 14]))
            # around 0°N 0°E: nowhere real
            ring = [[(e + sx * w / 2) / 111320, (n + sy * h / 2) / 111130] for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))]
            feats.append({"type": "Feature", "id": f"b{i}{j}", "properties": {"building": "apartments", "building:levels": str(lv)},
                          "geometry": {"type": "Polygon", "coordinates": [ring]}})
    return {"type": "FeatureCollection", "features": feats}


def cmd_selftest(a) -> int:
    import tempfile
    ok = near = 0
    S = argparse.Namespace(focal35="20:80", map_err=1.5, storey=3.0, roll_sigma=3.0)
    for k in range(a.runs):
        rng = np.random.default_rng(a.seed + k)
        with tempfile.TemporaryDirectory() as td:
            city = made_up_city(rng)
            path = Path(td) / "b.geojson"
            path.write_text(json.dumps(city), encoding="utf-8")
            fr = Frame(0.0, 0.0)
            blds = load_buildings(path, fr, 3.0)
        W, H = 1500, 1500
        st = Settings(S, math.hypot(W, H))
        f = rng.uniform(28, 48) * math.hypot(W, H) / DIAG35
        pos, nrm, ids = wall_spots(blds, 120, 3.0, 60, None)
        # the real city differs from the map the solver sees: buildings shifted, corners off, and the window
        # is anywhere on a wall, not on one of the solver's spots
        real = {bid: {**b, "xy": b["xy"] + rng.normal(0, 1.0, 2) + rng.normal(0, 0.6, b["xy"].shape)} for bid, b in blds.items()}
        tpos, tnrm, tids = wall_spots(real, 120, 0.37, 60, None)
        truth = None
        for _ in range(400):
            i = int(rng.integers(len(tpos)))
            z = (rng.integers(4, max(5, int(blds[tids[i]]["levels"]))) - 1) * 3.0 + EYE
            yaw = math.atan2(tnrm[i][0], tnrm[i][1]) + rng.uniform(-0.5, 0.5)
            fwd, right, up = basis(yaw, math.radians(rng.uniform(-5, 5)), math.radians(rng.uniform(-1.5, 1.5)))
            seen, pts = set(), []
            for bid, b in real.items():
                if bid == tids[i]:
                    continue
                for c, en in corners_of(b).items():
                    if len(c) != 2:
                        continue
                    hgt = blds[bid]["levels"] * 3.0 + 1.0 + rng.normal(0, 0.8)
                    v = np.array([en[0] - tpos[i][0], en[1] - tpos[i][1], hgt - z])
                    w = v @ fwd
                    if w < 15 or w > 260 or bid in seen:
                        continue
                    x, y = W / 2 + f * (v @ right) / w, H / 2 - f * (v @ up) / w
                    if not (40 < x < W - 40 and 40 < y < H - 40):
                        continue
                    probe = Points({"points": [{"corner": f"{bid}:{c}", "x": x, "y": y, "roof": True}] * 1
                                    + [{"ll": [0.01 * q, 0.02], "x": 1} for q in range(1, 4)]}, real, fr, (W, H), 3.0).keep([0])
                    if hidden(tpos[i], tids[i], z, probe, {bid: hgt}, real):
                        continue
                    seen.add(bid)
                    pts.append((w, {"name": f"{bid}:{c}", "corner": f"{bid}:{c}", "x": x + rng.normal(0, 4),
                                    "y": y + rng.normal(0, 4), "roof": True}))
            pts.sort(key=lambda t: t[0])
            if len(pts) >= 6:
                spec = {"points": [p for _, p in pts[:3]] + [{k2: v2 for k2, v2 in p.items() if k2 not in ("y", "roof")} for _, p in pts[-3:]]}
                truth = (tpos[i], tids[i], z)
                break
        if truth is None:
            print(f"run {k}: no view with 6 corners, skipped")
            continue
        P = Points(spec, blds, fr, (W, H), 3.0)
        res = search(pos, nrm, ids, P, st, blds, 120)
        hit = res[0]["bid"] == truth[1]
        rank = next((n for n, b in enumerate(dict.fromkeys(r["bid"] for r in res), 1) if b == truth[1]), None)
        d = float(np.hypot(*(res[0]["pos"] - truth[0])))
        ok += hit; near += d < 15
        print(f"run {k}: {'right building' if hit else f'WRONG (truth ranked {rank})'}, {d:.0f} m off, "
              f"floor off by {(res[0]['z'] - truth[2]) / 3.0:+.1f}, score {res[0]['score']:.1f}")
    print(f"{ok}/{a.runs} right building, {near}/{a.runs} within 15 m")
    return 0 if ok >= 0.8 * a.runs else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("straighten", help="rotate a tilted photo upright")
    s.add_argument("photo", type=Path)
    s.add_argument("--vertical", action="append", help="x1,y1:x2,y2 on an edge that is vertical in reality (repeatable: averaged)")
    s.add_argument("--roll", type=float, help="degrees to rotate counter-clockwise")
    s.add_argument("--out", type=Path, default=Path("upright.jpg"))
    s.set_defaults(fn=cmd_straighten)

    s = sub.add_parser("corners", help="list building corners around a point")
    s.add_argument("buildings", type=Path)
    s.add_argument("--at", required=True, help="lat,lon")
    s.add_argument("--radius", type=float, default=150)
    s.add_argument("--min-area", type=float, default=60, help="skip buildings smaller than this, m² (default 60)")
    s.add_argument("--storey", type=float, default=3.0, help="storey height, m (default 3.0)")
    s.add_argument("--out", type=Path)
    s.set_defaults(fn=cmd_corners)

    s = sub.add_parser("solve", help="rank buildings and spots on their walls")
    s.add_argument("spec", type=Path)
    s.add_argument("--buildings", type=Path, required=True, help="GeoJSON with building polygons")
    s.add_argument("--at", required=True, help="lat,lon: centre of the search area")
    s.add_argument("--radius", type=float, default=250, help="try walls within this many metres (default 250)")
    s.add_argument("--only", action="append", help="try only this building id (repeatable)")
    s.add_argument("--step", type=float, default=3.0, help="spacing of the spots along walls, m (default 3)")
    s.add_argument("--min-area", type=float, default=60, help="skip buildings smaller than this, m² (default 60)")
    s.add_argument("--focal35", default="20:80", help="35 mm-equivalent range LO:HI (default 20:80; a cropped photo reads longer)")
    s.add_argument("--map-err", type=float, default=1.5, help="typical error of an OSM corner, m (default 1.5)")
    s.add_argument("--roll-sigma", type=float, default=3.0, help="remaining tilt of the upright photo, degrees (default 3)")
    s.add_argument("--storey", type=float, default=3.0, help="storey height, m (default 3.0)")
    s.add_argument("--refine", type=int, default=250, help="spots that get the full fit (default 250)")
    s.add_argument("--top", type=int, default=8, help="buildings to list (default 8)")
    s.add_argument("--out", type=Path, default=Path("window_pose.json"))
    s.add_argument("--draw", type=Path, help="photo with measured and modelled points")
    s.set_defaults(fn=cmd_solve)

    s = sub.add_parser("selftest", help="solve made-up city blocks with a known answer")
    s.add_argument("--runs", type=int, default=10)
    s.add_argument("--seed", type=int, default=1)
    s.set_defaults(fn=cmd_selftest)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
