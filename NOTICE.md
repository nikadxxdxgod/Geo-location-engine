# Notice: what Geo Engine is built on and what it changed

## Based on geo-sleuth

Geo Engine is built on **[geo-sleuth](https://github.com/Oldcircle/geo-sleuth) by Oldcircle**
(MIT License, Copyright (c) 2026 Oldcircle). The whole photo-geolocation method comes from it: the
`SKILL.md` flow and hard rules, the candidate board (`board.py`), and the 25 scripts for OCR, reverse
image search, OpenStreetMap, sun and shadows, elevation skylines, satellite tiles, CLIP and DINOv2
ranking, street view, camera pose and evidence images.

- Copy: `skills/geo/vendor/geo-sleuth/` = upstream `skills/geo-sleuth/` + `LICENSE`, commit and date in
  its `SOURCE.md`. Refresh it with `geo sync_upstream`.
- **One change inside the copy:** upstream's `SKILL.md` is stored as `METHOD.md`, with its content
  unchanged. Agents that scan skill folders recursively would otherwise load geo-sleuth as a second skill,
  without Geo Engine's rules. `sync_upstream` does the rename.
- **Files whose content changed inside the copy: none so far.** Every other change below is outside it.
  If a vendored file is ever patched, it is listed here with the reason.

## What Geo Engine changed and added

Paths are relative to `skills/geo/` unless they start with `/`.

| Change | Where | Why |
|---|---|---|
| One self-contained skill folder, `geo`, usable by any agent that reads Agent Skills (Claude Code, Codex, Gemini CLI, Cursor, Copilot…), also packaged as a Claude Code plugin `geo-engine`; Georgian + English triggers | `SKILL.md`, `/.claude-plugin/`, `/AGENTS.md` | one entry point for every agent; the skill loads the geo-sleuth method and overrides a few rules |
| Rule, enforced by the launcher: no reverse image search (photo upload to Baidu/Yandex) without explicit consent for that photo — `intake` gets `--no-rev`, `revimg <image>` refuses, unless the call has `--allow-upload` | `SKILL.md`, `tools/launch.py` | privacy |
| Replaces geo-sleuth's hard rule 0 (ask when the photo isn't the user's): any photo is fine, no questions about ownership and no proof; the user's word that a person agreed is enough; still not for finding a person who hasn't agreed | `SKILL.md` §1, §3.11–3.12 (the vendored `METHOD.md` is unchanged) | agents refused even when the user had confirmed that the place was their own home |
| Rule: never write a case's place, coordinates or photos into shared files; case folders get a `.gitignore`; pre-commit guard (photos, caches, large files, personal e-mail, non-noreply author) | `SKILL.md`, `tools/launch.py`, `/.gitignore`, `/scripts/hooks/pre-commit` | a solved case can reveal where someone lives |
| Launchers `geo` / `geo.cmd` + `tools/launch.py`: run any geo-sleuth script or engine tool, create case folders, add the engine's region packs, handle paths with spaces | `geo`, `geo.cmd`, `tools/launch.py` | geo-sleuth's commands break when the skill path contains spaces |
| Windows fix: uv's venv launcher turns non-ASCII arguments (e.g. Georgian place names) into `?`; scripts are run through a shim that keeps Unicode | `tools/uvshim.py`, `tools/uv-shim.cmd` | `board.py` could not match Georgian candidate names |
| Python pinned to 3.12 for the scripts | launchers | the OCR package has no wheels for 3.13+ |
| OCR for scripts RapidOCR cannot read (Georgian, Armenian, Hebrew, Arabic, Thai…): RapidOCR's detector finds text boxes, Tesseract reads them (+ a whole-image pass); Tesseract is installed locally from conda-forge via micromamba (SHA-256-checked, no admin), language models from tessdata_best | `tools/ocr_tess.py`, `SKILL.md` | RapidOCR returned nothing for Georgian lettering |
| Local OpenStreetMap per country: download a Geofabrik extract once, build a SQLite database (R*Tree + tag-key index), query it with Overpass filter syntax including key-regex filters (`geom`, `find`, `near`); output format of `osm.py`, plus multipolygon relations | `tools/osm_local.py` | Overpass queries took 40 s – 5 min and often failed under load |
| Keyword image search on Bing's international market (numbered contact sheet, no photo upload) for places without Street View; geo-sleuth's `revimg --query` searches Chinese engines | `tools/img_search.py` | the first test round's forest/monastery photo had no Street View and `revimg --query` returned an empty Bing China page |
| Facades facing open space (building outlines, outward normal, no other building within --depth m) as aimed street-view targets | `tools/facade_targets.py`, `SKILL.md` §3.8 | a city-wide sweep of 7,000 views took about an hour on a CPU |
| Rule: list candidates from every kind of place (park, garden, monastery and church grounds, recreation areas, cemeteries…), with the key-regex filter | `SKILL.md` §3.7 | the first test round searched only `leisure=park` and missed monastery grounds |
| Rail-yard finder from OSM track lines (`landuse=railway` is incomplete in places); output readable by `board.py add --from` and `landmark_filter` | `tools/track_density.py` | candidate areas for photos over rail yards |
| Window-view solver: tries every wall of every building around as the camera position and ranks buildings by how well identified building corners land in the photo (columns alone are enough; roof heights from `building:levels`; hidden corners penalised; drop-one test), plus straightening of tilted photos | `tools/window_pose.py`, `SKILL.md` §3.14 | geo-sleuth's `pose.py` needs the height of every point and a start position |
| Multi-tower bearing matcher | `tools/tower_match.py` | camera search from several landmark x-positions (use with other constraints) |
| Polygon areas / centroids helper | `tools/geojson_areas.py` | — |
| Georgia region pack: admin table from OSM (regions, autonomous republics, municipalities; de facto and de jure trees explained), landline area code → municipality lookup, 12 sourced clue entries (phone codes, plates, scripts, Svan towers, metro, climate) | `regions/ge/`, `/scripts/build_ge_pack.py` | geo-sleuth had no Georgia pack; loaded through `GEO_SLEUTH_REGIONS` by the launcher |
| Landmark-bearing filter: samples every candidate area, solves the heading per point from identified landmarks' pixel columns (two landmarks, or one plus a heading / across-line / along-line constraint, optional focal range), reports fit / no fit per area and records a computed clue and evidence on the candidate board | `tools/landmark_filter.py`, `SKILL.md` §3.5 | the step that solved the first real test, now a script instead of hand calculation |
| Local registration helper | `/scripts/register-local.mjs` | develop the plugin from a local folder |

## Third-party data and services

- OpenStreetMap data (ODbL) is queried live or downloaded by the user from Geofabrik into a local folder;
  none is shipped in this repository. Credit "© OpenStreetMap contributors" when publishing results.
- Satellite tiles, Street View and search engines are third-party services with their own terms.
- Model weights (CLIP by OpenAI, DINOv2 by Meta AI) are downloaded on first use from Hugging Face.
- Tesseract (Apache-2.0) comes from conda-forge; language models from tesseract-ocr/tessdata_best (Apache-2.0);
  micromamba (BSD-3-Clause) from mamba-org. All are downloaded by `ocr_tess setup`, none is shipped here.
- Tables in `skills/geo/vendor/geo-sleuth/data/` derived from Wikipedia are CC BY-SA 4.0
  (see `data/README.md` there).
- `skills/geo/regions/ge/data/`: derived from OpenStreetMap (ODbL) and Wikipedia (CC BY-SA 4.0); sources and
  dates are in each table's `_meta`.
