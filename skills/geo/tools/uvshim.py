"""uv-ის შუამავალი (shim) Windows-ისთვის.

პრობლემა: uv 0.13.12-ის Windows-ის „trampoline“ (სკრიპტის გარემოს python.exe) არა-ASCII არგუმენტებს
„?“-ად აქცევს — ქართული სახელები (მაგ. „თბილისი“) სკრიპტამდე „???????“-ად აღწევს.
გამოსავალი: სკრიპტის PEP 723 დამოკიდებულებებს ვკითხულობთ და `uv run --with … python <script>`-ით ვუშვებთ —
ამ გზით ძირითადი Python-ი იშვება და Unicode არ იკარგება.

გამოძახება იგივეა, რაც uv-ის: `uvshim.py run [uv-ის ალმები] <script.py> [არგუმენტები]`.
სხვა ბრძანებები (არა `run <script.py>`) ნამდვილ uv-ს გადაეცემა უცვლელად.
"""
import os
import re
import subprocess
import sys
import tomllib

REAL_UV = os.environ.get("GEO_REAL_UV") or "uv"
META = re.compile(r"(?m)^# /// script\s*$\n((?:^#(?: .*)?\n)*?)^# ///\s*$")


def script_deps(path: str) -> tuple[list[str], str | None]:
    """PEP 723 ბლოკიდან: დამოკიდებულებები და requires-python."""
    with open(path, encoding="utf-8") as f:
        m = META.search(f.read())
    if not m:
        return [], None
    toml = "".join(line[2:] if line.startswith("# ") else line[1:] for line in m.group(1).splitlines(keepends=True))
    data = tomllib.loads(toml)
    return list(data.get("dependencies", [])), data.get("requires-python")


def exec_script(script: str, rest: list[str]) -> None:
    """uv-ის გარემოში: UV ცვლადი ისევ shim-ზე (uv run მას თავის გზით გადაწერს), მერე სკრიპტი __main__-ად."""
    import runpy
    if os.environ.get("GEO_SHIM_CMD"):
        os.environ["UV"] = os.environ["GEO_SHIM_CMD"]
    sys.argv = [script, *rest]
    sys.path.insert(0, os.path.dirname(os.path.abspath(script)))
    runpy.run_path(script, run_name="__main__")


def main() -> int:
    args = sys.argv[1:]
    if args[:1] == ["--exec"]:
        exec_script(args[1], args[2:])
        return 0
    if not args or args[0] != "run":
        return subprocess.call([REAL_UV, *args])
    flags, i = [], 1
    while i < len(args) and args[i].startswith("-"):
        flags.append(args[i])
        i += 1
    if i >= len(args) or not args[i].endswith(".py"):
        return subprocess.call([REAL_UV, *args])
    script, rest = args[i], args[i + 1:]
    deps, _ = script_deps(script)
    cmd = [REAL_UV, "run", "--no-project", "--quiet", *flags, *(f"--with={d}" for d in deps),
           "python", os.path.abspath(__file__), "--exec", script, *rest]
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
