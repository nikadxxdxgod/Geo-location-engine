"""Copy the geo-sleuth skill from upstream into skills/geo/vendor/geo-sleuth/.

Upstream: https://github.com/Oldcircle/geo-sleuth (MIT, Copyright (c) 2026 Oldcircle).
Only `skills/geo-sleuth/` and the upstream LICENSE are copied. SOURCE.md records the commit.
Its SKILL.md is stored as METHOD.md (content unchanged): agents that scan skill folders recursively
would otherwise register geo-sleuth as a second skill, without Geo Engine's rules.
Files we changed inside vendor/ are listed in NOTICE.md; re-apply those changes after a sync.

Usage:  geo sync_upstream [--ref <branch|tag|commit>]   (default: main)
"""
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

REPO = "https://github.com/Oldcircle/geo-sleuth"
SKILL = Path(__file__).resolve().parent.parent
DEST = SKILL / "vendor" / "geo-sleuth"


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def main() -> None:
    ref = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else "main"
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "geo-sleuth"
        git("clone", "--quiet", "--filter=blob:none", REPO, str(src))
        git("checkout", "--quiet", ref, cwd=src)
        commit = git("log", "-1", "--format=%H %cs %s", cwd=src)
        if DEST.exists():
            shutil.rmtree(DEST)
        shutil.copytree(src / "skills" / "geo-sleuth", DEST,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".geo-cache"))
        shutil.copy2(src / "LICENSE", DEST / "LICENSE")
        (DEST / "SKILL.md").rename(DEST / "METHOD.md")
    sha, day, subject = commit.split(" ", 2)
    (DEST / "SOURCE.md").write_text(
        "# Source\n\n"
        f"Copied from [{REPO}]({REPO}) (`skills/geo-sleuth/` + `LICENSE`).\n\n"
        f"- Commit: `{sha}` ({day}) — {subject}\n"
        f"- Synced: {date.today().isoformat()} with `tools/sync_upstream.py` (in this skill folder)\n"
        "- License: MIT, Copyright (c) 2026 Oldcircle (see `LICENSE` in this folder). "
        "Tables in `data/` derived from Wikipedia are CC BY-SA 4.0 (see `data/README.md`).\n\n"
        "`SKILL.md` is stored as `METHOD.md` (content unchanged). Files changed by Geo Engine after copying "
        "are listed in the repository's `NOTICE.md`.\n",
        encoding="utf-8")
    print(f"skills/geo/vendor/geo-sleuth <- {REPO} @ {sha[:7]} ({day})")


if __name__ == "__main__":
    main()
