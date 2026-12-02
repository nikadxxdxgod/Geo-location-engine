"""Camera search from several towers whose identity is NOT known yet.

The photo shows several tall buildings at known pixel columns (--x). For camera points around dense track
cells and a range of focal lengths, check whether some OSM tall buildings sit at bearings that explain all
of them at once (one shared heading). Weak alone in a dense city: many places match. When the landmarks
are identified, use landmark_filter.py instead.

Usage: tower_match.py rails.geojson tall.geojson --x 303,376,437 --width 1536 [--top 20] [--out cams.json]
"""
import json, math, sys
from collections import defaultdict

a = sys.argv
rails, tall = a[1], a[2]
xs = [float(v) for v in a[a.index("--x") + 1].split(",")]
W = float(a[a.index("--width") + 1]) if "--width" in a else 1536
TOP = int(a[a.index("--top") + 1]) if "--top" in a else 20
TOL = float(a[a.index("--tol") + 1]) if "--tol" in a else 0.6
MINTR = int(a[a.index("--min-tracks") + 1]) if "--min-tracks" in a else 4

_g0 = json.load(open(rails, encoding="utf-8"))
_lats = [p[1] for f in _g0["features"] if f["geometry"]["type"] == "LineString" for p in f["geometry"]["coordinates"]]
LAT0 = sum(_lats) / len(_lats) if _lats else 0.0   # local metres around the data's own latitude
KX, KY = 111320 * math.cos(math.radians(LAT0)), 110540


def brg_dist(c, p):
    dx, dy = (p[1] - c[1]) * KX, (p[0] - c[0]) * KY
    return (math.degrees(math.atan2(dx, dy)) + 360) % 360, math.hypot(dx, dy)


# 1) კამერის წერტილები: უჯრები, სადაც ≥ MINTR ლიანდაგია, + 50 მ-იანი წანაცვლებები 8 მხარეს
g = json.load(open(rails, encoding="utf-8"))
CELL = 60.0
cells = defaultdict(set)
for i, f in enumerate(g["features"]):
    if f["geometry"]["type"] != "LineString":
        continue
    pts = f["geometry"]["coordinates"]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        d = math.hypot((x2 - x1) * KX, (y2 - y1) * KY)
        n = max(1, int(d / 10))
        for k in range(n + 1):
            x = x1 + (x2 - x1) * k / n; y = y1 + (y2 - y1) * k / n
            cells[(int(x * KX // CELL), int(y * KY // CELL))].add(i)
cams = set()
for (cx, cy), s in cells.items():
    if len(s) < MINTR:
        continue
    lon0, lat0 = (cx + .5) * CELL / KX, (cy + .5) * CELL / KY
    for ang in range(0, 360, 45):
        for r in (0, 50, 90):
            lat = lat0 + r * math.cos(math.radians(ang)) / KY
            lon = lon0 + r * math.sin(math.radians(ang)) / KX
            cams.add((round(lat, 5), round(lon, 5)))
cams = sorted(cams)

# 2) მაღალი შენობები
t = json.load(open(tall, encoding="utf-8"))
towers = []
for f in t["features"]:
    p = f.get("properties", {}); tg = p.get("tags", p)
    c = f["geometry"]["coordinates"]; ring = c[0] if f["geometry"]["type"] == "Polygon" else c
    if not isinstance(ring[0], list):
        continue
    lat = sum(q[1] for q in ring) / len(ring); lon = sum(q[0] for q in ring) / len(ring)
    towers.append((lat, lon, int(tg.get("building:levels", 0)), tg.get("name", "")))

# 3) ძებნა: ფოკუსი (px) — 26 მმ (≈53° ჰორიზ.) ... 2x ზუმი
results = []
for fpx in (1300, 1540, 1900, 2300, 3080):
    rel = [math.degrees(math.atan((x - W / 2) / fpx)) for x in xs]
    for c in cams:
        bd = [(brg_dist(c, (tw[0], tw[1])), tw) for tw in towers]
        bd = [((b, d), tw) for (b, d), tw in bd if 150 < d < 6000]
        for (b0, d0), tw0 in bd:                     # tw0 = პირველი კოშკი
            heading = (b0 - rel[0]) % 360
            used, err, names = [tw0], 0.0, [tw0]
            ok = True
            for r in rel[1:]:
                want = (heading + r) % 360
                best = None
                for (b, d), tw in bd:
                    if tw in used:
                        continue
                    e = abs((b - want + 180) % 360 - 180)
                    if e <= TOL and (best is None or e < best[0]):
                        best = (e, tw)
                if not best:
                    ok = False; break
                used.append(best[1]); err += best[0]
            if ok:
                results.append((err, fpx, c, round(heading, 1), [f"{u[3] or '?'}({u[2]}lv)" for u in used]))
results.sort(key=lambda r: r[0])
print(f"{len(cams)} camera points, {len(towers)} towers, {len(results)} matches")
seen = set()
shown = []
for r in results:
    key = (round(r[2][0], 3), round(r[2][1], 3), r[1])
    if key in seen:
        continue
    seen.add(key); shown.append(r)
    print(f"err {r[0]:.2f}°  f={r[1]}  cam {r[2][0]:.5f},{r[2][1]:.5f}  heading {r[3]}°  {' | '.join(r[4])}")
    if len(shown) >= TOP:
        break
if "--out" in a:
    json.dump({f"C{i+1}_f{r[1]}_h{int(r[3])}": list(r[2]) for i, r in enumerate(shown)},
              open(a[a.index("--out") + 1], "w", encoding="utf-8"), indent=1)
