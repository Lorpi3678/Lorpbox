"""Versioni migliori: riconoscimento, confronto, sostituzione e ritorno. Uso: test_upgrade.py <dati> <cartella di lavoro>

Parte da brani di qualita alta della libreria: ne crea copie rovinate (la "tua" libreria finta) e usa le copie buone come download.
"""
import os
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import analysis
import discover
import lang
import library
import server
import upgrade

lang.system = lambda: "it"      # i testi attesi sono italiani, qualunque lingua abbia Windows

bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, info)
    if not ok:
        bad.append(name)


def ff(*args):
    subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", *map(str, args)], check=True)


data, work = sys.argv[1], os.path.abspath(sys.argv[2])
if os.path.isdir(work):
    shutil.rmtree(work)
root, home, down = (os.path.join(work, d) for d in ("libreria", "App", "scaricati"))
for d in (root, down, os.path.join(root, "House"), home):
    os.makedirs(d)
good = [t for t in library.Library(data).tracks() if not t["is_fx"] and t["quality"] == "alta" and 100 < t["duration"] < 330]
one, two, three, four = good[:4]


def make(job):
    kind, t, dst = job
    if kind == "rovinato":            # come un 128 kbps scaricato male, con 1,3 s in meno all'inizio
        ff("-ss", 1.3, "-i", t["path"], "-map", "0:a", "-map_metadata", -1, "-af", "lowpass=f=15800:p=2,lowpass=f=16000:p=2", "-b:a", "128k", dst)
    elif kind == "gonfiato":
        ff("-i", t["path"], "-map", "0:a", "-map_metadata", -1, "-b:a", "128k", dst + ".128.mp3")
        ff("-i", dst + ".128.mp3", "-map_metadata", -1, "-b:a", "320k", dst)
        os.remove(dst + ".128.mp3")
    else:
        ff("-i", t["path"], "-map", "0:a", "-map_metadata", -1, "-b:a", "320k", dst)


mine = lambda n: os.path.join(root, "House", f"Artista {n} - Canzone {n}.mp3")
jobs = [("rovinato", one, mine("Uno")), ("rovinato", two, mine("Due")), ("rovinato", three, mine("Tre")), ("rovinato", four, mine("Quattro")),
        ("buono", one, os.path.join(down, "Artista_Uno_-_Canzone_Uno_(Original_Mix).mp3")),
        ("gonfiato", two, os.path.join(down, "Artista Due - Canzone Due.mp3")),
        ("buono", four, os.path.join(down, "Artista Tre - Canzone Tre.mp3")),
        ("buono", four, os.path.join(work, "Artista Quattro - Canzone Quattro.mp3"))]
with ThreadPoolExecutor(4) as ex:
    list(ex.map(make, jobs))
before = {p: (os.stat(p).st_mtime, os.stat(p).st_size) for p in map(mine, ("Uno", "Due", "Tre", "Quattro"))}

discover.downloads_folder = lambda: down
app = server.App(os.path.join(home, "dati"), home)
app.set_up({"roots": [root]})
app.lib.scan([root], app.settings["new_root"])
find = lambda n: next(t for t in app.tracks() if t["title"] == f"Canzone {n}")
ids = {n: find(n)["id"] for n in ("Uno", "Due", "Tre", "Quattro")}
check("le copie rovinate risultano da migliorare", all(upgrade.improvable(find(n)) for n in ids), [find(n)["quality"] for n in ids])

# Uno ZIP come quelli dei negozi, con dentro un file da ignorare e un percorso furbo.
before_dl = os.path.join(home, "Download")            # la cartella dei download delle versioni di prima
os.makedirs(before_dl)
app.lib.put("download_old", [before_dl])
with zipfile.ZipFile(os.path.join(before_dl, "ordine 123.zip"), "w") as z:
    z.write(os.path.join(work, "Artista Quattro - Canzone Quattro.mp3"), "../../fuori/Artista Quattro - Canzone Quattro.mp3")
    z.writestr("installa.exe", b"MZ")
for p in [os.path.join(down, f) for f in os.listdir(down)] + [os.path.join(before_dl, "ordine 123.zip")]:
    os.utime(p, (1_700_000_000, 1_700_000_000))


def look(n):
    for _ in range(9):
        r = app.upgrades({"id": ids[n]})
        if not r["left"]:
            break
    return r["rows"]


app._files()
for base, _, names in os.walk(before_dl):
    for f in names:
        os.utime(os.path.join(base, f), (1_700_000_000, 1_700_000_000))
files = [f["name"] for f in app.downloads({})["files"]]
check("dallo ZIP esce solo la musica, dentro la sua cartella", "Artista Quattro - Canzone Quattro.mp3" in files
      and not os.path.exists(os.path.join(work, "fuori")) and not any(f.endswith(".exe") for _, _, x in os.walk(home) for f in x), len(files))
r1, r2, r3 = look("Uno"), look("Due"), look("Tre")
check("versione migliore riconosciuta", len(r1) == 1 and r1[0]["better"] and r1[0]["version"] == "uguale", (r1[0]["like"], r1[0]["cutoff"]))
check("spostamento misurato", abs(r1[0]["offset"] - 1.3) < 0.06, r1[0]["offset"])
check("file gonfiato smascherato", len(r2) == 1 and not r2[0]["better"] and r2[0]["inflated"], r2[0]["cutoff"])
check("altra canzone con lo stesso nome", len(r3) == 1 and r3[0]["version"] == "diversa", r3[0]["like"])
rows, left = [], 1
while left:
    r = app.upgrades({})
    rows, left = r["rows"], r["left"]
check("elenco automatico: solo quelli sicuri", {r["id"] for r in rows} == {ids["Uno"], ids["Quattro"]}, len(rows))

app.edit({"id": ids["Uno"], "changes": {"vote": 1, "camelot": "7A"}})
app.event({"id": ids["Uno"], "kind": "added"})
row = {"id": ids["Uno"], "start": 20.0, "end": 60.0, "locked": False}
app.draft({"rows": [dict(row)], "name": "x"})
app.set_save({"name": "prova", "body": {"rows": [dict(row)], "params": {}}})
new = app.replace({"id": ids["Uno"], "path": r1[0]["path"]})["id"]
t = find("Uno")
check("il brano ora usa il file nuovo", t["id"] == new and t["quality"] == "alta" and t["genre"] == "House" and not t["is_new"], t["path"][len(work):])
check("voto e tonalita corretti a mano restano", t.get("vote") == 1 and t["camelot"] == "7A")
moved = [app.lib.get("draft")["rows"][0], app.lib.sets()[0]["body"]["rows"][0]]
check("bozza e scalette aggiornate e a tempo", all(m["id"] == new and abs(m["start"] - 21.3) < 0.06 and abs(m["end"] - 61.3) < 0.06 for m in moved), moved[0])
check("i gusti seguono il brano", app.lib.events()[0][1] == new)
check("un solo brano in elenco", sum(x["title"] == "Canzone Uno" for x in app.tracks()) == 1)
app.lib.scan([root, app.settings["better_root"]], app.settings["new_root"])
check("resta cosi dopo una nuova lettura", find("Uno")["id"] == new)

again = server.App(os.path.join(home, "dati"), home)
check("resta cosi riaprendo l'app", next(x for x in again.tracks() if x["title"] == "Canzone Uno")["id"] == new)
again.lib.db.close()
app.restore({"id": new})
check("si torna a prima", find("Uno")["id"] == ids["Uno"] and app.lib.get("draft")["rows"][0]["start"] == 20.0 and len(app.tracks()) == 4)
app.lib.scan([root, app.settings["better_root"]], app.settings["new_root"])
check("il file scartato non riappare", len(app.tracks()) == 4)
check("e si puo riprendere", app.replace({"id": ids["Uno"], "path": r1[0]["path"]})["id"] == new and find("Uno")["id"] == new)
copies = [f for _, _, x in os.walk(app.settings["better_root"]) for f in x]
check("senza copie doppie", len(copies) == 1, copies)
try:
    app.replace({"id": ids["Due"], "path": mine("Tre")})
    check("rifiuta file fuori dai download", False)
except ValueError:
    check("rifiuta file fuori dai download", True)
flag = lambda: next(t["nofree"] for t in app.state(None)["tracks"] if t["id"] == ids["Due"])
app.nofree({"id": ids["Due"], "on": True})
marked = flag()
app.nofree({"id": ids["Due"], "on": False})
check("il segno “non regalato” si mette e si toglie", marked and not flag())
app.lib.db.close()

# La cartella dell'app cambia nome: tutto deve seguirla.
renamed = os.path.join(work, "App nuova")
os.rename(home, renamed)
app = server.App(os.path.join(renamed, "dati"), renamed)
t = find("Uno")
check("cartella dell'app rinominata: percorsi aggiornati", os.path.isfile(t["path"]) and library.within(t["path"], renamed)
      and all(library.within(app.settings[k], renamed) for k in ("new_root", "out_root", "better_root")) and app.settings["roots"] == [root])
os.remove(t["path"])
app.lib.scan([root, app.settings["better_root"]], app.settings["new_root"])
check("se cancelli il file nuovo torna il tuo", find("Uno")["id"] == ids["Uno"])
app.lib.db.close()
check("originali mai toccati", before == {p: (os.stat(p).st_mtime, os.stat(p).st_size) for p in before})
print("FALLITI:", bad or "nessuno")
sys.exit(bool(bad))
