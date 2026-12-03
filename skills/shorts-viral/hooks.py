#!/usr/bin/env python3
"""hooks.py - il gancio parlato di un campione di Shorts, dai sottotitoli automatici.

    python hooks.py --out DATA
    python hooks.py --out DATA --top 2 --mid 1 --bottom 1 --seconds 3

Per ogni canale in DATA/shorts.json sceglie i --top Shorts con il multiplo piu
alto, --mid vicini alla mediana (circa 1x) e --bottom tra i peggiori. Il mix
serve: senza i video medi e deboli non si vede cosa distingue i migliori.

Per ognuno apre il video (solo metadati, niente download), prende il titolo
originale e i sottotitoli nella lingua --lang, e tiene le parole dette prima di
--seconds secondi: quello e il gancio come viene detto, non come e scritto.

I sottotitoli sono quelli automatici che YouTube genera dal parlato: niente
audio scaricato. Se il parlato inizia dopo --seconds si prende la prima frase
detta (hook_source=captions_late) e speech_start dice quando inizia. Se
YouTube non ha generato sottotitoli - quasi sempre video senza voce, solo
musica e testo a schermo - si usa il titolo (hook_source=title).

--redo: rifa solo le righe di DATA/captured.tsv che non hanno un gancio dai
sottotitoli, lasciando invariate le altre.

Scrive DATA/captured.tsv (una riga per Short) e stampa un riepilogo.
"""
import csv
import datetime as dt
import argparse
import json
import os

from common import setup_utf8, ydl, extract, load_json, clean

COLS = ["account", "followers", "median", "views", "multiple", "hook", "hook_source",
        "speech_start", "published", "age_days", "title", "length", "url"]

# hook_source:
#   captions       parole dette entro --seconds
#   captions_late  il parlato inizia dopo --seconds: si prende la prima frase detta
#   title          nessun sottotitolo (di solito: video senza voce, solo musica e testo)
#   title_error    sottotitoli presenti ma non scaricabili, o video non leggibile


def pick(rows, top, mid, bottom):
    by = {}
    for r in rows:
        by.setdefault(r["channel_id"], []).append(r)
    out = []
    for rs in by.values():
        s = sorted(rs, key=lambda r: -(r["multiple"] or 0))
        sel = s[:top] + sorted(s, key=lambda r: abs((r["multiple"] or 0) - 1))[:mid] + (s[-bottom:] if bottom else [])
        seen = set()
        for r in sel:
            if r["id"] not in seen:
                seen.add(r["id"])
                out.append(r)
    return out


def caption_url(info, lang):
    for pool in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        for key in (f"{lang}-orig", lang):
            for f in pool.get(key) or []:
                if f.get("ext") == "json3" and f.get("url"):
                    return f["url"]
    return None


def timed_words(data):
    """Tutte le parole dei sottotitoli con il loro tempo d'inizio in secondi."""
    out = []
    for ev in data.get("events") or []:
        t0 = ev.get("tStartMs", 0)
        for seg in ev.get("segs") or []:
            w = (seg.get("utf8") or "").strip()
            if w:
                out.append(((t0 + seg.get("tOffsetMs", 0)) / 1000, w))
    return out


def hook_from(words, seconds, late_words=12):
    """(gancio, inizio del parlato, in_ritardo). Se nessuna parola cade entro
    `seconds`, prende la prima frase detta (fino a un punto o a `late_words` parole)."""
    if not words:
        return "", None, False
    start = round(words[0][0], 1)
    early = [w for t, w in words if t < seconds]
    if early:
        return clean(" ".join(early)), start, False
    first = []
    for _, w in words:
        first.append(w)
        if len(first) >= late_words or w.endswith((".", "?", "!")):
            break
    return clean(" ".join(first)), start, True


def main():
    setup_utf8()
    ap = argparse.ArgumentParser(description="Estrae il gancio parlato da un campione di Shorts.")
    ap.add_argument("--out", required=True, help="cartella dati")
    ap.add_argument("--top", type=int, default=2)
    ap.add_argument("--mid", type=int, default=1)
    ap.add_argument("--bottom", type=int, default=1)
    ap.add_argument("--seconds", type=float, default=3.0)
    ap.add_argument("--lang", default="it")
    ap.add_argument("--redo", action="store_true", help="rifai solo le righe senza gancio dai sottotitoli")
    a = ap.parse_args()

    path = os.path.join(a.out, "captured.tsv")
    sample = pick(load_json(os.path.join(a.out, "shorts.json")), a.top, a.mid, a.bottom)
    kept_rows = []
    if a.redo and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            old = list(csv.DictReader(fh, delimiter="\t"))
        redo_ids = {r["url"].rsplit("/", 1)[-1] for r in old if not r["hook_source"].startswith("captions")}
        kept_rows = [r for r in old if r["hook_source"].startswith("captions")]
        sample = [r for r in load_json(os.path.join(a.out, "shorts.json")) if r["id"] in redo_ids]
        print(f"--redo: rifaccio {len(sample)} Shorts, ne tengo {len(kept_rows)} invariati")
    full = ydl(a.lang, flat=False)
    out_rows, from_caps, counts = [], 0, {}
    for i, r in enumerate(sample, 1):
        if i % 20 == 0:
            print(f"  {i}/{len(sample)}...")
        url = f"https://www.youtube.com/shorts/{r['id']}"
        info = extract(full, url)
        title = clean(info.get("title") or r["title"])
        hook, source, start = "", "title" if info else "title_error", None
        cu = caption_url(info, a.lang) if info else None
        if cu:
            try:
                data = json.loads(full.urlopen(cu).read().decode("utf-8", "replace"))
                hook, start, late = hook_from(timed_words(data), a.seconds)
                if hook:
                    source = "captions_late" if late else "captions"
            except Exception:
                source = "title_error"
        if hook:
            from_caps += 1
        else:
            hook = title
        published, age = r.get("published") or "", r.get("age_days")
        if not published and info.get("upload_date"):  # la data e gia nella risposta del video
            d = info["upload_date"]
            published = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            age = (dt.date.today() - dt.date(int(d[:4]), int(d[4:6]), int(d[6:]))).days
        age = "" if age is None else age
        counts[source] = counts.get(source, 0) + 1
        out_rows.append({"account": r.get("handle") or r["channel"], "followers": r.get("subs") or "",
                         "median": int(r["median"]), "views": r["views"], "multiple": r["multiple"],
                         "hook": hook, "hook_source": source,
                         "speech_start": "" if start is None else start,
                         "published": published, "age_days": age, "title": title,
                         "length": info.get("duration") or "", "url": url})

    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\t".join(COLS) + "\n")
        for row in kept_rows + out_rows:
            fh.write("\t".join(clean(row.get(c, "")) for c in COLS) + "\n")
    print(f"{len(out_rows)} Shorts nel campione  ->  {path}")
    labels = {"captions": f"parlato entro {a.seconds:g}s", "captions_late": "parlato in ritardo (prima frase)",
              "title": "nessun sottotitolo, usato il titolo", "title_error": "errore, usato il titolo"}
    for k in ("captions", "captions_late", "title", "title_error"):
        if counts.get(k):
            print(f"  {counts[k]:>4}  {labels[k]}")


if __name__ == "__main__":
    main()
