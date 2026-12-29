"""Soulseek e libreria spostata. Uso: test_soulseek.py <dati> <cartella di lavoro>

Usa un finto SoulseekQt.exe (una finestra vuota): quello vero entrerebbe in rete con l'account dell'utente.
"""
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import analysis
import discover
import lang
import library
import server

lang.system = lambda: "it"      # i testi attesi sono italiani, qualunque lingua abbia Windows

bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, info, flush=True)
    if not ok:
        bad.append(name)


data, work = sys.argv[1], os.path.abspath(sys.argv[2])
if os.path.isdir(work):
    shutil.rmtree(work)
songs = [t for t in library.Library(data).tracks() if t["ext"] == "mp3" and not t["is_fx"] and t["quality"] in ("alta", "buona", "media") and t["duration"] < 330]
songs = sorted(songs, key=lambda t: t["quality"] != "alta")[:5]
old, new, root = (os.path.join(work, d) for d in ("vecchia", "nuova", "DJ"))
home, slsk = os.path.join(root, "Progetto", "Lorpbox"), os.path.join(root, "Soulseek download")
for d in (os.path.join(old, "House"), os.path.join(old, "Techno"), os.path.join(home, "dati"), os.path.join(work, "scaricati"),
          os.path.join(slsk, "downloading", "utente"), os.path.join(slsk, "complete", "utente", "Album")):
    os.makedirs(d)
for n, t in enumerate(songs[:3]):
    shutil.copy2(t["path"], os.path.join(old, ("House", "Techno", "Techno")[n], f"Artista {n} - Pezzo {n}.mp3"))
shutil.copy2(songs[0]["path"], os.path.join(old, "Techno", "Artista 0 - Pezzo 0.mp3"))           # doppione in un altro genere

# -- la libreria cambia disco, quella vecchia esiste ancora ---------------------
discover.downloads_folder = lambda: os.path.join(work, "scaricati")
app = server.App(os.path.join(home, "dati"), home)
app.set_up({})


def read(roots):
    app.set_settings({"roots": roots})
    app.lib.scan(app.settings["roots"] + [app.settings["better_root"]], app.settings["new_root"])
    return {t["id"]: t for t in app.tracks(full=True)}


a = read([old])
one = next(i for i, t in a.items() if t["title"] == "Pezzo 1")
app.edit({"id": one, "changes": {"vote": 1, "bpm": 171.5, "genre": "Mio genere"}, "genre_ok": True})
a = {t["id"]: t for t in app.tracks(full=True)}
shutil.copytree(old, new)
analyzed, real = [], analysis.analyze
analysis.analyze = lambda p, *x: (analyzed.append(p), real(p, *x))[1]
b = read([new])
bare = lambda d: {i: {k: v for k, v in t.items() if k != "path"} for i, t in d.items()}
check("copia su un altro disco: stessi brani, stessi dati", len(b) == 3 and bare(a) == bare(b), len(b))
check("i percorsi sono quelli nuovi, senza rianalisi", all(library.within(t["path"], new) for t in b.values()) and not analyzed, len(analyzed))
os.rename(os.path.join(new, "House"), os.path.join(new, "Tech House"))
c = read([new])
check("sottocartella rinominata: il brano resta", len(c) == 3 and all(os.path.isfile(t["path"]) for t in c.values()) and c[one]["bpm"] == 171.5 and not analyzed)
third = os.path.join(work, "terza")
shutil.copytree(os.path.join(new, "Techno"), os.path.join(third, "Altro"))
d = read([third])
check("copia con sottocartelle diverse: si usa quella scelta", len(d) == 3 and all(library.within(t["path"], third) for t in d.values()) and not analyzed, len(d))
analysis.analyze = real

# -- cartella di Soulseek ---------------------------------------------------------
app.set_settings({"watch": [slsk]})
done = os.path.join(slsk, "complete", "utente", "Album", "Artista Finito - Brano Finito.mp3")
shutil.copy2(songs[3]["path"], done)
whole = open(songs[4]["path"], "rb").read()
with open(os.path.join(slsk, "downloading", "utente", "Artista Meta - Brano a Meta.mp3"), "wb") as f:
    f.write(whole[:len(whole) // 2])
# Con l'opzione che toglie le due sottocartelle il file a meta sta insieme agli altri, con il nome vero.
flac = os.path.join(work, "intero.flac")
subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-i", songs[4]["path"], "-t", "60", flac], check=True)
cbr = os.path.join(work, "intero.mp3")
subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-i", songs[4]["path"], "-t", "60", "-b:a", "192k", cbr], check=True)
half = []
for src, name in ((flac, "Artista Mezzo - Uno.flac"), (cbr, "Artista Mezzo - Due.mp3")):
    raw = open(src, "rb").read()
    half.append(os.path.join(slsk, name))
    with open(half[-1], "wb") as f:
        f.write(raw[:len(raw) // 2])
fresh = os.path.join(slsk, "complete", "Appena arrivato.mp3")
shutil.copy2(songs[4]["path"], fresh)
for base, _, names in os.walk(slsk):
    for n in names:
        os.utime(os.path.join(base, n), (1_700_000_000, 1_700_000_000))
os.utime(fresh)
seen = {f["name"]: f for f in app.downloads({})["files"]}
check("il file finito compare", os.path.basename(done) in seen, sorted(seen))
check("quello in downloading no", "Artista Meta - Brano a Meta.mp3" not in seen)
check("quello che sta ancora crescendo no", "Appena arrivato.mp3" not in seen)
m = app.measure({"path": done})
check("qualita misurata", m["quality"] == "alta" and not m["short"], m)
cut = [app.measure({"path": p}) for p in half]
check("file a meta senza sottocartelle: riconosciuti", all(x.get("short") or x.get("error") for x in cut), cut)
try:
    app.measure({"path": songs[0]["path"]})
    check("rifiuta di misurare altri file", False)
except ValueError:
    check("rifiuta di misurare altri file", True)
r = app.import_files({"items": [{"path": done, "genre": "Prova Genere"}], "genre_ok": True})
for _ in range(100):
    if not app.lib.status["running"] and any(t["title"] == "Brano Finito" for t in app.tracks()):
        break
    time.sleep(0.2)
t = next((t for t in app.tracks() if t["title"] == "Brano Finito"), {})
check("copiato tra i nuovi con un clic, l'originale resta", r["count"] == 1 and t.get("is_new") and t["genre"] == "Prova Genere" and os.path.isfile(done), t.get("path", "")[len(work):])

# -- bottone "Apri Soulseek" ------------------------------------------------------
check("programma assente: nessun percorso inventato", discover.soulseek_exe(home) is None or not discover.soulseek_exe(home).startswith(work))
real_exe = discover.soulseek_exe
discover.soulseek_exe = lambda *x: None
try:
    app.soulseek({})
    check("programma assente: lo dice", False)
except ValueError as e:
    check("programma assente: lo dice", "SoulseekQt.exe non trovato" in str(e), e)
discover.soulseek_exe = real_exe
for wrong in (r"C:\Windows\System32\cmd.exe", "SoulseekQt.exe", os.path.join(work, "SoulseekQt.exe")):
    try:
        app.set_settings({"soulseek": wrong})
        check("percorso sbagliato rifiutato", False, wrong)
    except ValueError:
        check("percorso sbagliato rifiutato", True, os.path.basename(wrong))
csc = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if discover.bring_front("SoulseekQt.exe"):
    print("     SoulseekQt vero e aperto: salto la prova del bottone")
elif os.path.isfile(csc):
    exe = os.path.join(root, "SoulseekQt", "SoulseekQt.exe")
    os.makedirs(os.path.dirname(exe))
    code = os.path.join(work, "finto.cs")
    with open(code, "w") as f:
        f.write('using System;using System.Windows.Forms;class P{[STAThread]static void Main(string[] a){var f=new Form{Text="SoulseekQt finto",Width=300,Height=120};'
                'System.IO.File.WriteAllText("avvio.txt",a.Length+"|"+Environment.CurrentDirectory);'
                'var t=new Timer{Interval=15000};t.Tick+=(s,e)=>f.Close();t.Start();Application.Run(f);}}')
    subprocess.run([csc, "/nologo", "/target:winexe", "/out:" + exe, code], check=True, stdout=subprocess.DEVNULL, creationflags=analysis.NO_WINDOW)
    check("trovato da solo accanto all'app", discover.soulseek_exe(home) == exe)
    first = app.soulseek({})["state"]
    note = os.path.join(os.path.dirname(exe), "avvio.txt")
    for _ in range(50):
        if discover.bring_front("SoulseekQt.exe") == "davanti":
            break
        time.sleep(0.1)
    check("si apre, senza ricevere nessun dato", first == "avviato" and open(note).read() == "0|" + os.path.dirname(exe), open(note).read()[:2])
    check("secondo clic: torna davanti, non ne apre un altro", app.soulseek({})["state"] == "davanti")
    app.set_settings({"soulseek": exe})
    check("percorso scelto a mano accettato", app.settings["soulseek"] == exe)
app.lib.db.close()
print("FALLITI:", bad or "nessuno")
sys.exit(bool(bad))
