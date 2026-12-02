# Notice: what Geo Engine is built on and what it changed

## Based on geo-sleuth

Geo Engine is built on **[geo-sleuth](https://github.com/Oldcircle/geo-sleuth) by Oldcircle**
(MIT License, Copyright (c) 2026 Oldcircle). The whole photo-geolocation method comes from it: the
`SKILL.md` flow and hard rules, the candidate board (`board.py`), and the 25 scripts for OCR, reverse
image search, OpenStreetMap, sun and shadows, elevation skylines, satellite tiles, CLIP and DINOv2
ranking, street view, camera pose and evidence images.

- Copy: `vendor/geo-sleuth/` = upstream `skills/geo-sleuth/` + `LICENSE`, commit and date in
  `vendor/geo-sleuth/SOURCE.md`. Refresh it with `tools/sync_upstream.py`.
- **Files changed inside `vendor/geo-sleuth/`: none so far.** Every change below is outside that folder.
  If a vendored file is ever patched, it is listed here with the reason.

## What Geo Engine changed and added

| Change | Where | Why |
|---|---|---|
| Packaged as a Claude Code plugin `geo-engine` with one skill, `geo` (Georgian + English triggers) | `.claude-plugin/`, `skills/geo/SKILL.md` | one entry point; the skill loads the geo-sleuth method and overrides a few rules |
| Rule: no reverse image search (photo upload to Baidu/Yandex) without explicit consent for that photo | `skills/geo/SKILL.md` | privacy |
| Rule: never write a case's place, coordinates or photos into tracked files; `cases/` git-ignored; pre-commit guard (photos, caches, large files, personal e-mail, non-noreply author) | `skills/geo/SKILL.md`, `.gitignore`, `scripts/hooks/pre-commit` | a solved case can reveal where someone lives |
| Launchers `geo` / `geo.cmd`: run any geo-sleuth script or engine tool, create case folders, handle paths with spaces | `geo`, `geo.cmd` | geo-sleuth's commands break when the skill path contains spaces |
| Windows fix: uv's venv launcher turns non-ASCII arguments (e.g. Georgian place names) into `?`; scripts are run through a shim that keeps Unicode | `tools/uvshim.py`, `tools/uv-shim.cmd` | `board.py` could not match Georgian candidate names |
| Python pinned to 3.12 for the scripts | launchers | the OCR package has no wheels for 3.13+ |
| OCR for scripts RapidOCR cannot read (Georgian, Armenian, Hebrew, Arabic, Thai…): RapidOCR's detector finds text boxes, Tesseract reads them (+ a whole-image pass); Tesseract is installed locally from conda-forge via micromamba (SHA-256-checked, no admin), language models from tessdata_best | `tools/ocr_tess.py`, `skills/geo/SKILL.md` | RapidOCR returned nothing for Georgian lettering |
| Local OpenStreetMap per country: download a Geofabrik extract once, build a SQLite database (R*Tree + tag-key index), query it with Overpass filter syntax (`geom`, `find`, `near`); output format of `osm.py`, plus multipolygon relations | `tools/osm_local.py` | Overpass queries took 40 s – 5 min and often failed under load |
| Rail-yard finder from OSM track lines (`landuse=railway` is incomplete in places) | `tools/track_density.py` | candidate areas for photos over rail yards |
| Multi-tower bearing matcher | `tools/tower_match.py` | camera search from several landmark x-positions (use with other constraints) |
| Polygon areas / centroids helper | `tools/geojson_areas.py` | — |
| Landmark-first geometry filter written into the method | `skills/geo/SKILL.md` §3.5 | the step that solved the first real test |
| Local registration helper | `scripts/register-local.mjs` | develop the plugin from a local folder |

## Third-party data and services

- OpenStreetMap data (ODbL) is queried live or downloaded by the user from Geofabrik into a local folder;
  none is shipped in this repository. Credit "© OpenStreetMap contributors" when publishing results.
- Satellite tiles, Street View and search engines are third-party services with their own terms.
- Model weights (CLIP by OpenAI, DINOv2 by Meta AI) are downloaded on first use from Hugging Face.
- Tesseract (Apache-2.0) comes from conda-forge; language models from tesseract-ocr/tessdata_best (Apache-2.0);
  micromamba (BSD-3-Clause) from mamba-org. All are downloaded by `ocr_tess.py setup`, none is shipped here.
- Tables in `vendor/geo-sleuth/data/` derived from Wikipedia are CC BY-SA 4.0
  (`vendor/geo-sleuth/data/README.md`).
