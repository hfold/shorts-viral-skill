#!/usr/bin/env python3
"""thumbs.py - anteprime pubbliche degli Shorts del campione, in fogli numerati.

    python thumbs.py --out DATA --per-sheet 20 --cols 5

Legge DATA/captured.tsv, ordina per multiplo (come classify.tsv: la riga n del
file e la casella n dei fogli), scarica una sola immagine per video
(i.ytimg.com, nessun login, nessun video) in DATA/thumbs/ e compone
DATA/sheets/sheetNN.jpg. I fogli servono a riconoscere il formato del video
(persona in camera, cibo, testo a schermo...) guardando 20 anteprime alla volta
invece di 1: costa molto meno da leggere.

L'anteprima e un indizio, non il video: chi la sceglie puo usare un fotogramma
qualsiasi. Serve Pillow (python -m pip install --user pillow); senza, i fogli
non vengono creati e il formato si giudica solo da testo, voce e durata.
"""
import argparse
import csv
import os
import sys
import time
import urllib.request

from common import setup_utf8, thirds

URLS = ("https://i.ytimg.com/vi/{id}/oardefault.jpg", "https://i.ytimg.com/vi/{id}/hqdefault.jpg")
TILE_W, TILE_H, BAND = 216, 384, 34


def fetch(vid, folder, pause):
    path = os.path.join(folder, f"{vid}.jpg")
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path, False
    for url in URLS:
        try:
            req = urllib.request.Request(url.format(id=vid), headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
            if len(data) > 2000:
                with open(path, "wb") as fh:
                    fh.write(data)
                time.sleep(pause)
                return path, True
        except Exception:
            pass
        time.sleep(pause)
    return None, True


def tile(Image, ImageDraw, ImageFont, path, label):
    canvas = Image.new("RGB", (TILE_W, TILE_H + BAND), "white")
    if path:
        im = Image.open(path).convert("RGB")
        im.thumbnail((TILE_W, TILE_H))
        canvas.paste(im, ((TILE_W - im.width) // 2, BAND + (TILE_H - im.height) // 2))
    else:
        ImageDraw.Draw(canvas).text((10, BAND + TILE_H // 2), "anteprima assente", fill="black")
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, TILE_W, BAND], fill="black")
    try:
        font = ImageFont.truetype("arial.ttf", 22)
    except Exception:
        try:
            font = ImageFont.load_default(size=22)
        except Exception:
            font = ImageFont.load_default()
    d.text((8, 5), label, fill="white", font=font)
    return canvas


def main():
    setup_utf8()
    ap = argparse.ArgumentParser(description="Anteprime degli Shorts del campione in fogli numerati.")
    ap.add_argument("--out", required=True, help="cartella dati")
    ap.add_argument("--per-sheet", type=int, default=20)
    ap.add_argument("--cols", type=int, default=5)
    ap.add_argument("--pause", type=float, default=0.3)
    a = ap.parse_args()

    with open(os.path.join(a.out, "captured.tsv"), encoding="utf-8") as fh:
        rows, _, _ = thirds(list(csv.DictReader(fh, delimiter="\t")))
    folder = os.path.join(a.out, "thumbs")
    os.makedirs(folder, exist_ok=True)
    paths, missing, fetched = [], 0, 0
    for i, r in enumerate(rows, 1):
        p, new = fetch(r["url"].rsplit("/", 1)[-1], folder, a.pause)
        fetched += new
        missing += p is None
        paths.append(p)
        if i % 40 == 0:
            print(f"  {i}/{len(rows)} anteprime")
    print(f"Anteprime: {len(rows) - missing} su {len(rows)} ({fetched} scaricate ora, le altre gia presenti)"
          + (f", {missing} assenti" if missing else ""))

    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("Pillow non installato: fogli non creati. Il formato si giudichera da testo, voce e durata.\n"
              "Per i fogli:  python -m pip install --user pillow")
        return
    sheets = os.path.join(a.out, "sheets")
    os.makedirs(sheets, exist_ok=True)
    for old in os.listdir(sheets):
        if old.startswith("sheet") and old.endswith(".jpg"):
            os.remove(os.path.join(sheets, old))
    count = 0
    for start in range(0, len(rows), a.per_sheet):
        chunk = list(range(start, min(start + a.per_sheet, len(rows))))
        nrows = (len(chunk) + a.cols - 1) // a.cols
        sheet = Image.new("RGB", (a.cols * TILE_W, nrows * (TILE_H + BAND)), "white")
        for j, idx in enumerate(chunk):
            label = f"{idx + 1}  {float(rows[idx].get('multiple') or 0):.1f}x"
            t = tile(Image, ImageDraw, ImageFont, paths[idx], label)
            sheet.paste(t, ((j % a.cols) * TILE_W, (j // a.cols) * (TILE_H + BAND)))
        count += 1
        sheet.save(os.path.join(sheets, f"sheet{count:02d}.jpg"), quality=80)
    print(f"Fogli: {count} in DATA/sheets (casella n = riga n di classify.tsv, {a.per_sheet} per foglio)")


if __name__ == "__main__":
    sys.exit(main())
