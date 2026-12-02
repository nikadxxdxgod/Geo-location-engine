"""Rebuild skills/geo/regions/ge/data/admin.json and area_codes.json (maintainers only).

Inputs (not stored in the repository):
  GE_DIR    adm2/adm3/adm4/adm6.geojson from the local OSM copy, e.g. for L in 2 3 4 6:
              geo osm_local geom '["boundary"="administrative"]["admin_level"="<L>"]' --region GE \
                  --bbox 40.9,39.9,43.7,46.8 --out adm<L>.geojson
  WIKI_DIR  raw wikitext of en.wikipedia "ISO 3166-2:GE" (ISO_3166_2_GE.wiki) and
            "Telephone numbers in Georgia (country)" (Telephone_numbers_in_Georgia__country_.wiki),
            from https://en.wikipedia.org/w/index.php?title=<title>&action=raw

Usage:  uv run --with shapely python scripts/build_ge_pack.py GE_DIR WIKI_DIR skills/geo/regions/ge
Then:   geo regions lint ge   (must print "GE: ok"), and update FETCHED below and the dates in clues.md.
"""
import json, re, sys
from pathlib import Path
from shapely.geometry import shape
ge, wiki, pack = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
FETCHED = "2026-12-02"

def rels(L):
    return [f for f in json.loads((ge / f"adm{L}.geojson").read_text(encoding="utf-8"))["features"] if str(f["id"]).startswith("relation")]

def aliases(p, extra=()):
    seen, out = {p["name"]}, []
    for v in [p.get(k) for k in ("name:en", "int_name", "name:ka", "name:ru", "alt_name:en", "alt_name:ka", "official_name:en")] + list(extra):
        if v and v not in seen:
            seen.add(v); out.append(v)
    return out

# ISO 3166-2 short names (Wikipedia ISO_3166-2:GE): ka-Latn name, local variant, Georgian script
ISO = {}
iso = (wiki / "ISO_3166_2_GE.wiki").read_text(encoding="utf-8")
for m in re.finditer(r"\{\{mono\|(GE-[A-Z]{2})\}\}\s*\n\|[^|\n]*\|\s*(.*?)\n\|\s*(.*?)\n\|[^|\n]*\|\s*(.*?)\n", iso):
    code, latn, local, ka = m.groups()
    names = []
    for s in (latn, local, ka):
        s = re.sub(r"\{\{Flag\|([^}|]+)\}\}", r"\1", s)
        s = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", s).strip()
        if s:
            names.append(s)
    ISO[code] = names

l3 = {f["id"]: f for f in rels(3)}
so, ab3 = l3["relation/1152717"], l3["relation/1152720"]
sog = shape(so["geometry"]).buffer(0)
l4 = [(f, shape(f["geometry"]).buffer(0)) for f in rels(4)]
items = []
p = so["properties"]
items.append({"name": p["name"], "code": "", "level": 3, "parent": "", "aliases": aliases(p, [p.get("name:os"), p.get("alt_name:ka"), "Tskhinvali Region"])})
for f, g in l4:
    p = f["properties"]; code = p.get("ISO3166-2", "")
    extra = list(ISO.get(code, []))
    if code == "GE-AB":
        a = ab3["properties"]
        extra += [a["name"], a.get("name:en"), a.get("name:ka"), a.get("name:ru"), a.get("name:ab")]
    items.append({"name": p["name"], "code": code, "level": 4, "parent": "", "aliases": aliases(p, extra)})
for f in rels(6):
    p = f["properties"]; g = shape(f["geometry"]).buffer(0)
    if g.intersection(sog).area / g.area > 0.5:
        parent = so["properties"]["name"]
    else:
        parent = max(l4, key=lambda t: t[1].intersection(g).area)[0]["properties"]["name"]
    items.append({"name": p["name"], "code": "", "level": 6, "parent": parent, "aliases": aliases(p)})
for it in items:
    if not it["aliases"]:
        del it["aliases"]
admin = {"_meta": {
    "source": ["https://www.openstreetmap.org (boundary=administrative relations inside Georgia: admin_level 3 South Ossetia, admin_level 4 regions, autonomous republics and Tbilisi, admin_level 6 municipalities, self-governing cities and districts; read from the Geofabrik extract georgia-latest of 2026-12-02; name = OSM name tag)",
               "https://en.wikipedia.org/wiki/ISO_3166-2:GE (codes and short names)",
               "https://en.wikipedia.org/wiki/Administrative_divisions_of_Georgia_(country)"],
    "fetched": FETCHED, "license": "ODbL (OpenStreetMap) / CC BY-SA 4.0 (Wikipedia)", "count": len(items),
    "note": ("Follows OpenStreetMap's boundary=administrative tree, so that it matches what board.py children returns. "
             "Georgia has no effective control over Abkhazia and South Ossetia (Wikipedia: Administrative divisions of Georgia); "
             "OSM maps the administration in place there as boundary=administrative (Abkhazia's districts under the Autonomous Republic of Abkhazia, "
             "South Ossetia at admin_level 3 with its districts) and Georgia's de jure municipalities there as boundary=disputed relations, "
             "which are not in this table (clues.md, 'Using this pack'). Parents of level-6 items were assigned by area overlap. "
             "Aliases: OSM name:en, int_name, name:ka, name:ru and ISO 3166-2 short names.")},
    "items": items}
(pack / "data" / "admin.json").write_text(json.dumps(admin, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

# ---- area codes: Wikipedia table town -> OSM admin item (by name)
by_en = {}
for it in items:
    for a in [it["name"], *it.get("aliases", [])]:
        by_en[a] = it
parent_of = {it["name"]: it["parent"] for it in items}
TOWN = {  # Wikipedia town -> OSM item (English alias), when the town is not '<town> Municipality'
    "Tbilisi": "Tbilisi", "Rustavi": "Rustavi", "Kutaisi": "Kutaisi", "Batumi": "Batumi", "Poti": "Poti",
    "Akhalgori": "Leningor District", "Tskhinvali": "Tskhinvali", "Java": "Dzau District", "Tighvi": "Znaur District",
    "Stepantsminda": "Kazbegi Municipality", "Tsqaltubo": "Tskaltubo Municipality", "Tetritsqaro": "Tetritskaro Municipality",
    "Tkibuli": "Tqibuli Municipality", "Sukhumi": "Sukhum", "Gagra": "Gagra District", "Gudauta": "Gudauta District",
    "Ochamchire": "Ochamchira District", "Tkvarcheli": "Tkuarchal District", "Gali": "Gal District", "Gulripshi": "Gulrypsh District",
}
NOTE = {"Akhalgori": "Akhalgori (OSM: Leningor District)", "Java": "Java (OSM: Dzau District)", "Tighvi": "Tighvi (OSM place node in Znaur District)",
        "Stepantsminda": "Stepantsminda", "Sukhumi": "Sukhumi"}
tel = (wiki / "Telephone_numbers_in_Georgia__country_.wiki").read_text(encoding="utf-8")
geo_table = tel.split("=== Geographic numbering ===")[1].split("|}")[0]
pairs = re.findall(r"(\d{2,3})(?:\s*\((\d{2})\))?\s*\n?\|\|?\s*\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", geo_table.replace("||", "\n|"))
entries, unmapped = {}, []
for code, reserved, town in pairs:
    town = town.strip()
    key = TOWN.get(town, f"{town} Municipality")
    it = by_en.get(key)
    if not it:
        unmapped.append((code, town)); continue
    if it["level"] in (3, 4):
        row = {"admin1": it["name"]}
    else:
        row = {"admin1": parent_of[it["name"]], "admin2": it["name"]}
    if town in NOTE:
        row["note"] = NOTE[town]
    entries["0" + code] = [row]
    if reserved:
        entries["0" + reserved] = [{**row, "note": "reserved for Tbilisi in the numbering plan"}]
if unmapped:
    sys.exit(f"unmapped: {unmapped}")
area = {"_meta": {
    "kind": "area-code",
    "normalize": {"drop_prefix": ["+995", "00995"], "digits_only": True, "ensure_prefix": "0"},
    "key_pattern": "^0(?:3[23](?=\\d{7}$)|[34]\\d{2}(?=\\d{6}$))",
    "usage": "full landline number (9 digits, with or without the trunk 0): 032 2 12 34 56, (0422) 27 12 34, +995 431 24 56 78. A bare code is not accepted, so other countries' codes don't match",
    "note": ("Plan in force since 2011: area codes starting with 3 are in eastern Georgia, 4 in western Georgia; Tbilisi 32 + 7 digits, "
             "other codes 3 digits + 6. Wikipedia names a town for each code; the entry gives the municipality (OSM admin_level 6) that contains "
             "the town, so villages of that municipality are assumed to share it. Codes for Abkhazia (442-448) and South Ossetia (342, 344, 347, 374) "
             "are in Georgia's plan; numbers there are also written in the Russian plan (Abkhazia +7 840/940, South Ossetia +7 929)."),
    "miss_note": "not a Georgian landline code: 5XX mobile (any region, number portability since 2011), 7XX non-geographic (790/791 fixed wireless), 8XX toll-free, 9XX premium; a number written before the 2011 reform; or a number of another country",
    "source": ["https://en.wikipedia.org/wiki/Telephone_numbers_in_Georgia_(country) (geographic numbering table)",
               "https://en.wikipedia.org/wiki/Abkhazia and https://en.wikipedia.org/wiki/South_Ossetia (infobox calling codes)",
               "https://www.openstreetmap.org (municipality that contains each town; Geofabrik extract 2026-12-02)"],
    "fetched": FETCHED, "license": "CC BY-SA 4.0 (derived from Wikipedia) / ODbL (OpenStreetMap)", "count": len(entries)},
    "entries": dict(sorted(entries.items()))}
(pack / "data" / "area_codes.json").write_text(json.dumps(area, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("admin items", len(items), "area codes", len(entries), "pairs", len(pairs))
