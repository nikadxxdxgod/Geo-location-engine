#!/usr/bin/env bash
# Geo Engine launcher (Git Bash / Linux / macOS).
#   geo <script> [args]     run vendor/geo-sleuth/scripts/<script>.py, or tools/<script>.py
#   geo case <name>         create cases/<date>-<name>/ and print its path
# Scripts write board.json and .geo-cache/ into the current directory: cd into the case folder first.
set -euo pipefail

ENGINE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export CLAUDE_SKILL_DIR="$ENGINE/vendor/geo-sleuth"
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
export UV_PYTHON="${UV_PYTHON:-3.12}"        # rapidocr-onnxruntime has no wheels for 3.13+

# uv: PATH first, then the portable install used on Windows
if command -v uv >/dev/null 2>&1; then REAL_UV="$(command -v uv)"
elif [ -n "${LOCALAPPDATA:-}" ] && [ -x "$LOCALAPPDATA/Programs/uv/uv.exe" ]; then REAL_UV="$LOCALAPPDATA/Programs/uv/uv.exe"
else echo "uv not found: https://docs.astral.sh/uv/getting-started/installation/" >&2; exit 1; fi

if [ $# -eq 0 ]; then
  echo "usage: geo <script> [args] | geo case <name>"
  echo "geo-sleuth: $(ls "$CLAUDE_SKILL_DIR/scripts" | grep -v '^_' | sed 's/\.py$//' | tr '\n' ' ')"
  echo "tools:      $(ls "$ENGINE/tools" | grep '\.py$' | grep -v '^uvshim' | sed 's/\.py$//' | tr '\n' ' ')"
  exit 0
fi

if [ "$1" = "case" ]; then
  # installed as a plugin (cache folder, replaced on update) -> keep cases in the working directory
  case "$ENGINE" in */.claude/plugins/*) default_cases="$PWD/geo-cases" ;; *) default_cases="$ENGINE/cases" ;; esac
  dir="${GEO_CASES_DIR:-$default_cases}/$(date +%Y-%m-%d)-${2:?case name required}"
  mkdir -p "$dir"
  echo "$dir"
  exit 0
fi

GEO_PY="$("$REAL_UV" python find "$UV_PYTHON" 2>/dev/null || true)"
if [ -z "$GEO_PY" ]; then "$REAL_UV" python install "$UV_PYTHON" >&2; GEO_PY="$("$REAL_UV" python find "$UV_PYTHON")"; fi
export GEO_PY GEO_REAL_UV="$REAL_UV"

name="${1%.py}"; shift
if [ -f "$CLAUDE_SKILL_DIR/scripts/$name.py" ]; then
  case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
      # Windows: uv's venv trampoline turns non-ASCII arguments into "?" -> go through tools/uvshim.py
      export GEO_SHIM_CMD="$(cygpath -w "$ENGINE/tools/uv-shim.cmd")"
      export UV="$GEO_SHIM_CMD"
      exec "$GEO_PY" "$ENGINE/tools/uvshim.py" run "$CLAUDE_SKILL_DIR/scripts/$name.py" "$@" ;;
    *)
      export UV="$REAL_UV"
      exec "$REAL_UV" run --quiet "$CLAUDE_SKILL_DIR/scripts/$name.py" "$@" ;;
  esac
elif [ -f "$ENGINE/tools/$name.py" ]; then
  exec "$GEO_PY" "$ENGINE/tools/$name.py" "$@"
else
  echo "unknown script: $name (run geo without arguments for the list)" >&2; exit 2
fi
