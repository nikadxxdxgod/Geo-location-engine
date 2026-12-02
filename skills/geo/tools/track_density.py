"""Where many tracks (or other lines) run side by side: rail yards, depots, multi-lane interchanges.

Samples every GeoJSON line every 10 m, counts how many different lines cross each grid cell (--cell, default
60 m), keeps cells with at least --min lines (default 6) and groups neighbouring dense cells.
OSM's landuse=railway is incomplete in many cities; this finds yards from the tracks themselves.

Usage: track_density.py rails.geojson [--min 6] [--cell 60] [--out yards.json]
--out writes {"Y1": {"center": [lat, lon], "bbox": [s, w, n, e], "cells": n, "max_tracks": m}, …}, which
board.py add --from and landmark_filter.py --areas read directly.
"""
import json, math, sys
from collections import defaultdict
a = sys.argv
path = a[1]
MIN = int(a[a.index("--min") + 1]) if "--min" in a else 6
CELL = float(a[a.index("--cell") + 1]) if "--cell" in a else 60.0
g = json.load(open(path, encoding="utf-8"))
_lats = [p[1] for f in g["features"] if f["geometry"]["type"] == "LineString" for p in f["geometry"]["coordinates"]]
lat0 = sum(_lats) / len(_lats) if _lats else 0.0   # local metres around the data's own latitude
kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
cells = defaultdict(set)
for i, f in enumerate(g["features"]):
    if f["geometry"]["type"] != "LineString":
        continue
    pts = f["geometry"]["coordinates"]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        d = math.hypot((x2 - x1) * kx, (y2 - y1) * ky)
        n = max(1, int(d / 10))
        for k in range(n + 1):
            x = x1 + (x2 - x1) * k / n; y = y1 + (y2 - y1) * k / n
            cells[(int(x * kx // CELL), int(y * ky // CELL))].add(i)
dense = {c: len(s) for c, s in cells.items() if len(s) >= MIN}
# group neighbouring dense cells
seen, groups = set(), []
for c in dense:
    if c in seen:
        continue
    stack, grp = [c], []
    seen.add(c)
    while stack:
        cx, cy = stack.pop(); grp.append((cx, cy))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nb = (cx + dx, cy + dy)
                if nb in dense and nb not in seen:
                    seen.add(nb); stack.append(nb)
    groups.append(grp)
rows = []
for grp in groups:
    lon = sum((cx + .5) * CELL / kx for cx, cy in grp) / len(grp)
    lat = sum((cy + .5) * CELL / ky for cx, cy in grp) / len(grp)
    xs = [cx for cx, _ in grp]; ys = [cy for _, cy in grp]
    ext = round(max(max(xs) - min(xs) + 1, max(ys) - min(ys) + 1) * CELL)
    bbox = [min(ys) * CELL / ky, min(xs) * CELL / kx, (max(ys) + 1) * CELL / ky, (max(xs) + 1) * CELL / kx]
    rows.append((len(grp), max(dense[c] for c in grp), lat, lon, ext, bbox))
rows.sort(reverse=True)
print(f"{len(dense)} cells with >= {MIN} tracks, {len(rows)} groups")
print(" #  cells  max_tracks  center               extent_m")
for i, (n, mx, lat, lon, ext, bb) in enumerate(rows, 1):
    print(f"{i:2d}  {n:5d}  {mx:10d}  {lat:.5f},{lon:.5f}  {ext}")
if "--out" in a:
    json.dump({f"Y{i}": {"center": [round(lat, 6), round(lon, 6)], "bbox": [round(v, 6) for v in bb], "cells": n, "max_tracks": mx}
               for i, (n, mx, lat, lon, ext, bb) in enumerate(rows, 1)},
              open(a[a.index("--out") + 1], "w", encoding="utf-8"), indent=1)
