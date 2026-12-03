#!/usr/bin/env python3
"""rank.py - classifica il campione per multiplo e confronta il terzo migliore con il peggiore.

    python rank.py --out DATA
    python rank.py --out DATA --md DATA/swipe.md

Legge DATA/captured.tsv (da hooks.py). Non prova a dare un voto al gancio:
misura alcune caratteristiche semplici e verificabili, in italiano, e mostra
se compaiono piu spesso nei migliori che nei peggiori. Il nome della formula di
ogni gancio lo assegna Claude leggendo il testo (vedi SKILL.md).

Attenzione al campione: con meno di ~30 Shorts e ~6 canali le differenze tra
terzi sono indicative, non prove.
"""
import argparse
import csv
import os
import re
import statistics

from common import setup_utf8, clean, thirds

NUM_WORDS = r"\b(uno|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|venti|cento|mille|mezzo)\b"
QUESTION = r"\?|^(cosa|come|perch[eé]|quale|quali|quanto|quanti|quando|chi|dove)\b|\bs[iì] o no\b|\bo non\b"
NEGATIVE = r"^(non|mai|smetti|stop|evita|basta|attenzione|occhio)\b"
YOU = r"\b(tu|ti|te|tuo|tua|tuoi|tue|voi|vi|vostro|vostra)\b"
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⬀-⯿]")

FEATURES = {
    "numero nel gancio": lambda h, t: bool(re.search(r"\d", h) or re.search(NUM_WORDS, h, re.I)),
    "domanda": lambda h, t: bool(re.search(QUESTION, h.strip(), re.I) or "?" in t),
    "inizia con divieto/avviso": lambda h, t: bool(re.search(NEGATIVE, h.strip(), re.I)),
    "si rivolge a te": lambda h, t: bool(re.search(YOU, h, re.I)),
    "titolo in MAIUSCOLO": lambda h, t: caps_ratio(t) >= 0.6,
    "emoji nel titolo": lambda h, t: bool(EMOJI.search(t)),
}


def caps_ratio(text):
    letters = [c for c in text if c.isalpha()]
    return sum(c.isupper() for c in letters) / len(letters) if letters else 0


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main():
    setup_utf8()
    ap = argparse.ArgumentParser(description="Classifica il campione e confronta i terzi.")
    ap.add_argument("--out", required=True, help="cartella dati")
    ap.add_argument("--md", help="scrive anche lo swipe file in markdown")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--formulas", help="TSV con colonne id, formula, off_topic (assegnate da Claude o dall'utente)")
    ap.add_argument("--drop-off-topic", action="store_true", help="ignora le righe con off_topic=1")
    ap.add_argument("--min-count", type=int, default=4, help="casi minimi nel gruppo per un risultato")
    ap.add_argument("--min-ratio", type=float, default=2.0, help="quante volte piu frequente dell'altro gruppo")
    ap.add_argument("--min-channels", type=int, default=3, help="canali distinti minimi")
    a = ap.parse_args()

    with open(os.path.join(a.out, "captured.tsv"), encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    for r in rows:
        r["m"] = num(r.get("multiple")) or 0
        r["words"] = len(r["hook"].split())
    rows, top, bottom = thirds(rows)
    n = len(rows)
    third = len(top)
    accounts = len({r["account"] for r in rows})

    print(f"\nCAMPIONE  {n} Shorts  {accounts} canali  base: mediana del canale")
    src = {}
    for r in rows:
        src[r["hook_source"]] = src.get(r["hook_source"], 0) + 1
    print("  origine del gancio: " + ", ".join(f"{k} {v}" for k, v in sorted(src.items())) + "\n")
    for r in rows[:a.top]:
        print(f"  {r['m']:6.1f}x {int(num(r['views']) or 0):>10,}  {clean(r['account'], 22):<22}  {clean(r['hook'], 80)}")

    print(f"\nTERZO MIGLIORE ({third}) vs TERZO PEGGIORE ({third})")
    for name, fn in FEATURES.items():
        pt = 100 * sum(fn(r["hook"], r["title"]) for r in top) / third
        pb = 100 * sum(fn(r["hook"], r["title"]) for r in bottom) / third
        flag = "  <--" if abs(pt - pb) >= 20 else ""
        print(f"  {name:<26} {pt:5.0f}%  vs {pb:5.0f}%{flag}")
    mt = statistics.median(r["words"] for r in top)
    mb = statistics.median(r["words"] for r in bottom)
    print(f"  {'parole nel gancio (med.)':<26} {mt:5.0f}   vs {mb:5.0f}")
    lt = [num(r["length"]) for r in top if num(r["length"])]
    lb = [num(r["length"]) for r in bottom if num(r["length"])]
    if lt and lb:
        print(f"  {'durata in secondi (med.)':<26} {statistics.median(lt):5.0f}   vs {statistics.median(lb):5.0f}")
    st = [num(r.get("speech_start")) for r in top if num(r.get("speech_start")) is not None]
    sb = [num(r.get("speech_start")) for r in bottom if num(r.get("speech_start")) is not None]
    if st and sb:
        print(f"  {'inizio parlato in s (med.)':<26} {statistics.median(st):5.1f}   vs {statistics.median(sb):5.1f}")
        print(f"  {'senza voce':<26} {100 * sum(r['hook_source'] == 'title' for r in top) / third:5.0f}%  vs "
              f"{100 * sum(r['hook_source'] == 'title' for r in bottom) / third:5.0f}%")
    if n < 30 or accounts < 6:
        print("\n  Campione piccolo: le differenze sono indicative, non prove.")

    formula_of = {}
    if a.formulas:
        with open(a.formulas, encoding="utf-8") as fh:
            ftab = {r["id"]: r for r in csv.DictReader(fh, delimiter="\t")}
        formula_of = {k: v["formula"] for k, v in ftab.items()}
        vid = lambda r: r["url"].rsplit("/", 1)[-1]
        keep = lambda r: vid(r) in ftab and not (a.drop_off_topic and ftab[vid(r)].get("off_topic") == "1")
        T = [r for r in top if keep(r)]
        B = [r for r in bottom if keep(r)]
        names = sorted({ftab[vid(r)]["formula"] for r in T + B})
        res = []
        for f in names:
            t = [r for r in T if ftab[vid(r)]["formula"] == f]
            b = [r for r in B if ftab[vid(r)]["formula"] == f]
            ct, cb = len({r["account"] for r in t}), len({r["account"] for r in b})
            if len(t) >= a.min_count and len(t) >= a.min_ratio * len(b) and ct >= a.min_channels:
                v = "RICORRE NEI MIGLIORI"
            elif len(b) >= a.min_count and len(b) >= a.min_ratio * len(t) and cb >= a.min_channels:
                v = "RICORRE NEI PEGGIORI"
            elif max(len(t), len(b)) >= 2 and max(len(t), len(b)) >= a.min_ratio * max(1, min(len(t), len(b))):
                v = "indicazione"
            else:
                v = "non distingue"
            res.append((f, len(t), ct, len(b), cb, v))
        order = {"RICORRE NEI MIGLIORI": 0, "RICORRE NEI PEGGIORI": 1, "indicazione": 2, "non distingue": 3}
        res.sort(key=lambda x: (order[x[5]], -(x[1] + x[3])))
        print(f"\nFORMULE  (migliori {len(T)} vs peggiori {len(B)} classificati"
              f"{', fuori tema esclusi' if a.drop_off_topic else ''};  soglie: >={a.min_count} casi, "
              f">={a.min_ratio:g}x l'altro gruppo, >={a.min_channels} canali)")
        print(f"  {'formula':<24} {'migliori':>8} {'canali':>6}   {'peggiori':>8} {'canali':>6}   esito")
        for f, nt, ct, nb, cb, v in res:
            print(f"  {f[:24]:<24} {nt:>8} {ct:>6}   {nb:>8} {cb:>6}   {v}")
        print("  Le formule sono un giudizio di chi le ha assegnate, non una misura.")

    if a.md:
        lines = ["# Swipe file", "", f"{n} Shorts da {accounts} canali, ordinati per multiplo sulla mediana del canale.", ""]
        for r in rows:
            lines += [f"## {r['m']:.1f}x  {r['account']}",
                      f"- view: {int(num(r['views']) or 0):,}  mediana: {int(num(r['median']) or 0):,}  durata: {r['length']}s",
                      f"- gancio ({r['hook_source']}): \"{r['hook']}\"",
                      f"- titolo: {r['title']}",
                      f"- formula: {formula_of.get(r['url'].rsplit('/', 1)[-1], '')}",
                      f"- {r['url']}", ""]
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        print(f"\nswipe file -> {a.md}")


if __name__ == "__main__":
    main()
