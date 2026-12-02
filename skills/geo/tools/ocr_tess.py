# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "pillow-heif", "numpy", "rapidocr-onnxruntime"]
# ///
"""OCR for scripts RapidOCR cannot read (Georgian, Armenian, Hebrew, Arabic, Thai, Greek, Cyrillic …) with Tesseract.

RapidOCR's detector finds text boxes (it works for any script); each box is cropped, upscaled and read by
Tesseract in the requested languages. A second pass reads the whole image (sparse text) to catch boxes the
detector missed. Text read only after upscaling is marked by its pass, like ocr.py; treat low confidence
as a hypothesis and check the crop yourself.

  setup --langs ara,eng [--fast]     install Tesseract locally if missing (micromamba + conda-forge, no admin)
                                     and download the language models (tessdata_best; --fast = smaller)
  read  <image> [--lang ara+eng] [--out ocr_tess.json] [--draw ocr_tess.png] [--min-conf 40]
                                     default --lang: every installed model (slower than naming the script)
  langs                              installed language models

Tesseract is looked up in: $TESSERACT_CMD, PATH, the local install from `setup`, standard install folders.
Language codes (Tesseract names): ara (Arabic), fas (Persian), heb (Hebrew), hye (Armenian), kat (Georgian),
hin (Hindi), tha (Thai), ell (Greek), rus, ukr, bul, srp, eng …
Data folder: $GEO_DATA_DIR, else %LOCALAPPDATA%\\geo-engine (Windows) or ~/.cache/geo-engine.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

UA = "geo-engine/0.1 (+https://github.com/nikadxxdxgod/Geo-location-engine)"
MAMBA = {  # micromamba release assets per platform
    ("Windows", "AMD64"): "micromamba-win-64",
    ("Linux", "x86_64"): "micromamba-linux-64",
    ("Linux", "aarch64"): "micromamba-linux-aarch64",
    ("Darwin", "arm64"): "micromamba-osx-arm64",
    ("Darwin", "x86_64"): "micromamba-osx-64",
}
MAMBA_URL = "https://github.com/mamba-org/micromamba-releases/releases/latest/download/"
TESSDATA = {"best": "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/",
            "fast": "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/"}


def base_dir() -> Path:
    if os.environ.get("GEO_DATA_DIR"):
        d = Path(os.environ["GEO_DATA_DIR"])
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        d = Path(os.environ["LOCALAPPDATA"]) / "geo-engine"
    else:
        d = Path.home() / ".cache" / "geo-engine"
    d.mkdir(parents=True, exist_ok=True)
    return d


def tessdata_dir() -> Path:
    d = base_dir() / "tessdata"
    d.mkdir(parents=True, exist_ok=True)
    return d


def env_dir() -> Path:
    return base_dir() / "tesseract-env"


def download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest.with_suffix(dest.suffix + ".part"), "wb") as f:
        shutil.copyfileobj(r, f)
    dest.with_suffix(dest.suffix + ".part").replace(dest)


def find_tesseract() -> str | None:
    cands = [os.environ.get("TESSERACT_CMD"), shutil.which("tesseract")]
    e = env_dir()
    cands += [str(e / "Library" / "bin" / "tesseract.exe"), str(e / "bin" / "tesseract")]
    if os.name == "nt":
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if root:
                cands += [str(Path(root) / "Tesseract-OCR" / "tesseract.exe"),
                          str(Path(root) / "Programs" / "Tesseract-OCR" / "tesseract.exe")]
    for c in cands:
        if c and Path(c).exists():
            return c
    return None


def cmd_setup(a) -> None:
    tess = find_tesseract()
    if tess:
        print(f"tesseract: {tess}")
    else:
        key = (platform.system(), platform.machine())
        asset = MAMBA.get(key)
        if not asset:
            sys.exit(f"no micromamba build for {key}: install Tesseract with your package manager")
        bindir = base_dir() / "bin"; bindir.mkdir(exist_ok=True)
        mm = bindir / ("micromamba.exe" if os.name == "nt" else "micromamba")
        if not mm.exists():
            print(f"downloading {asset} …", file=sys.stderr)
            download(MAMBA_URL + asset, mm)
            want = urllib.request.urlopen(urllib.request.Request(MAMBA_URL + asset + ".sha256", headers={"User-Agent": UA}),
                                          timeout=60).read().decode().split()[0]
            got = hashlib.sha256(mm.read_bytes()).hexdigest()
            if got != want:
                mm.unlink()
                sys.exit(f"micromamba SHA-256 mismatch ({got} != {want}); removed")
            if os.name != "nt":
                mm.chmod(0o755)
            print(f"micromamba SHA-256 ok", file=sys.stderr)
        print("installing tesseract from conda-forge (no admin) …", file=sys.stderr)
        r = subprocess.run([str(mm), "create", "-y", "-r", str(base_dir() / "mamba-root"), "-p", str(env_dir()),
                            "-c", "conda-forge", "--override-channels", "tesseract"])
        if r.returncode:
            sys.exit("micromamba failed (see above)")
        # trim: the package bundles every language (~340 MB, we keep our own models in tessdata/),
        # debug symbols, and micromamba's download cache
        for p in (env_dir() / "share" / "tessdata", env_dir() / "Library" / "share" / "tessdata"):
            shutil.rmtree(p, ignore_errors=True)
        for p in env_dir().rglob("*.pdb"):
            p.unlink(missing_ok=True)
        subprocess.run([str(mm), "clean", "-a", "-y"], capture_output=True,
                       env=dict(os.environ, MAMBA_ROOT_PREFIX=str(base_dir() / "mamba-root")))
        tess = find_tesseract()
        if not tess:
            sys.exit("tesseract was installed but not found in the environment")
        print(f"tesseract: {tess}")
    src = TESSDATA["fast" if a.fast else "best"]
    for lang in sorted(set(a.langs.split(",")) | {"osd"}):
        dest = tessdata_dir() / f"{lang}.traineddata"
        if dest.exists():
            continue
        url = (TESSDATA["fast"] if lang == "osd" else src) + f"{lang}.traineddata"
        print(f"model {lang} <- {url}", file=sys.stderr)
        download(url, dest)
    ver = subprocess.run([tess, "--version"], capture_output=True, text=True)
    print((ver.stdout or ver.stderr).splitlines()[0])
    print(f"models in {tessdata_dir()}: {', '.join(sorted(p.stem for p in tessdata_dir().glob('*.traineddata')))}")


def tess_run(tess: str, img_path: Path, lang: str, psm: int) -> list[dict]:
    env = dict(os.environ, TESSDATA_PREFIX=str(tessdata_dir()), OMP_THREAD_LIMIT="1")
    # TSV through -c instead of the "tsv" config file: setup trims share/tessdata, configs/ included
    r = subprocess.run([tess, str(img_path), "stdout", "-l", lang, "--psm", str(psm),
                        "-c", "tessedit_create_tsv=1", "-c", "tessedit_create_txt=0"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[:300])
    rows = []
    lines = r.stdout.splitlines()
    if not lines:
        return rows
    head = lines[0].split("\t")
    for ln in lines[1:]:
        parts = ln.split("\t")
        if len(parts) != len(head):
            continue
        d = dict(zip(head, parts))
        if d.get("level") != "5" or not d.get("text", "").strip():
            continue
        rows.append({"text": d["text"], "conf": float(d["conf"]), "line": (d["block_num"], d["par_num"], d["line_num"]),
                     "box": [int(d["left"]), int(d["top"]), int(d["left"]) + int(d["width"]), int(d["top"]) + int(d["height"])]})
    return rows


def join_lines(words: list[dict]) -> list[dict]:
    by = {}
    for w in words:
        by.setdefault(w["line"], []).append(w)
    out = []
    for ws in by.values():
        xs0 = [w["box"][0] for w in ws]; ys0 = [w["box"][1] for w in ws]
        xs1 = [w["box"][2] for w in ws]; ys1 = [w["box"][3] for w in ws]
        out.append({"text": " ".join(w["text"] for w in ws), "conf": round(sum(w["conf"] for w in ws) / len(ws), 1),
                    "box": [min(xs0), min(ys0), max(xs1), max(ys1)]})
    return out


def detect_boxes(im) -> list[list[int]]:
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    eng = RapidOCR()
    res, _ = eng(np.array(im.convert("RGB"))[:, :, ::-1], use_det=True, use_cls=False, use_rec=False)
    boxes = []
    for item in res or []:
        pts = item[0] if (len(item) == 3 and isinstance(item[1], str)) else item
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        boxes.append([int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))])
    return boxes


def cmd_read(a) -> None:
    from PIL import Image, ImageOps
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except Exception:
        pass
    tess = find_tesseract()
    if not tess:
        sys.exit("tesseract not found: run `ocr_tess.py setup --langs <code>,eng` (or set TESSERACT_CMD)")
    if not a.lang:
        have = sorted(p.stem for p in tessdata_dir().glob("*.traineddata") if p.stem != "osd")
        if not have:
            sys.exit("no language models installed: run `ocr_tess.py setup --langs <code>,eng` (e.g. ara, heb, hye, kat, tha)")
        a.lang = "+".join([l for l in have if l != "eng"] + (["eng"] if "eng" in have else []))
    missing = [l for l in a.lang.split("+") if not (tessdata_dir() / f"{l}.traineddata").exists()]
    if missing:
        sys.exit(f"language model(s) missing: {', '.join(missing)} -> ocr_tess.py setup --langs {','.join(missing)}")
    im = ImageOps.exif_transpose(Image.open(a.image)).convert("RGB")
    W, H = im.size
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        # pass 1: detector boxes → crop, pad, upscale, grayscale → single-line OCR
        boxes = detect_boxes(im)
        for i, (x0, y0, x1, y1) in enumerate(boxes):
            pad = max(4, int((y1 - y0) * 0.25))
            bx = [max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)]
            crop = im.crop(bx)
            h = crop.size[1]
            scale = max(1.0, min(6.0, 64 / max(h, 1)))
            crop = ImageOps.autocontrast(crop.convert("L").resize((int(crop.size[0] * scale), int(h * scale)), Image.LANCZOS))
            p = tmp / f"box{i}.png"; crop.save(p)
            for psm in (7, 6):
                words = tess_run(tess, p, a.lang, psm)
                lines = join_lines(words)
                if lines:
                    best = max(lines, key=lambda l: (len(l["text"]) > 1, l["conf"]))
                    results.append({"text": best["text"], "conf": best["conf"], "box": bx,
                                    "pass": "box" if scale <= 1.01 else "box-up"})
                    break
        # pass 2: whole image, sparse text (upscaled when small)
        scale = 2.0 if max(W, H) < 2500 else 1.0
        full = ImageOps.autocontrast(im.convert("L").resize((int(W * scale), int(H * scale)), Image.LANCZOS))
        p = tmp / "full.png"; full.save(p)
        for l in join_lines(tess_run(tess, p, a.lang, 11)):
            b = [int(v / scale) for v in l["box"]]
            if not any(_overlap(b, r["box"]) > 0.5 for r in results):
                results.append({"text": l["text"], "conf": l["conf"], "box": b, "pass": "full" if scale == 1 else "full-up"})
    results = [r for r in results if r["conf"] >= a.min_conf and len(r["text"].strip()) > 1]
    results.sort(key=lambda r: (r["box"][1], r["box"][0]))
    out = {"image": str(a.image), "size": [W, H], "lang": a.lang, "engine": "tesseract", "lines": results}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.draw:
        from PIL import ImageDraw
        d = ImageDraw.Draw(im)
        for r in results:
            d.rectangle(r["box"], outline=(255, 0, 0), width=3)
        im.save(a.draw)
    print(f"| Conf | Pass | Box (px) | Text |\n|---|---|---|---|")
    for r in results:
        print(f"| {r['conf']:.0f} | {r['pass']} | {r['box']} | {r['text']} |")
    print(f"\n{len(results)} lines -> {a.out}" + (f", boxes drawn -> {a.draw}" if a.draw else ""))


def _overlap(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    area = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    return inter / area


def cmd_langs(a) -> None:
    print(f"tesseract: {find_tesseract() or 'not found (run setup)'}")
    print(f"models ({tessdata_dir()}): {', '.join(sorted(p.stem for p in tessdata_dir().glob('*.traineddata'))) or 'none'}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup"); s.add_argument("--langs", required=True, help="Tesseract codes, comma-separated (e.g. ara,eng)")
    s.add_argument("--fast", action="store_true")
    s = sub.add_parser("read"); s.add_argument("image")
    s.add_argument("--lang", help="Tesseract codes joined with + (default: every installed model)")
    s.add_argument("--out", default="ocr_tess.json"); s.add_argument("--draw"); s.add_argument("--min-conf", type=float, default=40)
    sub.add_parser("langs")
    a = ap.parse_args()
    {"setup": cmd_setup, "read": cmd_read, "langs": cmd_langs}[a.cmd](a)


if __name__ == "__main__":
    main()
