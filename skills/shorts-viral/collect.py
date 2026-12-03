#!/usr/bin/env python3
"""collect.py - ultimi N Shorts di ogni canale, mediana e multiplo di ogni video.

    python collect.py --out DATA
    python collect.py --out DATA --n 40 --exclude "Pianeta B12,UCxxxx"

Legge DATA/channels.json (da discover.py), scrive DATA/shorts.json e
DATA/channel_stats.json.

    multiplo = view del video / mediana delle view degli ultimi N Shorts del canale

Le view di questa lista sono arrotondate da YouTube (es. 1,4 Mln): vanno bene
per i multipli, non per la contabilita. I canali con meno di --min-shorts
Shorts vengono saltati: una mediana su pochi video non e una mediana.

Eta dei video: la lista Shorts non ha le date. Per ogni canale si legge il feed
RSS pubblico (una richiesta, ultimi 15 caricamenti con data esatta). Gli Shorts
con meno di --min-age-days giorni non hanno ancora accumulato le loro view:
vengono esclusi sia dalla mediana sia dal campione. 0 disattiva la regola.
Data ed eta in giorni vengono salvate per i video presenti nel feed.
"""
import argparse
import datetime as dt
import os
import re
import time
import urllib.request

from common import setup_utf8, ydl, extract, save_json, load_json, median, clean


def rss_dates(channel_id):
    """{video_id: data ISO di pubblicazione} per gli ultimi 15 caricamenti del canale."""
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        xml = urllib.request.urlopen(url, timeout=20).read().decode("utf-8", "replace")
    except Exception:
        return {}
    return dict(re.findall(r"<yt:videoId>(.*?)</yt:videoId>.*?<published>(.*?)</published>", xml, re.S))


def age_days(iso, now):
    try:
        return (now - dt.datetime.fromisoformat(iso)).total_seconds() / 86400
    except Exception:
        return None


def main():
    setup_utf8()
    ap = argparse.ArgumentParser(description="Raccoglie Shorts e mediane per canale.")
    ap.add_argument("--out", required=True, help="cartella dati")
    ap.add_argument("--n", type=int, default=40, help="Shorts per canale")
    ap.add_argument("--min-shorts", type=int, default=12)
    ap.add_argument("--min-age-days", type=float, default=1, help="escludi gli Shorts piu giovani (0 = nessuna esclusione)")
    ap.add_argument("--exclude", default="", help="nomi o ID da escludere, separati da virgola")
    ap.add_argument("--keep", help="file: tieni solo questi canali (ID, @handle o parte del nome, uno per riga)")
    ap.add_argument("--top", type=int, default=25, help="quanti outlier stampare")
    ap.add_argument("--lang", default="it")
    a = ap.parse_args()

    excl = [x.strip().lower() for x in a.exclude.split(",") if x.strip()]
    chans = [c for c in load_json(os.path.join(a.out, "channels.json"))
             if not any(x in (c["channel_id"].lower(), str(c.get("channel", "")).lower()) or
                        x in str(c.get("channel", "")).lower() for x in excl)]
    if a.keep:
        with open(a.keep, encoding="utf-8") as fh:
            keep = [l.strip().lower() for l in fh if l.strip() and not l.lstrip().startswith("#")]

        def kept(c):
            cid, handle = c["channel_id"].lower(), str(c.get("handle") or "").lower()
            name = str(c.get("channel") or "").lower()
            return any(k in (cid, handle) or (len(k) >= 4 and k in name) for k in keep)
        chans = [c for c in chans if kept(c)]
    flat = ydl(a.lang, flat=True, playlistend=a.n)
    subs_client = ydl("en", flat=True, playlistend=1)

    rows, stats, skipped, young_total = [], [], [], 0
    now = dt.datetime.now(dt.timezone.utc)
    for c in chans:
        info = extract(flat, f"https://www.youtube.com/channel/{c['channel_id']}/shorts")
        es = [e for e in (info.get("entries") or []) if e and e.get("view_count") is not None]
        name = c.get("channel") or info.get("channel") or c["channel_id"]
        dates = rss_dates(c["channel_id"])
        time.sleep(0.5)
        young = [e for e in es if e["id"] in dates and a.min_age_days > 0
                 and (age_days(dates[e["id"]], now) or 999) < a.min_age_days]
        young_total += len(young)
        es = [e for e in es if e not in young]
        if len(es) < a.min_shorts:
            skipped.append(f"{clean(name, 30)} ({len(es)})")
            continue
        med = median([e["view_count"] for e in es])
        subs = info.get("channel_follower_count") or c.get("subs")
        if not subs:  # con lang=it yt-dlp non sempre legge "425.000 iscritti": chiedi in inglese
            subs = extract(subs_client, f"https://www.youtube.com/channel/{c['channel_id']}/shorts").get("channel_follower_count")
        stats.append({"channel_id": c["channel_id"], "channel": name, "handle": c.get("handle"),
                      "subs": subs, "shorts": len(es), "median": med, "source": c.get("source"),
                      "young_excluded": len(young), "dated": sum(e["id"] in dates for e in es)})
        for e in es:
            pub = dates.get(e["id"])
            age = age_days(pub, now) if pub else None
            rows.append({"channel_id": c["channel_id"], "channel": name, "handle": c.get("handle"),
                         "subs": subs, "median": med, "views": e["view_count"],
                         "multiple": round(e["view_count"] / med, 2) if med else None,
                         "id": e["id"], "title": clean(e.get("title")),
                         "published": pub[:10] if pub else None,
                         "age_days": round(age, 1) if age is not None else None})

    save_json(rows, os.path.join(a.out, "shorts.json"))
    save_json(stats, os.path.join(a.out, "channel_stats.json"))

    print(f"\n{len(stats)} canali, {len(rows)} Shorts  ->  {os.path.join(a.out, 'shorts.json')}")
    if a.min_age_days > 0:
        print(f"esclusi perche piu giovani di {a.min_age_days:g} giorni: {young_total}")
    if skipped:
        print("saltati (troppo pochi Shorts): " + ", ".join(skipped))
    print(f"\n  {'iscritti':>9}  {'mediana':>8}  canale")
    for s in sorted(stats, key=lambda s: -s["median"]):
        subs = f"{s['subs']:,}" if s.get("subs") else "?"
        print(f"  {subs:>9}  {int(s['median']):>8,}  {clean(s['channel'], 34)}")
    m = [r["multiple"] for r in rows if r["multiple"]]
    print(f"\n  sopra 3x: {sum(x >= 3 for x in m)}   sopra 10x: {sum(x >= 10 for x in m)}\n")
    print(f"TOP {a.top} PER MULTIPLO")
    for r in sorted(rows, key=lambda r: -(r["multiple"] or 0))[:a.top]:
        print(f"  {r['multiple']:6.1f}x {r['views']:>10,}  {clean(r['channel'], 20):<20}  {clean(r['title'], 70)}")


if __name__ == "__main__":
    main()
