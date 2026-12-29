"""Cestino, convertitore e link di YouTube. Uso: test_trash.py <dati> <cartella di lavoro> (lavora solo su copie)"""
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import analysis
import convert
import discover
import lang
import library
import mutagen
import server
import trash

lang.system = lambda: "it"      # i testi attesi sono italiani, qualunque lingua abbia Windows

bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, info, flush=True)
    if not ok:
        bad.append(name)


def fails(name, fn, word=""):
    try:
        fn()
        check(name, False, "nessun errore")
    except ValueError as e:
        check(name, word in str(e), e)


def ff(*args):
    subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", *map(str, args)], check=True)


data, work = sys.argv[1], os.path.abspath(sys.argv[2])
if os.path.isdir(work):
    shutil.rmtree(work)
root, home = os.path.join(work, "Musica"), os.path.join(work, "App")
for d in (os.path.join(root, "House"), os.path.join(root, "Techno"), os.path.join(home, "dati")):
    os.makedirs(d)
songs = [t for t in library.Library(data).tracks() if t["ext"] == "mp3" and not t["is_fx"] and 100 < t["duration"] < 330][:5]
for n, t in enumerate(songs):
    shutil.copy2(t["path"], os.path.join(root, "House" if n < 2 else "Techno", f"Artista {n} - Pezzo {n}.mp3"))
shutil.copy2(songs[0]["path"], os.path.join(root, "Techno", "Copia uguale.mp3"))
listing = lambda: sorted(os.path.relpath(os.path.join(b, f), root) for b, _, x in os.walk(root) for f in x)
start = listing()
discover.downloads_folder = lambda: work


def opened(settings=None):
    a = server.App(os.path.join(home, "dati"), home)
    if not a.ready:
        a.set_up({"roots": [root]})
    a.set_settings({"roots": [root], **(settings or {})})
    return a


def read(a):
    a.lib.scan([*a.settings["roots"], a.settings["better_root"]], a.settings["new_root"])
    return {t["id"]: t for t in a.tracks(full=True)}


app = opened()
first = read(app)
ids = {t["title"]: i for i, t in first.items()}
one = next(i for i in first if i not in {ids[f"Pezzo {n}"] for n in range(1, 5)})       # la copia puo avere il titolo scritto nei tag
two, three = ids["Pezzo 1"], ids["Pezzo 2"]
app.edit({"id": two, "changes": {"vote": 1, "bpm": 133.7}})
before = {t["id"]: t for t in app.tracks(full=True)}

# -- nel cestino e ritorno ----------------------------------------------------------
r = app.trash_put({"id": one})
check("escono tutte le copie identiche", r["count"] == 2 and one not in {t["id"] for t in app.tracks()} and len(listing()) == len(start) - 2, r["count"])
check("non torna alla lettura dopo", one not in read(app))
row = app.trash_list({})["rows"][0]
check("elenco: 30 giorni e peso", row["days"] == 30 and row["size"] == 2 * before[one]["size"], (row["days"], row["size"]))
check("si riascolta dal cestino", app.audio_file("trash-" + row["key"])[1] == "audio/mpeg")
app.trash_restore({"key": row["key"]})
check("ripristino: file al loro posto e dati uguali", listing() == start and {t["id"]: t for t in app.tracks(full=True)} == before and not app.trash_list({})["rows"])
check("e resta cosi dopo una lettura", {i: t["bpm"] for i, t in read(app).items()} == {i: t["bpm"] for i, t in before.items()})
key = app.trash_put({"id": two})["key"]
spot = before[two]["path"]
shutil.copy2(songs[4]["path"], spot)
app.trash_restore({"key": key})
back = next(t for t in app.tracks() if t["id"] == two)
check("posto occupato: torna accanto senza coprire niente", back["path"] != spot and os.path.isfile(back["path"]) and library.fingerprint(spot) != two and back["bpm"] == 133.7 and back["vote"] == 1, os.path.basename(back["path"]))
os.remove(spot)

# -- file in uso ----------------------------------------------------------------------
with open(before[three]["path"], "rb"):
    fails("file aperto da un altro programma: resta dov'e", lambda: app.trash_put({"id": three}), "aperto in un altro programma")
check("e resta in libreria", three in {t["id"] for t in app.tracks()} and os.path.isfile(before[three]["path"]) and not app.trash_list({})["rows"] and not os.listdir(app.trash.folder))

# -- versione migliore: vanno via tutte e due, tornano tutte e due -------------------------
better = os.path.join(work, "Artista 2 - Pezzo 2 nuovo.mp3")
ff("-i", before[three]["path"], "-b:a", "320k", better)
app.by_hand.add(better)
new = app.replace({"id": three, "path": better})["id"]
r = app.trash_put({"id": new})
names = {t["title"] for t in app.tracks()}
check("brano migliorato: la versione vecchia non rispunta", r["count"] == 2 and "Pezzo 2" not in names and "Pezzo 2" not in {t["title"] for t in read(app).values()})
app.trash_restore({"key": r["key"]})
t = next(t for t in app.tracks() if t["title"] == "Pezzo 2")
check("e torna com'era, migliorato", t["id"] == new and t["instead_of"] == three)
again = os.path.join(work, "Artista 2 - Pezzo 2 ancora.mp3")
ff("-i", before[three]["path"], "-b:a", "256k", again)
app.by_hand.add(again)
last = app.replace({"id": new, "path": again})["id"]
r = app.trash_put({"id": last})
check("migliorato due volte: vanno via tutte e tre le versioni", r["count"] == 3 and "Pezzo 2" not in {t["title"] for t in read(app).values()}, r["count"])
app.trash_restore({"key": r["key"]})
app.restore({"id": last})
check("e si torna indietro un passo per volta", any(t["id"] == new and t["instead_of"] == three for t in app.tracks()))
app.restore({"id": new})
check("con la versione di prima ancora disponibile", any(t["id"] == three for t in app.tracks()))

# -- tra dischi diversi -----------------------------------------------------------------
real = os.replace


def other_disk(a, b):
    if os.path.dirname(a) != os.path.dirname(b):
        raise OSError(18, "dischi diversi")
    real(a, b)


os.replace = other_disk
key = app.trash_put({"id": three})["key"]
gone = not os.path.exists(before[three]["path"])
app.trash_restore({"key": key})
os.replace = real
check("disco diverso: copiata, verificata e tornata uguale", gone and library.fingerprint(before[three]["path"]) == three)

# -- eliminazione ----------------------------------------------------------------------
key = app.trash_put({"id": three})["key"]
app.trash_erase({"keys": [key]})
check("eliminata per sempre solo lei", not os.listdir(app.trash.folder) and len(listing()) == len(start) - 1)
fails("due volte no", lambda: app.trash_erase({"keys": [key]}), "non è più nel cestino")
a, b = app.trash_put({"id": ids["Pezzo 3"]})["key"], app.trash_put({"id": ids["Pezzo 4"]})["key"]


def age(days, k):
    rows = app.lib.get("trash")
    next(r for r in rows if r["key"] == k)["ts"] = time.time() - days * trash.DAY
    app.lib.put("trash", rows)


age(29.9, a)
age(30.1, b)
stranger = os.path.join(app.trash.folder, "non mio.mp3")
open(stranger, "wb").write(b"x")
app.lib.db.close()
app = opened()
left = app.trash_list({})["rows"]
check("dopo 30 giorni esce da sola, prima no", [r["key"] for r in left] == [a] and left[0]["days"] == 1 and app.state({})["expired"] == ["Pezzo 4"], left[0]["days"])
check("avviso una volta sola", app.state({})["expired"] == [])
check("un file messo li a mano non si tocca", os.path.exists(stranger))
rows = app.lib.get("trash")
rows[0]["ts"] = 1000.0
app.lib.put("trash", rows)
check("orologio sbagliato: non elimina, riparte da oggi", app.trash_list({})["rows"][0]["days"] == 30)
rows = app.lib.get("trash")
victim = os.path.join(root, "House", "Artista 1 - Pezzo 1.mp3")
victim = victim if os.path.exists(victim) else os.path.join(root, listing()[0])
rows.append({**rows[0], "key": "furbo", "files": [{**rows[0]["files"][0], "file": victim}]})
app.lib.put("trash", rows)
app.trash_erase({"keys": ["furbo"]})
check("un percorso fuori dal cestino non viene mai eliminato", os.path.exists(victim))
app.settings["roots"] = [root, work]
check("il cestino non viene letto come libreria", not any(library.within(t["path"], app.trash.folder) for t in read(app).values()))
app.set_settings({"roots": [root]})

# -- convertitore -----------------------------------------------------------------------
src, box = songs[1]["path"], os.path.join(work, "video")
os.makedirs(box)
clip = ["-f", "lavfi", "-i", "color=c=black:s=64x64:r=5:d=70", "-i", src, "-t", "70", "-map", "0:v", "-map", "1:a:0", "-map_metadata", "-1"]
mp4, webm, mute, mp3 = (os.path.join(box, n) for n in ("Norvel – Prova Uno (Official Video) [aB3dEfGh1Jk].mp4", "Due_Artisti - Prova_Due.webm", "Muto.mp4", "Gia - Mp3.mp3"))
ff(*clip, "-c:a", "aac", "-b:a", "128k", mp4)
ff("-i", src, "-t", "70", "-vn", "-map_metadata", "-1", "-c:a", "libopus", "-b:a", "128k", webm)
ff("-f", "lavfi", "-i", "color=c=black:s=64x64:r=5:d=3", mute)
ff("-i", src, "-t", "70", "-map_metadata", "-1", "-vn", "-b:a", "192k", mp3)
notes = os.path.join(box, "note.txt")
open(notes, "w").write("x")
sums = {p: library.fingerprint(p) for p in (mp4, webm, mp3)}
app.pick_media = lambda: [mp4, webm, mute, mp3, notes]
rows = {r["name"]: r for r in app.media_pick({})["rows"]}
v = rows[os.path.basename(mp4)]
check("nome ripulito in artista e titolo", (v["artist"], v["title"]) == ("Norvel", "Prova Uno") and rows[os.path.basename(webm)]["artist"] == "Due Artisti", (v["artist"], v["title"]))
check("altri file rifiutati", "error" in rows["note.txt"], rows["note.txt"].get("error"))
check("si ascolta prima di convertire", os.path.isfile(app.audio_file("conv-" + v["key"])[0] or ""))
m = app.media_measure({"key": v["key"]})
check("qualita misurata prima", m["quality"] in ("bassa", "media", "buona", "alta") and 68 < m["seconds"] < 72, m)
check("video muto: lo dice", "error" in app.media_measure({"key": rows["Muto.mp4"]["key"]}))
fails("e non crea niente", lambda: app.media_convert({"key": rows["Muto.mp4"]["key"], "title": "x"}), "non c'è audio")
new = app.media_convert({"key": v["key"], "artist": "Norvel", "title": 'Prova: "Uno"/due', "genre": "Mashup", "format": "mp3", "genre_ok": True})["id"]
t = next(t for t in app.tracks() if t["id"] == new)
f = mutagen.File(t["path"], easy=True)
check("MP3 320 tra i nuovi, con i dati scritti dentro", t["is_new"] and t["genre"] == "Mashup" and t["bitrate"] == 320 and f["title"] == ['Prova: "Uno"/due'] and f["artist"] == ["Norvel"], os.path.basename(t["path"]))
for kind in ("m4a", "flac", "wav", "aiff"):
    i = app.media_convert({"key": rows[os.path.basename(webm)]["key"], "artist": "Due", "title": "Formato " + kind, "genre": "", "format": kind})["id"]
    t = next(t for t in app.tracks() if t["id"] == i)
    check("formato " + kind, t["ext"] == kind and 68 < t["duration"] < 72 and not t["error"], t["quality"])
i = app.media_convert({"key": rows["Gia - Mp3.mp3"]["key"], "artist": "Gia", "title": "Mp3", "genre": "", "format": "mp3"})["id"]
check("un MP3 resta com'e: niente seconda compressione", next(t for t in app.tracks() if t["id"] == i)["bitrate"] == 192)
fails("formato inventato", lambda: app.media_convert({"key": v["key"], "title": "x", "format": "exe"}), "Formato")
fails("solo file scelti da te", lambda: app.media_convert({"key": src, "title": "x"}), "selezionalo di nuovo")
check("file di partenza intatti e niente avanzi", all(library.fingerprint(p) == s for p, s in sums.items()) and not any("parziale" in f for _, _, x in os.walk(home) for f in x))

# -- link di YouTube ---------------------------------------------------------------------
for link in ("https://youtu.be/aB3dEfGh1Jk?si=x", "https://music.youtube.com/watch?v=aB3dEfGh1Jk&list=1", "m.youtube.com/watch?v=aB3dEfGh1Jk", "https://www.youtube.com/shorts/aB3dEfGh1Jk"):
    check("link riconosciuto", convert.video_id(link) == "aB3dEfGh1Jk", link)
for link in ("https://youtube.com.finto.it/watch?v=aB3dEfGh1Jk", "https://soundcloud.com/x", "", "https://www.youtube.com/watch?v=corto"):
    check("link rifiutato", not convert.video_id(link), link)
app.lib.db.close()
print("FALLITI:", bad or "nessuno")
sys.exit(bool(bad))
