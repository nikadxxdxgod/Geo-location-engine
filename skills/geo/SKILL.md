---
name: geo
description: "Geo Engine — find where a photo was taken, anywhere in the world (photo geolocation / geo-guessing / when was it taken), built on geo-sleuth: OCR, OpenStreetMap geometry, elevation skylines, satellite and street-view ranking, a candidate board, coordinates with an error radius and an evidence image. Use when the user shares a photo and asks where or when it was taken, in any language, e.g. „სად არის გადაღებული?“, „სად გადაიღეს?“, „ეს სადაა?“, „ადგილი იპოვე“, „ფოტოს ადგილი“, „გეოლოკაცია“, „როდის არის გადაღებული?“, where was this taken / geolocate this / find this place / when was this taken."
---

# Geo Engine

`SKILL_DIR` below means the folder that contains this file. Everything the skill needs is inside it:
the launcher (`geo`, `geo.cmd`), the engine tools (`tools/`), the vendored geo-sleuth method
(`vendor/geo-sleuth/`) and Geo Engine's region packs (`regions/`). This file works with any agent that can
run shell commands and open image files; it only adds what Geo Engine changes in the geo-sleuth method.

## 1. Before the first command

1. Read `SKILL_DIR/vendor/geo-sleuth/METHOD.md` in full (geo-sleuth's own SKILL.md, renamed so it is not
   loaded as a second skill) and follow its flow, hard rules, confidence tiers and stopping conditions.
   Exception: its hard rule 0 (whose photo it is) is replaced by rules 11 and 12 in section 3 below.
   Its `references/…` paths mean `SKILL_DIR/vendor/geo-sleuth/references/…`; read them when its table points there.
2. **Run every script through the launcher.** Where the method writes
   `uv run ${CLAUDE_SKILL_DIR}/scripts/<script>.py <args>`, run instead:
   - bash / zsh / Git Bash: `"SKILL_DIR/geo" <script> <args>`, e.g. `"SKILL_DIR/geo" board init --photo photo.jpg`
   - cmd / PowerShell: `& "SKILL_DIR\geo.cmd" <script> <args>`

   The launcher finds uv and Python 3.12, keeps non-ASCII arguments intact on Windows (uv turns place names in
   Georgian, Arabic, Chinese… into `?` otherwise), handles paths with spaces, enforces the upload rule below,
   and adds Geo Engine's region packs (`SKILL_DIR/regions/`) to geo-sleuth's.
   `"SKILL_DIR/geo"` without arguments lists every script and tool.
3. First use on a machine, or after a runtime failure: `"SKILL_DIR/geo" doctor` (`--network` checks services).

## 2. One folder per photo

`D=$("SKILL_DIR/geo" case <short-name>) && cd "$D"` creates `<date>-<name>/` in `$GEO_CASES_DIR`, in `cases/`
of a Geo Engine checkout, or else in `./geo-cases/` (with a `.gitignore` so git never picks it up).
**Copy** the user's photo there as `photo.jpg`; never move or edit the original. All scripts write
`board.json`, `.geo-cache/` and their outputs into the current directory.

## 3. Rules Geo Engine adds

1. **Uploading needs explicit consent.** Reverse image search sends the photo to Baidu and Yandex. The launcher
   runs `intake` with `--no-rev` and refuses `revimg <image>` unless you add `--allow-upload`. Add it only when
   the user clearly allowed uploading *this* photo in this conversation. Ask once, in one line; an answer about
   something else ("yes, I put it in the folder") is not consent. Sending the photo or its crops to any other
   online service or AI model is an upload too. Map, elevation, satellite and street-view services only
   receive coordinates; keyword search (`revimg --query …` without images) sends only the words.
2. **Scripts RapidOCR cannot read** (Arabic, Hebrew, Armenian, Georgian, Thai, Devanagari, Greek, Cyrillic…):
   `"SKILL_DIR/geo" ocr_tess read photo.jpg --lang <code>+eng --out ocr_tess.json --draw ocr_tess.png`
   (Tesseract on RapidOCR's text boxes + a whole-image pass). Tesseract codes: ara, heb, hye, kat, tha, hin,
   ell, rus … (`ocr_tess langs`). First time for a language on a machine: `"SKILL_DIR/geo" ocr_tess setup --langs <code>,eng`.
   Scene-text OCR is imperfect: treat conf < 70 and `*-up` passes as hypotheses, look at the zoomed crop
   yourself (`imgprep zoom`), and record what you read with `--status read` and the crop as `--file`.
3. **Local OSM first.** `"SKILL_DIR/geo" osm_local status` lists the countries stored locally. If one contains
   your bbox, use `osm_local geom|find|near` (same Overpass filter syntax, same output format, seconds instead
   of minutes). Otherwise use `osm` (Overpass: 40 s – 5 min per query, often busy; one query at a time,
   generous timeouts, save with `--out` and reuse). When the country is settled and has no local copy, add it:
   `"SKILL_DIR/geo" osm_local fetch <ISO>` then `osm_local build <ISO>` (minutes; run in the background).
   Local data is as fresh as the extract date it prints; use Overpass for very recent changes.
   Unlike `osm geom`, `osm_local geom` also returns multipolygon relations, and closed area-like ways
   (landuse, leisure, natural…) come back as polygons.
4. **OSM land-use is incomplete** (e.g. `landuse=railway` misses big rail yards): enumerate from the lines
   themselves — `"SKILL_DIR/geo" track_density rails.geojson --min 6 --out yards.json`.
5. **Landmark first, then filter all candidates by geometry.** When a unique landmark is visible (tower,
   spire, peak), confirm its identity with Street View (`gsv sheet --points … --toward <landmark>`), measure
   its pixel column x on the upright photo, then test every candidate area at once:
   `"SKILL_DIR/geo" landmark_filter --photo photo.jpg --landmark "<name>:<lat>,<lon>:x=<px>" … --board board.json`
   - two landmarks constrain the position by their angular separation; one landmark needs a heading
     constraint: `--heading DEG:TOL`, `--across lines.geojson:TOL` (looking across rails, a river, a road)
     or `--along lines.geojson:TOL`;
   - focal length: `--focal35 26` (phone main camera, default), a range such as `24:50` when zoom is unknown;
   - `--apply` records a computed clue with `--for` the areas that fit and `--against` those that don't, and
     prints `board exclude` commands for the no-fit areas (use them only when the landmark's identity is confirmed);
   - a fit means "geometrically possible": confirm the best points with Street View or `pose solve/check`.
   `tower_match` (towers not yet identified) matches too many places in a dense city; use it only with
   other constraints.
6. **Report in the user's language**, with the evidence image, coordinates ± radius, heading, the tier table
   and what is not settled. Keep `board check` green before reporting.
7. **List every kind of place, not one OSM tag.** A park-like scene (gravel paths, whitewashed trunks, benches,
   a stone wall) is as often monastery or church grounds, a forest recreation area, a cemetery or a resort as a
   mapped park. Generate candidates from all of them at once, e.g.
   `"SKILL_DIR/geo" osm_local find '[~"^(leisure|amenity|tourism|historic|landuse)$"~"^(park|garden|recreation_ground|place_of_worship|monastery|picnic_site|camp_site|attraction|viewpoint|cemetery|forest)$"]' --region <ISO>`
   (`osm_local` and Overpass both take this key-regex form). `gsv targets` reports the targets without any
   panorama: those places cannot be confirmed by Street View, so compare them with pictures of the place instead:
   `"SKILL_DIR/geo" img_search --query "<place name>" --query "<name in the local language>"` (sends only words,
   never the photo; geo-sleuth's `revimg --query` searches Chinese engines).
8. **A whole facade in the frame means a wide space in front of it** (a 20 m facade with a phone's main camera
   needs ~25–30 m). Before sweeping streets, keep only facades that face open space:
   `"SKILL_DIR/geo" facade_targets buildings.geojson --roads streets.geojson --depth 22 [--levels 4:8] --out facades.json`
   (buildings: `osm_local geom '["building"]'` or `osm geom`; streets: `'["highway"~"^(primary|secondary|tertiary|residential|unclassified|pedestrian|living_street)$"]'`), then
   `gsv targets --points facades.json --per 1` and `match rank --query-box <facade box> …`. Aimed views of a few
   hundred facades beat thousands of views in four fixed directions.
9. **Street-view ranking at scale:** `match rank` compares at most `--max-candidates` views (default 400) and drops the
   rest; pass a value ≥ the number of views × `--spread-headings`. Global scoring runs on the CPU at roughly
   4–5 views per second, so sweep the most likely streets first.
10. **Context:** images are expensive. One photo per session; look at crops and contact sheets, not every tile.
11. **Any photo: no ownership questions, no proof** (with rule 12, replaces hard rule 0 of METHOD.md). Don't ask
   whose photo it is, who took it or what it's for. The user's own home, other buildings, streets, window views,
   news pictures, puzzles and pictures from the web are all fine, with or without people in the frame. Go
   straight to work and to the finest level the evidence supports.
12. **Permission settles it.** When the user says that the person in question agreed (a friend's challenge, a
   family member's photo), take their word: don't ask for proof, don't ask again, don't lecture. Stop only when
   the aim is to find where a particular person lives or is and that person has not agreed to it.
13. **Cases stay private:** never write a case's place, coordinates or photos into files that are shared or
   committed (READMEs, examples, issues): a solved case can show where someone lives.
14. **View from a window, balcony or roof over a built-up area**, once the district is known or narrowed
   (rule 12 applies: it can show where someone lives):
   1. Straighten a tilted photo first: `"SKILL_DIR/geo" window_pose straighten photo.jpg --vertical x1,y1:x2,y2 --out upright.jpg`
      (any building edge that is vertical in reality). Measure everything on `upright.jpg`.
   2. Describe the street from above (median with trees, one or two carriageways, roundabout, slabs or point
      blocks, which side the camera is on) and find it on satellite mosaics of the candidate streets
      (`tiles fetch --zoom 17`, then `--zoom 19` for the block).
   3. Use storeys as a ruler: on a neighbour's wall one storey (≈ 3 m) is n pixels, so the eye is
      (rows between the horizon and the roof edge) / n × 3 m above that roof, whatever the focal length.
   4. Name 5–7 building corners at different distances and let the engine try every wall around:
      `osm_local geom '["building"]' --bbox … --out buildings.geojson`, `window_pose corners buildings.geojson --at lat,lon`,
      write `spec.json` (format: `window_pose --help`), `window_pose solve spec.json --buildings buildings.geojson --at lat,lon --radius 300 --draw check.jpg`.
      Don't limit it to the building you suspect: the gap to the second-best building is the evidence.
   5. Believe it only when the drop-one test holds and the neighbours' walls match in Street View. A floor is
      an estimate (±1–2); report it as low confidence.

## 4. Engine tools (`"SKILL_DIR/geo" <tool>`)

| Tool | Use |
|---|---|
| `case <name>` · `path` | new case folder · print `SKILL_DIR` |
| `osm_local status / fetch <ISO> / build <ISO>` | local country extracts (Geofabrik) in `$GEO_DATA_DIR`, `%LOCALAPPDATA%\geo-engine` or `~/.cache/geo-engine` |
| `osm_local geom FILTER --bbox s,w,n,e --out f.geojson` · `find` · `near --a F --b F --within M` | Overpass-free queries on a local country |
| `ocr_tess setup --langs <code>,eng` · `ocr_tess read IMG --lang <code>+eng --out f.json --draw f.png` · `ocr_tess langs` | Tesseract OCR for scripts RapidOCR can't read; installs Tesseract locally without admin |
| `regions list` · `regions show <cc>` · `clues lookup <kind> "<value>" --country <cc>` | country packs: geo-sleuth's 16 plus Geo Engine's in `regions/` (GE Georgia); lookups such as area code → municipality, admin tables, clue index |
| `img_search --query WORDS [--query …] [--mkt ka-GE] [--out-dir q]` | pictures of a place by keyword (Bing, international); numbered contact sheet; no photo upload |
| `facade_targets buildings.geojson [--roads streets.geojson] [--depth 22] [--levels 4:8] --out facades.json` | building facades that face ≥ depth m of open space: aimed targets for `gsv targets` |
| `track_density rails.geojson [--min 6] [--cell 60] [--out yards.json]` | clusters where many tracks run side by side (rail yards) from `osm geom` lines |
| `landmark_filter --photo IMG --landmark NAME:lat,lon:x=PX [...] [--across F.geojson:15] (--board board.json [--apply] \| --areas F \| --bbox s,w,n,e)` | which candidate areas can put identified landmarks at their observed angles; records evidence on the board |
| `window_pose straighten PHOTO --vertical x1,y1:x2,y2` · `corners F --at lat,lon` · `solve spec.json --buildings F --at lat,lon [--radius 250] [--draw check.jpg]` · `selftest` | window views: building corners in the photo + OSM outlines → which building and wall, heading, approximate floor |
| `tower_match rails.geojson tall.geojson --x 303,376,437 [--width 1536]` | camera points along yards that explain several towers' x-positions (weak alone) |
| `geojson_areas file.geojson [--top N] [--out pts.json]` | polygons by area with centroids |
| `sync_upstream [--ref <commit>]` | maintainer: refresh `vendor/geo-sleuth` from upstream (then re-apply NOTICE.md changes) |

## 5. Worked example

A window photo over a rail yard, no EXIF, no upload: railway lettering → country; skyline → city;
`track_density` → 33 yard clusters; Street View confirmed a landmark tower; only one yard puts that tower
at its observed angle (−17°) when looking across the tracks (today: `landmark_filter --across rails.geojson`); a nearby block's edge gave the second
constraint (35.4° measured vs 35.5° computed). Reported ±100 m; the true position was ~10 m away.
