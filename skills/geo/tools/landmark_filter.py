# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "pillow-heif"]
# ///
"""Landmark-bearing filter: which candidate areas can put a known landmark where it is in the photo?

A landmark you have identified (a tower, a spire, a mountain peak) sits at pixel column x in the photo.
From a camera point P with heading h, it appears at the angle atan((x - W/2) / f) right of the centre,
so bearing(P -> landmark) = h + that angle. Every candidate area is sampled on a grid; for each point the
best heading is solved and the angular residual is measured.

  - Two or more landmarks: their angular separation alone constrains the position (no heading needed).
  - One landmark: also give a heading constraint, otherwise every point fits:
      --heading 120:10          camera heading 120° ± 10° (compass, sun, a known street direction)
      --across rails.geojson:15 camera looks across the nearest line (rails, river, road) ± 15°
      --along roads.geojson:15  camera looks along the nearest line ± 15°
  - Focal length: --focal35 26 (phone main camera, default) or a range 24:50 when zoom is unknown;
    --f <px> or --hfov <deg> when known.

Candidate areas (any of):
  --board board.json      open board candidates with a bbox (results can be recorded with --apply)
  --areas FILE            GeoJSON (polygons sampled inside, lines along, points within --radius),
                          {name: [lat, lon]}, {name: {center, bbox}} or [{name, lat, lon}] (track_density --out, poi.py, gazetteer.py)
  --bbox S,W,N,E          one area

Examples:
  landmark_filter.py --photo photo.jpg --landmark "tower:<lat>,<lon>:x=812" --across rails.geojson:15 --areas yards.json
  landmark_filter.py --photo photo.jpg --landmark "A:<lat>,<lon>:x=300" --landmark "B:<lat>,<lon>:x=1210" --board board.json
  landmark_filter.py ... --board board.json --apply        # record a computed clue + evidence on the board

Output: a table per area (fits / marginal / no fit, share of the area that fits, best point, heading,
focal), --out JSON (default landmark_filter.json) and --geojson with the points that fit.
A pass means "geometrically possible", not "found": confirm the best points with Street View or pose.py.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path

R_EARTH = 6371008.8
DIAG35 = math.hypot(36, 24) / 2          # half-diagonal of a 35 mm frame, mm


# ---------------------------------------------------------------- geometry

def bearing_dist(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    brg = (math.degrees(math.atan2(y, x)) + 360) % 360
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return brg, 2 * R_EARTH * math.asin(min(1.0, math.sqrt(a)))


def wrap(d: float) -> float:
    return (d + 180) % 360 - 180


def circ_mean(angles: list[float]) -> float:
    s = sum(math.sin(math.radians(a)) for a in angles)
    c = sum(math.cos(math.radians(a)) for a in angles)
    return (math.degrees(math.atan2(s, c)) + 360) % 360


class Local:
    """Equirectangular metres around a reference latitude (sampling and line lookups only)."""
    def __init__(self, lat0: float):
        self.kx, self.ky = 111320.0 * math.cos(math.radians(lat0)), 110540.0

    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        return lon * self.kx, lat * self.ky

    def ll(self, x: float, y: float) -> tuple[float, float]:
        return y / self.ky, x / self.kx


def point_in_ring(x: float, y: float, ring: list[tuple[float, float]]) -> bool:
    inside, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-300) + xi:
            inside = not inside
        j = i
    return inside


# ---------------------------------------------------------------- inputs

def parse_landmark(s: str) -> dict:
    """NAME:lat,lon:x=PX"""
    try:
        name, ll, xs = s.rsplit(":", 2)
        lat, lon = (float(v) for v in ll.split(","))
        if not xs.startswith("x="):
            raise ValueError
        return {"name": name, "lat": lat, "lon": lon, "x": float(xs[2:])}
    except ValueError:
        sys.exit(f"--landmark must be NAME:lat,lon:x=PIXEL_COLUMN, got {s!r}")


def photo_size(path: Path) -> tuple[int, int]:
    from PIL import Image, ImageOps
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except Exception:
        pass
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)   # columns are measured on the photo as a viewer shows it
        return im.size


def focal_candidates(a, W: int, H: int) -> list[float]:
    if a.f:
        return [a.f]
    if a.hfov:
        return [(W / 2) / math.tan(math.radians(a.hfov / 2))]
    lo, _, hi = a.focal35.partition(":")
    lo, hi = float(lo), float(hi or lo)
    half_diag = math.hypot(W, H) / 2
    steps = 1 if hi == lo else 9
    return [half_diag / (DIAG35 / (lo + (hi - lo) * k / max(1, steps - 1))) for k in range(steps)]


def read_areas(a) -> list[dict]:
    """[{name, kind: polygon|line|box, rings|lines|bbox, bbox}]"""
    out: list[dict] = []

    def box_around(lat: float, lon: float) -> list[float]:
        dlat = a.radius / 110540.0
        dlon = a.radius / (111320.0 * math.cos(math.radians(lat)))
        return [lat - dlat, lon - dlon, lat + dlat, lon + dlon]

    def add_value(name: str, v) -> None:
        if isinstance(v, (list, tuple)) and len(v) >= 2 and all(isinstance(t, (int, float)) for t in v[:2]):
            out.append({"name": name, "kind": "box", "bbox": box_around(float(v[0]), float(v[1]))})
        elif isinstance(v, dict):
            if v.get("bbox"):
                out.append({"name": name, "kind": "box", "bbox": [float(t) for t in v["bbox"]]})
            elif v.get("center") or ("lat" in v and "lon" in v):
                c = v.get("center") or [v["lat"], v["lon"]]
                out.append({"name": name, "kind": "box", "bbox": box_around(float(c[0]), float(c[1]))})

    if a.bbox:
        out.append({"name": "bbox", "kind": "box", "bbox": [float(t) for t in a.bbox.split(",")]})
    if a.board:
        b = json.loads(Path(a.board).read_text(encoding="utf-8"))
        for name, c in (b.get("candidates") or {}).items():
            if c.get("status", "open") != "open":
                continue
            bb = c.get("scan_bbox") or c.get("bbox")
            if bb:
                out.append({"name": name, "kind": "box", "bbox": [float(t) for t in bb]})
            elif c.get("center"):
                add_value(name, c["center"])
    if a.areas:
        d = json.loads(Path(a.areas).read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("type") == "FeatureCollection":
            for i, f in enumerate(d.get("features") or [], 1):
                g, pr = f.get("geometry") or {}, f.get("properties") or {}
                name = str(pr.get("name") or f.get("id") or pr.get("@id") or f"#{i}")
                t, co = g.get("type"), g.get("coordinates")
                if t == "Point":
                    add_value(name, [co[1], co[0]])
                elif t in ("Polygon", "MultiPolygon"):
                    polys = [co] if t == "Polygon" else co
                    rings = [[(p[1], p[0]) for p in poly[0]] for poly in polys]
                    lats = [p[0] for r in rings for p in r]; lons = [p[1] for r in rings for p in r]
                    out.append({"name": name, "kind": "polygon", "rings": rings,
                                "bbox": [min(lats), min(lons), max(lats), max(lons)]})
                elif t in ("LineString", "MultiLineString"):
                    lines = [co] if t == "LineString" else co
                    lines = [[(p[1], p[0]) for p in ln] for ln in lines]
                    lats = [p[0] for ln in lines for p in ln]; lons = [p[1] for ln in lines for p in ln]
                    out.append({"name": name, "kind": "line", "lines": lines,
                                "bbox": [min(lats), min(lons), max(lats), max(lons)]})
        elif isinstance(d, dict):
            for name, v in d.items():
                if not str(name).startswith("_"):
                    add_value(str(name), v)
        elif isinstance(d, list):
            for i, v in enumerate(d, 1):
                if isinstance(v, dict):
                    add_value(str(v.get("name") or f"#{i}"), v)
    if not out:
        sys.exit("No candidate areas: give --board, --areas or --bbox")
    return out


def sample(area: dict, step: float) -> list[tuple[float, float]]:
    s, w, n, e = area["bbox"]
    L = Local((s + n) / 2)
    if area["kind"] == "line":
        pts = []
        for ln in area["lines"]:
            for (la1, lo1), (la2, lo2) in zip(ln, ln[1:]):
                x1, y1 = L.xy(la1, lo1); x2, y2 = L.xy(la2, lo2)
                k = max(1, int(math.hypot(x2 - x1, y2 - y1) / step))
                pts += [L.ll(x1 + (x2 - x1) * i / k, y1 + (y2 - y1) * i / k) for i in range(k)]
        return pts or [((s + n) / 2, (w + e) / 2)]
    x0, y0 = L.xy(s, w); x1, y1 = L.xy(n, e)
    nx, ny = max(1, int((x1 - x0) / step) + 1), max(1, int((y1 - y0) / step) + 1)
    pts = [L.ll(x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny) for i in range(nx) for j in range(ny)]
    if area["kind"] == "polygon":
        rings = [[L.xy(la, lo) for la, lo in r] for r in area["rings"]]
        pts = [p for p in pts if any(point_in_ring(*L.xy(*p), r) for r in rings)] or [((s + n) / 2, (w + e) / 2)]
    return pts


class LineIndex:
    """Nearest line direction for --across / --along (grid of segments, cell = --near)."""
    def __init__(self, path: str, near: float, lat0: float):
        self.L, self.near = Local(lat0), near
        self.cells: dict[tuple[int, int], list] = {}
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        n = 0
        for f in d.get("features") or []:
            g = f.get("geometry") or {}
            lines = [g.get("coordinates")] if g.get("type") == "LineString" else (g.get("coordinates") or []) if g.get("type") == "MultiLineString" else []
            for ln in lines:
                for (lo1, la1), (lo2, la2) in zip(ln, ln[1:]):
                    a, b = self.L.xy(la1, lo1), self.L.xy(la2, lo2)
                    for c in {self._cell(*a), self._cell(*b), self._cell((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)}:
                        self.cells.setdefault(c, []).append((a, b))
                    n += 1
        if not n:
            sys.exit(f"{path}: no LineString features")

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return int(x // self.near), int(y // self.near)

    def direction(self, lat: float, lon: float) -> float | None:
        """Bearing (0–180) of the nearest segment within --near, or None."""
        x, y = self.L.xy(lat, lon)
        cx, cy = self._cell(x, y)
        best, bd = None, self.near
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for (ax, ay), (bx, by) in self.cells.get((cx + i, cy + j), ()):
                    dx, dy = bx - ax, by - ay
                    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy + 1e-12)))
                    dist = math.hypot(ax + t * dx - x, ay + t * dy - y)
                    if dist < bd:
                        bd, best = dist, (math.degrees(math.atan2(dx, dy)) + 360) % 180
        return best


def parse_spec(s: str, default_tol: float) -> tuple[str, float]:
    head, sep, tail = s.rpartition(":")
    if sep and tail.replace(".", "", 1).isdigit():
        return head, float(tail)
    return s, default_tol


# ---------------------------------------------------------------- scoring

def windows(a, lat: float, lon: float, idx: dict) -> list[tuple[float, float]] | None:
    """Allowed heading windows [(centre, half_width)] at this point; [] = unconstrained; None = constraint not applicable here."""
    wins: list[tuple[float, float]] = []
    if a.heading:
        c, t = parse_spec(a.heading, 10.0)
        wins.append((float(c) % 360, t))
    for key, offsets in (("across", (90, 270)), ("along", (0, 180))):
        if key in idx:
            d = idx[key][0].direction(lat, lon)
            if d is None:
                return None
            wins += [((d + o) % 360, idx[key][1]) for o in offsets]
    return wins


def score_point(lat: float, lon: float, lms: list[dict], focals: list[float], cx: float, wins, max_dist: float | None):
    bd = [bearing_dist(lat, lon, m["lat"], m["lon"]) for m in lms]
    if max_dist and any(d > max_dist for _, d in bd):
        return None
    best = None
    for f in focals:
        hs = [(b - math.degrees(math.atan((m["x"] - cx) / f))) % 360 for (b, _), m in zip(bd, lms)]
        h0 = circ_mean(hs)
        if wins:   # heading must lie in one of the windows: take the closest allowed heading to the landmarks' optimum
            cands = []
            for c, t in wins:
                dv = wrap(h0 - c)
                cands.append((c + max(-t, min(t, dv))) % 360)
        else:
            cands = [h0]
        for h in cands:
            rms = math.sqrt(sum(wrap(hi - h) ** 2 for hi in hs) / len(hs))
            if best is None or rms < best[0]:
                best = (rms, h, f, [round(d) for _, d in bd])
    return best


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--landmark", action="append", required=True, help="NAME:lat,lon:x=PIXEL_COLUMN (upright photo), repeatable")
    ap.add_argument("--photo", type=Path, help="photo, for its size (EXIF orientation applied)")
    ap.add_argument("--size", help="W,H in pixels instead of --photo")
    ap.add_argument("--focal35", default="26", help="35 mm-equivalent focal length or range LO:HI (default 26, phone main camera)")
    ap.add_argument("--f", type=float, help="focal length in pixels (overrides --focal35)")
    ap.add_argument("--hfov", type=float, help="horizontal field of view in degrees (overrides --focal35)")
    ap.add_argument("--heading", help="DEG[:TOL] known camera heading (default TOL 10)")
    ap.add_argument("--across", help="FILE.geojson[:TOL] camera looks across the nearest line (default TOL 15)")
    ap.add_argument("--along", help="FILE.geojson[:TOL] camera looks along the nearest line (default TOL 15)")
    ap.add_argument("--near", type=float, default=300, help="--across/--along: nearest line within this many metres (default 300)")
    ap.add_argument("--board", help="board.json: open candidates with a bbox are the areas")
    ap.add_argument("--areas", help="areas file (GeoJSON or name → point/bbox JSON)")
    ap.add_argument("--bbox", help="S,W,N,E one area")
    ap.add_argument("--radius", type=float, default=150, help="extent around point areas, m (default 150)")
    ap.add_argument("--step", type=float, default=20, help="sampling step, m (default 20)")
    ap.add_argument("--max-points", type=int, default=4000, help="per area; the step grows to stay under it")
    ap.add_argument("--tol", type=float, default=1.5, help="angular residual that still fits, degrees (default 1.5)")
    ap.add_argument("--max-dist", type=float, help="landmarks farther than this from a point (m) count as not visible")
    ap.add_argument("--out", type=Path, default=Path("landmark_filter.json"))
    ap.add_argument("--geojson", type=Path, help="points that fit, for maps and evidence")
    ap.add_argument("--apply", action="store_true", help="with --board: record a computed clue and evidence on the board")
    ap.add_argument("--lr-fit", type=float, default=5.0, help="--apply: likelihood ratio for areas that fit (default 5)")
    ap.add_argument("--lr-nofit", type=float, default=0.1, help="--apply: likelihood ratio for areas with no fit (default 0.1)")
    a = ap.parse_args()

    lms = [parse_landmark(s) for s in a.landmark]
    if a.photo:
        W, H = photo_size(a.photo)
    elif a.size:
        W, H = (int(v) for v in a.size.split(","))
    else:
        sys.exit("Give --photo or --size W,H")
    if len(lms) == 1 and not (a.heading or a.across or a.along):
        sys.exit("One landmark fits every point at some heading: add a second landmark, or a heading constraint "
                 "(--heading, --across, --along)")
    if a.apply and not a.board:
        sys.exit("--apply needs --board")
    focals = focal_candidates(a, W, H)
    cx = W / 2
    areas = read_areas(a)
    lat0 = sum((ar["bbox"][0] + ar["bbox"][2]) / 2 for ar in areas) / len(areas)
    idx = {}
    for key in ("across", "along"):
        v = getattr(a, key)
        if v:
            path, tol = parse_spec(v, 15.0)
            idx[key] = (LineIndex(path, a.near, lat0), tol)

    rows, fit_feats = [], []
    for ar in areas:
        step = a.step
        pts = sample(ar, step)
        while len(pts) > a.max_points:
            step *= 1.5
            pts = sample(ar, step)
        n_ok = n_eval = 0
        best = None
        for lat, lon in pts:
            wins = windows(a, lat, lon, idx)
            if wins is None:
                continue
            r = score_point(lat, lon, lms, focals, cx, wins, a.max_dist)
            if r is None:
                continue
            n_eval += 1
            rms, h, f, dists = r
            if rms <= a.tol:
                n_ok += 1
                fit_feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
                                  "properties": {"area": ar["name"], "residual_deg": round(rms, 2), "heading": round(h, 1), "f_px": round(f)}})
            if best is None or rms < best["residual_deg"]:
                best = {"residual_deg": round(rms, 2), "at": [round(lat, 6), round(lon, 6)], "heading": round(h, 1),
                        "f_px": round(f), "dist_m": dists}
        if best is None:
            verdict = "not tested"   # no point had the line nearby / landmarks within --max-dist
        elif n_ok:
            verdict = "fits"
        elif best["residual_deg"] <= 3 * a.tol:
            verdict = "marginal"
        else:
            verdict = "no fit"
        rows.append({"area": ar["name"], "verdict": verdict, "fit_share": round(n_ok / n_eval, 3) if n_eval else 0.0,
                     "points": len(pts), "evaluated": n_eval, "step_m": round(step), "bbox": [round(v, 6) for v in ar["bbox"]],
                     "best": best})

    order = {"fits": 0, "marginal": 1, "no fit": 2, "not tested": 3}
    rows.sort(key=lambda r: (order[r["verdict"]], -r["fit_share"], (r["best"] or {}).get("residual_deg", 1e9)))
    res = {"landmarks": lms, "image_size": [W, H], "focal_px": [round(f) for f in focals], "tol_deg": a.tol,
           "constraints": {k: getattr(a, k) for k in ("heading", "across", "along") if getattr(a, k)},
           "areas": rows}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.geojson:
        a.geojson.write_text(json.dumps({"type": "FeatureCollection", "features": fit_feats}, ensure_ascii=False), encoding="utf-8")

    fr = f"{focals[0]:.0f}" if len(focals) == 1 else f"{focals[0]:.0f}–{focals[-1]:.0f}"
    print(f"{len(lms)} landmark(s), image {W}×{H}, f {fr} px, tol {a.tol}°; {len(rows)} areas")
    print(f"{'verdict':<11}{'fit':>6}  {'best °':>7}  {'heading':>7}  {'f px':>6}  best point            area")
    for r in rows:
        b = r["best"] or {}
        at = f"{b['at'][0]:.5f},{b['at'][1]:.5f}" if b else "-"
        print(f"{r['verdict']:<11}{r['fit_share']:>6.0%}  {b.get('residual_deg', '-'):>7}  {b.get('heading', '-'):>7}  "
              f"{b.get('f_px', '-'):>6}  {at:<21} {r['area']}")
    print(f"-> {a.out}" + (f", {a.geojson} ({len(fit_feats)} points)" if a.geojson else ""))
    fits = [r for r in rows if r["verdict"] == "fits"]
    nofit = [r for r in rows if r["verdict"] == "no fit"]
    untested = sum(r["verdict"] == "not tested" for r in rows)
    print(f"{len(fits)} fit, {sum(r['verdict'] == 'marginal' for r in rows)} marginal, {len(nofit)} no fit"
          + (f", {untested} not tested (no line within --near, or landmarks beyond --max-dist)" if untested else "") + ". "
          "A fit is only 'geometrically possible': confirm with Street View or pose.py. A no-fit is only as good as the landmark's identity and x.")

    if a.board:
        names = ", ".join(m["name"] for m in lms)
        clue_text = f"landmark bearing filter: {names} at x={','.join(str(int(m['x'])) for m in lms)}"
        if a.apply:
            board_py = Path(os.environ.get("CLAUDE_SKILL_DIR", "")) / "scripts" / "board.py"
            if not board_py.is_file():
                sys.exit("--apply: geo-sleuth's board.py not found (run through the geo launcher)")
            uv = os.environ.get("UV") or "uv"
            run = lambda *args: subprocess.run([uv, "run", str(board_py), *args], text=True, capture_output=True,
                                               encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
            r = run("clue", clue_text, "--kind", "infra", "--status", "computed", "--file", str(a.out.resolve()))
            print(r.stdout.strip() or r.stderr.strip())
            kid = (r.stdout.split()[0] if r.returncode == 0 and r.stdout.startswith("K") else None)
            if not kid:
                return 1
            ev = [f"--for={x['area']}:{a.lr_fit:g}" for x in fits] + [f"--against={x['area']}:{a.lr_nofit:g}" for x in nofit]
            if ev:
                r = run("evidence", "--clue", kid, *ev, "--why", f"landmark bearing filter, tol {a.tol}°",
                        "--file", str(a.out.resolve()), "--command", " ".join(sys.argv))
                print(r.stdout.strip() or r.stderr.strip())
            if nofit:
                print("To exclude a no-fit area (only when the landmark's identity is confirmed):")
                for x in nofit[:5]:
                    s, w, n, e = x["bbox"]
                    print(f'  geo board exclude "{x["area"]}" --clue {kid} --computed {a.out} --covers "{s},{w}:{n},{e}" '
                          f'--why "no point puts {names} at the observed angle (best {x["best"]["residual_deg"]}°)"')
        else:
            print(f'Record it: geo board clue "{clue_text}" --kind infra --status computed --file {a.out}, then evidence '
                  f"(--for fits, --against no fit), or rerun with --apply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
