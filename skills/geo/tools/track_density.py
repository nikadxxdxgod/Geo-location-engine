"""სად დგას ბევრი ლიანდაგი პარალელურად: GeoJSON-ის ხაზებს 10 მ-ში ერთხელ ვზომავთ, 60 მ-იან უჯრაში ვითვლით
რამდენი განსხვავებული ხაზი გადის, მერე მეზობელ „მკვრივ“ უჯრებს ვაჯგუფებთ.
გამოყენება: track_density.py rails.geojson [--min 6] [--cell 60] [--out yards.json]"""
import json, math, sys
from collections import defaultdict
a = sys.argv
path = a[1]
MIN = int(a[a.index("--min") + 1]) if "--min" in a else 6
CELL = float(a[a.index("--cell") + 1]) if "--cell" in a else 60.0
g = json.load(open(path, encoding="utf-8"))
lat0 = 41.72; kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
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
# მეზობელი მკვრივი უჯრების დაჯგუფება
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
    rows.append((len(grp), max(dense[c] for c in grp), lat, lon, ext))
rows.sort(reverse=True)
print(f"{len(dense)} cells with >= {MIN} tracks, {len(rows)} groups")
print(" #  cells  max_tracks  center               extent_m")
for i, (n, mx, lat, lon, ext) in enumerate(rows, 1):
    print(f"{i:2d}  {n:5d}  {mx:10d}  {lat:.5f},{lon:.5f}  {ext}")
if "--out" in a:
    json.dump({f"Y{i}": [round(lat, 6), round(lon, 6)] for i, (n, mx, lat, lon, ext) in enumerate(rows, 1)},
              open(a[a.index("--out") + 1], "w", encoding="utf-8"), indent=1)
