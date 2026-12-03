"""Test di shorts-viral senza rete: la procedura di run.py, i controlli dei file di
giudizio e i conteggi di rank.py su dati inventati.

    python -m unittest discover tests
"""
import csv
import json
import os
import re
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
            if s["kind"] == "auto":
                self.assertTrue(os.path.exists(os.path.join(SKILL, s["script"])), s["name"])
                keys = {q["key"] for q in s["questions"]} | {"data", "lang"}
                for spec in s["commands"]:
                    for _, tmpl in spec:
                        for name in re.findall(r"\{(\w+)\}", tmpl):
                            self.assertIn(name, keys, f"passo {s['id']}: {{{name}}} non e una domanda")
            if s["kind"] == "judgement":
                self.assertTrue(s.get("file") and s.get("fill"))
        names = [f["name"].lower() for f in runpy_mod.CATALOG]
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
        self.assertIn("## 6 Risultati", md)
        self.assertIn("risultato di prova", md)


class TestSelection(Base):
    def test_keep_candidates(self):
        self.init()
        self.force({0: "done", 1: "done"})
        chans = [{"channel_id": f"UC{i}", "handle": f"@c{i}", "channel": f"Canale {i}", "subs": 1000 * i,
                  "hits": 5 - i, "best_views": 100, "source": "hashtag+seed" if i == 0 else "hashtag",
                  "langs": {"it": 3}} for i in range(4)]
        with open(os.path.join(self.data(), "channels.json"), "w", encoding="utf-8") as fh:
            json.dump(chans, fh)
        self.assertIn("prima summary", self.run_cmd("check", "2", ok=False))
        self.run_cmd("confirm", "2")
        self.run_cmd("exec", "2")
        path = os.path.join(self.data(), "keep_candidates.tsv")
        rows = read_tsv(path)
        self.assertEqual(rows[0]["decision"], "keep")          # i semi partono tenuti
        self.assertEqual(rows[0]["lingua"], "it")
        out = self.run_cmd("check", "2", ok=False)
        self.assertIn("group deve essere", out)
        self.assertIn("decision deve essere", out)
        rows[0]["group"] = "direct"
        rows[1].update(decision="keep", group="adjacent")
        rows[2].update(decision="drop")
        rows[3].update(decision="drop", reason="altra lingua")
        write_tsv(path, list(rows[0].keys()), rows)
        self.assertIn("manca reason", self.run_cmd("check", "2", ok=False))
        rows[2]["reason"] = "TV"
        write_tsv(path, list(rows[0].keys()), rows)
        self.assertIn("tenuti 2", self.run_cmd("check", "2"))
        with open(os.path.join(self.data(), "keep.txt"), encoding="utf-8") as fh:
            ids = [line.strip() for line in fh if line.strip() and not line.startswith("#")]
        self.assertEqual(ids, ["UC0", "UC1"])
        # rigenerando il file le decisioni prese restano
        self.run_cmd("confirm", "2")
        self.assertIn("4 conservano", self.run_cmd("exec", "2"))
        self.assertEqual(read_tsv(path)[3]["reason"], "altra lingua")


class TestFormulasAndRank(Base):
    def prepare(self):
        self.init()
        self.force({k: "done" for k in range(5)})
        write_tsv(os.path.join(self.data(), "captured.tsv"), CAPTURED_COLS, fake_captured())
        self.run_cmd("confirm", "5")
        self.run_cmd("exec", "5")
        return os.path.join(self.data(), "formulas.tsv")

    def fill(self, path, rows):
        """Migliori: 5 Errore su 5 canali, poi Storia. Peggiori: 5 Spiegazione su 5 canali, poi Domanda."""
        for i, r in enumerate(rows):
            if r["group"] == "top":
                r["formula"] = "Errore" if i < 5 else "Storia"
            else:
                r["formula"] = "Spiegazione / lezione" if i < 15 else "domanda si/no"
            r["off_topic"] = "0"
        write_tsv(path, list(rows[0].keys()), rows)

    def test_formulas_check_and_verdicts(self):
        path = self.prepare()
        rows = read_tsv(path)
        self.assertEqual(len(rows), 20)
        self.assertEqual([r["group"] for r in rows].count("top"), 10)
        self.assertEqual(rows[0]["id"], "vid00")
        self.fill(path, rows)
        rows = read_tsv(path)
        rows[0]["formula"] = "Inventata"
        rows[1]["formula"] = "nuova: Prova"
        rows[2]["off_topic"] = "forse"
        write_tsv(path, list(rows[0].keys()), rows)
        out = self.run_cmd("check", "5", ok=False)
        self.assertIn("non e nel catalogo", out)
        self.assertIn("senza definizione", out)
        self.assertIn("off_topic deve essere 0 o 1", out)
        self.fill(path, rows)
        self.run_cmd("check", "5")
        self.assertEqual(read_tsv(path)[19]["formula"], "Domanda")   # alias normalizzato
        self.run_cmd("confirm", "6")
        out = self.run_cmd("exec", "6")
        verdict = {line.split()[0]: line for line in out.splitlines() if "RICORRE" in line or "distingue" in line}
        self.assertIn("RICORRE NEI MIGLIORI", verdict["Errore"])
        self.assertIn("RICORRE NEI PEGGIORI", verdict["Spiegazione"])
        self.assertIn("RICORRE NEI PEGGIORI", verdict["Domanda"])
        self.assertTrue(any("emoji nel titolo" in line and "100%" in line for line in out.splitlines()), out)
        self.assertTrue(os.path.exists(os.path.join(self.data(), "swipe.md")))
        # rigenerando formulas.tsv la classificazione resta
        self.run_cmd("confirm", "5")
        self.assertIn("20 conservano", self.run_cmd("exec", "5"))
        self.run_cmd("confirm", "5")
        self.assertNotIn("conservano", self.run_cmd("exec", "5", "--force"))

    def test_off_topic_is_dropped(self):
        path = self.prepare()
        rows = read_tsv(path)
        self.fill(path, rows)
        rows = read_tsv(path)
        for r in rows[:5]:
            r["off_topic"] = "1"
        write_tsv(path, list(rows[0].keys()), rows)
        self.run_cmd("check", "5")
        self.run_cmd("confirm", "6")
        out = self.run_cmd("exec", "6")
        first = out[out.index("FORMULE"):]
        first = first[:first.index("Le formule sono")]
        self.assertNotIn("Errore", first)        # i 5 Errore erano fuori tema
        self.assertIn("migliori 5 vs peggiori 10", first)


if __name__ == "__main__":
    unittest.main()
