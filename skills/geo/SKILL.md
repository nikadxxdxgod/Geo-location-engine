---
name: geo
description: "Geo Engine — find where a photo was taken (photo geolocation / geo-guessing / when was it taken), built on geo-sleuth: OCR, OpenStreetMap geometry, elevation skylines, satellite and street-view ranking, a candidate board, coordinates with an error radius and an evidence image. Use when the user shares a photo and asks in Georgian or English, e.g. „სად არის გადაღებული?“, „სად გადაიღეს?“, „ეს სადაა?“, „ადგილი იპოვე“, „ფოტოს ადგილი“, „გეოლოკაცია“, „როდის არის გადაღებული?“, where was this taken / geolocate this / find this place / when was this taken."
---

# Geo Engine

Engine root (ENGINE): two levels above this skill's base directory. The method lives in the vendored
geo-sleuth skill: `ENGINE/vendor/geo-sleuth/SKILL.md`. This file only adds what Geo Engine changes.

## 1. Before the first command

1. Read `ENGINE/vendor/geo-sleuth/SKILL.md` in full and follow its flow, hard rules, confidence tiers and
   stopping conditions. Read its `references/*.md` when its table points there.
2. **Run every geo-sleuth script through the launcher**, never `uv run ${CLAUDE_SKILL_DIR}/scripts/…` directly
   (on Windows uv turns non-ASCII arguments such as Georgian names into `?`; the launcher fixes it, and the
   engine path contains spaces):
   - Git Bash / Linux / macOS: `"ENGINE/geo" <script> [args]` — e.g. `"ENGINE/geo" intake photo.jpg --out-dir intake --no-rev`
   - cmd / PowerShell: `& "ENGINE\geo.cmd" <script> [args]`
   - `references/` paths in geo-sleuth mean `ENGINE/vendor/geo-sleuth/references/`.
3. First use on a machine, or after a runtime failure: `"ENGINE/geo" doctor` (`--network` for services).
   Python 3.12 is used on purpose (`UV_PYTHON=3.12`): the OCR package has no wheels for 3.13+.

## 2. One folder per photo

`D=$("ENGINE/geo" case <short-name>) && cd "$D"` creates `cases/<date>-<name>/` (or `$GEO_CASES_DIR/…`).
**Copy** the user's photo there as `photo.jpg` (never move or edit the original). All scripts write
`board.json`, `.geo-cache/` and outputs into the current directory. `cases/` is never committed.

## 3. Rules Geo Engine adds

1. **Uploading needs explicit consent.** `intake.py` without `--no-rev` uploads the photo to Baidu and Yandex
   (reverse image search). Run with `--no-rev` unless the user clearly allowed uploading *this* photo in
   this conversation. Ask once, in one line; an answer about something else ("yes, I put it in the folder")
   is not consent. Map, elevation, satellite and street-view services only receive coordinates.
2. **Georgian script:** RapidOCR cannot read Georgian (მხედრული). Zoom (`imgprep zoom`) and read it
   yourself; record it with `--status read` and the zoomed crop as `--file`.
3. **Overpass is slow and often busy** (40 s – 5 min per query here). One query at a time, generous
   timeouts or background runs, save results with `--out` and reuse them instead of re-querying.
4. **OSM land-use is incomplete** (e.g. `landuse=railway` misses big yards in Tbilisi): enumerate from
   the lines themselves — `"ENGINE/geo" track_density rails.geojson --min 6 --out yards.json`.
5. **Landmark first, then filter all candidates by geometry.** When a unique tall landmark is visible,
   confirm its identity with Street View (`gsv sheet --points … --toward <landmark>`), then test every
   candidate area for whether that landmark can fall where it is in the frame (bearing vs. heading,
   phone main camera ≈ 26 mm ⇒ f ≈ 1.0 × image width in px for a portrait 3:4 frame, ≈ 0.75 × width
   for a landscape 4:3 frame; zoomed shots are longer). Use a second landmark or a building edge as an
   independent constraint.
   `tower_match` alone matches too many places in a dense city; use it only with other constraints.
6. **Report in the user's language** (Georgian for this user), with the evidence image, coordinates ± radius,
   heading, the tier table and what is not settled. Keep `board.py check` green before reporting.
7. **Context:** images are expensive. One photo per session; look at crops and contact sheets, not every tile.

## 4. Engine tools (`"ENGINE/geo" <tool>`)

| Tool | Use |
|---|---|
| `track_density rails.geojson [--min 6] [--cell 60] [--out yards.json]` | clusters where many tracks run side by side (rail yards) from `osm geom` lines |
| `tower_match rails.geojson tall.geojson --x 303,376,437 [--width 1536]` | camera points along yards that explain several towers' x-positions (weak alone) |
| `geojson_areas file.geojson [--top N] [--out pts.json]` | polygons by area with centroids |
| `sync_upstream [--ref <commit>]` | maintainer: refresh `vendor/geo-sleuth` from upstream (then re-apply NOTICE.md changes) |

## 5. Worked example

A window photo over a rail yard, no EXIF, no upload: railway lettering → country; skyline → city;
`track_density` → 33 yard clusters; Street View confirmed a landmark tower; only one yard puts that tower
at its observed angle (−17°) when looking across the tracks; a nearby block's edge gave the second
constraint (35.4° measured vs 35.5° computed). Reported ±100 m; the true position was ~10 m away.
Never write a case's place, coordinates or photos into tracked files: they can reveal where someone lives.
