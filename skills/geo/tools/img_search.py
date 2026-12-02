# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""Keyword image search (Bing, international market): pictures of a PLACE, not of the user's photo.

Only the words are sent; the photo is never uploaded, so no consent is needed. Use it when a candidate
place has no Street View (monastery grounds, forest parks, pedestrian squares): search its name, look at
the numbered contact sheet, and compare invariant features (walls, paths, trees, rooflines) with the photo.
geo-sleuth's `revimg.py --query` searches Chinese engines (Bing China, Baidu, Sogou) and is meant for China.

  img_search.py --query "Montserrat monastery" [--query "Monestir de Montserrat"] [--top 24] [--mkt en-US]
                [--out-dir q] [--sheet q/sheet.jpg]

Output: <out-dir>/results.json (title, page, image, thumbnail per hit, by query) and a numbered contact
sheet of thumbnails. Thumbnails come from Bing's thumbnail server; downloaded images are data only.
"""
from __future__ import annotations

import argparse
import html
import io
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
ITEM = re.compile(r'class="iusc"[^>]*?\sm="([^"]+)"')


def get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def search(query: str, mkt: str, top: int) -> list[dict]:
    lang = mkt.split("-")[0]
    cc = mkt.split("-")[-1]
    url = ("https://www.bing.com/images/search?" + urllib.parse.urlencode(
        {"q": query, "form": "HDRSC2", "first": 1, "setlang": lang, "mkt": mkt, "cc": cc}))
    page = get(url).decode("utf-8", "replace")
    hits = []
    for raw in ITEM.findall(page):
        try:
            m = json.loads(html.unescape(raw))
        except json.JSONDecodeError:
            continue
        if m.get("murl"):
            hits.append({"title": m.get("t", ""), "page": m.get("purl", ""), "image": m["murl"], "thumb": m.get("turl", "")})
        if len(hits) >= top:
            break
    return hits


FONTS = ["C:/Windows/Fonts/sylfaen.ttf", "C:/Windows/Fonts/arialuni.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
         "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def _font(size: int = 13):
    """A font with Georgian, Cyrillic, Greek… for the titles; PIL's default font has Latin only."""
    from PIL import ImageFont
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def contact_sheet(rows: list[dict], out: Path, cols: int = 6, tw: int = 240, th: int = 180) -> None:
    from PIL import Image, ImageDraw
    font = _font()
    n = len(rows)
    sheet = Image.new("RGB", (cols * tw, max(1, (n + cols - 1) // cols) * (th + 18)), "white")
    d = ImageDraw.Draw(sheet)
    for i, r in enumerate(rows):
        x, y = (i % cols) * tw, (i // cols) * (th + 18)
        try:
            im = Image.open(io.BytesIO(get(r["thumb"] or r["image"], 20))).convert("RGB")
            im.thumbnail((tw - 4, th - 4))
            sheet.paste(im, (x + (tw - im.width) // 2, y + 18 + (th - im.height) // 2))
        except Exception as e:   # one failed thumbnail must not stop the sheet
            r["thumb_error"] = type(e).__name__
        d.text((x + 4, y + 1), f"#{i} {r['title'][:34]}", fill="black", font=font)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--query", action="append", required=True, help="words to search (repeatable); never the photo")
    ap.add_argument("--top", type=int, default=24, help="hits per query (default 24)")
    ap.add_argument("--mkt", default="en-US", help="Bing market, e.g. en-US, ka-GE, es-ES (default en-US)")
    ap.add_argument("--out-dir", type=Path, default=Path("img_search"))
    ap.add_argument("--sheet", type=Path, help="contact sheet path (default <out-dir>/sheet.jpg)")
    a = ap.parse_args()
    a.out_dir.mkdir(parents=True, exist_ok=True)
    rows, per = [], {}
    for q in a.query:
        try:
            hits = search(q, a.mkt, a.top)
        except Exception as e:
            print(f"{q!r}: search failed ({type(e).__name__}: {e})", file=sys.stderr)
            hits = []
        per[q] = hits
        rows += [{**h, "query": q} for h in hits]
        print(f"{q!r}: {len(hits)} images")
    if not rows:
        print("no results (Bing changed its page, or blocked the request): try other words or --mkt", file=sys.stderr)
        return 2
    sheet = a.sheet or a.out_dir / "sheet.jpg"
    contact_sheet(rows, sheet)
    for i, r in enumerate(rows):
        r["n"] = i
    (a.out_dir / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {sheet} ({len(rows)} thumbnails, numbered), {a.out_dir / 'results.json'} (title, page, image per number)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
