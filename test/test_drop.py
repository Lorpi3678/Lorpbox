"""Cartelle trascinate nella finestra: si leggono, si usano e alla chiusura non ne resta niente. Uso: python test/test_drop.py <cartella di lavoro>

Lavora solo su file finti dentro la cartella di lavoro. I percorsi che darebbe Windows li mette la prova.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
work = os.path.abspath(sys.argv[1])
shutil.rmtree(work, ignore_errors=True)
os.makedirs(work)
os.environ["APPDATA"] = os.path.join(work, "appdata")
os.environ.pop("LORPBOX_DATA", None)
import analysis
import lang
from server import App

lang.system = lambda: "it"
bad, count = [], 0


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, "" if ok else info)
    if not ok:
        bad.append(name)


def song(*path, genre=""):
    global count
    count += 1
    path = os.path.join(*path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='0.4*sin(2*PI*{200 + count * 7}*t)*exp(-4*mod(t,0.5))':d=50:s=22050",
                    "-metadata", f"genre={genre}", "-b:a", "48k", path], check=True)
    return path


def rest(app):
    end = time.time() + 60
    while time.time() < end:
        if not app.lib.status["running"] and not app.rescan and all(g in app.lib.read for g in app.lib.guests):
            return
        time.sleep(0.05)
    raise SystemExit("non finisce")


def drop(app, *paths):
    app.dropped = lambda n: list(paths)
    r = app.drop({"count": len(paths)})
    rest(app)
    return r


def refused(app, *paths):
    try:
        drop(app, *paths)
    except ValueError as e:
        return str(e)
    return ""


def titles(app):
    return sorted(t["title"] for t in app.state(None)["tracks"])


def files(root):
    return {os.path.join(b, f): (hashlib.sha1(open(os.path.join(b, f), "rb").read()).hexdigest(), os.stat(os.path.join(b, f)).st_mtime) for b, _, fs in os.walk(root) for f in fs}


def rows(app, *tables):
    """Tutto quello che c'e nel database, tranne quello che cambia da solo."""
    return {t: sorted(map(str, app.lib.db.execute(f"SELECT * FROM {t}").fetchall())) for t in tables or ("tracks", "events", "track_genres", "sets", "settings")}


home, out = os.path.join(work, "app"), os.path.join(work, "chiavetta")
data = os.path.join(home, "dati")
os.makedirs(home)
app = App(data, home, True, home)
app.set_up({})
new = app.settings["new_root"]
mine = song(new, "House", "Uno", "Uno - Mia.mp3")
app.scan(None)
rest(app)

# -- la cartella trascinata: una copia di un brano che c'e gia, un genere come cartella, uno come etichetta, un file rotto
os.makedirs(os.path.join(out, "Techno", "Due"))
shutil.copy(mine, os.path.join(out, "Copia.mp3"))
song(out, "Techno", "Due", "Due - Ospite.mp3")
song(out, "Disco 1", "Tre - Con etichetta.mp3", genre="DnB")
song(out, "Quattro - Senza genere.mp3")
with open(os.path.join(out, "rotto.mp3"), "wb") as f:
    f.write(b"non sono musica" * 99)
before, was = files(work + "/chiavetta"), rows(app)
r = drop(app, out)
s = app.state(None)
by = {t["title"]: t for t in s["tracks"]}
check("si apre e si legge", r == {"opened": ["chiavetta"], "known": []} and s["guests"] == [{"path": out, "name": "chiavetta", "count": 4, "read": True}], (r, s["guests"]))
check("i brani ci sono, quello che c'era gia una volta sola", titles(app) == ["Con etichetta", "Mia", "Ospite", "Senza genere", "rotto"], titles(app))
check("genere da cartella, etichetta o niente", [by[k]["genre"] for k in ("Ospite", "Con etichetta", "Senza genere")] == ["Techno", "Drum & Bass", "No Genre"], [t["genre"] for t in s["tracks"]])
check("si riconoscono", by["Ospite"]["guest"] and not by["Mia"]["guest"])
check("chi archivia e scarica non li conta", [t["title"] for t in app.tracks()] == ["Mia"])
tid = by["Ospite"]["id"]
check("si ascoltano", app.audio_file(tid)[0].endswith("Ospite.mp3") and bool(app.lib.wave(tid)) and bool(app.exact(tid)[0]))
near = {r["id"] for r in app.match({"id": tid})["rows"]}
check("compatibili e passaggio", {by["Mia"]["id"], by["Senza genere"]["id"]} <= near and len(app.pair({"a": tid, "b": by["Mia"]["id"]})["rows"]) == 2, (near, {k: t.get("bpm") for k, t in by.items()}))
check("spazio per l'esportazione", app.estimate({"rows": [{"id": tid, "at": 0, "play": 9}]})["size"] > 0)

# -- si usano, poi si chiude: deve restare tutto come prima, tranne la scaletta salvata a mano
check("si corregge il BPM", app.edit({"id": tid, "changes": {"bpm": 131}})["track"]["bpm"] == 131)
check("un genere nuovo non crea cartelle", app.edit({"id": tid, "changes": {"genre": "Genere Inventato"}})["track"]["genre"] == "Genere Inventato" and not app.lib.get("genres_ok"))
app.edit({"id": tid, "changes": {"vote": 1}})
app.event({"id": tid, "kind": "played"})
app.set_nofree(tid, True)
app.draft({"rows": [{"id": tid}, {"id": by["Mia"]["id"]}], "name": "x", "params": {"excluded": [tid]}})
try:
    app.trash_put({"id": tid})
    check("niente cestino per i file trascinati", False)
except ValueError:
    check("niente cestino per i file trascinati", True)
app.lib.forget()
now = rows(app)
settings = {k: json.loads(v) for k, v in app.lib.db.execute("SELECT k,v FROM settings")}
check("chiusa: brani, voti, generi e ascolti come prima", all(now[t] == was[t] for t in ("tracks", "events", "track_genres", "sets")), {t: (len(now[t]), len(was[t])) for t in now})
check("chiusa: nessun codice nelle impostazioni", not any(tid in json.dumps(v) or "chiavetta" in json.dumps(v) for v in settings.values()), settings)
check("la bozza tiene i brani di casa", settings["draft"]["rows"] == [{"id": by["Mia"]["id"]}] and settings["draft"]["params"]["excluded"] == [])
check("i file non sono stati toccati", files(work + "/chiavetta") == before)
app.scan(None)
rest(app)
check("nemmeno rileggendo le cartelle tornano", titles(app) == ["Mia"], titles(app))

# -- programma chiuso male con la cartella aperta: la pulizia la fa l'apertura
drop(app, out)
check("si riapre", len(titles(app)) == 5)
again = App(data, home, True, home)
check("dopo una chiusura improvvisa non c'e piu", titles(again) == ["Mia"] and rows(again, "tracks") == {"tracks": was["tracks"]} and not again.state(None)["guests"], titles(again))
app.lib.db.close()
app = again

# -- la X mentre legge
app.dropped = lambda n: [out]
app.drop({"count": 1})
app.drop_close({"path": out})
rest(app)
check("chiusa mentre leggeva: niente resti", titles(app) == ["Mia"] and rows(app, "tracks") == {"tracks": was["tracks"]}, titles(app))

# -- casi da rifiutare o gia in libreria
empty = os.path.join(work, "vuota")
os.makedirs(empty)
check("un file solo", refused(app, mine).startswith("Trascina una cartella"))
check("senza canzoni", refused(app, empty) == "Nessuna canzone in “vuota”.", refused(app, empty))
check("una vuota ferma anche l'altra, senza aprirla a meta", refused(app, out, empty) and not app.lib.guests)
check("il cestino e i dati", all(refused(app, p).startswith("Questa cartella serve") for p in (app.settings["trash_root"], data)))
check("la cartella principale e le sue sottocartelle", all(drop(app, p) == {"opened": [], "known": [os.path.basename(p)]} for p in (new, os.path.join(new, "House"))) and titles(app) == ["Mia"])
inside = os.path.join(out, "Techno")
drop(app, inside)
r = drop(app, out)
check("quella grande prende il posto di quella dentro", [g["path"] for g in app.state(None)["guests"]] == [out] and len(titles(app)) == 5, titles(app))
check("aperta due volte non si raddoppia", drop(app, out)["opened"] == [] and len(titles(app)) == 5)
all_ = drop(app, work)
check("una cartella che contiene la libreria non ne raddoppia i brani", titles(app).count("Mia") == 1, titles(app))
app.drop_close({"path": work})

# -- una cartella che era in libreria, con le sue correzioni, poi tolta e trascinata
app.set_settings({"roots": [out]})
app.scan(None)
rest(app)
real = next(t["id"] for t in app.state(None)["tracks"] if t["title"] == "Ospite")
app.edit({"id": real, "changes": {"bpm": 99}})
app.set_settings({"roots": []})
app.scan(None)
rest(app)
drop(app, out)
t = next(t for t in app.state(None)["tracks"] if t["title"] == "Ospite")
app.lib.forget()
row = app.lib.db.execute("SELECT present,path,user FROM tracks WHERE id=?", (real,)).fetchone()
check("le correzioni di una volta restano al loro posto", t["guest"] and row[0] == 0 and row[1].endswith("Ospite.mp3") and json.loads(row[2])["bpm"] == 99, (t["guest"], row))

# -- aggiunta alle Impostazioni mentre e aperta: diventa libreria vera
drop(app, out)
app.set_settings({"roots": [out]})
app.scan(None)
rest(app)
s = app.state(None)
check("scelta nelle Impostazioni, resta", not s["guests"] and not any(t["guest"] for t in s["tracks"]) and "Ospite" in titles(app), titles(app))

print("\nTutto bene." if not bad else f"\nDa sistemare: {len(bad)}")
sys.stdout.flush()
os._exit(bool(bad))
