#!/usr/bin/env python3
"""rank.py - classifica il campione per multiplo e confronta il terzo migliore con il peggiore.

    python rank.py --out DATA
    python rank.py --out DATA --md DATA/06-swipe.md --classify DATA/classify.tsv --drop-off-topic \
        --report DATA/06-report.md --title "nutrizione 2026-12-03"

Legge DATA/captured.tsv (da hooks.py). Non prova a dare un voto al gancio:
misura alcune caratteristiche semplici e verificabili e mostra se compaiono piu
spesso nei migliori che nei peggiori. Formule (forma del gancio), temi e
formati li assegnano Claude e l'utente in classify.tsv (passo 5); qui si
contano soltanto, con soglie fisse.

Attenzione al campione: con meno di ~30 Shorts e ~6 canali le differenze tra
terzi sono indicative, non prove.
"""
import argparse
import csv
import os
import re
import math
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
ORDER = {"RICORRE NEI MIGLIORI": 0, "RICORRE NEI PEGGIORI": 1, "indicazione": 2, "non distingue": 3}
LIMITS = ("I canali dipendono da hashtag, ricerche e nomi di partenza. La selezione dei canali, le formule, "
          "i temi e i formati sono un giudizio (di Claude, controllato dall'utente), non una misura. Le view "
          "nelle liste sono arrotondate. Il campione prende di proposito i migliori e i peggiori di ogni "
          "canale: i multipli mediani servono a confrontare i gruppi tra loro, non a prevedere le view.")


def caps_ratio(text):
    letters = [c for c in text if c.isalpha()]
    return sum(c.isupper() for c in letters) / len(letters) if letters else 0


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def vid(r):
    return r["url"].rsplit("/", 1)[-1]


def verdict(nt, ct, nb, cb, a):
    if nt >= a.min_count and nt >= a.min_ratio * nb and ct >= a.min_channels:
        return "RICORRE NEI MIGLIORI"
    if nb >= a.min_count and nb >= a.min_ratio * nt and cb >= a.min_channels:
        return "RICORRE NEI PEGGIORI"
    if max(nt, nb) >= 2 and max(nt, nb) >= a.min_ratio * max(1, min(nt, nb)):
        return "indicazione"
    return "non distingue"


def gmean(ms):
    """Multiplo tipico: media geometrica dei multipli. Usa tutti i video (la mediana si appiattisce sui video
    a 1,0x che la raccolta prende apposta, uno per canale) e non si lascia trascinare dai pochi video a 100x."""
    ms = [max(m, 0.01) for m in ms]
    return math.exp(sum(math.log(m) for m in ms) / len(ms)) if ms else None


def compare(label_of, T, B, a, everyone=None):
    """Per ogni etichetta: casi e canali nei migliori e nei peggiori, esito, multiplo mediano su tutti."""
    names = sorted({label_of(r) for r in T + B + (everyone or [])} - {""})
    res = []
    for f in names:
        t = [r for r in T if label_of(r) == f]
        b = [r for r in B if label_of(r) == f]
        ct, cb = len({r["account"] for r in t}), len({r["account"] for r in b})
        allr = [r for r in (everyone or []) if label_of(r) == f]
        med = statistics.median(r["m"] for r in allr) if allr else None
        res.append({"name": f, "nt": len(t), "ct": ct, "nb": len(b), "cb": cb, "v": verdict(len(t), ct, len(b), cb, a),
                    "n": len(allr), "ch": len({r["account"] for r in allr}), "med": med,
                    "gm": gmean([r["m"] for r in allr]),
                    "examples": sorted(t if t else allr, key=lambda r: -r["m"])[:3],
                    "bad_examples": sorted(b, key=lambda r: r["m"])[:2]})
    res.sort(key=lambda x: (ORDER[x["v"]], -(x["nt"] + x["nb"]), -(x["med"] or 0)))
    return res


def print_table(title, res, with_all=False):
    if title:
        print(title)
    head = f"  {'':<26} {'migliori':>8} {'canali':>6}   {'peggiori':>8} {'canali':>6}"
    print(head + (f"   {'tutti':>5} {'mult.med':>8}" if with_all else "") + "   esito")
    for x in res:
        line = f"  {x['name'][:26]:<26} {x['nt']:>8} {x['ct']:>6}   {x['nb']:>8} {x['cb']:>6}"
        if with_all:
            line += f"   {x['n']:>5} {x['med'] or 0:>7.1f}x"
        print(line + f"   {x['v']}")


def md_table(res, with_all=False):
    head = "| | migliori (canali) | peggiori (canali) |" + (" tutti | multiplo mediano |" if with_all else "") + " esito |"
    sep = "| --- | --- | --- |" + (" --- | --- |" if with_all else "") + " --- |"
    lines = [head, sep]
    for x in res:
        line = f"| {x['name']} | {x['nt']} ({x['ct']}) | {x['nb']} ({x['cb']}) |"
        if with_all:
            line += f" {x['n']} | {x['med'] or 0:.1f}x |"
        lines.append(line + f" {x['v']} |")
    return lines


def md_examples(res):
    lines = []
    for x in res:
        if x["v"] not in ("RICORRE NEI MIGLIORI", "RICORRE NEI PEGGIORI"):
            continue
        ex = x["examples"] if x["v"] == "RICORRE NEI MIGLIORI" else x["bad_examples"]
        lines.append(f"- **{x['name']}** ({x['v'].lower()}):")
        for r in ex:
            lines.append(f"  - {r['m']:.1f}x {r['account']}: \"{clean(r['hook'], 110)}\" {r['url']}")
    return lines


def by_multiple(res, m0):
    """Ranking di un asse per multiplo tipico; indice = multiplo tipico del gruppo / quello di tutto il campione.
    Con meno di 3 video o di 2 canali l'indice non si calcola (pochi dati)."""
    out = []
    for x in res:
        x = dict(x)
        x["idx"] = (x["gm"] / m0) if (x["gm"] is not None and m0 and x["n"] >= 3 and x["ch"] >= 2) else None
        out.append(x)
    out.sort(key=lambda x: (x["idx"] is None, -(x["idx"] or 0), -(x["gm"] or 0)))
    return out


def print_ranking(title, res):
    print(f"\n{title}  (indice 1,0 = come il campione)")
    print(f"  {'':<28} {'video':>5} {'canali':>6} {'mult.':>8} {'indice':>6}   {'migl.':>5} {'pegg.':>5}   esito")
    for x in res:
        idx = f"{x['idx']:.2f}" if x["idx"] is not None else "  -  "
        print(f"  {x['name'][:28]:<28} {x['n']:>5} {x['ch']:>6} {x['gm'] or 0:>7.1f}x {idx:>6}   {x['nt']:>5} {x['nb']:>5}   "
              + (x["v"] if x["idx"] is not None else "pochi dati"))


def md_ranking(res):
    lines = ["| | video | canali | multiplo tipico | indice | migliori | peggiori | esito |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for x in res:
        idx = f"{x['idx']:.2f}" if x["idx"] is not None else "-"
        lines.append(f"| {x['name']} | {x['n']} | {x['ch']} | {x['gm'] or 0:.1f}x | {idx} | {x['nt']} | {x['nb']} | "
                     f"{x['v'] if x['idx'] is not None else 'pochi dati'} |")
    return lines


def aggregate(ALL, label, ranks, m0):
    """Ranking aggregato: ogni combinazione formula + tema + formato presente nel campione riceve come punteggio
    la media geometrica degli indici dei suoi tre gruppi (quanto e forte ciascuno da solo). Accanto, quanti video
    ha davvero quella combinazione e il loro multiplo tipico: il punteggio dice quanto promette, i video osservati
    se e gia stata provata."""
    idx = {col: {x["name"]: x["idx"] for x in res} for col, res in ranks.items()}
    cells = {}
    for r in ALL:
        key = tuple(label(col)(r) for col in ("formula", "tema", "formato"))
        cells.setdefault(key, []).append(r)
    out = []
    for key, v in cells.items():
        ix = [idx[col].get(k) for col, k in zip(("formula", "tema", "formato"), key)]
        if any(i is None for i in ix):
            continue
        score = (ix[0] * ix[1] * ix[2]) ** (1 / 3)
        best = max(v, key=lambda r: r["m"])
        out.append({"key": key, "score": score, "ix": ix, "n": len(v), "ch": len({r["account"] for r in v}),
                    "med": gmean([r["m"] for r in v]), "best": best})
    out.sort(key=lambda x: -x["score"])
    return out


def load_classify(a, rows, top, bottom):
    with open(a.classify, encoding="utf-8") as fh:
        ctab = {r["id"]: r for r in csv.DictReader(fh, delimiter="\t")}
    keep = lambda r: vid(r) in ctab and not (a.drop_off_topic and ctab[vid(r)].get("off_topic") == "1")
    label = lambda col: (lambda r: (ctab[vid(r)].get(col) or "").strip())
    ALL = [r for r in rows if keep(r)]
    return ctab, label, ALL, [r for r in top if keep(r)], [r for r in bottom if keep(r)]


def groups_view(a, rows, top, bottom):
    if not a.classify:
        raise SystemExit("serve --classify")
    _, label, ALL, T, B = load_classify(a, rows, top, bottom)
    m0 = gmean([r["m"] for r in ALL])
    print(f"\nRANKING PER GRUPPO  {len(ALL)} video{' (fuori tema esclusi)' if a.drop_off_topic else ''}, "
          f"multiplo tipico del campione {m0:.2f}x (media geometrica dei multipli)")
    for col, title in (("formula", "GANCI"), ("tema", "TEMI"), ("formato", "FORMATI")):
        print_ranking(title, by_multiple(compare(label(col), T, B, a, ALL), m0))
    print("\n  Un gruppo per volta: le combinazioni e il ranking aggregato sono il passo 6. "
          "I gruppi sono un giudizio, i multipli una misura.")


def main():
    setup_utf8()
    ap = argparse.ArgumentParser(description="Classifica il campione e confronta i terzi.")
    ap.add_argument("--out", required=True, help="cartella dati")
    ap.add_argument("--md", help="scrive anche lo swipe file in markdown")
    ap.add_argument("--report", help="scrive il rapporto finale in markdown")
    ap.add_argument("--title", default="", help="titolo del rapporto (settore e data)")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--classify", help="classify.tsv: formula, tema, formato e off_topic per ogni video (passo 5)")
    ap.add_argument("--view", choices=["groups", "full"], default="full",
                    help="groups: solo il ranking di ogni gruppo per multiplo (passo 5); full: tutto (passo 6)")
    ap.add_argument("--drop-off-topic", action="store_true", help="ignora le righe con off_topic=1")
    ap.add_argument("--min-count", type=int, default=4, help="casi minimi nel gruppo per un risultato")
    ap.add_argument("--min-ratio", type=float, default=2.0, help="quante volte piu frequente dell'altro gruppo")
    ap.add_argument("--min-channels", type=int, default=3, help="canali distinti minimi")
    a = ap.parse_args()
    if a.classify and not os.path.exists(a.classify):
        a.classify = None

    with open(os.path.join(a.out, "captured.tsv"), encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    for r in rows:
        r["m"] = num(r.get("multiple")) or 0
        r["words"] = len(r["hook"].split())
    rows, top, bottom = thirds(rows)
    n = len(rows)
    third = len(top)
    accounts = len({r["account"] for r in rows})
    src = {}
    for r in rows:
        src[r["hook_source"]] = src.get(r["hook_source"], 0) + 1

    if a.view == "groups":
        return groups_view(a, rows, top, bottom)

    print(f"\nCAMPIONE  {n} Shorts  {accounts} canali  base: mediana del canale")
    print("  origine del gancio: " + ", ".join(f"{k} {v}" for k, v in sorted(src.items())) + "\n")
    for r in rows[:a.top]:
        print(f"  {r['m']:6.1f}x {int(num(r['views']) or 0):>10,}  {clean(r['account'], 22):<22}  {clean(r['hook'], 80)}")

    feats = []
    print(f"\nTERZO MIGLIORE ({third}) vs TERZO PEGGIORE ({third})")
    for name, fn in FEATURES.items():
        pt = 100 * sum(fn(r["hook"], r["title"]) for r in top) / third
        pb = 100 * sum(fn(r["hook"], r["title"]) for r in bottom) / third
        flag = "  <--" if abs(pt - pb) >= 20 else ""
        feats.append((name, f"{pt:.0f}%", f"{pb:.0f}%", bool(flag)))
        print(f"  {name:<26} {pt:5.0f}%  vs {pb:5.0f}%{flag}")
    mt = statistics.median(r["words"] for r in top)
    mb = statistics.median(r["words"] for r in bottom)
    feats.append(("parole nel gancio (mediana)", f"{mt:.0f}", f"{mb:.0f}", False))
    print(f"  {'parole nel gancio (med.)':<26} {mt:5.0f}   vs {mb:5.0f}")
    lt = [num(r["length"]) for r in top if num(r["length"])]
    lb = [num(r["length"]) for r in bottom if num(r["length"])]
    if lt and lb:
        feats.append(("durata in secondi (mediana)", f"{statistics.median(lt):.0f}", f"{statistics.median(lb):.0f}", False))
        print(f"  {'durata in secondi (med.)':<26} {statistics.median(lt):5.0f}   vs {statistics.median(lb):5.0f}")
    st = [num(r.get("speech_start")) for r in top if num(r.get("speech_start")) is not None]
    sb = [num(r.get("speech_start")) for r in bottom if num(r.get("speech_start")) is not None]
    if st and sb:
        nv_t = 100 * sum(r["hook_source"] == "title" for r in top) / third
        nv_b = 100 * sum(r["hook_source"] == "title" for r in bottom) / third
        feats.append(("inizio del parlato in s (mediana)", f"{statistics.median(st):.1f}", f"{statistics.median(sb):.1f}", False))
        feats.append(("senza voce", f"{nv_t:.0f}%", f"{nv_b:.0f}%", abs(nv_t - nv_b) >= 20))
        print(f"  {'inizio parlato in s (med.)':<26} {statistics.median(st):5.1f}   vs {statistics.median(sb):5.1f}")
        print(f"  {'senza voce':<26} {nv_t:5.0f}%  vs {nv_b:5.0f}%")
    small = n < 30 or accounts < 6
    if small:
        print("\n  Campione piccolo: le differenze sono indicative, non prove.")
    thresholds = (f"soglie: almeno {a.min_count} casi, almeno {a.min_ratio:g} volte l'altro gruppo, "
                  f"almeno {a.min_channels} canali")

    DIMS = (("formula", "GANCI (formule)", "Con quale gancio"), ("tema", "TEMI", "Di cosa parlano"),
            ("formato", "FORMATI", "Come sono fatti"))
    PAIRS = (("tema", "formato"), ("formula", "tema"), ("formula", "formato"))
    ctab, res, ranks, combos, agg, nall, nT, nB, m0 = {}, {}, {}, {}, [], 0, 0, 0, 0
    if a.classify:
        ctab, label, ALL, T, B = load_classify(a, rows, top, bottom)
        nall, nT, nB = len(ALL), len(T), len(B)
        m0 = gmean([r["m"] for r in ALL]) or 0
        print(f"\nRANKING  tutti {nall}, terzo migliore {nT} vs terzo peggiore {nB}"
              f"{', fuori tema esclusi' if a.drop_off_topic else ''};  {thresholds}")
        for col, title, _ in DIMS:
            res[col] = compare(label(col), T, B, a, ALL)
            ranks[col] = by_multiple(res[col], m0)
            print_ranking(title, ranks[col])
        for c1, c2 in PAIRS:
            cells = {}
            for r in ALL:
                cells.setdefault((label(c1)(r), label(c2)(r)), []).append(r)
            cl = [(k, v) for k, v in cells.items() if len(v) >= 3 and len({r["account"] for r in v}) >= 2]
            cl.sort(key=lambda kv: -gmean([r["m"] for r in kv[1]]))
            combos[(c1, c2)] = cl
            if cl:
                print(f"\nCOMBINAZIONI {c1} + {c2}  (almeno 3 video da almeno 2 canali, per multiplo tipico)")
                show_rows = cl if len(cl) <= 8 else cl[:5] + [None] + cl[-3:]
                for item in show_rows:
                    if item is None:
                        print("  ...")
                        continue
                    (x1, x2), v = item
                    print(f"  {gmean([r['m'] for r in v]):5.1f}x  {len(v):>3} video "
                          f"{len({r['account'] for r in v}):>2} canali  {x1} + {x2}")
        agg = aggregate(ALL, label, ranks, m0)
        if agg:
            print(f"\nRANKING AGGREGATO  formula + tema + formato presenti nel campione; punteggio = media geometrica "
                  f"degli indici dei tre gruppi")
            show = agg if len(agg) <= 15 else agg[:12] + [None] + agg[-3:]
            for x in show:
                if x is None:
                    print("  ...")
                    continue
                f, t, fo = x["key"]
                print(f"  {x['score']:4.2f}  {f} + {t} + {fo}   [{x['n']} video, {x['ch']} canali, osservato "
                      f"{x['med']:.1f}x]  es. {clean(x['best']['hook'], 60)}")
        print("\n  Formule, temi e formati sono un giudizio di chi li ha assegnati, non una misura.")

    if a.md:
        lines = ["# Swipe file", "", f"{n} Shorts da {accounts} canali, ordinati per multiplo sulla mediana del canale.", ""]
        for r in rows:
            c = ctab.get(vid(r), {})
            lines += [f"## {r['m']:.1f}x  {r['account']}",
                      f"- view: {int(num(r['views']) or 0):,}  mediana: {int(num(r['median']) or 0):,}  durata: {r['length']}s",
                      f"- gancio ({r['hook_source']}): \"{r['hook']}\"",
                      f"- titolo: {r['title']}"]
            if c:
                lines.append(f"- formula: {c.get('formula', '')}  |  tema: {c.get('tema', '')}  |  formato: {c.get('formato', '')}")
            lines += [f"- {r['url']}", ""]
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        print(f"\nswipe file -> {a.md}")

    if a.report:
        L = [f"# Rapporto {a.title}".rstrip(), "",
             "## Campione", "",
             f"{n} Shorts da {accounts} canali. Ogni video e misurato sul proprio canale: multiplo = view / mediana "
             f"degli ultimi Shorts del canale. Si confrontano il terzo migliore e il terzo peggiore; il multiplo "
             f"tipico (media geometrica) e calcolato su tutti i video classificati ({nall}).",
             f"Origine del gancio: {', '.join(f'{k} {v}' for k, v in sorted(src.items()))}. "
             f"Esiti con {thresholds}." + (" Fuori tema esclusi." if a.drop_off_topic else ""), ""]
        if small:
            L += ["**Campione piccolo: le differenze sono indicative, non prove.**", ""]
        if ranks:
            L += [f"Multiplo tipico (media geometrica dei multipli) del campione: {m0:.2f}x. Indice di un gruppo = il suo multiplo tipico diviso "
                  f"questo (1,0 = nella media); non si calcola con meno di 3 video o 2 canali.", ""]
        for col, _, heading in DIMS:
            if res.get(col):
                L += [f"## {heading}: {col}", ""] + md_ranking(ranks[col]) + [""]
                ex = md_examples(res[col])
                if ex:
                    L += ["Esempi:", ""] + ex + [""]
        for (c1, c2), cl in combos.items():
            if cl:
                L += [f"## Combinazioni {c1} + {c2}", "", "Almeno 3 video da almeno 2 canali, per multiplo tipico.", "",
                      f"| {c1} | {c2} | video | canali | multiplo tipico |", "| --- | --- | --- | --- | --- |"]
                for (x1, x2), v in cl:
                    L.append(f"| {x1} | {x2} | {len(v)} | {len({r['account'] for r in v})} | "
                             f"{gmean([r['m'] for r in v]):.1f}x |")
                L.append("")
        if agg:
            L += ["## Ranking aggregato", "",
                  "Ogni combinazione formula + tema + formato presente nel campione. Punteggio = media geometrica degli "
                  "indici dei tre gruppi: quanto promette la combinazione mettendo insieme la forza di ciascun "
                  "elemento. Le ultime colonne dicono quante volte e stata provata davvero e come e andata.", "",
                  "| punteggio | formula | tema | formato | video | canali | multiplo osservato | esempio |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- |"]
            for x in agg:
                f, t, fo = x["key"]
                L.append(f"| {x['score']:.2f} | {f} | {t} | {fo} | {x['n']} | {x['ch']} | {x['med']:.1f}x | "
                         f"{clean(x['best']['hook'], 70)} {x['best']['url']} |")
            L.append("")
        L += ["## Caratteristiche misurate (migliori vs peggiori)", "", "| | migliori | peggiori |", "| --- | --- | --- |"]
        L += [f"| {'**' + k + '**' if flag else k} | {t} | {b} |" for k, t, b, flag in feats]
        L += ["", "In grassetto le differenze di almeno 20 punti.", "",
              "## Limiti", "", LIMITS, "",
              "## Conclusioni e idee", "",
              "Al passo 7, in 07-ideas.md: si mescolano questi risultati e si propongono idee di video concrete.", ""]
        with open(a.report, "w", encoding="utf-8") as fh:
            fh.write("\n".join(L))
        print(f"rapporto -> {a.report}")

if __name__ == "__main__":
    main()
