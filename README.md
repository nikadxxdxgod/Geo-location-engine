# Geo Engine

**Find where a photo was taken.** A Claude Code plugin built on
[geo-sleuth](https://github.com/Oldcircle/geo-sleuth) by Oldcircle, and modified.

[ქართული](README.ka.md)

> **Based on geo-sleuth.** The geolocation method and most of the code come from geo-sleuth (MIT).
> This repository packages it as a Claude Code plugin and adds Georgian support, a Windows fix and
> extra search tools. Everything that was changed or added is listed in [NOTICE.md](NOTICE.md).

Status: **v0.1, work in progress** (see [Roadmap](#roadmap)).

## What it does

Give Claude a photo and ask *"where was this taken?"* (or in Georgian, *„სად არის გადაღებული?“*).
The agent follows the geo-sleuth method:

- it reads the photo: text, signs and landmarks;
- it narrows the location down with OpenStreetMap geometry, elevation skylines, satellite imagery and Street View;
- it records every clue and candidate on a candidate board.

The answer contains coordinates with an error radius, the camera heading, an evidence image and a confidence level for each tier (city, area, road, building).

It works worldwide. Accuracy depends on three things:

- whether the photo shows something unique (text, a landmark, a skyline, a railway or power line);
- how complete OpenStreetMap is in the area;
- whether Street View covers it.

First real test: a window photo with no EXIF data and no readable text except lettering on a railway car. The reported radius was ±100 m; the true position was about 10 m away.

## Install

In Claude Code:

```text
/plugin marketplace add nikadxxdxgod/Geo-location-engine
/plugin install geo-engine@geo-engine
```

Requirements:

- [`uv`](https://docs.astral.sh/uv/) and `curl`. uv installs Python 3.12 and each script's packages on first use.
- Google Chrome or Playwright Chromium, only for reverse image search.
- About 2.5 GB of disk for Python packages and the CLIP/DINOv2 models, plus caches per photo.
- No GPU is needed. The models run on the CPU, slowly.

Check the setup with `geo doctor` (add `--network` to check service reachability).

### Local OpenStreetMap (optional, recommended)

Overpass queries can take minutes and fail under load. Store a country locally once, and later queries take seconds:

```bash
geo osm_local fetch GE      # ISO code or Geofabrik id; downloads <country>-latest.osm.pbf (MD5-checked)
geo osm_local build GE      # SQLite database next to it
geo osm_local status
geo osm_local geom '["railway"="rail"]' --bbox 41.62,44.68,41.82,45.05 --out rails.geojson
```

- **Where the data goes:** `$GEO_DATA_DIR`, or `%LOCALAPPDATA%\geo-engine` (Windows) / `~/.cache/geo-engine` (elsewhere). It is never stored in the repository.
- **Source:** extracts by [Geofabrik](https://download.geofabrik.de/), data © OpenStreetMap contributors (ODbL).
- **Size:** the database is about 4–5× the `.pbf`. Georgia: a 103 MB download became a 467 MB database, built in 9 minutes on a 2-core laptop.
- **Coverage check:** a query runs locally only when the whole bbox lies inside the country's Geofabrik boundary. Otherwise use Overpass, because an empty local answer could be mistaken for "nothing here".

### OCR for other scripts (optional)

RapidOCR reads Latin and CJK text but not Georgian, Armenian, Hebrew, Arabic, Thai and others. For those scripts there is a Tesseract pass:

```bash
geo ocr_tess setup --langs kat,eng     # installs Tesseract locally (micromamba + conda-forge, no admin), ~165 MB
geo ocr_tess read photo.jpg --lang kat+eng --out ocr_tess.json --draw ocr_tess.png
```

### Working on the engine locally

```bash
git clone https://github.com/nikadxxdxgod/Geo-location-engine "Geo Engine"
cd "Geo Engine"
git config core.hooksPath scripts/hooks      # privacy guard, see below
node scripts/register-local.mjs              # load this folder as a plugin in new Claude Code sessions
```

## Use

In Claude Code: share the photo and ask where it was taken. The `geo` skill handles everything from there.

By hand:

```bash
D=$(./geo case my-photo) && cd "$D"                    # cases/<date>-my-photo/
cp ~/Pictures/photo.jpg photo.jpg
../../geo intake photo.jpg --out-dir intake --no-rev   # metadata, crops, OCR; no upload
../../geo board init --photo photo.jpg                 # candidate board
../../geo                                              # list of all scripts and tools
```

On Windows, use `geo.cmd` from cmd or PowerShell.

## Privacy and responsible use

- **Uploads:** reverse image search sends the photo to Baidu and Yandex. The skill keeps it off unless you allow it for that photo. The other services only receive coordinates.
- **Cases:** a solved case can show where someone lives, so cases never leave your computer:
  - `cases/` is git-ignored;
  - the pre-commit hook blocks photos, caches, files over 5 MB, personal e-mail addresses and non-noreply authors.
- Use it on your own photos or ones you have permission to analyze. Never use it to find people who have not agreed to be found.

## Roadmap

- [x] Plugin and skill (Georgian and English triggers), launchers, case folders
- [x] Windows fix for non-ASCII arguments (`tools/uvshim.py`)
- [x] Rail-yard finder (`tools/track_density.py`)
- [x] Local OpenStreetMap extracts per country (`tools/osm_local.py`)
- [ ] Georgia region pack (`regions/ge`)
- [x] OCR for Georgian and other scripts (`tools/ocr_tess.py`)
- [ ] Landmark-bearing filter as a script tied to the candidate board
- [ ] Hook that blocks uploads without consent
- [ ] Test set with known answers
- [ ] Offer the Georgia pack and the Windows fix to geo-sleuth upstream

## License

MIT, see [LICENSE](LICENSE).

- `vendor/geo-sleuth/` is geo-sleuth, MIT, Copyright (c) 2026 Oldcircle.
- Tables derived from Wikipedia are CC BY-SA 4.0.
- OpenStreetMap results: © OpenStreetMap contributors.

Details are in [NOTICE.md](NOTICE.md).
