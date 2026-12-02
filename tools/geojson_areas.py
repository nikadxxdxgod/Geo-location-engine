"""GeoJSON-ის პოლიგონები ფართობის მიხედვით: ფართობი (ჰა), ცენტრი, სახელი. გამოყენება: geojson_areas.py file.geojson [--top N] [--out points.json]"""
import json, math, sys
path = sys.argv[1]
top = int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else 25
g = json.load(open(path, encoding="utf-8"))
rows = []
for f in g["features"]:
    geom = f["geometry"]; t = geom["type"]; c = geom["coordinates"]
    ring = c[0] if t == "Polygon" else c[0][0] if t == "MultiPolygon" else c
    lat = sum(p[1] for p in ring) / len(ring); lon = sum(p[0] for p in ring) / len(ring)
    kx, ky = 111320 * math.cos(math.radians(lat)), 110540
    a = abs(sum(x1 * kx * y2 * ky - x2 * kx * y1 * ky for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))) / 2
    p = f.get("properties", {})
    rows.append((a, lat, lon, p.get("name") or p.get("tags", {}).get("name") or str(p.get("id", ""))))
rows.sort(reverse=True)
print(len(rows), "features")
for i, (a, lat, lon, n) in enumerate(rows[:top], 1):
    print(f"{i:2d} {a / 1e4:7.1f} ha  {lat:.5f},{lon:.5f}  {n}")
if "--out" in sys.argv:
    out = {f"{i}_{(n or 'yard')[:30]}": [round(lat, 6), round(lon, 6)] for i, (a, lat, lon, n) in enumerate(rows[:top], 1)}
    json.dump(out, open(sys.argv[sys.argv.index("--out") + 1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
