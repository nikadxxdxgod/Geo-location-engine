# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Facades that face open space: candidate targets for street-view matching of a building photo.

When a photo shows a whole facade, the camera stood far enough away to fit it in the frame (a 20 m facade
with a phone's main camera: roughly 25–30 m). Such a view exists only where the facade faces a square, a
wide street, a park or water. This script keeps only those facades, so street-view matching renders a few
hundred aimed views instead of sweeping every street in every direction.

For every building outline edge longer than --min-edge, it looks out along the edge's outward normal (at
the middle and at the quarters of the edge) and keeps the edge when no other building stands within
--depth metres. Optional: --roads keeps only facades whose open side reaches a street, square or path
within --depth (otherwise backyards count as open space too); --levels LO:HI keeps buildings whose
building:levels tag is in range (untagged buildings are kept unless --require-levels).

  facade_targets.py buildings.geojson --roads streets.geojson --depth 22 --levels 4:8 --out facades.json
  gsv targets --points facades.json --per 2 --max-dist 60 --out sv/facades.index.json
  match rank --query photo.jpg --query-box <facade box> --items sv/facades.index.json --render gsv ...

Input: GeoJSON with building polygons, e.g. `osm_local geom '["building"]' --bbox …` or `osm geom`.
Output: {name: [lat, lon]} at the facade midpoints (gsv targets / board add --from read it), and
<out>.meta.json with each facade's outward bearing, length and levels.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


def ring_area(r):
    return sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1)) / 2


def inside(x, y, ring) -> bool:
    c, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]; xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-300) + xi:
            c = not c
        j = i
    return c


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("buildings", type=Path)
    ap.add_argument("--depth", type=float, default=22, help="open space in front of the facade, m (default 22)")
    ap.add_argument("--min-edge", type=float, default=10, help="shortest facade edge, m (default 10)")
    ap.add_argument("--roads", type=Path, help="GeoJSON of streets/squares/paths (e.g. osm geom '[\"highway\"]'): the open side must reach one")
    ap.add_argument("--levels", help="LO:HI building:levels range")
    ap.add_argument("--require-levels", action="store_true", help="drop buildings without building:levels")
    ap.add_argument("--out", type=Path, default=Path("facades.json"))
    a = ap.parse_args()

    feats = json.loads(a.buildings.read_text(encoding="utf-8")).get("features") or []
    polys = []   # (id, tags, outer ring in lon/lat)
    for i, f in enumerate(feats):
        g, pr = f.get("geometry") or {}, f.get("properties") or {}
        if g.get("type") == "Polygon":
            rings = [g["coordinates"][0]]
        elif g.get("type") == "MultiPolygon":
            rings = [p[0] for p in g["coordinates"]]
        else:
            continue
        for r in rings:
            if len(r) >= 4:
                polys.append((str(f.get("id") or pr.get("@id") or f"#{i}"), pr, r))
    if not polys:
        sys.exit(f"{a.buildings}: no building polygons")
    lat0 = sum(p[2][0][1] for p in polys) / len(polys)
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540.0
    xy = [[(lo * kx, la * ky) for lo, la in r] for _, _, r in polys]
    cell = max(a.depth, 20.0)
    grid: dict[tuple[int, int], list[int]] = {}
    for idx, r in enumerate(xy):
        xs, ys = [p[0] for p in r], [p[1] for p in r]
        for cx in range(int(min(xs) // cell), int(max(xs) // cell) + 1):
            for cy in range(int(min(ys) // cell), int(max(ys) // cell) + 1):
                grid.setdefault((cx, cy), []).append(idx)

    road_cells: dict[tuple[int, int], list] = {}
    if a.roads:
        for f in json.loads(a.roads.read_text(encoding="utf-8")).get("features") or []:
            g = f.get("geometry") or {}
            t, co = g.get("type"), g.get("coordinates")
            lines = [co] if t == "LineString" else co if t == "MultiLineString" else [co[0]] if t == "Polygon" else []
            for ln in lines:
                pts = [(lo * kx, la * ky) for lo, la in ln]
                for p1, p2 in zip(pts, pts[1:]):
                    for c in {(int(p1[0] // cell), int(p1[1] // cell)), (int(p2[0] // cell), int(p2[1] // cell))}:
                        road_cells.setdefault(c, []).append((p1, p2))

    def near_road(x, y, tol=6.0) -> bool:
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for (ax, ay), (bx, by) in road_cells.get((int(x // cell) + i, int(y // cell) + j), ()):
                    dx, dy = bx - ax, by - ay
                    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy + 1e-12)))
                    if math.hypot(ax + t * dx - x, ay + t * dy - y) <= tol:
                        return True
        return False

    def blocked(x, y, own) -> bool:
        for idx in grid.get((int(x // cell), int(y // cell)), ()):
            if idx != own and inside(x, y, xy[idx]):
                return True
        return False

    lo_lv, hi_lv = (float(v) for v in a.levels.split(":")) if a.levels else (None, None)
    out, meta = {}, {}
    for idx, (oid, tags, _) in enumerate(polys):
        lv = tags.get("building:levels")
        try:
            lv = float(str(lv).split(";")[0]) if lv is not None else None
        except ValueError:
            lv = None
        if a.levels and (lv is None and a.require_levels or lv is not None and not lo_lv <= lv <= hi_lv):
            continue
        r = xy[idx]
        ccw = ring_area(r) > 0
        for k in range(len(r) - 1):
            (x1, y1), (x2, y2) = r[k], r[k + 1]
            L = math.hypot(x2 - x1, y2 - y1)
            if L < a.min_edge:
                continue
            ux, uy = (x2 - x1) / L, (y2 - y1) / L
            nx, ny = (uy, -ux) if ccw else (-uy, ux)          # outward normal
            ok = True
            for t in (0.25, 0.5, 0.75):
                bx, by = x1 + (x2 - x1) * t + nx * 1.5, y1 + (y2 - y1) * t + ny * 1.5
                if inside(bx, by, r):                        # concave corner: the normal points inwards
                    ok = False; break
                for d in range(3, int(a.depth) + 1, 3):
                    if blocked(bx + nx * d, by + ny * d, idx):
                        ok = False; break
                if not ok:
                    break
            if not ok:
                continue
            if road_cells:   # the open side must reach a street or square, not a backyard
                cx0, cy0 = (x1 + x2) / 2 + nx * 1.5, (y1 + y2) / 2 + ny * 1.5
                if not any(near_road(cx0 + nx * d, cy0 + ny * d) for d in range(0, int(a.depth) + 1, 3)):
                    continue
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            name = f"{tags.get('name') or tags.get('addr:street', '')} {oid} e{k}".strip()
            out[name] = [round(my / ky, 6), round(mx / kx, 6)]
            meta[name] = {"facing": round((math.degrees(math.atan2(nx, ny)) + 360) % 360), "length_m": round(L),
                          "levels": lv, "building": oid}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    a.out.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{len(polys)} buildings -> {len(out)} facades facing ≥{a.depth:g} m of open space -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
