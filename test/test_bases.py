"""Basi con dj-claude: tempo, tonalita, forme, codice incollato, gabbia, salvataggio. Uso: test_bases.py <cartella di lavoro>"""
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "app"))
import analysis
import bases
import planner
import server
import lang

lang.system = lambda: "it"      # i testi attesi sono italiani, qualunque lingua abbia Windows

bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, info, flush=True)
    if not ok:
        bad.append(name)


work = os.path.abspath(sys.argv[1])
if os.path.isdir(work):
    shutil.rmtree(work)
os.makedirs(work)
kept = os.path.join(BASE, "strumenti", "cache", "campioni")       # i suoni si scaricano una volta sola
os.makedirs(kept, exist_ok=True)
data = os.path.join(BASE, "strumenti", "cache")
styles = bases.styles(BASE, data)
check("stili di casa e di dj-claude", len(styles) == 39 and len({s["id"] for s in styles}) == 39, len(styles))


def make(name, **body):
    path = os.path.join(work, name + ".mp3")
    try:
        return bases.make(BASE, data, {"bpm": 150, "camelot": "9A", "bars": 16, **body}, path), path
    except ValueError as e:
        return str(e), None


def loud(path, a, b):
    x = analysis.decode(path)
    x = x[0] if isinstance(x, tuple) else x
    n = len(x)
    return float(np.sqrt((x[int(a * n):int(b * n)] ** 2).mean()))


# Tutti gli stili producono suono, al BPM chiesto.
def one(s):
    res, path = make(s["id"].replace(":", "_").replace(" ", "_"), style=s["id"], bpm=s["bpm"], bars=8)
    if not path:
        return s["name"], res
    a = analysis.analyze(path, "", 320)[0]
    ratio = a["bpm"] / s["bpm"]
    return s["name"], None if any(abs(ratio / k - 1) < 0.01 for k in (0.5, 0.75, 1, 1.25, 1.5, 2)) else f"{a['bpm']} invece di {s['bpm']}"


with ThreadPoolExecutor(4) as ex:
    wrong = [r for r in ex.map(one, styles) if r[1]]
check("ogni stile suona e tiene il tempo", len(wrong) <= 2 and not any("vuota" in w[1] or "errore" in w[1] for w in wrong), wrong)

intro, path = make("intro", style="style:House", shape="intro", parts=["bass", "melody"])
levels = [loud(path, 0, 0.44), loud(path, 0.5, 0.65), loud(path, 0.76, 0.9)]
check("intro: silenzio, poi basso, poi anche melodia", levels[0] < 1e-3 < levels[1] < levels[2], [round(v, 3) for v in levels])
outro, path = make("outro", style="style:House", shape="outro", parts=["melody"])
check("outro: la melodia esce per prima", loud(path, 0, 0.2) > 1e-3 > loud(path, 0.5, 0.9), outro["title"])
drums, path = make("drums", style="style:House", parts=["drums"], bpm=125.5, camelot="")
check("solo batteria, BPM con la virgola", drums["title"] == "House 125.5 batteria" and abs(analysis.analyze(path, "House", 320)[0]["bpm"] - 125.5) < 0.1)
code = '''// DJ Claude Export
// Status: playing

stack(
  s("bd*2").gain(0.5), s("[~ hh]*2").gain(0.18).lpf(6000), s("~ cp").gain(0.25).room(0.2),
  note("<f2 f2 db2 eb2>(3,8)").s("sawtooth").lpf(600).decay(0.15).sustain(0).gain(0.3),
  note("<[f3,ab3,c4] [f3,ab3,c4] [db3,f3,ab3] [eb3,g3,bb3]>(3,8,1)").s("square").decay(0.12).sustain(0).room(0.4).gain(0.16)
).cpm(75)'''
res, path = make("codice", code=code, bpm=174, camelot="1A")
a = analysis.analyze(path, "Drum & Bass", 320)[0] if path else {}
check("codice esportato da dj-claude, a un altro BPM e in un'altra tonalita", path and abs(a["bpm"] - 174) < 0.5 and planner.key_step(a["camelot"], "1A")[0] <= 0.2, (a.get("bpm"), a.get("camelot")))
raw = os.path.join(work, "x.f32")
exact = bases.ask(BASE, data, {"code": code, "bpm": 174, "key": 1, "bars": 4, "tail": 1, "out": raw}, raw)
check("note lette come Fa minore (4A) e alzate di 3 semitoni (1A)", (exact["from"], exact["shift"]) == (4, 3))
for name, body, word in (("BPM zero", {"bpm": 0, "style": "style:House"}, "BPM"), ("tonalita sbagliata", {"camelot": "13C", "style": "style:House"}, "Tonalità"),
                         ("stile inventato", {"style": "style:Boh"}, "stile"), ("codice rotto", {"code": "stack(note("}, "errore"),
                         ("troppo lunga", {"bpm": 5, "bars": 128, "style": "style:House"}, "15 minuti"),
                         ("il codice non legge i file del PC", {"code": 'process.getBuiltinModule("fs").readdirSync("C:/Users")'}, "restricted"),
                         ("il codice non avvia programmi", {"code": 'process.getBuiltinModule("child_process").execSync("echo ciao")'}, "restricted")):
    res, path = make("errore", **body)
    check("rifiutato: " + name, path is None and word in res, res[:90])

# Dentro l'app: prova, salvataggio, e niente basi nelle scalette automatiche.
bases.engine = lambda home, real=bases.engine: real(BASE)
app = server.App(os.path.join(work, "App", "dati"), os.path.join(work, "App"))
app.set_up({})
b = app.base_make({"style": "style:Techno", "bpm": 138, "camelot": "4A", "bars": 16})
check("ascolto prima di salvare", app.audio_file("base-" + b["key"])[1] == "audio/mpeg" and not app.tracks())
saved = app.base_save({"key": b["key"]})["id"]
t = next(x for x in app.tracks() if x["id"] == saved)
check("salvata con dati esatti", (t["bpm"], t["camelot"], t["bar"], t["is_base"], t["is_new"]) == (138, "4A", 0.0, True, False), t["title"])
full = app.tracks(full=True)
pick = lambda genres: planner.Planner(full, planner.public({"mode": "manual", "minutes": 5, "genres": genres, "bpm_min": 100, "bpm_max": 200}), app.taste(app.tracks()))
check("fuori dalle scalette automatiche, dentro se le scegli", t["id"] not in pick([])._pool() and t["id"] in pick([bases.GENRE])._pool())
app.lib.db.close()
print("FALLITI:", bad or "nessuno")
sys.exit(bool(bad))
