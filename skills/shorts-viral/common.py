"""common.py - helper condivisi dagli script di shorts-viral.

Usa yt-dlp come libreria Python (nessun eseguibile nel PATH richiesto) e forza
l'output UTF-8, cosi emoji e accenti nei titoli non mandano in errore la
console di Windows.
"""
import json
import os
import statistics
import sys
import time


def setup_utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except Exception:
            pass


def ydl(lang="it", flat=True, playlistend=None, sleep=1.0):
    """Un'istanza YoutubeDL che legge soltanto: niente download, niente login."""
    try:
        import yt_dlp
    except ImportError:
        sys.exit("yt-dlp non e installato. Installa con:  python -m pip install --user yt-dlp")
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "ignoreerrors": True,
        "extractor_args": {"youtube": {"lang": [lang]}},
        "sleep_interval_requests": sleep,
    }
    if flat:
        opts["extract_flat"] = "in_playlist"
    if playlistend:
        opts["playlistend"] = playlistend
    return yt_dlp.YoutubeDL(opts)


def extract(client, url, pause=1.0):
    """extract_info che non solleva eccezioni e rispetta una pausa tra le chiamate."""
    try:
        info = client.extract_info(url, download=False)
    except Exception:
        info = None
    time.sleep(pause)
    return info or {}


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_json(obj, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else 0


def thirds(rows):
    """Ordina per multiplo (dal piu alto) e restituisce (ordinati, terzo migliore, terzo peggiore).
    Unica definizione usata sia da rank.py sia da run.py: i file da compilare e i
    conteggi parlano sempre degli stessi video."""
    def m(r):
        try:
            return float(r.get("multiple"))
        except (TypeError, ValueError):
            return 0.0
    s = sorted(rows, key=lambda r: -m(r))
    t = max(1, len(s) // 3)
    return s, s[:t], s[-t:]


def clean(text, limit=None):
    text = " ".join(("" if text is None else str(text)).replace("\t", " ").split())
    return text[:limit] if limit else text
