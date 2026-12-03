#!/usr/bin/env python3
"""run.py - il direttore della procedura shorts-viral.

Tiene lo stato di un giro in DATA/run.json, fa le stesse domande in ogni
sessione (da steps.json), impedisce di saltare passi e scrive run.md da solo.

    python run.py init --sector "nutrizione"      crea il giro (DATA = ./shorts-viral-data/<settore>/<AAAA-MM-GG>)
    python run.py list                            i giri presenti
    python run.py status                          a che passo siamo e cosa fare adesso
    python run.py ask N                           le domande del passo N, con i valori proposti
    python run.py set N chiave=valore ...         registra le risposte dell'utente (liste separate da virgola)
    python run.py summary N                       riepilogo da mostrare all'utente prima di eseguire
    python run.py confirm N                       l'utente ha dato il via libera
    python run.py exec N                          esegue il passo (solo se confermato e se i precedenti sono finiti)
    python run.py check N                         passi di giudizio (2, 5): controlla il file compilato e chiude il passo
    python run.py note N "testo"                  aggiunge una nota al passo (es. i risultati del passo 6)
    python run.py done N --note "testo"           chiude un passo senza comando (es. 7)
    python run.py reset N                         riapre il passo N; i passi dopo diventano "da rifare"
    python run.py catalog                         il catalogo delle formule

Senza --data si usa il giro modificato piu di recente in ./shorts-viral-data.
"""
import argparse
import csv
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import setup_utf8, thirds  # noqa: E402

VERSION = "0.3.0"
# Versione di yt-dlp con cui la skill e stata provata. Sotto questa si avvisa:
# YouTube cambia spesso e le versioni vecchie smettono di leggere i dati. Non si
# blocca una versione esatta, perche yt-dlp va aggiornato per continuare a funzionare.
MIN_YTDLP = "2026.11.23"
UPDATE_YTDLP = "python -m pip install --user -U yt-dlp"
with open(os.path.join(HERE, "steps.json"), encoding="utf-8") as _fh:
    STEPS = {str(s["id"]): s for s in json.load(_fh)["steps"]}
with open(os.path.join(HERE, "formulas_catalog.json"), encoding="utf-8") as _fh:
    CATALOG = json.load(_fh)["formulas"]

ICON = {"pending": "⬜", "set": "✏️", "confirmed": "👍", "running": "⏳", "awaiting_file": "📝",
        "done": "✅", "failed": "❌", "stale": "🔁"}
LABEL = {"pending": "da fare", "set": "risposte registrate, da riepilogare", "confirmed": "confermato, da eseguire",
         "running": "in esecuzione", "awaiting_file": "file da compilare", "done": "fatto", "failed": "fallito",
         "stale": "da rifare (cambiato un passo precedente)"}


# --- stato -------------------------------------------------------------------

def slugify(s):
    s = s.lower()
    for a, b in (("à", "a"), ("è", "e"), ("é", "e"), ("ì", "i"), ("ò", "o"), ("ù", "u")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "settore"


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def find_runs(root):
    return sorted(glob.glob(os.path.join(root, "shorts-viral-data", "*", "*", "run.json")),
                  key=os.path.getmtime, reverse=True)


def load(data):
    if not data:
        runs = find_runs(os.getcwd())
        if not runs:
            sys.exit("Nessun giro trovato in ./shorts-viral-data. Inizia con:  run.py init --sector \"...\"")
        data = os.path.dirname(runs[0])
    path = os.path.join(data, "run.json")
    if not os.path.exists(path):
        sys.exit(f"run.json non trovato in {data}")
    with open(path, encoding="utf-8") as fh:
        st = json.load(fh)
    st["_data"] = os.path.abspath(data)
    return st


def save(st):
    data = st.pop("_data")
    with open(os.path.join(data, "run.json"), "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False, indent=1)
    st["_data"] = data
    write_md(st)


def step_state(st, n):
    return st["steps"].setdefault(str(n), {"status": "pending", "choices": {}, "history": []})


def log(st, n, event):
    step_state(st, n)["history"].append(f"{now()} {event}")


def version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or ""))


def ytdlp_version():
    try:
        import yt_dlp
        return yt_dlp.version.__version__
    except Exception:
        return None


def ytdlp_warnings(v):
    if not v:
        return ["ATTENZIONE: yt-dlp non e installato. Installa con:  python -m pip install --user yt-dlp"]
    if version_tuple(v) < version_tuple(MIN_YTDLP):
        return [f"ATTENZIONE: yt-dlp {v} e piu vecchio di {MIN_YTDLP}, la versione con cui la skill e stata "
                f"provata. Se una raccolta trova pochi dati, aggiorna:  {UPDATE_YTDLP}"]
    return []


def invalidate_after(st, n):
    """Un passo cambiato rende da rifare i successivi gia avviati."""
    for k in STEPS:
        if int(k) > int(n) and step_state(st, k)["status"] in ("done", "awaiting_file", "confirmed", "set", "failed"):
            step_state(st, k)["status"] = "stale"
            log(st, k, f"da rifare: cambiato il passo {n}")


def previous_choices(st, n):
    prev = st.get("previous")
    if not prev or not os.path.exists(prev):
        return {}
    with open(prev, encoding="utf-8") as fh:
        return json.load(fh).get("steps", {}).get(str(n), {}).get("choices", {})


# --- valori ------------------------------------------------------------------

def parse_value(q, raw):
    t = q["type"]
    if t == "list":
        return [x.strip() for x in raw.split(",") if x.strip()]
    if t == "int":
        return int(raw)
    if t == "float":
        return float(raw.replace(",", "."))
    if t == "choice":
        for o in q["options"]:
            if raw.strip().lower() == o.lower():
                return o
        raise ValueError(f"'{raw}' non e tra le opzioni {q['options']}")
    return raw.strip()


def show(v):
    if v is None or v == "" or v == []:
        return "—"
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def value(st, n, key):
    """Valore effettivo: risposta registrata, altrimenti predefinito di steps.json."""
    ch = step_state(st, n)["choices"]
    if key in ch:
        return ch[key]
    q = next((q for q in STEPS[str(n)]["questions"] if q["key"] == key), None)
    return q.get("default") if q else None


def missing(st, n):
    return [q["key"] for q in STEPS[str(n)]["questions"]
            if q.get("required") and value(st, n, q["key"]) in (None, "", [])]


def render(st, n):
    """I comandi del passo con i valori sostituiti. Un argomento con valore vuoto viene omesso."""
    s = STEPS[str(n)]
    if not s.get("script"):
        return []
    ctx = {"data": st["_data"], "lang": value(st, 0, "lang") or "it"}
    for q in s["questions"]:
        v = value(st, n, q["key"])
        ctx[q["key"]] = ",".join(map(str, v)) if isinstance(v, list) else ("" if v is None else str(v))
    cmds = []
    for spec in s["commands"]:
        args = [sys.executable, os.path.join(HERE, s["script"])]
        for flag, tmpl in spec:
            if tmpl == "":
                args.append(flag)
                continue
            v = tmpl.format(**ctx)
            if re.fullmatch(r"\{\w+\}", tmpl) and v == "":
                continue
            args += [flag, v]
        cmds.append(args)
    return cmds


def prerequisites(st, n):
    return [k for k in sorted(STEPS, key=int) if int(k) < int(n) and not STEPS[k].get("optional")
            and step_state(st, k)["status"] != "done"]


# --- run.md ------------------------------------------------------------------

def write_md(st):
    lines = [f"# Giro {st['sector']} {st['date']}", "",
             f"Generato da run.py (shorts-viral {st.get('skill_version')}). Non modificarlo a mano: "
             f"usa `run.py note`. yt-dlp {st.get('yt_dlp') or '?'}. Creato {st['created']}.", ""]
    if st.get("previous"):
        lines += [f"Giro precedente dello stesso settore: `{st['previous']}`", ""]
    for k in sorted(STEPS, key=int):
        s, ss = STEPS[k], step_state(st, k)
        lines += [f"## {k} {s['name']}  —  {ICON[ss['status']]} {LABEL[ss['status']]}", ""]
        for q in s["questions"]:
            lines.append(f"- {q['key']}: {show(value(st, k, q['key']))}"
                         + ("" if q["key"] in ss["choices"] else " (predefinito)"))
        if ss.get("commands"):
            lines += ["", "Comandi eseguiti" + (f" (yt-dlp {ss['yt_dlp']})" if ss.get("yt_dlp") else "") + ":", ""]
            lines += [f"    {c}" for c in ss["commands"]]
        if ss.get("result"):
            lines += ["", "Risultato:", ""] + [f"    {r}" for r in ss["result"]]
        for note in ss.get("notes", []):
            lines += ["", note]
        lines.append("")
    with open(os.path.join(st["_data"], "run.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


# --- comandi -----------------------------------------------------------------

def cmd_init(a):
    slug = slugify(a.sector)
    day = a.date or dt.date.today().isoformat()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        sys.exit(f"--date deve essere AAAA-MM-GG, ricevuto: {day}")
    base = os.path.abspath(os.path.join(a.root, "shorts-viral-data", slug))
    # Mai scrivere in una cartella che contiene gia qualcosa: un secondo giro nello
    # stesso giorno va in <data>-2, <data>-3 ...
    name, i = day, 1
    while os.path.isdir(os.path.join(base, name)) and os.listdir(os.path.join(base, name)):
        i += 1
        name = f"{day}-{i}"
    data = os.path.join(base, name)
    if i > 1:
        print(f"La cartella {day} esiste gia e non viene toccata: il nuovo giro va in {name}.")
    os.makedirs(os.path.join(data, "logs"), exist_ok=True)
    prev = [p for p in glob.glob(os.path.join(a.root, "shorts-viral-data", slug, "*", "run.json"))
            if os.path.dirname(os.path.abspath(p)) != data]
    ytv = ytdlp_version()
    st = {"sector": a.sector, "slug": slug, "date": name, "created": now(), "skill_version": VERSION,
          "yt_dlp": ytv, "previous": os.path.abspath(sorted(prev)[-1]) if prev else None,
          "steps": {}, "_data": data}
    for k in STEPS:
        step_state(st, k)
    log(st, 0, f"giro creato per il settore '{a.sector}'")
    save(st)
    print(f"Giro creato: {data}")
    if st["previous"]:
        print(f"Trovato un giro precedente dello stesso settore: le sue scelte verranno proposte come valori predefiniti.")
        with open(st["previous"], encoding="utf-8") as fh:
            pv = json.load(fh).get("yt_dlp")
        if pv and ytv and pv != ytv:
            print(f"Nota: il giro precedente usava yt-dlp {pv}, questo usa {ytv}. Se i numeri cambiano molto "
                  f"tra i due giri, una parte puo dipendere dallo strumento: dillo all'utente.")
    for w in ytdlp_warnings(ytv):
        print(w)
    print("Prossimo:  run.py ask 0")


def cmd_list(a):
    runs = find_runs(a.root)
    if not runs:
        print("Nessun giro in ./shorts-viral-data")
    for p in runs:
        with open(p, encoding="utf-8") as fh:
            st = json.load(fh)
        done = sum(1 for s in st["steps"].values() if s["status"] == "done")
        print(f"  {st['sector']:<20} {st['date']}  {done}/{len(STEPS)} passi  {os.path.dirname(p)}")


def next_action(st):
    for k in sorted(STEPS, key=int):
        stt = step_state(st, k)["status"]
        if stt == "done":
            continue
        if STEPS[k].get("optional") and all(step_state(st, j)["status"] == "done" for j in STEPS
                                             if not STEPS[j].get("optional")) and stt == "pending":
            return k, f"passo {k} facoltativo: chiedi all'utente se vuole farlo  (run.py ask {k})"
        return k, {
            "pending": f"run.py ask {k}  -> fai le domande all'utente -> run.py set {k} ...",
            "stale": f"run.py ask {k}  (il passo va rifatto) -> set -> summary -> confirm -> exec",
            "set": f"run.py summary {k}  -> mostralo all'utente -> se d'accordo: run.py confirm {k}",
            "confirmed": f"run.py exec {k}",
            "running": f"il passo {k} e in esecuzione: aspetta la fine (log in logs/step{k}.log)",
            "awaiting_file": f"compila {STEPS[k].get('file')} -> fallo controllare all'utente -> run.py check {k}",
            "failed": f"vedi logs/step{k}.log, correggi, poi run.py exec {k}",
        }[stt]
    return None, "giro completo"


def cmd_status(a):
    st = load(a.data)
    print(f"Giro: {st['sector']} {st['date']}   DATA = {st['_data']}")
    for k in sorted(STEPS, key=int):
        ss = step_state(st, k)
        opt = " (facoltativo)" if STEPS[k].get("optional") else ""
        print(f"  {ICON[ss['status']]} {k} {STEPS[k]['name']:<14} {LABEL[ss['status']]}{opt}")
    k, act = next_action(st)
    print(f"\nProssima azione: {act}")


def cmd_ask(a):
    st = load(a.data)
    n, s = str(a.step), STEPS[str(a.step)]
    pre = prerequisites(st, n)
    print(f"PASSO {n} - {s['name']}  [{LABEL[step_state(st, n)['status']]}]")
    if pre:
        print(f"  attenzione: prima vanno completati i passi {', '.join(pre)}")
    print(f"\nCosa fa: {s['explain']}")
    print(f"Tempo: {s['estimate']}")
    if s["kind"] == "judgement":
        print(f"\nPasso di giudizio: nessuna domanda. run.py summary {n} -> confirm -> exec prepara {s['file']}.")
        print(f"Come compilarlo: {s['fill']}")
        return
    prev = previous_choices(st, n)
    print(f"\nDomande da fare all'utente (settore: {st['sector']}, lingua: {value(st, 0, 'lang') or 'it'}):")
    for q in s["questions"]:
        cur = step_state(st, n)["choices"].get(q["key"])
        line = f"  - {q['key']} ({q['type']}{', obbligatoria' if q.get('required') else ''}): {q['text']}"
        if q.get("options"):
            line += f"  opzioni: {' | '.join(q['options'])}"
        print(line)
        if cur is not None:
            print(f"      risposta registrata: {show(cur)}")
        elif q["key"] in prev:
            print(f"      giro precedente: {show(prev[q['key']])}  (proponilo come predefinito)")
        elif q.get("generate"):
            print(f"      PROPONI TU valori adatti al settore e alla lingua, poi fai confermare o modificare")
        elif "default" in q:
            print(f"      predefinito: {show(q['default'])}")
        if q.get("help"):
            print(f"      nota: {q['help']}")
    print(f"\nPoi:  run.py set {n} chiave=valore ...   (liste separate da virgola)")


def cmd_set(a):
    st = load(a.data)
    n, s = str(a.step), STEPS[str(a.step)]
    qs = {q["key"]: q for q in s["questions"]}
    ss = step_state(st, n)
    for pair in a.pairs:
        if "=" not in pair:
            sys.exit(f"formato atteso chiave=valore, ricevuto: {pair}")
        k, raw = pair.split("=", 1)
        if k not in qs:
            sys.exit(f"'{k}' non e una domanda del passo {n}. Valide: {', '.join(qs)}")
        try:
            ss["choices"][k] = parse_value(qs[k], raw)
        except ValueError as e:
            sys.exit(f"{k}: {e}")
    ss["status"] = "set"
    invalidate_after(st, n)
    log(st, n, "risposte registrate: " + ", ".join(a.pairs))
    save(st)
    print(f"Registrato. Prossimo:  run.py summary {n}")


def cmd_summary(a):
    st = load(a.data)
    n, s = str(a.step), STEPS[str(a.step)]
    miss = missing(st, n)
    print(f"RIEPILOGO PASSO {n} - {s['name']}  (da mostrare all'utente)")
    for q in s["questions"]:
        tag = "" if q["key"] in step_state(st, n)["choices"] else "  (predefinito)"
        print(f"  {q['text']}: {show(value(st, n, q['key']))}{tag}")
    if s["kind"] == "judgement":
        print(f"  Verra preparato {s['file']} da compilare.")
    for c in render(st, n):
        print("  Comando: python " + " ".join(c[1:]).replace(HERE + os.sep, "").replace(st["_data"], "DATA"))
    print(f"  Tempo stimato: {s['estimate']}")
    if s.get("background"):
        print("  Esecuzione lunga: lanciala in background e aspetta la notifica di fine.")
    pre = prerequisites(st, n)
    if pre:
        print(f"\n  NON eseguibile: prima vanno completati i passi {', '.join(pre)}")
    if miss:
        print(f"\n  Mancano risposte obbligatorie: {', '.join(miss)}  ->  run.py set {n} ...")
    else:
        print(f"\nSe l'utente e d'accordo:  run.py confirm {n}")


def cmd_confirm(a):
    st = load(a.data)
    n = str(a.step)
    miss = missing(st, n)
    if miss:
        sys.exit(f"Mancano risposte obbligatorie: {', '.join(miss)}")
    ss = step_state(st, n)
    ss["status"] = "confirmed"
    log(st, n, "confermato dall'utente")
    save(st)
    print(f"Confermato. Prossimo:  run.py exec {n}")


def run_commands(st, n):
    cmds = render(st, n)
    ss = step_state(st, n)
    if STEPS[str(n)].get("network"):
        v = ytdlp_version()
        for w in ytdlp_warnings(v):
            print(w)
        if not v:
            sys.exit("Passo non eseguito.")
        if st.get("yt_dlp") and v != st["yt_dlp"]:
            print(f"Nota: il giro e iniziato con yt-dlp {st['yt_dlp']}, questo passo usa {v}. Viene registrato in run.md.")
            log(st, n, f"yt-dlp cambiato: {st['yt_dlp']} -> {v}")
        ss["yt_dlp"] = v
    ss["status"], ss["commands"], ss["result"] = "running", [], []
    save(st)
    logpath = os.path.join(st["_data"], "logs", f"step{n}.log")
    tail = []
    with open(logpath, "w", encoding="utf-8") as lf:
        for args in cmds:
            shown = "python " + " ".join(f'"{x}"' if " " in x else x for x in args[1:])
            ss["commands"].append(shown.replace(HERE + os.sep, "").replace(st["_data"], "DATA"))
            lf.write(f"$ {shown}\n")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
            p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                                 text=True, encoding="utf-8", errors="replace")
            for line in p.stdout:
                print(line, end="", flush=True)
                lf.write(line)
                if line.strip():
                    tail.append(line.rstrip().replace(st["_data"], "DATA"))
            if p.wait() != 0:
                ss["status"], ss["result"] = "failed", tail[-5:]
                log(st, n, f"fallito (codice {p.returncode})")
                save(st)
                sys.exit(f"\nPasso {n} fallito: vedi {logpath}")
    ss["status"], ss["result"] = "done", tail[-8:]
    log(st, n, "eseguito")
    save(st)
    print(f"\nPasso {n} fatto. Log completo: {logpath}")


def previous_rows(path, key, fields, fresh):
    """Decisioni gia prese nel file esistente (per chiave), salvo --force."""
    if fresh or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return {r[key]: {f: r.get(f) or "" for f in fields} for r in csv.DictReader(fh, delimiter="\t")}


def write_tsv(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def prepare_keep(st, fresh=False):
    path = os.path.join(st["_data"], "keep_candidates.tsv")
    old = previous_rows(path, "channel_id", ("decision", "group", "reason"), fresh)
    with open(os.path.join(st["_data"], "channels.json"), encoding="utf-8") as fh:
        chans = json.load(fh)
    chans.sort(key=lambda c: (-c["hits"], -(c.get("best_views") or 0)))
    cols = ["channel_id", "handle", "channel", "subs", "hits", "best_views", "lingua", "source",
            "decision", "group", "reason"]
    rows = []
    for c in chans:
        langs = c.get("langs") or {}
        r = {"channel_id": c["channel_id"], "handle": c.get("handle") or "",
             "channel": " ".join(str(c.get("channel") or "").split()), "subs": c.get("subs") or "",
             "hits": c["hits"], "best_views": c.get("best_views") or 0,
             "lingua": max(langs, key=langs.get) if langs else "", "source": c.get("source"),
             "decision": "keep" if "seed" in str(c.get("source")) else "", "group": "", "reason": ""}
        r.update(old.get(c["channel_id"], {}))
        rows.append(r)
    write_tsv(path, cols, rows)
    return path, len(rows), sum(bool(old.get(r["channel_id"], {}).get("decision")) for r in rows)


def prepare_formulas(st, fresh=False):
    path = os.path.join(st["_data"], "formulas.tsv")
    old = previous_rows(path, "id", ("formula", "off_topic", "note"), fresh)
    with open(os.path.join(st["_data"], "captured.tsv"), encoding="utf-8") as fh:
        captured = list(csv.DictReader(fh, delimiter="\t"))
    _, top, bottom = thirds(captured)
    cols = ["id", "group", "multiple", "account", "hook", "title", "formula", "off_topic", "note"]
    rows = []
    for g, grp in (("top", top), ("bottom", bottom)):
        for c in grp:
            vid = c["url"].rsplit("/", 1)[-1]
            r = {"id": vid, "group": g, "multiple": c["multiple"], "account": c["account"], "hook": c["hook"],
                 "title": c["title"] if c.get("hook_source", "").startswith("captions") else "",
                 "formula": "", "off_topic": "", "note": ""}
            r.update(old.get(vid, {}))
            rows.append(r)
    write_tsv(path, cols, rows)
    return path, len(rows), sum(bool(old.get(r["id"], {}).get("formula")) for r in rows)


def cmd_exec(a):
    st = load(a.data)
    n, s = str(a.step), STEPS[str(a.step)]
    ss = step_state(st, n)
    pre = prerequisites(st, n)
    if pre:
        sys.exit(f"Non eseguibile: prima vanno completati i passi {', '.join(pre)}  (run.py status)")
    if ss["status"] != "confirmed":
        sys.exit(f"Il passo {n} non e confermato (stato: {LABEL[ss['status']]}). "
                 f"Fai le domande, poi run.py summary {n} e run.py confirm {n}.")
    if s["kind"] == "auto":
        run_commands(st, n)
    elif s["kind"] == "judgement":
        path, rows, kept = (prepare_keep if n == "2" else prepare_formulas)(st, fresh=a.force)
        ss["status"] = "awaiting_file"
        log(st, n, f"preparato {s['file']} ({rows} righe, {kept} con decisioni gia prese)")
        save(st)
        todo = f"; {kept} conservano le decisioni gia prese, compila solo le altre" if kept else ""
        print(f"Preparato {path} ({rows} righe{todo}).\nCome compilarlo: {s['fill']}\nPoi:  run.py check {n}")
    elif n == "0":
        seeds = value(st, 0, "seeds") or []
        with open(os.path.join(st["_data"], "seeds.txt"), "w", encoding="utf-8") as fh:
            fh.write("# canali seme indicati dall'utente\n" + "\n".join(seeds) + "\n")
        ss["status"], ss["result"] = "done", [f"seeds.txt con {len(seeds)} canali"]
        log(st, n, "eseguito")
        save(st)
        print(f"Setup registrato, seeds.txt con {len(seeds)} canali. Prossimo:  run.py ask 1")
    else:
        sys.exit(f"Il passo {n} non ha un comando: quando hai finito,  run.py done {n} --note \"...\"")


def cmd_check(a):
    st = load(a.data)
    n, s = str(a.step), STEPS[str(a.step)]
    if s["kind"] != "judgement":
        sys.exit(f"Il passo {n} non e un passo di giudizio.")
    if step_state(st, n)["status"] != "awaiting_file":
        sys.exit(f"Il passo {n} e '{LABEL[step_state(st, n)['status']]}': prima summary -> confirm -> exec {n}.")
    path = os.path.join(st["_data"], s["file"])
    with open(path, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    errors, result = [], []
    if n == "2":
        groups = {"direct", "adjacent", "outsized"}
        for i, r in enumerate(rows, 2):
            d, g = (r.get("decision") or "").strip().lower(), (r.get("group") or "").strip().lower()
            if d not in ("keep", "drop"):
                errors.append(f"riga {i} ({r['channel']}): decision deve essere keep o drop")
            elif d == "keep" and g not in groups:
                errors.append(f"riga {i} ({r['channel']}): group deve essere direct, adjacent o outsized")
            elif d == "drop" and not (r.get("reason") or "").strip():
                errors.append(f"riga {i} ({r['channel']}): manca reason per lo scarto")
        if not errors:
            keep = [r for r in rows if r["decision"].strip().lower() == "keep"]
            with open(os.path.join(st["_data"], "keep.txt"), "w", encoding="utf-8") as fh:
                fh.write("# generato da run.py check 2 a partire da keep_candidates.tsv\n")
                for r in keep:
                    fh.write(f"{r['channel_id']}\n")
            by = {g: sum(r["group"].strip().lower() == g for r in keep) for g in sorted(groups)}
            result = [f"tenuti {len(keep)} ({', '.join(f'{g} {c}' for g, c in by.items())}), "
                      f"scartati {len(rows) - len(keep)}"]
    else:
        names = {f["name"].lower(): f["name"] for f in CATALOG}
        for f in CATALOG:
            for al in f.get("aliases", []):
                names[al.lower()] = f["name"]
        new = []
        for i, r in enumerate(rows, 2):
            f = (r.get("formula") or "").strip()
            if not f:
                errors.append(f"riga {i} ({r['account']}): formula mancante")
            elif f.lower().startswith("nuova:"):
                if not (r.get("note") or "").strip():
                    errors.append(f"riga {i}: formula nuova senza definizione in note")
                new.append(f)
            elif f.lower() not in names:
                errors.append(f"riga {i}: '{f}' non e nel catalogo (run.py catalog) e non inizia con 'nuova:'")
            else:
                r["formula"] = names[f.lower()]
            if (r.get("off_topic") or "").strip() not in ("0", "1"):
                errors.append(f"riga {i} ({r['account']}): off_topic deve essere 0 o 1")
        if not errors:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), delimiter="\t", lineterminator="\n")
                w.writeheader()
                w.writerows(rows)
            result = [f"{len(rows)} ganci classificati, fuori tema {sum(r['off_topic'].strip() == '1' for r in rows)}"
                      + (f", formule nuove: {', '.join(sorted(set(new)))}" if new else "")]
    if errors:
        print(f"{len(errors)} problemi in {s['file']}:")
        for e in errors[:30]:
            print(f"  - {e}")
        sys.exit("Correggi il file e rilancia  run.py check " + n)
    ss = step_state(st, n)
    ss["status"], ss["result"] = "done", result
    invalidate_after(st, n)
    log(st, n, "file controllato")
    save(st)
    print(f"{s['file']} valido. {result[0]}\nProssimo:  run.py ask {int(n) + 1}")


def cmd_note(a):
    st = load(a.data)
    ss = step_state(st, str(a.step))
    ss.setdefault("notes", []).append(a.text)
    log(st, a.step, "nota aggiunta")
    save(st)
    print("Nota aggiunta a run.md")


def cmd_done(a):
    st = load(a.data)
    n = str(a.step)
    if STEPS[n]["kind"] != "manual":
        sys.exit(f"Il passo {n} si chiude con exec o check, non con done.")
    if missing(st, n):
        sys.exit(f"Mancano risposte obbligatorie: {', '.join(missing(st, n))}")
    ss = step_state(st, n)
    ss["status"] = "done"
    if a.note:
        ss.setdefault("notes", []).append(a.note)
    log(st, n, "chiuso")
    save(st)
    print(f"Passo {n} chiuso.")


def cmd_reset(a):
    st = load(a.data)
    n = int(a.step)
    step_state(st, n)["status"] = "pending"
    log(st, n, "riaperto")
    invalidate_after(st, n)
    save(st)
    print(f"Passo {n} riaperto; i passi successivi gia fatti sono ora 'da rifare'.")


def cmd_catalog(a):
    for f in CATALOG:
        al = f" (anche: {', '.join(f['aliases'])})" if f.get("aliases") else ""
        print(f"- {f['name']}{al}: {f['shape']}. Es. \"{f['example']}\""
              + (f". Da non confondere con: {f['not_to_confuse']}" if f.get("not_to_confuse") else ""))


def main():
    setup_utf8()
    ap = argparse.ArgumentParser(description="Direttore della procedura shorts-viral.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, step=False):
        p = sub.add_parser(name)
        p.add_argument("--data", help="cartella del giro (predefinito: il piu recente)")
        if step:
            p.add_argument("step", type=int, choices=[int(k) for k in STEPS])
        p.set_defaults(fn=fn)
        return p

    p = sub.add_parser("init")
    p.add_argument("--sector", required=True)
    p.add_argument("--root", default=".")
    p.add_argument("--date", help="AAAA-MM-GG, predefinito oggi")
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("list")
    p.add_argument("--root", default=".")
    p.set_defaults(fn=cmd_list)
    add("status", cmd_status)
    add("ask", cmd_ask, True)
    add("set", cmd_set, True).add_argument("pairs", nargs="+")
    add("summary", cmd_summary, True)
    add("confirm", cmd_confirm, True)
    add("exec", cmd_exec, True).add_argument("--force", action="store_true", help="passi 2 e 5: ricomincia il file da zero")
    add("check", cmd_check, True)
    add("note", cmd_note, True).add_argument("text")
    add("done", cmd_done, True).add_argument("--note")
    add("reset", cmd_reset, True)
    p = sub.add_parser("catalog")
    p.set_defaults(fn=cmd_catalog)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
