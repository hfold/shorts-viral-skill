#!/usr/bin/env python3
"""discover.py - trova i canali Shorts di una nicchia partendo da hashtag e canali seme.

    python discover.py --hashtags nutrizionista,dieta --out DATA
    python discover.py --hashtags nutrizionista --seeds seeds.txt --out DATA

Perche gli hashtag e non la ricerca: la ricerca di YouTube premia chi mette le
parole chiave nel titolo o nel nome del canale e restituisce soprattutto video
lunghi. La pagina /hashtag/<tag>/shorts contiene solo Shorts, ordinati per
popolarita, quindi fa emergere anche i creator che scrivono titoli-gancio.

Il canale di uno Short dell'hashtag non e nella lista: va ricavato aprendo il
video, una richiesta per video. Per questo si aprono solo i primi --resolve
per hashtag, ordinati per view.

seeds.txt: un canale per riga - @handle, URL del canale o ID (UC...). Le righe
che iniziano con # sono commenti. Sono i nomi che conosci gia: valgono piu di
qualsiasi ricerca.

--queries: ricerche per parole chiave (es. il nome della professione). Trovano i
professionisti che la ricerca per hashtag perde, ma premiano chi usa le parole
chiave e restituiscono soprattutto video lunghi: sono una fonte di canali, non
di Shorts.

La colonna "lingua" e la lingua che YouTube associa ai video aperti (solo per i
canali trovati via hashtag). E informativa: non e ancora verificata come filtro.

Se DATA/channels.json esiste gia, i nuovi canali vengono aggiunti.
Scrive DATA/channels.json. Stampa solo un riepilogo.
"""
import argparse
import os
import re

from common import setup_utf8, ydl, extract, save_json, load_json, clean


def seed_url(line):
    line = line.strip()
    if re.fullmatch(r"UC[\w-]{22}", line):
        return f"https://www.youtube.com/channel/{line}/shorts"
    if line.startswith("@"):
        return f"https://www.youtube.com/{line}/shorts"
    if line.startswith("http"):
        return line.rstrip("/") + ("" if line.rstrip("/").endswith("/shorts") else "/shorts")
    return None


def main():
    setup_utf8()
    ap = argparse.ArgumentParser(description="Trova canali Shorts da hashtag e canali seme.")
    ap.add_argument("--hashtags", default="", help="separati da virgola, senza #")
    ap.add_argument("--seeds", help="file con un canale per riga")
    ap.add_argument("--queries", default="", help="ricerche per parole chiave, separate da virgola")
    ap.add_argument("--per-query", type=int, default=40, help="risultati letti per ricerca")
    ap.add_argument("--show", type=int, default=40, help="quanti canali stampare nel riepilogo")
    ap.add_argument("--per-tag", type=int, default=60, help="Shorts letti per hashtag")
    ap.add_argument("--resolve", type=int, default=20, help="Shorts aperti per hashtag per ricavare il canale")
    ap.add_argument("--titles", type=int, default=5,
                    help="titoli degli ultimi Shorts letti per canale, per il passo 2 (0 = nessuno)")
    ap.add_argument("--lang", default="it")
    ap.add_argument("--out", required=True, help="cartella dati")
    a = ap.parse_args()

    path = os.path.join(a.out, "channels.json")
    channels = {c["channel_id"]: c for c in load_json(path)} if os.path.exists(path) else {}
    flat = ydl(a.lang, flat=True, playlistend=a.per_tag)
    full = ydl(a.lang, flat=False)

    for tag in [t.strip().lstrip("#") for t in a.hashtags.split(",") if t.strip()]:
        info = extract(flat, f"https://www.youtube.com/hashtag/{tag}/shorts")
        entries = [e for e in (info.get("entries") or []) if e and e.get("id")]
        entries.sort(key=lambda e: -(e.get("view_count") or 0))
        found = set()
        for e in entries[:a.resolve]:
            v = extract(full, f"https://www.youtube.com/shorts/{e['id']}")
            cid = v.get("channel_id")
            if not cid:
                continue
            c = channels.setdefault(cid, {
                "channel_id": cid, "channel": v.get("channel"), "handle": v.get("uploader_id"),
                "subs": v.get("channel_follower_count"), "hits": 0, "best_views": 0,
                "tags": [], "source": "hashtag"})
            c["hits"] += 1
            c["best_views"] = max(c["best_views"], v.get("view_count") or e.get("view_count") or 0)
            if tag not in c["tags"]:
                c["tags"].append(tag)
            lang = v.get("language") or "?"
            c.setdefault("langs", {})[lang] = c.setdefault("langs", {}).get(lang, 0) + 1
            found.add(cid)
        print(f"#{tag}: {len(entries)} Shorts letti, {len(found)} canali dai primi {a.resolve}")

    # Ricerca per parole chiave: trova i professionisti che usano i termini del settore nel
    # titolo o nel nome. Restituisce soprattutto video lunghi, ma il canale e gia nel risultato.
    search = ydl(a.lang, flat=True, playlistend=a.per_query)
    for q in [q.strip() for q in a.queries.split(",") if q.strip()]:
        info = extract(search, f"ytsearch{a.per_query}:{q}")
        found = set()
        for e in info.get("entries") or []:
            cid = e and e.get("channel_id")
            if not cid:
                continue
            c = channels.setdefault(cid, {
                "channel_id": cid, "channel": e.get("channel"), "handle": e.get("uploader_id"),
                "subs": None, "hits": 0, "best_views": 0, "tags": [], "source": "query"})
            c["hits"] += 1
            c["best_views"] = max(c["best_views"], e.get("view_count") or 0)
            if c["source"] == "hashtag":
                c["source"] = "hashtag+query"
            found.add(cid)
        print(f"'{q}': {len(found)} canali")

    if a.seeds:
        with open(a.seeds, encoding="utf-8") as fh:
            lines = [l.strip() for l in fh if l.strip() and not l.lstrip().startswith("#")]
        one = ydl(a.lang, flat=True, playlistend=1)
        for line in lines:
            url = seed_url(line)
            info = extract(one, url) if url else {}
            cid = info.get("channel_id") or (info.get("id") if str(info.get("id", "")).startswith("UC") else None)
            if not cid:
                print(f"seme non trovato: {line}")
                continue
            c = channels.setdefault(cid, {
                "channel_id": cid, "channel": info.get("channel") or info.get("title"),
                "handle": info.get("uploader_id"), "subs": info.get("channel_follower_count"),
                "hits": 0, "best_views": 0, "tags": [], "source": "seed"})
            if "seed" not in c["source"]:
                c["source"] = f"{c['source']}+seed"

    # Titoli recenti: l'hashtag dice solo che il canale l'ha usato una volta; i titoli dicono di cosa parla.
    if a.titles:
        recent = ydl(a.lang, flat=True, playlistend=a.titles)
        todo = [c for c in channels.values() if "recent" not in c]
        for c in todo:
            info = extract(recent, f"https://www.youtube.com/channel/{c['channel_id']}/shorts")
            c["recent"] = [clean(e.get("title") or "", 80) for e in (info.get("entries") or []) if e][:a.titles]
        print(f"titoli recenti letti per {len(todo)} canali")

    save_json(list(channels.values()), path)
    rows = sorted(channels.values(), key=lambda c: (-c["hits"], -(c["best_views"] or 0)))
    print(f"\n{len(rows)} canali in {path}  (stampati i primi {min(a.show, len(rows))})\n")
    print(f"  {'hit':>3}  {'iscritti':>9}  {'top view':>10}  {'lingua':<7} origine        canale")
    for c in rows[:a.show]:
        subs = f"{c['subs']:,}" if c.get("subs") else "?"
        langs = c.get("langs") or {}
        lang = max(langs, key=langs.get) if langs else "-"
        print(f"  {c['hits']:>3}  {subs:>9}  {c['best_views']:>10,}  {lang:<7} {c['source']:<13}  "
              f"{clean(c['channel'], 30)}  {c.get('handle') or ''}")


if __name__ == "__main__":
    main()
