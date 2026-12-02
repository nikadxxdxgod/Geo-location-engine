# /// script
# requires-python = ">=3.10"
# dependencies = ["osmium>=4"]
# ///
"""Local OpenStreetMap: download a country extract once, then query it in seconds instead of Overpass.

  fetch  <region>      download <region>-latest.osm.pbf from Geofabrik (region = ISO code like PT, or a
                       Geofabrik id like portugal / bayern / us/california), MD5-checked
  build  <region>      turn the .pbf into a SQLite database (R*Tree + tag-key index, Geofabrik boundary);
                       ~4-5x the .pbf size; the .pbf is removed afterwards (--keep-pbf keeps it)
  boundary <region>    store/refresh the Geofabrik boundary in an existing database (coverage check)
  status               local regions: date, size, bbox
  geom   FILTER        GeoJSON, same format as `osm.py geom` (+ multipolygon relations as polygons)
  find   FILTER        {name or id: [lat, lon]} (centroids), same as `osm.py find`
  near   --a F --b F --within M [--c F --within-c M]   A features with a B (and C) within M metres

FILTER uses Overpass tag-filter syntax: ["k"] [!"k"] ["k"="v"] ["k"!="v"] ["k"~"re"] ["k"!~"re"] ["k"~"re",i] [~"key-re"~"value-re"]
Area: --bbox s,w,n,e (or --region <id> for the whole region). The region is picked automatically when one
local region contains the bbox; otherwise use osm.py (Overpass).

Data folder: $GEO_DATA_DIR, else %LOCALAPPDATA%\\geo-engine (Windows) or ~/.cache/geo-engine.
Data © OpenStreetMap contributors (ODbL); extracts by Geofabrik GmbH.

Examples:
  osm_local.py fetch PT && osm_local.py build PT          (any ISO code or Geofabrik id: japan, us/california, bayern)
  osm_local.py geom '["railway"~"^(rail|light_rail)$"]' --bbox 38.69,-9.23,38.80,-9.09 --out rails.geojson
  osm_local.py find '["building"]["building:levels"~"^[2-9][0-9]$"]' --bbox 38.70,-9.20,38.78,-9.10 --out tall.json
  osm_local.py near --a '["amenity"="place_of_worship"]' --b '["waterway"="river"]' --within 150 --bbox ...
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time
import urllib.request
from array import array
from pathlib import Path

INDEX_URL = "https://download.geofabrik.de/index-v1-nogeom.json"
UA = "geo-engine/0.1 (+https://github.com/nikadxxdxgod/Geo-location-engine)"
# keys not put in the key index (noisy or huge); filters on them still work, just via a bbox scan
NOINDEX = re.compile(r"^(addr:|source|name:|alt_name|old_name|official_name|int_name|note|fixme|FIXME|created_by|"
                     r"wikidata|wikipedia|website|url|phone|email|opening_hours|description|check_date|start_date|"
                     r"ref:|is_in|survey|image|contact:|mapillary)")
DROP_ONLY = {"created_by", "source", "note", "fixme", "FIXME"}   # a node with only these tags is skipped
AREA_KEYS = {"building", "landuse", "leisure", "amenity", "area", "place", "man_made", "military", "aeroway",
             "tourism", "historic", "shop", "office", "boundary", "building:part", "railway", "public_transport"}
AREA_NATURAL_LINEAR = {"coastline", "tree_row", "cliff", "ridge", "arete", "valley"}
SCALE = 1e7


# ---------- data folder and regions ----------

def data_dir() -> Path:
    if os.environ.get("GEO_DATA_DIR"):
        d = Path(os.environ["GEO_DATA_DIR"])
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        d = Path(os.environ["LOCALAPPDATA"]) / "geo-engine"
    else:
        d = Path.home() / ".cache" / "geo-engine"
    d = d / "osm"
    d.mkdir(parents=True, exist_ok=True)
    return d


def http_get(url: str, dest: Path | None = None) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        if dest is None:
            return r.read()
        total = int(r.headers.get("Content-Length") or 0)
        done, t0, last = 0, time.time(), 0.0
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if time.time() - last > 5:
                    last = time.time()
                    pct = f"{100 * done / total:.0f}%" if total else ""
                    print(f"  {done / 1e6:.0f} MB {pct} ({done / 1e6 / max(time.time() - t0, 1e-3):.1f} MB/s)", file=sys.stderr)
        tmp.replace(dest)
        return None


def resolve_region(name: str) -> dict:
    """ISO code (GE, PT) or Geofabrik id (georgia, bayern, us/california) → index entry."""
    cache = data_dir() / "geofabrik-index.json"
    if not cache.exists() or time.time() - cache.stat().st_mtime > 7 * 86400:
        cache.write_bytes(http_get(INDEX_URL))
    feats = [f["properties"] for f in json.loads(cache.read_text(encoding="utf-8"))["features"]]
    key = name.strip().lower()
    for p in feats:                                   # exact id first ("georgia" = the country, not "us/georgia")
        if p["id"].lower() == key:
            return p
    if len(key) == 2:
        for p in feats:
            if key.upper() in [c.upper() for c in p.get("iso3166-1:alpha2", [])]:
                return p
    for p in feats:
        if p.get("name", "").lower() == key:
            return p
    for p in feats:
        if p["id"].lower().endswith("/" + key):
            return p
    sys.exit(f"unknown region \"{name}\": use an ISO code (PT) or a Geofabrik id (see {INDEX_URL})")


def region_polygon(region_id: str) -> list:
    """Geofabrik's extract boundary for a region: list of polygons, each a list of rings [[lon, lat], …]."""
    cache = data_dir() / "geofabrik-index-geom.json"
    if not cache.exists() or time.time() - cache.stat().st_mtime > 30 * 86400:
        cache.write_bytes(http_get(INDEX_URL.replace("-nogeom", "")))
    for f in json.loads(cache.read_text(encoding="utf-8"))["features"]:
        if f["properties"]["id"] == region_id and f.get("geometry"):
            g = f["geometry"]
            return g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    return []


def _in_ring(lon: float, lat: float, ring) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def covers(meta: dict, bbox) -> bool:
    """True if the whole bbox (corners, edge midpoints, centre) lies inside the region's extract boundary."""
    s, w, n, e = bbox
    pts = [(w, s), (w, n), (e, s), (e, n), ((w + e) / 2, s), ((w + e) / 2, n), (w, (s + n) / 2), (e, (s + n) / 2),
           ((w + e) / 2, (s + n) / 2)]
    polys = json.loads(meta["poly"]) if meta.get("poly") else None
    if not polys:                                       # old database without a boundary: bbox only
        S, W, N, E = meta["bbox"]
        return S <= s and W <= w and N >= n and E >= e
    return all(any(_in_ring(x, y, poly[0]) and not any(_in_ring(x, y, h) for h in poly[1:]) for poly in polys)
               for x, y in pts)


def slug(p: dict) -> str:
    return p["id"].replace("/", "_")


def db_path(region_slug: str) -> Path:
    return data_dir() / f"{region_slug}.sqlite"


# ---------- fetch / build ----------

def cmd_fetch(a) -> None:
    p = resolve_region(a.region)
    url = p["urls"]["pbf"]
    dest = data_dir() / f"{slug(p)}.osm.pbf"
    print(f"{p['name']} ({p['id']}): {url}", file=sys.stderr)
    http_get(url, dest)
    want = http_get(url + ".md5").decode().split()[0]
    h = hashlib.md5()
    with open(dest, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != want:
        dest.unlink()
        sys.exit(f"MD5 mismatch for {dest.name}: download removed, try again")
    print(f"{dest} ({dest.stat().st_size / 1e6:.0f} MB, MD5 ok). Next: osm_local.py build {a.region}")


def pack_line(coords) -> bytes:
    return array("i", [v for lon, lat in coords for v in (round(lon * SCALE), round(lat * SCALE))]).tobytes()


def pack_rings(rings) -> bytes:
    head = [len(rings)] + [len(r) for r in rings]
    return array("i", head + [v for r in rings for lon, lat in r for v in (round(lon * SCALE), round(lat * SCALE))]).tobytes()


def is_area_way(tags: dict) -> bool:
    if tags.get("area") == "no":
        return False
    if tags.get("area") == "yes" or any(k in tags for k in AREA_KEYS if k not in ("railway", "public_transport")):
        return True
    if tags.get("railway") == "platform" or tags.get("public_transport") == "platform":
        return True
    nat = tags.get("natural")
    if nat and nat not in AREA_NATURAL_LINEAR:
        return True
    return tags.get("waterway") in ("riverbank", "dock") or tags.get("water") is not None


def cmd_build(a) -> None:
    import osmium
    p = resolve_region(a.region)
    pbf = data_dir() / f"{slug(p)}.osm.pbf"
    if not pbf.exists():
        sys.exit(f"{pbf} missing: run osm_local.py fetch {a.region} first")
    out = db_path(slug(p))
    tmp = out.with_suffix(".building")
    if tmp.exists():
        tmp.unlink()
    db = sqlite3.connect(tmp)
    db.executescript("""
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE feat(fid INTEGER PRIMARY KEY, osm TEXT, kind INTEGER, tags TEXT, geom BLOB);
        CREATE VIRTUAL TABLE feat_rt USING rtree(fid, minlon, maxlon, minlat, maxlat);
        CREATE TABLE keyidx(key TEXT, fid INTEGER);
    """)
    t0 = time.time()
    fid = 0
    feats, rts, keys = [], [], []
    counts = {"node": 0, "way": 0, "relation-area": 0}
    bb = [180.0, -180.0, 90.0, -90.0]

    def flush():
        db.executemany("INSERT INTO feat VALUES (?,?,?,?,?)", feats)
        db.executemany("INSERT INTO feat_rt VALUES (?,?,?,?,?)", rts)
        db.executemany("INSERT INTO keyidx VALUES (?,?)", keys)
        feats.clear(); rts.clear(); keys.clear()

    def add(osm: str, kind: int, tags: dict, geom: bytes, lons, lats):
        nonlocal fid
        fid += 1
        x0, x1, y0, y1 = min(lons), max(lons), min(lats), max(lats)
        feats.append((fid, osm, kind, json.dumps(tags, ensure_ascii=False, separators=(",", ":")), geom))
        rts.append((fid, x0, x1, y0, y1))
        keys.extend((k, fid) for k in tags if not NOINDEX.match(k))
        bb[0], bb[1], bb[2], bb[3] = min(bb[0], x0), max(bb[1], x1), min(bb[2], y0), max(bb[3], y1)
        if len(feats) >= 20000:
            flush()

    fp = osmium.FileProcessor(str(pbf)).with_locations().with_areas()
    seen = 0
    for o in fp:
        seen += 1
        if seen % 2_000_000 == 0:
            print(f"  {seen / 1e6:.0f}M objects read, {fid} stored ({time.time() - t0:.0f}s)", file=sys.stderr)
        if o.is_node():
            if not o.tags:
                continue
            tags = {t.k: t.v for t in o.tags}
            if set(tags) <= DROP_ONLY or not o.location.valid():
                continue
            lon, lat = o.location.lon, o.location.lat
            add(f"node/{o.id}", 0, tags, pack_line([(lon, lat)]), [lon], [lat])
            counts["node"] += 1
        elif o.is_way():
            if not o.tags:
                continue
            tags = {t.k: t.v for t in o.tags}
            try:
                coords = [(n.lon, n.lat) for n in o.nodes]
            except Exception:          # missing node locations (way crosses the extract border)
                coords = [(n.lon, n.lat) for n in o.nodes if n.location.valid()]
            if len(coords) < 2:
                continue
            closed = len(coords) > 3 and coords[0] == coords[-1]
            kind = 2 if closed and is_area_way(tags) else 1
            geom = pack_rings([coords]) if kind == 2 else pack_line(coords)
            add(f"way/{o.id}", kind, tags, geom, [c[0] for c in coords], [c[1] for c in coords])
            counts["way"] += 1
        elif o.is_area():
            if o.from_way() or not o.tags:
                continue                      # closed ways are already stored as ways
            tags = {t.k: t.v for t in o.tags}
            rings = []
            for outer in o.outer_rings():
                rings.append([(n.lon, n.lat) for n in outer])
                for inner in o.inner_rings(outer):
                    rings.append([(n.lon, n.lat) for n in inner])
            if not rings:
                continue
            lons = [c[0] for r in rings for c in r]; lats = [c[1] for r in rings for c in r]
            add(f"relation/{o.orig_id()}", 3, tags, pack_rings(rings), lons, lats)
            counts["relation-area"] += 1
    flush()
    print(f"  indexing ({time.time() - t0:.0f}s so far)…", file=sys.stderr)
    db.execute("CREATE INDEX keyidx_key ON keyidx(key)")
    db.execute("CREATE INDEX keyidx_fid ON keyidx(fid, key)")   # small-bbox queries: R*Tree first, then the key
    meta = {"region": p["id"], "name": p["name"], "source": p["urls"]["pbf"],
            "pbf_mtime": time.strftime("%Y-%m-%d %H:%M", time.gmtime(pbf.stat().st_mtime)),
            "built": time.strftime("%Y-%m-%d %H:%M"), "bbox": json.dumps([bb[2], bb[0], bb[3], bb[1]]),
            "counts": json.dumps(counts), "poly": json.dumps(region_polygon(p["id"]))}
    db.executemany("INSERT INTO meta VALUES (?,?)", meta.items())
    db.commit()
    db.close()
    if out.exists():
        out.unlink()
    tmp.replace(out)
    print(f"{out} ({out.stat().st_size / 1e6:.0f} MB) in {time.time() - t0:.0f}s: {counts}")
    if not a.keep_pbf:
        pbf.unlink()
        print(f"removed {pbf.name} (fetch again to update; --keep-pbf keeps it)")


def cmd_boundary(a) -> None:
    """Store (or refresh) the Geofabrik boundary in an existing database."""
    p = resolve_region(a.region)
    f = db_path(slug(p))
    if not f.exists():
        sys.exit(f"{f} not built")
    poly = region_polygon(p["id"])
    if not poly:
        sys.exit(f"no boundary for {p['id']} in the Geofabrik index")
    db = sqlite3.connect(f)
    db.execute("INSERT OR REPLACE INTO meta VALUES ('poly', ?)", (json.dumps(poly),))
    db.commit(); db.close()
    print(f"{p['id']}: boundary stored ({sum(len(r) for poly_ in poly for r in poly_)} points)")


# ---------- query ----------

FILTER_RE = re.compile(
    r'\[\s*(?P<neg>!)?\s*(?P<k>"(?:[^"\\]|\\.)*"|[\w:\-]+)\s*'
    r'(?:(?P<op>!=|=|!~|~)\s*(?P<v>"(?:[^"\\]|\\.)*"|[^\],]+?)\s*(?P<ci>,\s*i)?)?\s*\]')


KEYRE_RE = re.compile(r'\[\s*~\s*(?P<k>"(?:[^"\\]|\\.)*")\s*~\s*(?P<v>"(?:[^"\\]|\\.)*")\s*(?P<ci>,\s*i)?\s*\]')
LITERAL_KEYS = re.compile(r"^\^?\(?([\w:]+(?:\|[\w:]+)*)\)?\$?$")


def parse_filter(s: str) -> list[tuple]:
    conds, pos = [], 0
    s = s.strip()
    while pos < len(s):
        km = KEYRE_RE.match(s, pos)
        if km:   # Overpass key-regex: any key matching k whose value matches v
            kpat, vpat = json.loads(km["k"]), json.loads(km["v"])
            flags = re.I if km["ci"] else 0
            lit = LITERAL_KEYS.match(kpat)
            keys = lit.group(1).split("|") if lit else None   # ^(amenity|tourism)$ -> indexable keys
            conds.append(("kre", (re.compile(kpat), keys), re.compile(vpat, flags)))
            pos = km.end()
            while pos < len(s) and s[pos].isspace():
                pos += 1
            continue
        m = FILTER_RE.match(s, pos)
        if not m:
            sys.exit(f"can't parse filter at: {s[pos:]!r} (use Overpass syntax, e.g. [\"k\"=\"v\"])")
        unq = lambda x: json.loads(x) if x and x.startswith('"') else x
        k, v, op = unq(m["k"]), unq(m["v"]), m["op"]
        if m["neg"]:
            conds.append(("absent", k, None))
        elif op is None:
            conds.append(("has", k, None))
        elif op in ("~", "!~"):
            conds.append(("re" if op == "~" else "nre", k, re.compile(v, re.I if m["ci"] else 0)))
        else:
            conds.append(("eq" if op == "=" else "ne", k, v))
        pos = m.end()
        while pos < len(s) and s[pos].isspace():
            pos += 1
    return conds


def match(tags: dict, conds) -> bool:
    for op, k, v in conds:
        val = tags.get(k) if op != "kre" else None
        if op == "has" and val is None: return False
        if op == "absent" and val is not None: return False
        if op == "eq" and val != v: return False
        if op == "ne" and val == v: return False
        if op == "re" and (val is None or not v.search(val)): return False
        if op == "nre" and val is not None and v.search(val): return False
        if op == "kre" and not any(k[0].search(tk) and v.search(tv) for tk, tv in tags.items()): return False
    return True


def regions() -> list[tuple[Path, dict]]:
    out = []
    for f in sorted(data_dir().glob("*.sqlite")):
        try:
            c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
            meta = dict(c.execute("SELECT key, value FROM meta WHERE key != 'poly'"))
            poly = c.execute("SELECT value FROM meta WHERE key = 'poly'").fetchone()
            c.close()
            meta["bbox"] = json.loads(meta["bbox"])
            meta["poly"] = poly[0] if poly else None
            out.append((f, meta))
        except sqlite3.Error:
            continue
    return out


def open_db(f) -> sqlite3.Connection:
    """Read-only connection; databases built before the (fid, key) index get it once (about a minute)."""
    c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name = 'keyidx_fid'").fetchone():
        c.close()
        print(f"one-time upgrade of {Path(f).name}: adding a (fid, key) index for fast small-area queries …", file=sys.stderr)
        w = sqlite3.connect(f)
        w.execute("CREATE INDEX IF NOT EXISTS keyidx_fid ON keyidx(fid, key)")
        w.commit(); w.close()
        c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
    return c


def pick_db(bbox, region: str | None) -> tuple[sqlite3.Connection, dict]:
    regs = regions()
    if not regs:
        sys.exit("no local regions: osm_local.py fetch <ISO> && osm_local.py build <ISO>  (or use osm.py / Overpass)")
    if region:
        p = resolve_region(region)
        for f, m in regs:
            if m["region"] == p["id"]:
                return open_db(f), m
        sys.exit(f"region {p['id']} is not built locally")
    for f, m in regs:
        if covers(m, bbox):
            return open_db(f), m
    sys.exit("no local region covers this whole bbox: use osm.py (Overpass), or fetch/build that country "
             "(an empty local answer outside a region would look like 'nothing here')")


def unpack(kind: int, blob: bytes):
    a = array("i"); a.frombytes(blob)
    if kind in (0, 1):
        return [(a[i] / SCALE, a[i + 1] / SCALE) for i in range(0, len(a), 2)]
    nr = a[0]; lens = a[1:1 + nr]; pos = 1 + nr; rings = []
    for L in lens:
        rings.append([(a[pos + 2 * j] / SCALE, a[pos + 2 * j + 1] / SCALE) for j in range(L)]); pos += 2 * L
    return rings


def query(db, conds, bbox, otype: str = "nwr"):
    """Yield (osm, kind, tags, geom_blob) matching the filter, inside bbox (s,w,n,e) if given."""
    keys = next(([k] for op, k, v in conds if op in ("has", "eq", "re") and not NOINDEX.match(k)), None)
    if keys is None:   # a key-regex with literal keys (^(amenity|tourism)$) can still use the key index
        keys = next((k[1] for op, k, v in conds if op == "kre" and k[1] and not any(NOINDEX.match(x) for x in k[1])), None)
    kin = f"k.key IN ({','.join('?' * len(keys))})" if keys else ""
    params: list = []
    small = bbox is not None and (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) < 0.01   # ≈ 10 × 10 km
    box = "r.maxlon >= ? AND r.minlon <= ? AND r.maxlat >= ? AND r.minlat <= ?"
    if keys and small:
        # small area: the R*Tree first, then the key (key first would walk every 'highway' in the country per call)
        sql = (f"SELECT f.osm, f.kind, f.tags, f.geom FROM feat_rt r CROSS JOIN keyidx k ON k.fid = r.fid AND {kin} "
               f"JOIN feat f ON f.fid = r.fid WHERE {box}")
        params = [*keys, bbox[1], bbox[3], bbox[0], bbox[2]]
    elif keys and bbox:
        sql = (f"SELECT f.osm, f.kind, f.tags, f.geom FROM keyidx k JOIN feat_rt r ON r.fid = k.fid "
               f"JOIN feat f ON f.fid = k.fid WHERE {kin} AND {box}")
        params = [*keys, bbox[1], bbox[3], bbox[0], bbox[2]]
    elif keys:
        sql = f"SELECT f.osm, f.kind, f.tags, f.geom FROM keyidx k JOIN feat f ON f.fid = k.fid WHERE {kin}"
        params = list(keys)
    elif bbox:
        sql = f"SELECT f.osm, f.kind, f.tags, f.geom FROM feat_rt r JOIN feat f ON f.fid = r.fid WHERE {box}"
        params = [bbox[1], bbox[3], bbox[0], bbox[2]]
    else:
        sql = "SELECT osm, kind, tags, geom FROM feat"
    types = {"n": "node", "w": "way", "r": "relation"}
    allowed = {types[c] for c in otype if c in types}
    seen: set[str] = set()
    for osm, kind, tags, geom in db.execute(sql, params):
        if osm.split("/")[0] not in allowed or (keys and len(keys) > 1 and osm in seen):
            continue
        t = json.loads(tags)
        if match(t, conds):
            if keys and len(keys) > 1:
                seen.add(osm)
            yield osm, kind, t, geom


def to_geometry(kind, blob):
    g = unpack(kind, blob)
    if kind == 0:
        return {"type": "Point", "coordinates": list(g[0])}
    if kind == 1:
        return {"type": "LineString", "coordinates": [list(c) for c in g]}
    return {"type": "Polygon", "coordinates": [[list(c) for c in r] for r in g]}


def centroid(kind, blob):
    g = unpack(kind, blob)
    pts = g if kind in (0, 1) else g[0]
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def parse_bbox(s):
    v = [float(x) for x in s.split(",")]
    if len(v) != 4 or v[0] > v[2] or v[1] > v[3]:
        sys.exit("--bbox must be s,w,n,e")
    return v


def cmd_geom(a) -> None:
    bbox = parse_bbox(a.bbox) if a.bbox else None
    db, m = pick_db(bbox or [0, 0, 0, 0], a.region if not bbox else a.region)
    t0 = time.time()
    feats = []
    for osm, kind, tags, geom in query(db, parse_filter(a.filter), bbox, a.type):
        if kind == 3:      # multipolygon relation: one Polygon per outer ring (+ its holes), same id
            rings = unpack(3, geom)
            feats.append({"type": "Feature", "id": osm, "properties": tags,
                          "geometry": {"type": "Polygon", "coordinates": [[list(c) for c in r] for r in rings]}})
        else:
            feats.append({"type": "Feature", "id": osm, "properties": tags, "geometry": to_geometry(kind, geom)})
    out = Path(a.out or "osm_geom.geojson")
    out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False), encoding="utf-8")
    print(f"{len(feats)} features -> {out}  (local {m['region']}, data {m['pbf_mtime']} UTC, {time.time() - t0:.1f}s)")


def label(tags, osm, used):
    name = tags.get("name") or tags.get("ref") or osm
    key = name if name not in used else f"{name} ({osm})"
    used.add(key)
    return key


def cmd_find(a) -> None:
    bbox = parse_bbox(a.bbox) if a.bbox else None
    db, m = pick_db(bbox or [0, 0, 0, 0], a.region)
    out, used = {}, set()
    for osm, kind, tags, geom in query(db, parse_filter(a.filter), bbox, a.type):
        lat, lon = centroid(kind, geom)
        out[label(tags, osm, used)] = [round(lat, 6), round(lon, 6)]
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"{len(out)} points -> {a.out}  (local {m['region']}, data {m['pbf_mtime']} UTC)")
    else:
        print(text)


def _xy(lat0):
    return 111320 * math.cos(math.radians(lat0)), 110540


def _dist_point_geom(lat, lon, kind, blob, kx, ky) -> float:
    g = unpack(kind, blob)
    lines = [g] if kind in (0, 1) else g
    best = float("inf")
    for pts in lines:
        P = [((p[0] - lon) * kx, (p[1] - lat) * ky) for p in pts]
        if len(P) == 1:
            best = min(best, math.hypot(*P[0])); continue
        for (x1, y1), (x2, y2) in zip(P, P[1:]):
            dx, dy = x2 - x1, y2 - y1
            L = dx * dx + dy * dy
            t = 0 if L == 0 else max(0, min(1, -(x1 * dx + y1 * dy) / L))
            best = min(best, math.hypot(x1 + t * dx, y1 + t * dy))
    return best


def _has_near(db, conds, lat, lon, within, otype) -> bool:
    kx, ky = _xy(lat)
    dlat, dlon = within / ky, within / kx
    for osm, kind, tags, geom in query(db, conds, [lat - dlat, lon - dlon, lat + dlat, lon + dlon], otype):
        if _dist_point_geom(lat, lon, kind, geom, kx, ky) <= within:
            return True
    return False


def cmd_near(a) -> None:
    bbox = parse_bbox(a.bbox) if a.bbox else None
    db, m = pick_db(bbox or [0, 0, 0, 0], a.region)
    A, B = parse_filter(a.a), parse_filter(a.b)
    C = parse_filter(a.c) if a.c else None
    out, used = {}, set()
    for osm, kind, tags, geom in query(db, A, bbox, a.type):
        lat, lon = centroid(kind, geom)
        if not _has_near(db, B, lat, lon, a.within, "nwr"):
            continue
        if C and not _has_near(db, C, lat, lon, a.within_c or a.within, "nwr"):
            continue
        out[label(tags, osm, used)] = [round(lat, 6), round(lon, 6)]
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"{len(out)} points -> {a.out}  (local {m['region']}, data {m['pbf_mtime']} UTC)")
    else:
        print(text)


def cmd_status(a) -> None:
    d = data_dir()
    print(f"data folder: {d}")
    regs = regions()
    for f, m in regs:
        age = (time.time() - f.stat().st_mtime) / 86400
        print(f"  {m['region']:<24} {m['name']:<20} data {m['pbf_mtime']} UTC  built {m['built']}  "
              f"{f.stat().st_size / 1e6:6.0f} MB  coverage: {'Geofabrik boundary' if m.get('poly') else 'bbox only'}"
              f"  ({age:.0f} days old)")
    for p in sorted(d.glob("*.osm.pbf")):
        if not db_path(p.name[:-len('.osm.pbf')]).exists():
            print(f"  {p.name}: downloaded, not built (osm_local.py build ...)")
    if not regs:
        print("  none yet: osm_local.py fetch <ISO or Geofabrik id> && osm_local.py build <same>")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "build", "boundary"):
        s = sub.add_parser(name); s.add_argument("region")
        if name == "build":
            s.add_argument("--keep-pbf", action="store_true", help="keep the downloaded .pbf after building")
    sub.add_parser("status")
    for name in ("geom", "find"):
        s = sub.add_parser(name)
        s.add_argument("filter")
        s.add_argument("--bbox"); s.add_argument("--region"); s.add_argument("--out")
        s.add_argument("--type", default="nwr", help="n, w, r or a combination (default nwr)")
    s = sub.add_parser("near")
    s.add_argument("--a", required=True); s.add_argument("--b", required=True); s.add_argument("--c")
    s.add_argument("--within", type=float, required=True); s.add_argument("--within-c", type=float)
    s.add_argument("--bbox"); s.add_argument("--region"); s.add_argument("--out")
    s.add_argument("--type", default="nwr")
    a = ap.parse_args()
    {"fetch": cmd_fetch, "build": cmd_build, "boundary": cmd_boundary, "status": cmd_status, "geom": cmd_geom,
     "find": cmd_find, "near": cmd_near}[a.cmd](a)


if __name__ == "__main__":
    main()
