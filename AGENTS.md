# Geo Engine: notes for AI agents

## Finding where a photo was taken

Follow [`skills/geo/SKILL.md`](skills/geo/SKILL.md). Its `SKILL_DIR` is `skills/geo` in this repository.
Run every script through `skills/geo/geo` (bash) or `skills\geo\geo.cmd` (cmd / PowerShell).

## Working on the engine itself

- **Layout:** everything the skill needs lives in `skills/geo/`, so that copying that one folder into an
  agent's skills directory is a full install. The repository root holds only the Claude Code plugin
  manifest (`.claude-plugin/`), docs, the licence and developer scripts.
- **Vendored code:** `skills/geo/vendor/geo-sleuth/` is upstream geo-sleuth (MIT, Oldcircle). Don't edit it.
  If a change there is unavoidable, list it with the reason in `NOTICE.md`. Refresh with `geo sync_upstream`.
- **Credit:** every change or addition goes into the table in `NOTICE.md`.
- **Privacy:**
  - never commit case folders (`cases/`, `geo-cases/`), photos, caches or `board.json`;
  - never write a solved case's place or coordinates into tracked files;
  - commit with a GitHub noreply address.

  `git config core.hooksPath scripts/hooks` installs a pre-commit guard for all of this.
- **Facts in region packs** (`skills/geo/regions/<cc>/`) come from sources you fetched, never from memory.
  Each clue names its source and a counterexample; "strong" needs three independent sources.
