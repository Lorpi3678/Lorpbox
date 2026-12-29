"""Cartelle: primo avvio, nomi nelle due lingue, struttura, generi e riordino con annullamento. Uso: python test/test_folders.py <cartella di lavoro>

Lavora solo su file finti dentro la cartella di lavoro.
"""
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
import folders
import genres
import lang
import library
import sorter
from server import App, NewGenre

lang.system = lambda: "it"
bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, "" if ok else info)
    if not ok:
        bad.append(name)


def fails(fn, kind=ValueError):
    try:
        fn()
    except kind as e:
        return e
    return None


def tree(root):
    return sorted(os.path.relpath(os.path.join(b, f), root).replace(os.sep, "/") for b, _, fs in os.walk(root) for f in fs)


count = 0


def song(*path):
    """Un brano finto, ognuno con una nota diversa."""
    global count
    count += 1
    path = os.path.join(*path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='0.4*sin(2*PI*{200 + count * 7}*t)*exp(-4*mod(t,0.5))':d=50:s=22050", "-b:a", "48k", path], check=True)
    return path


def rest(app):
    for _ in range(600):
        if not app.reorder.state["running"] and not app.lib.status["running"]:
            time.sleep(0.3)
            if not app.lib.status["running"]:
                return app.reorder.state.get("result")
        time.sleep(0.05)
    raise SystemExit("non finisce")


# -- artista principale e generi
want = {"Avicii x Seb": "Avicii", "Martin Garrix": "Martin Garrix", "Felix": "Felix", "Excision": "Excision", "Martin Garrix x Felix": "Martin Garrix",
        "Lil Nas X": "Lil Nas X", "Lil Nas X x Avicii": "Lil Nas X", "Above & Beyond": "Above & Beyond", "Uno, Due": "Uno", "Uno， Due": "Uno", "Uno feat. Due": "Uno", "Uno (ft. Due)": "Uno", "DJ X-Treme": "DJ X-Treme", "Defeat": "Defeat"}
got = {k: folders.main_artist(k) for k in want}
check("artista principale: la x separa solo con gli spazi", got == want, {k: v for k, v in got.items() if v != want[k]})
check("anche nell'elenco degli artisti", [library.split_artists(x) for x in ("Martin Garrix", "DJ X-Treme", "Avicii x Seb")] == [["Martin Garrix"], ["DJ X-Treme"], ["Avicii", "Seb"]])
check("altri nomi dei generi", [genres.resolve(x) for x in ("techn", "tech", "dnb", "drum and bass", "TECHNO", "Tech House", "Hip Hop e Trap", "shit")]
      == ["Techno", "Techno", "Drum & Bass", "Drum & Bass", "Techno", "Tech House", "Hip Hop & Trap", "shit"])
check("nel catalogo nessun nome misto", not [g for g in (*genres.GENRES, *genres.FAMILIES) if " e " in g])

# -- primo avvio: niente cartelle finche non si conferma
home = os.path.join(work, "Lorpbox")
lang.system = lambda: "en"
app = App(os.path.join(home, "data-en"), home)
places = app.state({})["places"]
check("inglese: nomi proposti tutti in inglese", {k: os.path.basename(v) for k, v in places.items() if k != "data"} == {
    "new_root": "New Music", "better_root": "Upgraded Tracks", "out_root": "Playlists", "trash_root": "Trash", "unsorted": "To Sort"}, places)
app.set_settings({"lang": "it"})
check("prima della conferma cambia lingua, cambiano le proposte", os.path.basename(app.state({})["places"]["new_root"]) == "Musica nuova")
app.set_settings({"lang": "en"})
app.scan(None)
app.tidy()
app.set_settings({"new_root": os.path.join(home, "Di Nascosto")})
check("prima della conferma nessuna cartella", os.listdir(home) == ["data-en"], os.listdir(home))
app.lib.db.close()
app = App(os.path.join(home, "data-en"), home)
check("riaperto senza conferma: chiede ancora", not app.ready)
lib = os.path.join(work, "Libreria")
for g, n in (("Techno", "Tizio - Uno"), ("Tekno", "Tizio - Due"), ("House & Disco", "Caio - Tre"), ("DnB", "Caio - Quattro"), ("Hardcore & Uptempo", "Oskar - Cinque")):
    song(lib, g, n + ".mp3")
before = {p: os.stat(os.path.join(lib, p)).st_mtime_ns for p in tree(lib)}
check("cartelle una dentro l'altra rifiutate", fails(lambda: app.set_up({"new_root": os.path.join(home, "A"), "better_root": os.path.join(home, "A", "B")})) and not os.path.exists(os.path.join(home, "A")))
check("libreria dentro una cartella dell'app rifiutata", fails(lambda: app.set_up({"roots": [lib], "new_root": work})))
custom = os.path.join(work, "Le mie nuove")
app.set_up({"roots": [lib], "new_root": custom, "unsorted": "Inbox"})
check("create solo quelle confermate, con i nomi scelti", os.path.isdir(custom) and set(os.listdir(home)) == {"data-en", "Upgraded Tracks", "Playlists", "Trash"}, os.listdir(home))
saved = {k: app.settings[k] for k in (*folders.KEYS, "unsorted")}
app.set_settings({"lang": "it"})
app.lib.db.close()
app = App(os.path.join(home, "data-en"), home)
check("cambiare lingua non tocca le cartelle", app.ready and {k: app.settings[k] for k in saved} == saved and lang.now == "it", app.settings)
check("sottocartelle da scegliere", os.path.join(lib, "Techno") in app.subfolders({})["folders"])

# -- struttura
app.scan(None)
rest(app)
where = lambda g, a="Avicii x Seb", t="Prova": os.path.relpath(os.path.join(*folders.spot(app.lib, custom, g, a, t)), custom).replace(os.sep, "/")
check("Genere/Artista/Artista - Titolo", where("Techno") == "Techno/Avicii/Avicii x Seb - Prova", where("Techno"))
check("caratteri vietati", where("Techno", 'AC/DC: "x"?', "a|b") == "Techno/AC_DC_ _x__/AC_DC_ _x__ - a_b", where("Techno", 'AC/DC: "x"?', "a|b"))
check("cartella gia presente con un altro nome", where("Drum & Bass").startswith("DnB/") and where("house and disco").startswith("House & Disco/"), where("Drum & Bass"))
check("da ordinare con il nome scelto", where("", "") .startswith("Inbox/Artista sconosciuto/"), where("", ""))
app.set_settings({"layout": folders.LAYOUTS[1]})
check("modello senza cartella dell'artista", where("Techno") == "Techno/Avicii x Seb - Prova")
app.set_settings({"layout": folders.LAYOUTS[0]})
check("modello inventato rifiutato", fails(lambda: app.set_settings({"layout": "{title}"})))
e = fails(lambda: app.genre("shit"), NewGenre)
check("genere sconosciuto: serve la conferma", e and e.name == "shit" and not app.lib.get("genres_ok"))
check("genere del catalogo senza cartella: serve la conferma", fails(lambda: app.genre("trance"), NewGenre).name == "Trance")
check("genere scritto in un altro modo: si riconosce", app.genre("techn") == "Techno" and app.genre("TEKNO") in ("TEKNO", "Tekno"))
check("in automatico un genere del catalogo crea la sua cartella", sorter.choose(app.lib, custom, app.tracks(), "Nessuno", "Prova (Frenchcore Remix)", online=False)[::2] == ("Frenchcore", ""))
check("un nome sconosciuto non crea cartelle da solo", not folders.usable(app.lib, custom, "shit"))
olds = os.path.join(work, "Generi di prima")
for d in ("House & Disco", "Hardcore & Uptempo", "Tekno", "Hip Hop & Trap", "Drum & Bass"):
    os.makedirs(os.path.join(olds, d))
near = {g: folders._wider([olds], g) for g in ("House", "Hardcore", "Uptempo", "Tekno & Tribe", "Tech House", "Bass House", "Happy Hardcore", "Techno", "Pop")}
check("cartelle di prima con due generi: niente doppioni", near == {"House": "House & Disco", "Hardcore": "Hardcore & Uptempo", "Uptempo": "Hardcore & Uptempo", "Tekno & Tribe": "Tekno",
                                                                     "Tech House": None, "Bass House": None, "Happy Hardcore": None, "Techno": None, "Pop": None}, near)
app.set_settings({"unsorted": "Dopo"})
check("cartella da ordinare rinominata: quella di prima si riconosce ancora", genres.canon("Inbox", app.lib.unsorted()) == genres.UNSORTED and where("", "x").startswith("Dopo/"))
app.set_settings({"unsorted": "Inbox"})

# -- riordino: due cartelle di brani nuovi in una
other = os.path.join(work, "New Music")
names = [("Techno", "Tizio - A"), ("Hip Hop e Trap", "Caio x Sempronio - B"), ("shit", "Boh - C"), ("shit", "Boh - D"), ("techn", "Tizio - E"), ("Da ordinare", "Nessuno - F"), ("House & Disco", "Kayzo - G"), ("House & Disco", "KAYZO - H")]
for g, n in names:
    song(other, g, n + ".mp3")
song(custom, "Techno", "Tizio - A.mp3")                                             # stesso nome, altro suono
twin = song(custom, "Techno", "Zeta - Doppio.mp3")
shutil.copyfile(twin, os.path.join(other, "Techno", "Zeta - Doppio.mp3"))
app.set_settings({"new_root": other})
app.scan(None)
rest(app)
ids = {t["title"]: t["id"] for t in app.tracks()}
app.lib.edit(ids["C"], {"genre": "shit", "vote": 1})
app.set_settings({"new_root": custom})
app.scan(None)
rest(app)
snap, snap2 = tree(custom), tree(other)
p = app.reorder.plan({})
by = {g["name"]: g for g in p["groups"]}
to = lambda p: {os.path.relpath(r["from"], work).replace(os.sep, "/"): os.path.relpath(r["to"], work).replace(os.sep, "/") for r in p["rows"] if r["act"] == "move"}
check("trova da solo l'altra cartella", [os.path.normcase(x) for x in p["sources"]] == [os.path.normcase(other)], p["sources"])
check("shit e techn li decide l'utente, intanto restano dove sono", all(by[x]["kind"] == "decide" and by[x]["do"] == "leave" for x in ("shit", "techn")) and by["techn"]["hint"] == "Techno" and p["left"] == 3 and p["double"] == 1, p["groups"])
check("nomi italiani dei generi sistemati", to(p).get("New Music/Hip Hop e Trap/Caio x Sempronio - B.mp3") == "Le mie nuove/Hip Hop & Trap/Caio/Caio x Sempronio - B.mp3", to(p))
check("stesso artista, una cartella sola", len({x.split("/")[2] for x in to(p).values() if "/House & Disco/" in x}) == 1, to(p))
check("l'anteprima non tocca niente", (tree(custom), tree(other)) == (snap, snap2) and not os.path.exists(app.reorder.diary))
check("la libreria non si puo riordinare", fails(lambda: app.reorder.plan({"sources": [lib]})) and fails(lambda: app.reorder.plan({"sources": [os.path.join(lib, "Techno")]})) and fails(lambda: app.reorder.plan({"dest": os.path.join(lib, "Nuovi")})))
old = p["key"]
p = app.reorder.plan({"choices": {"shit": {"do": "unsorted"}, "techn": {"do": "to", "genre": "Techno"}}})
check("un'anteprima vecchia non vale piu", fails(lambda: app.reorder.go({"key": old})))
check("scelte rispettate", to(p)["New Music/shit/Boh - C.mp3"] == "Le mie nuove/Inbox/Boh/Boh - C.mp3" and to(p)["New Music/techn/Tizio - E.mp3"] == "Le mie nuove/Techno/Tizio/Tizio - E.mp3", to(p))
check("stesso nome, suono diverso: nessuno si perde", len(set(map(os.path.normcase, to(p).values()))) == len(to(p)) and p["move"] == 10, (p["move"], to(p)))
path = app.reorder.save({"key": p["key"]})["path"]
check("anteprima in un foglio", len(open(path, encoding="utf-8-sig").readlines()) == len(p["rows"]) + 1)
app.reorder.go({"key": p["key"]})
res = rest(app)
check("spostati tutti", res == {"moved": 10, "problems": []}, res)
check("tutto nella cartella scelta, con la struttura giusta", all(os.path.isfile(os.path.join(work, x)) for x in to(p).values()) and tree(other) == ["Techno/Zeta - Doppio.mp3"], (tree(custom), tree(other)))
t = {t["title"]: t for t in app.tracks()}
check("i brani restano gli stessi, con voto e genere nuovo", t["C"]["id"] == ids["C"] and t["C"]["vote"] == 1 and t["C"]["genre"] == genres.UNSORTED and t["C"]["is_new"] and t["E"]["genre"] == "Techno", t["C"])
check("rifatta l'anteprima non c'e piu niente da spostare", app.reorder.plan({})["move"] == 0, app.reorder.plan({})["rows"])
app.real = True
app.tidy()
check("l'archivio automatico non cambia idea", app.reorder.plan({})["move"] == 0 and tree(other) == ["Techno/Zeta - Doppio.mp3"])
app.reorder.undo({})
res = rest(app)
check("annullato: tutto come prima", res["moved"] == 10 and (tree(custom), tree(other)) == (snap, snap2), (res, tree(custom), tree(other)))
check("anche il genere scritto a mano", app.lib.user_data(ids["C"]).get("genre") == "shit")
check("si annulla una volta sola", fails(lambda: app.reorder.undo({})))

# -- riunire nell'altra cartella: diventa quella dei brani nuovi, e annullando torna quella di prima
p = app.reorder.plan({"dest": other, "sources": []})
app.reorder.go({"key": p["key"]})
rest(app)
check("cartella di arrivo diversa: diventa quella in uso", library.within(app.settings["new_root"], other) and not [x for x in tree(custom) if "Doppio" not in x], (app.settings["new_root"], tree(custom)))
app.reorder.undo({})
rest(app)
check("annullato: torna quella di prima", app.settings["new_root"] == custom and (tree(custom), tree(other)) == (snap, snap2))
app.real = False
p = app.reorder.plan({})
check("con dati di prova non si sposta niente", fails(lambda: app.reorder.go({"key": p["key"]})) and tree(other) == snap2)
app.real = True

# -- cestino cambiato: quello che c'era si usa ancora
one = app._track(ids["C"])["id"] if any(x["id"] == ids["C"] for x in app.tracks()) else next(x["id"] for x in app.tracks() if x["is_new"])
spot = app._track(one)["path"]
key = app.trash_put({"id": one})["key"]
app.set_settings({"trash_root": os.path.join(work, "Altro cestino")})
app.trash_restore({"key": key})
check("cestino cambiato: si ripristina dal vecchio", os.path.isfile(spot))
check("la libreria dell'utente non e mai cambiata", before == {p: os.stat(os.path.join(lib, p)).st_mtime_ns for p in tree(lib)})
app.lib.db.close()

# -- chi usava la versione di prima
old = os.path.join(work, "Vecchia")
os.makedirs(os.path.join(old, "dati", "temporanei"))
db = library.Library(os.path.join(old, "dati"))
db.put("settings", {"roots": [lib], "new_root": os.path.join(old, "Musica nuova"), "out_root": os.path.join(old, "Scalette"), "better_root": os.path.join(old, "Versioni migliori"), "download_root": os.path.join(old, "Download")})
db.db.close()
os.rename(os.path.join(old, "dati", "library.db"), os.path.join(old, "dati", "libreria.db"))
lang.system = lambda: "en"
check("dati di prima trovati accanto al programma", folders.data_dir(old) == os.path.join(old, "dati"))
app = App(folders.data_dir(old), old, True)
check("chi usava gia l'app non rifa la configurazione e tiene i suoi nomi, anche in inglese", app.ready and [os.path.basename(app.settings[k]) for k in folders.KEYS] == ["Musica nuova", "Versioni migliori", "Scalette", "Cestino"] and app.settings["unsorted"] == "Da ordinare", app.settings)
check("la cartella Download di prima non si crea e non si usa piu", "download_root" not in app.settings and not os.path.exists(os.path.join(old, "Download")) and not app._files(windows=False))
song(os.path.join(old, "Download"), "Tizio - Scaricato.mp3")
os.utime(os.path.join(old, "Download", "Tizio - Scaricato.mp3"), (time.time() - 60,) * 2)
check("se c'e ancora, i suoi file si vedono", any("Scaricato" in p for p, _ in app._files(windows=False)))
check("dati e temporanei di prima restano in uso", app.lib.name == "libreria.db" and folders.inner(app.data_dir, "temp").endswith("temporanei") and not os.path.exists(os.path.join(old, "Musica nuova")))
app.lib.db.close()

# -- dati in un'altra cartella
fresh = os.path.join(work, "Programma")
os.makedirs(fresh)
check("installazione nuova: dati in %APPDATA%", folders.data_dir(fresh) == os.path.join(work, "appdata", "Lorpbox"), folders.data_dir(fresh))
app = App(folders.data_dir(fresh), fresh, True)
r = app.set_up({"roots": [lib], "data": os.path.join(work, "I miei dati")})
app.lib.db.close()
check("cartella dei dati scelta: vale dalla riapertura", r["restart"] and folders.data_dir(fresh) == os.path.join(work, "I miei dati"))
app = App(folders.data_dir(fresh), fresh, True)
check("e la configurazione e gia fatta", app.ready and app.settings["roots"] == [lib] and os.path.basename(app.settings["new_root"]) == "New Music")
app.lib.db.close()
source = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
check("dal codice sorgente non si propone mai la sua cartella", not library.within(folders.base(source, False), source) and folders.data_dir(source) == os.path.join(work, "I miei dati"))
print("FALLITI:", bad or "nessuno")
sys.exit(bool(bad))
