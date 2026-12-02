"""Geo Engine launcher core, called by `geo` (bash) and `geo.cmd` (cmd / PowerShell).

  geo                         list the geo-sleuth scripts and the engine tools
  geo <script> [args]         run vendor/geo-sleuth/scripts/<script>.py, or tools/<script>.py
  geo case <name>             create a case folder and print its path
  geo path                    print this skill's folder

The shell launchers only find uv and Python 3.12; everything else happens here, the same on every
system and for every agent.

Uploads need consent. intake.py and revimg.py send the photo to Baidu and Yandex (reverse image search).
`geo intake` therefore always runs with --no-rev, and `geo revimg <image>` refuses, unless the call
carries --allow-upload. An agent adds --allow-upload only when the user allowed uploading this photo.
"""
import os
import shutil
import sys
from datetime import date
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
VENDOR = SKILL / "vendor" / "geo-sleuth"
TOOLS = SKILL / "tools"
REGIONS = SKILL / "regions"
INTERNAL_TOOLS = {"launch", "uvshim"}
# revimg.py options that take a value: everything else that is not an option is an image to upload
REVIMG_VALUE_OPTS = {"--out-dir", "--engines", "--query", "--text-engines", "--proxy", "--exclude",
                     "--similar-pages", "--similar-sheet"}
CONSENT_HINT = "Add --allow-upload only if the user allowed uploading this photo in this conversation."
# output options whose folder some geo-sleuth scripts expect to exist already (gsv.py sheet --out sv/x.jpg failed)
OUTPUT_OPTS = {"--out", "--sheet", "--heat", "--save", "--geojson", "--draw"}


def say(msg: str) -> None:
    print(f"geo: {msg}", file=sys.stderr)


def cases_base() -> Path:
    """$GEO_CASES_DIR; in a checkout of this repository <repo>/cases; otherwise ./geo-cases."""
    if os.environ.get("GEO_CASES_DIR"):
        return Path(os.environ["GEO_CASES_DIR"]).expanduser()
    repo = SKILL.parent.parent
    if (repo / ".git").exists() and (repo / ".claude-plugin").is_dir():
        return repo / "cases"
    # installed copies (plugin cache, ~/.agents/skills …) are replaced on update: keep cases where the user works
    return Path.cwd() / "geo-cases"


def new_case(name: str) -> int:
    if not name or any(c in name for c in '/\\:*?"<>|') or name in (".", ".."):
        say("case name required (letters, digits, '-' or '_')")
        return 2
    base = cases_base()
    case = base / f"{date.today():%Y-%m-%d}-{name}"
    case.mkdir(parents=True, exist_ok=True)
    ignore = base / ".gitignore"
    if not ignore.exists():  # a solved case can show where someone lives: never let git pick it up
        ignore.write_text("# Geo Engine cases can reveal where someone lives. Never commit them.\n*\n", encoding="utf-8")
    print(case)
    return 0


def listing() -> int:
    vendor = sorted(p.stem for p in (VENDOR / "scripts").glob("*.py") if not p.name.startswith("_"))
    tools = sorted(p.stem for p in TOOLS.glob("*.py") if p.stem not in INTERNAL_TOOLS)
    print("usage: geo <script> [args] | geo case <name> | geo path")
    print("geo-sleuth: " + " ".join(vendor))
    print("tools:      " + " ".join(tools))
    return 0


def find_script(name: str) -> Path | None:
    name = name[:-3] if name.endswith(".py") else name
    for folder in (VENDOR / "scripts", TOOLS):
        p = folder / f"{name}.py"
        if p.is_file() and name not in INTERNAL_TOOLS and not name.startswith("_"):
            return p
    return None


def revimg_images(args: list[str]) -> list[str]:
    images, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in REVIMG_VALUE_OPTS:
            skip = True
        elif not a.startswith("-"):
            images.append(a)
    return images


def gate_uploads(name: str, args: list[str]) -> list[str] | None:
    """Returns the arguments to run with, or None when the call must not run."""
    allow = "--allow-upload" in args
    args = [a for a in args if a != "--allow-upload"]
    if any(a in ("-h", "--help") for a in args):
        return args
    if name == "intake":
        if allow:
            say("intake may upload this photo to Baidu and Yandex (--allow-upload)")
        elif "--no-rev" not in args:
            args.append("--no-rev")
            say("intake runs with --no-rev: the photo is not uploaded. " + CONSENT_HINT)
    elif name == "revimg" and revimg_images(args):
        if not allow:
            say("revimg uploads images to Baidu and Yandex and was not run. " + CONSENT_HINT
                + " Keyword search (--query without images) needs no consent.")
            return None
        say("revimg uploads the given images (--allow-upload)")
    elif allow:
        say(f"--allow-upload has no effect on {name}")
    return args


def make_output_dirs(args: list[str]) -> None:
    for opt, val in zip(args, args[1:]):
        if opt in OUTPUT_OPTS and not val.startswith("-"):
            parent = Path(val).parent
            if str(parent) not in ("", ".") and not parent.exists():
                parent.mkdir(parents=True, exist_ok=True)


def run(target: Path, args: list[str]) -> int:
    make_output_dirs(args)
    env = os.environ
    env["CLAUDE_SKILL_DIR"] = str(VENDOR)  # geo-sleuth's own commands refer to its folder by this name
    env["GEO_SKILL_DIR"] = str(SKILL)
    extra = [p for p in env.get("GEO_SLEUTH_REGIONS", "").split(os.pathsep) if p.strip()]
    if REGIONS.is_dir() and str(REGIONS) not in extra:
        extra.insert(0, str(REGIONS))
    env["GEO_SLEUTH_REGIONS"] = os.pathsep.join(extra)
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("UV_PYTHON", "3.12")  # rapidocr-onnxruntime has no wheels for 3.13+
    real_uv = env.get("GEO_REAL_UV") or shutil.which("uv")
    if not real_uv:
        say("uv not found: https://docs.astral.sh/uv/getting-started/installation/")
        return 1
    env["GEO_REAL_UV"] = real_uv
    if os.name == "nt":
        # uv's venv launcher on Windows turns non-ASCII arguments (Georgian names…) into "?":
        # run through tools/uvshim.py, and point child scripts (they call $UV) at the same shim
        env["GEO_PY"] = sys.executable
        env["GEO_SHIM_CMD"] = env["UV"] = str(TOOLS / "uv-shim.cmd")
        sys.path.insert(0, str(TOOLS))
        import uvshim
        uvshim.REAL_UV = real_uv
        sys.argv = [str(TOOLS / "uvshim.py"), "run", str(target), *args]
        return uvshim.main()
    env["UV"] = real_uv
    os.execv(real_uv, [real_uv, "run", "--quiet", str(target), *args])
    return 0  # not reached


def main() -> int:
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        return listing()
    if argv[0] == "case":
        return new_case(argv[1] if len(argv) > 1 else "")
    if argv[0] == "path":
        print(SKILL)
        return 0
    target = find_script(argv[0])
    if target is None:
        say(f"unknown script: {argv[0]} (run geo without arguments for the list)")
        return 2
    args = gate_uploads(target.stem, argv[1:])
    if args is None:
        return 3
    return run(target, args)


if __name__ == "__main__":
    sys.exit(main())
