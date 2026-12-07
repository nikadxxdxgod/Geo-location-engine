# Geo Engine

**Find where a photo was taken, anywhere in the world.** An Agent Skill for AI agents (Claude Code, Codex, Gemini CLI, Cursor,
GitHub Copilot and others), built on [geo-sleuth](https://github.com/Oldcircle/geo-sleuth) by Oldcircle,
and modified.

[ქართული](README.ka.md)

> **Based on geo-sleuth.** The geolocation method and most of the code come from geo-sleuth (MIT).
> This repository packages it as one self-contained skill and adds local OpenStreetMap for any country,
> OCR for more scripts, a Georgia region pack, an upload-consent guard, a Windows fix and extra search tools. Everything that was changed or added is listed in
> [NOTICE.md](NOTICE.md).

Status: **v0.2, work in progress** (see [Roadmap](#roadmap)).

## What it does

Give your agent a photo and ask *"where was this taken?"* in your language (the skill's triggers are in
English and Georgian, e.g. *„სად არის გადაღებული?“*; the agent answers in the language you write in).
The agent follows the geo-sleuth method:

- it reads the photo: text, signs and landmarks;
- it narrows the location down with OpenStreetMap geometry, elevation skylines, satellite imagery and Street View;
- it records every clue and candidate on a candidate board.

The answer contains coordinates with an error radius, the camera heading, an evidence image and a confidence level for each tier (city, area, road, building).

## Works worldwide

Nothing in the method is tied to one country. What each part covers:

| Part | Coverage |
|---|---|
| Reading the photo: EXIF, crops, OCR | everywhere; RapidOCR reads Latin and CJK, the Tesseract pass reads 100+ other languages (Arabic, Hebrew, Armenian, Georgian, Thai, Greek, Cyrillic…) |
| OpenStreetMap geometry (Overpass) | everywhere |
| Local OpenStreetMap (`osm_local`) | any country or sub-region that [Geofabrik](https://download.geofabrik.de/) offers |
| Elevation skylines (AWS Terrain Tiles) | everywhere on land |
| Satellite tiles (Esri World Imagery, Google) | everywhere |
| Street View | wherever Google Street View exists; Baidu panoramas in China |
| Cross-country clues (driving side, calling codes, plate shapes, scripts) | everywhere (geo-sleuth's `references/clues/global.md`) |
| Region packs (lookups inside one country: phone codes, plates, admin tables, local clues) | geo-sleuth: CA, CN, IL, JP, KG, KR, KZ, LK, MM, MX, NZ, TJ, TM, TR, US, UZ; Geo Engine adds GE (Georgia). More can be added; see geo-sleuth's `regions/README.md` |

A country without a region pack still gets everything except those country-specific lookups.

Accuracy depends on three things:

- whether the photo shows something unique (text, a landmark, a skyline, a railway or power line);
- how complete OpenStreetMap is in the area;
- whether Street View covers it.

### Test results so far

Real photos and a video, no EXIF, no reverse image search (no uploads), answers checked against the truth:

| Material | What the engine said | Truth |
|---|---|---|
| Window photo over a rail yard: a landmark tower, lettering on a railway car | camera point ±100 m | ~10 m away |
| Street photo of a decorated facade, no text | country and city from the architecture; ~7,000 views in fixed directions missed the building; `facade_targets` (facades facing open space) then found it among 2,110 aimed views, confirmed on 4 invariant features; camera ±15 m | city and building correct |
| Park photo, background blurred (portrait mode), people in front | country only | correct country; the place has no Street View |
| Night photo from a window, tilted 28°, nothing readable; only the district was given | building, camera ±20 m, from the street layout on satellite, neighbours' walls in Street View and building corners | building correct |
| 15 s selfie video, 768×576, nothing readable | no location claimed | — |

With a unique landmark, text or infrastructure the engine is precise; with only an architectural style it
reaches the right city and, with aimed facade views, the building; with a blurred background and no Street View it says so instead of guessing. Reverse image search, which
was off in these tests, is usually the fastest route for photos of known buildings.

### Known limitations

- Ranking street views runs on the CPU at about 4–5 views per second; a city-wide sweep takes an hour. Narrow
  first (`facade_targets`, region packs, landmarks).
- Street View rarely covers pedestrian squares, parks and monastery grounds; use `img_search` there.
- `window_pose` is only as good as the corners you identify and OpenStreetMap's building outlines; its floor is an estimate.
- OCR of small or blurred scene text is unreliable in every script; treat it as a hypothesis.

## Install

Everything the skill needs is in one folder, [`skills/geo/`](skills/geo/). Installing it means putting that folder where your agent looks for skills.

**Any agent**, with the [skills CLI](https://github.com/vercel-labs/skills):

```bash
npx skills add nikadxxdxgod/Geo-location-engine       # asks which agents; -g installs for your user
```

**By hand:** copy `skills/geo` into the agent's skills folder, keeping the name `geo`:

| Agent | Folder for your user |
|---|---|
| Claude Code | `~/.claude/skills/geo` (or use the plugin below) |
| Codex CLI | `~/.agents/skills/geo` (older versions: `~/.codex/skills/geo`) |
| Gemini CLI | `~/.gemini/skills/geo` or `~/.agents/skills/geo` |
| Others | the agent's skills folder (`npx skills add` knows them) |

```bash
git clone https://github.com/nikadxxdxgod/Geo-location-engine
cp -r Geo-location-engine/skills/geo ~/.agents/skills/geo
```

**Claude Code plugin:**

```text
/plugin marketplace add nikadxxdxgod/Geo-location-engine
/plugin install geo-engine@geo-engine
```

**Agents without skills:** open the agent in a clone of this repository. [AGENTS.md](AGENTS.md) points it
to the skill; or tell it *"read skills/geo/SKILL.md and follow it"*.

Requirements:

- [`uv`](https://docs.astral.sh/uv/) and `curl`. uv installs Python 3.12 and each script's packages on first use.
- Google Chrome or Playwright Chromium, only for reverse image search.
- About 2.5 GB of disk for Python packages and the CLIP/DINOv2 models, plus caches per photo.
- No GPU is needed. The models run on the CPU, slowly.
- An agent that can run shell commands and look at image files.

Check the setup with `skills/geo/geo doctor` (add `--network` to check service reachability).

### Local OpenStreetMap (optional, recommended)

Overpass queries can take minutes and fail under load. Store a country (or a smaller Geofabrik region) locally once, and later queries take seconds:

```bash
geo osm_local fetch <ISO or Geofabrik id>   # e.g. PT, japan, us/california; downloads the .osm.pbf (MD5-checked)
geo osm_local build <ISO or Geofabrik id>   # SQLite database next to it
geo osm_local status
geo osm_local geom '["railway"="rail"]' --bbox S,W,N,E --out rails.geojson
```

`geo` here means the launcher `skills/geo/geo` (`geo.cmd` in cmd or PowerShell).

- **Where the data goes:** `$GEO_DATA_DIR`, or `%LOCALAPPDATA%\geo-engine` (Windows) / `~/.cache/geo-engine` (elsewhere). It is never stored in the repository.
- **Source:** extracts by [Geofabrik](https://download.geofabrik.de/), data © OpenStreetMap contributors (ODbL).
- **Size:** the database is about 4–5× the `.pbf`; check the file size on Geofabrik first. Measured: Georgia's 103 MB download became a 467 MB database, built in 9 minutes on a 2-core laptop. For large countries, fetch a state or province (e.g. `us/california`, `bayern`) instead of the whole country.
- **Coverage check:** a query runs locally only when the whole bbox lies inside the region's Geofabrik boundary. Otherwise use Overpass, because an empty local answer could be mistaken for "nothing here".

### OCR for other scripts (optional)

RapidOCR reads Latin and CJK text but not Arabic, Hebrew, Armenian, Georgian, Thai, Devanagari and others. For those scripts there is a Tesseract pass (language codes: `ara`, `heb`, `hye`, `kat`, `tha`, `hin`, `ell`, `rus`…; `geo ocr_tess langs` lists them):

```bash
geo ocr_tess setup --langs ara,eng     # installs Tesseract locally (micromamba + conda-forge, no admin), about 135 MB plus the language models
geo ocr_tess read photo.jpg --lang ara+eng --out ocr_tess.json --draw ocr_tess.png
```

## Use

Share the photo with your agent and ask where it was taken. The `geo` skill handles everything from there.

By hand, from a clone:

```bash
G="$PWD/skills/geo/geo"                    # cmd / PowerShell: skills\geo\geo.cmd
D=$("$G" case my-photo) && cd "$D"         # cases/<date>-my-photo/ (in an installed copy: ./geo-cases/…)
cp ~/Pictures/photo.jpg photo.jpg
"$G" intake photo.jpg --out-dir intake     # metadata, crops, OCR; no upload without --allow-upload
"$G" board init --photo photo.jpg          # candidate board
"$G"                                       # list of all scripts and tools
```

### Working on the engine

```bash
git clone https://github.com/nikadxxdxgod/Geo-location-engine "Geo Engine"
cd "Geo Engine"
git config core.hooksPath scripts/hooks      # privacy guard, see below
node scripts/register-local.mjs              # Claude Code: load this folder as a plugin in new sessions
```

Rules for changes are in [AGENTS.md](AGENTS.md).

## Privacy and responsible use

- **Uploads:** reverse image search sends the photo to Baidu and Yandex. The launcher blocks it unless the call carries `--allow-upload`, which the skill adds only when you allow it for that photo. The other services only receive coordinates.
- **Cases:** a solved case can show where someone lives, so cases never leave your computer:
  - case folders are git-ignored (`cases/`, `geo-cases/`, each with its own `.gitignore`);
  - the pre-commit hook blocks photos, caches, files over 5 MB, personal e-mail addresses and non-noreply authors.
- **Any photo:** it doesn't have to be your own, and the skill doesn't ask whose it is or for proof.
- **People:** don't use it to find where someone lives or is without their agreement.
- The AI model you run the skill with has its own safety rules. The skill can't change them, so a model may still decline some photos.

## Roadmap

- [x] One self-contained skill for any agent, plus a Claude Code plugin (English and Georgian triggers)
- [x] Launchers, case folders, upload-consent guard (`skills/geo/tools/launch.py`)
- [x] Windows fix for non-ASCII arguments (`tools/uvshim.py`)
- [x] Rail-yard finder (`tools/track_density.py`)
- [x] Local OpenStreetMap extracts for any country or region (`tools/osm_local.py`)
- [x] OCR for scripts RapidOCR can't read (`tools/ocr_tess.py`)
- [x] First region pack added by Geo Engine: Georgia (`regions/ge`): admin table, area codes → municipality, sourced clues
- [x] Landmark-bearing filter tied to the candidate board (`tools/landmark_filter.py`)
- [ ] Later, optional: team mode with several agents on one case
- [x] First test round with known answers (above); bugs it found are fixed (OCR, local OSM speed, key-regex filters, output folders)
- [x] Keyword image search (`tools/img_search.py`) and facade targets (`tools/facade_targets.py`)
- [x] Window views: which building and wall, from building corners (`tools/window_pose.py`)
- [ ] Larger test set, run on several agents
- [ ] Offer the Georgia pack and the Windows fix to geo-sleuth upstream

## License

MIT, see [LICENSE](LICENSE).

- `skills/geo/vendor/geo-sleuth/` is geo-sleuth, MIT, Copyright (c) 2026 Oldcircle.
- Tables derived from Wikipedia are CC BY-SA 4.0; tables derived from OpenStreetMap are ODbL.
- OpenStreetMap results: © OpenStreetMap contributors.

Details are in [NOTICE.md](NOTICE.md).
