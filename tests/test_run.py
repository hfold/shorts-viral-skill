"""Test di shorts-viral senza rete: la procedura di run.py, i controlli dei file di
giudizio e i conteggi di rank.py su dati inventati.

    python -m unittest discover tests
"""
import csv
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

SKILL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "shorts-viral")
sys.path.insert(0, SKILL)
import common  # noqa: E402
import run as runpy_mod  # noqa: E402

CAPTURED_COLS = ["account", "followers", "median", "views", "multiple", "hook", "hook_source", "speech_start",
                 "published", "age_days", "title", "length", "url"]


def write_tsv(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_tsv(path):
    with open(path, encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def fake_captured():
    """30 Shorts da 6 canali; multipli da 30x a 0,1x. Il terzo migliore sono i primi 10."""
    rows = []
    for i in range(30):
        ch = "ABCDEF"[i % 6]
        rows.append({"account": f"Canale {ch}", "followers": 1000, "median": 1000, "views": 1000 * (30 - i),
                     "multiple": round((30 - i) / (1 if i < 29 else 10), 2), "hook": f"gancio {i}",
                     "hook_source": "captions", "speech_start": 0.2, "published": "", "age_days": 10,
                     "title": f"titolo {i} \U0001F600" if i < 10 else f"titolo {i}", "length": 30,
                     "url": f"https://www.youtube.com/shorts/vid{i:02d}"})
    rows[-1]["multiple"] = 0.1
    return rows


class Base(unittest.TestCase):
    def setUp(self):
        self.tmpobj = tempfile.TemporaryDirectory()
        self.tmp = self.tmpobj.name

    def tearDown(self):
        self.tmpobj.cleanup()

    def run_cmd(self, *args, ok=True):
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        p = subprocess.run([sys.executable, os.path.join(SKILL, "run.py"), *args], cwd=self.tmp, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        out = p.stdout + p.stderr
        if ok:
            self.assertEqual(p.returncode, 0, out)
        else:
            self.assertNotEqual(p.returncode, 0, out)
        return out

    def data(self, sector="test", date="2026-12-01"):
        return os.path.join(self.tmp, "shorts-viral-data", sector, date)

    def force(self, statuses, sector="test", date="2026-12-01"):
        """Simula passi gia fatti (quelli che userebbero la rete)."""
        p = os.path.join(self.data(sector, date), "run.json")
        with open(p, encoding="utf-8") as fh:
            st = json.load(fh)
        for k, v in statuses.items():
            st["steps"][str(k)]["status"] = v
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(st, fh)

    def init(self, sector="test", date="2026-12-01"):
        return self.run_cmd("init", "--sector", sector, "--date", date)


class TestHelpers(unittest.TestCase):
    def test_thirds(self):
        rows = [{"multiple": m} for m in ("1", "5", "", "x", "3", "0.5")]
        s, top, bottom = common.thirds(rows)
        self.assertEqual([r["multiple"] for r in top], ["5", "3"])
        self.assertEqual(len(bottom), 2)
        self.assertEqual(s[0]["multiple"], "5")
        self.assertEqual(len(common.thirds([{"multiple": 1}])[1]), 1)

    def test_clean_keeps_zero(self):
        self.assertEqual(common.clean(0.0), "0.0")
        self.assertEqual(common.clean(None), "")
        self.assertEqual(common.clean("a\tb  c", 3), "a b")

    def test_versions(self):
        self.assertLess(runpy_mod.version_tuple("2025.12.31"), runpy_mod.version_tuple("2026.1.2"))
        self.assertTrue(runpy_mod.ytdlp_warnings("2020.01.01"))
        self.assertFalse(runpy_mod.ytdlp_warnings(runpy_mod.MIN_YTDLP))
        self.assertIn("non e installato", runpy_mod.ytdlp_warnings(None)[0])

    def test_steps_and_catalog_are_consistent(self):
        ids = sorted(int(k) for k in runpy_mod.STEPS)
        self.assertEqual(ids, list(range(len(ids))))
        for s in runpy_mod.STEPS.values():
            if s.get("script"):
                self.assertTrue(os.path.exists(os.path.join(SKILL, s["script"])), s["name"])
                keys = {q["key"] for q in s["questions"]} | {"data", "lang", "sector", "date"}
                for spec in s["commands"]:
                    if isinstance(spec, dict):
                        self.assertIn(spec["if"].split("=")[0], keys)
                        spec = spec["args"]
                    for _, tmpl in spec:
                        for name in re.findall(r"\{(\w+)\}", tmpl):
                            self.assertIn(name, keys, f"passo {s['id']}: {{{name}}} non e una domanda")
            if s["kind"] == "judgement":
                self.assertTrue(s.get("file") and s.get("fill"))
        for cat in (runpy_mod.CATALOG, runpy_mod.FORMATS):
            names = [f["name"].lower() for f in cat] + [al.lower() for f in cat for al in f.get("aliases", [])]
            self.assertEqual(len(names), len(set(names)))


class TestProcedure(Base):
    def test_cannot_skip_or_run_unconfirmed(self):
        self.init()
        self.assertIn("non e confermato", self.run_cmd("exec", "0", ok=False))
        self.assertIn("non e tra le opzioni", self.run_cmd("set", "1", "resolve=30", ok=False))
        self.assertIn("non e una domanda", self.run_cmd("set", "0", "colore=blu", ok=False))
        self.run_cmd("set", "0", "lang=it", "seeds=@uno, @due")
        self.run_cmd("confirm", "0")
        self.run_cmd("exec", "0")
        with open(os.path.join(self.data(), "seeds.txt"), encoding="utf-8") as fh:
            self.assertIn("@due", fh.read())
        self.run_cmd("confirm", "2")
        self.assertIn("prima vanno completati i passi 1", self.run_cmd("exec", "2", ok=False))
        self.assertIn("Mancano risposte obbligatorie: hashtags", self.run_cmd("confirm", "1", ok=False))

    def test_summary_shows_command_and_omits_empty_args(self):
        self.init()
        self.run_cmd("set", "1", "hashtags=a,b", "resolve=10")
        out = self.run_cmd("summary", "1")
        cmd = next(line for line in out.splitlines() if "Comando:" in line)
        self.assertIn("--hashtags a,b", cmd)
        self.assertIn("--resolve 10", cmd)
        self.assertNotIn("--queries", cmd)

    def test_init_never_overwrites(self):
        os.makedirs(self.data())
        with open(os.path.join(self.data(), "run.md"), "w", encoding="utf-8") as fh:
            fh.write("lavoro a mano")
        out = self.init()
        self.assertIn("2026-12-01-2", out)
        with open(os.path.join(self.data(), "run.md"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "lavoro a mano")
        self.assertIn("--date deve essere", self.run_cmd("init", "--sector", "x", "--date", "2026-12", ok=False))

    def test_previous_run_answers_are_proposed(self):
        self.init(date="2026-11-01")
        self.run_cmd("set", "1", "hashtags=uno,due", "--data", self.data(date="2026-11-01"))
        self.assertIn("giro precedente", self.init(date="2026-12-01"))
        out = self.run_cmd("ask", "1", "--data", self.data())
        self.assertIn("giro precedente: uno, due", out)

    def test_change_makes_later_steps_stale(self):
        self.init()
        self.force({0: "done", 1: "done", 2: "done", 3: "done"})
        self.run_cmd("reset", "1")
        out = self.run_cmd("status")
        self.assertEqual(out.count("da rifare"), 2, out)

    def test_run_md_is_written(self):
        self.init()
        self.run_cmd("note", "6", "risultato di prova")
        with open(os.path.join(self.data(), "run.md"), encoding="utf-8") as fh:
            md = fh.read()
        self.assertIn("## 6 Ranking", md)
        self.assertIn("risultato di prova", md)


class TestSelection(Base):
    def test_keep_candidates(self):
        self.init()
        self.force({0: "done", 1: "done"})
        chans = [{"channel_id": f"UC{i}", "handle": f"@c{i}", "channel": f"Canale {i}", "subs": 1000 * i,
                  "hits": 1 if i == 3 else 5 - i, "best_views": 100,
                  "source": "hashtag+seed" if i == 0 else "hashtag", "langs": {"it": 3}, "tags": ["dieta"],
                  "recent": ["Titolo a", "Titolo b"]} for i in range(4)]
        with open(os.path.join(self.data(), "channels.json"), "w", encoding="utf-8") as fh:
            json.dump(chans, fh)
        self.assertIn("prima summary", self.run_cmd("check", "2", ok=False))
        self.run_cmd("confirm", "2")
        self.run_cmd("exec", "2")
        path = os.path.join(self.data(), "keep_candidates.tsv")
        rows = read_tsv(path)
        self.assertEqual(rows[0]["decision"], "keep")          # i semi partono tenuti
        self.assertEqual(rows[0]["lingua"], "it")
        self.assertEqual((rows[0]["tags"], rows[0]["titoli_recenti"]), ("dieta", "Titolo a / Titolo b"))
        self.assertEqual(rows[3]["avviso"], "una sola comparsa, da confermare")
        self.assertEqual(rows[2]["avviso"], "")
        out = self.run_cmd("check", "2", ok=False)
        self.assertIn("group deve essere", out)
        self.assertIn("decision deve essere", out)
        rows[0]["group"] = "direct"
        rows[1].update(decision="keep", group="adjacent")
        rows[2].update(decision="drop")
        rows[3].update(decision="keep", group="direct")
        write_tsv(path, list(rows[0].keys()), rows)
        self.assertIn("manca reason", self.run_cmd("check", "2", ok=False))
        rows[2]["reason"] = "TV"
        write_tsv(path, list(rows[0].keys()), rows)
        out = self.run_cmd("check", "2")
        self.assertIn("tenuti 3", out)
        self.assertIn("da confermare con l'utente guardando i titoli: @c3", out)
        with open(os.path.join(self.data(), "keep.txt"), encoding="utf-8") as fh:
            ids = [line.strip() for line in fh if line.strip() and not line.startswith("#")]
        self.assertEqual(ids, ["UC0", "UC1", "UC3"])
        # rigenerando il file le decisioni prese restano
        self.run_cmd("confirm", "2")
        self.assertIn("4 conservano", self.run_cmd("exec", "2"))
        self.assertEqual(read_tsv(path)[2]["reason"], "TV")


class TestClassifyAndRank(Base):
    GROUPS = ("formulas=Errore,Storia,Spiegazione / lezione,Domanda", "themes=Colazione,Ricette,Glicemia",
              "formats=Parlato in camera,Voce fuori campo,Testo a schermo")

    def prepare(self):
        self.init()
        self.force({k: "done" for k in range(5)})
        write_tsv(os.path.join(self.data(), "captured.tsv"), CAPTURED_COLS, fake_captured())
        self.run_cmd("set", "5", "thumbnails=no")
        self.assertNotIn("Comando:", self.run_cmd("summary", "5"))      # senza anteprime nessun comando
        self.run_cmd("confirm", "5")
        self.run_cmd("exec", "5")
        return os.path.join(self.data(), "classify.tsv")

    def describe(self, path, rows):
        """Fase 1: descrizioni libere."""
        for i, r in enumerate(rows):
            r["descr_gancio"] = f"forma {i % 4}"
            r["descr_tema"] = ("colazione salata" if i % 2 else "colazione dolce") if i < 10 else (
                "indice glicemico" if i >= 20 else "dolce light")
            r["descr_formato"] = "lei in camera" if i < 10 else ("slide di testo" if i >= 20 else "voce su cibo")
            r["off_topic"] = "0"
        write_tsv(path, list(rows[0].keys()), rows)

    def group(self, path, rows):
        """Fase 2: migliori = Errore/Storia, colazione in camera; peggiori = Spiegazione/Domanda, glicemia a testo.
        Maiuscole a caso e un alias del catalogo per provare la normalizzazione."""
        for i, r in enumerate(rows):
            if i < 10:
                r["formula"], r["tema"], r["formato"] = ("Errore" if i < 5 else "Storia"), "colazione", "parlato in camera"
            elif i < 20:
                r["formula"], r["tema"], r["formato"] = "Domanda", "Ricette", "voce fuori campo"
            else:
                r["formula"] = "Spiegazione / lezione" if i < 25 else "domanda si/no"
                r["tema"], r["formato"] = "GLICEMIA", "Testo a schermo"
        write_tsv(path, list(rows[0].keys()), rows)

    def classified(self, off_first=0):
        path = self.prepare()
        self.describe(path, read_tsv(path))
        self.run_cmd("check", "5")
        self.run_cmd("set", "5", *self.GROUPS)
        rows = read_tsv(path)
        self.group(path, rows)
        rows = read_tsv(path)
        for r in rows[:off_first]:
            r["off_topic"] = "1"
        write_tsv(path, list(rows[0].keys()), rows)
        self.run_cmd("check", "5")
        self.run_cmd("confirm", "6")
        return path, self.run_cmd("exec", "6")

    def test_thumbnail_command_and_later_questions(self):
        self.init()
        self.run_cmd("set", "5", "thumbnails=si")
        self.assertIn("thumbs.py --out", self.run_cmd("summary", "5"))
        self.assertEqual(self.run_cmd("ask", "5").count("NON chiederlo ora"), 3)

    def test_describe_then_group(self):
        path = self.prepare()
        rows = read_tsv(path)
        self.assertEqual(len(rows), 30)
        self.assertEqual((rows[0]["n"], rows[0]["id"], rows[0]["voce"], rows[0]["group"]), ("1", "vid00", "si", "top"))
        self.assertEqual([r["group"] for r in rows].count("mid"), 10)
        self.assertIn("descr_gancio mancante", self.run_cmd("check", "5", ok=False))
        # fase 1: descrizioni complete, gruppi non ancora decisi -> il passo resta aperto
        self.describe(path, rows)
        out = self.run_cmd("check", "5")
        self.assertIn("Fase 1 completa: 30 video descritti", out)
        self.assertIn("4 descrizioni diverse in descr_tema", out)
        self.assertIn("file da compilare", self.run_cmd("status"))
        # fase 2: gruppi approvati; set non riapre il passo
        self.assertIn("resta da compilare", self.run_cmd("set", "5", *self.GROUPS))
        self.assertIn("formula mancante", self.run_cmd("check", "5", ok=False))
        rows = read_tsv(path)
        self.group(path, rows)
        rows = read_tsv(path)
        rows[0]["tema"] = "Sport"
        rows[1]["formula"] = "altro: sfida"
        rows[2]["formato"] = "Danza"
        rows[3]["off_topic"] = "forse"
        write_tsv(path, list(rows[0].keys()), rows)
        out = self.run_cmd("check", "5", ok=False)
        self.assertIn("non e tra i gruppi approvati", out)
        self.assertIn("senza spiegazione", out)
        self.assertIn("off_topic deve essere 0 o 1", out)
        self.group(path, rows)
        rows[3]["off_topic"] = "0"
        write_tsv(path, list(rows[0].keys()), rows)
        out = self.run_cmd("check", "5")
        self.assertIn("Ricette 10", out)
        # a fine passo: ranking per gruppo, senza combinazioni
        self.assertIn("RANKING PER GRUPPO", out)
        ganci = out[out.index("GANCI"):out.index("TEMI")]
        self.assertLess(ganci.index("Errore"), ganci.index("Spiegazione / lezione"))
        self.assertNotIn("COMBINAZIONI", out)
        self.assertNotIn("RANKING AGGREGATO", out)
        rows = read_tsv(path)
        self.assertEqual((rows[0]["tema"], rows[0]["formato"]), ("Colazione", "Parlato in camera"))
        self.assertEqual((rows[29]["tema"], rows[29]["formula"]), ("Glicemia", "Domanda"))   # alias normalizzato
        self.assertEqual(rows[0]["descr_tema"], "colazione dolce")                          # la descrizione resta
        self.run_cmd("confirm", "5")
        self.assertIn("30 conservano", self.run_cmd("exec", "5"))
        self.run_cmd("confirm", "5")
        self.assertNotIn("conservano", self.run_cmd("exec", "5", "--force"))

    def test_proposal_checks_then_approve(self):
        path = self.prepare()
        self.describe(path, read_tsv(path))
        self.run_cmd("check", "5")
        rows = read_tsv(path)
        self.group(path, rows)                       # proposta scritta nel file, nessun set
        rows = read_tsv(path)
        rows[3]["note"] = "incerto: anteprima scura"
        rows[4]["off_topic"] = "1"
        rows[6]["note"] = "tema dubbio: scenetta di coppia"
        rows[5]["formato"] = "Testo, infografiche e animazioni"     # nome con virgola
        write_tsv(path, list(rows[0].keys()), rows)
        out = self.run_cmd("check", "5")
        for part in ("PROPOSTA DI GRUPPI, non ancora approvata", "VERIFICHE DA MOSTRARE ALL'UTENTE",
                     "fuori dal consigliato 8-15", "troppo largo, dividerlo?", "unirlo a un altro",
                     "fuori tema: 1 video (n 5)", "incerti: 1 video (n 4)", "tema dubbio: 1 video (n 7)"):
            self.assertIn(part, out)
        self.assertIn("file da compilare", self.run_cmd("status"))   # la proposta non chiude il passo
        cmd = next(line for line in out.splitlines() if line.strip().startswith("run.py set 5"))
        self.run_cmd(*shlex.split(cmd.strip())[1:])                   # il comando stampato funziona cosi com'e
        out = self.run_cmd("check", "5")
        self.assertIn("RANKING PER GRUPPO", out)
        self.assertIn("Testo, infografiche e animazioni", out)

    def test_ranking_and_report(self):
        _, out = self.classified()
        first = out.split("CAMPIONE")[1]
        verdict = {line.strip().split("  ")[0]: line for line in first.splitlines() if "RICORRE" in line}
        for name, v in (("Errore", "MIGLIORI"), ("Storia", "MIGLIORI"), ("Spiegazione / lezione", "PEGGIORI"),
                        ("Domanda", "PEGGIORI"), ("Colazione", "MIGLIORI"), ("Glicemia", "PEGGIORI"),
                        ("Parlato in camera", "MIGLIORI"), ("Testo a schermo", "PEGGIORI")):
            self.assertIn(f"RICORRE NEI {v}", verdict[name], name)
        self.assertIn("Colazione + Parlato in camera", first)
        self.assertIn("Errore + Colazione", first)
        self.assertTrue(any("emoji nel titolo" in line and "100%" in line for line in first.splitlines()), first)
        agg = first[first.index("RANKING AGGREGATO"):].splitlines()[1]
        self.assertIn("+ Colazione + Parlato in camera", agg)            # la combinazione migliore e in cima
        self.assertTrue(agg.split("+")[0].strip().split("  ")[-1] in ("Errore", "Storia"), agg)
        with open(os.path.join(self.data(), "06-report.md"), encoding="utf-8") as fh:
            report = fh.read()
        for part in ("# Rapporto test 2026-12-01", "## Con quale gancio", "## Di cosa parlano", "## Come sono fatti",
                     "## Combinazioni tema + formato", "## Combinazioni formula + tema", "## Ranking aggregato", "multiplo tipico", "## Limiti",
                     "vid00"):
            self.assertIn(part, report)
        with open(os.path.join(self.data(), "06-swipe.md"), encoding="utf-8") as fh:
            self.assertIn("formula: Errore  |  tema: Colazione  |  formato: Parlato in camera", fh.read())

    def test_off_topic_is_dropped(self):
        _, out = self.classified(off_first=5)
        first = out.split("CAMPIONE")[1]
        self.assertIn("tutti 25, terzo migliore 5 vs terzo peggiore 10, fuori tema esclusi", first)
        gancio = first[first.index("GANCI"):first.index("TEMI")]
        self.assertNotIn("Errore", gancio)          # i 5 Errore erano fuori tema
        second = out.split("CAMPIONE")[2]
        self.assertIn("Errore", second)              # la seconda esecuzione li include

    def test_previous_groups_are_proposed(self):
        self.init(date="2026-11-01")
        self.run_cmd("set", "5", *self.GROUPS, "--data", self.data(date="2026-11-01"))
        self.init(date="2026-12-01")
        out = self.run_cmd("ask", "5", "--data", self.data())
        self.assertIn("giro precedente: Colazione, Ricette, Glicemia", out)


class TestIdeas(Base):
    def test_ideas_file_required(self):
        self.init()
        self.force({k: "done" for k in range(7)})
        self.assertIn("Come farlo", self.run_cmd("ask", "7"))
        self.assertIn("Mancano risposte obbligatorie", self.run_cmd("done", "7", ok=False))
        self.run_cmd("set", "7", "profile=nutrizionista", "camera=solo voce", "per_week=3")
        self.assertIn("Manca 07-ideas.md", self.run_cmd("done", "7", ok=False))
        with open(os.path.join(self.data(), "07-ideas.md"), "w", encoding="utf-8") as fh:
            fh.write("# Idee\n| 1 | Pizza | [9x](https://www.youtube.com/shorts/abc) |\n")
        self.assertIn("Manca 07-ideas-whatsapp.txt", self.run_cmd("done", "7", ok=False))
        wa = os.path.join(self.data(), "07-ideas-whatsapp.txt")
        with open(wa, "w", encoding="utf-8") as fh:
            fh.write("## Idee\n| a | b |\n**forte**\n")
        out = self.run_cmd("done", "7", ok=False)
        for part in ("titolo con #", "tabella", "doppio * o _", "nessuna idea trovata"):
            self.assertIn(part, out)
        with open(wa, "w", encoding="utf-8") as fh:
            fh.write("*IDEE*\n1. *Pizza di ceci*\n\"La pizza che...\"\n_mostrata e assaggiata_\nEsempio: https://www.youtube.com/shorts/abc\n\n"
                     "2. *Spuntini*\n\"I tre spuntini...\"\n")
        self.assertIn("idea 2 senza link di esempio", self.run_cmd("done", "7", ok=False))
        with open(wa, "a", encoding="utf-8") as fh:
            fh.write("Nessun esempio nel campione\n")
        self.assertIn("Passo 7 chiuso", self.run_cmd("done", "7", "--note", "10 idee"))
        self.assertIn("giro completo", self.run_cmd("status"))


if __name__ == "__main__":
    unittest.main()
