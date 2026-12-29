"""Prova i generi senza internet: fusione delle fonti, BPM, scelte dell'utente, coda.

Uso: python test/test_genres.py
"""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import analysis
import genres
import library
import server
import sorter
import tagger

bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, "" if ok else info)
    if not ok:
        bad.append(name)


def song(title="Prova", artist="Tizio", bpm=125.0, conf=1.0):
    return {"title": title, "artist": artist, "bpm": bpm, "bpm_conf": conf}


for table in (tagger._ELECTRONIC, tagger._FAMILY):
    names = [g for v in table.values() for g in ([v] if isinstance(v, str) else v)]
    lost = [g for g in names if genres.key(g) not in tagger._NAMED and genres.canon(g) not in genres.RENAMED.values()]
    check("stili verso generi del catalogo", not lost, lost)

r = tagger.classify(song(bpm=155), audio=[["Electronic---Hard Techno", .6], ["Electronic---Schranz", .5], ["Electronic---Techno", .3]], artists={"tizio": ["house"]})
check("suono da Hard Techno, artista etichettato House", r["primary_genre"] == "Hard Techno", r)
r = tagger.classify(song(bpm=155), audio=[["Electronic---House", .3], ["Electronic---Hard Techno", .25]])
check("a 155 BPM non finisce in House", r["primary_genre"] != "House", r)
r = tagger.classify(song(bpm=124), audio=[["Electronic---House", .5], ["Electronic---Deep House", .1]])
check("House a 124 BPM", r["primary_genre"] == "House", r)
check("BPM a meta", tagger.bpm_fit("Hard Techno", 77) > .7 > tagger.bpm_fit("House", 77), "")
r = tagger.classify(song(), audio=[["Electronic---House", .12], ["Electronic---Techno", .12], ["Electronic---Trance", .12]])
check("indizi deboli: da verificare", r["primary_genre"] is None and r["secondary_genres"], r)
check("nessun indizio", tagger.classify(song())["primary_genre"] is None)
r = tagger.classify(song(bpm=117), audio=[["Rock---Grunge", .6], ["Rock---Alternative Rock", .1]], tags=[["grunge", 48], ["rock", 5]])
check("rock: vince lo stile", r["primary_genre"] == "Grunge", r)
r = tagger.classify(song(bpm=117), audio=[["Rock---Punk", .2], ["Rock---Hard Rock", .2], ["Rock---Grunge", .2], ["Rock---Indie Rock", .2]])
check("rock senza uno stile chiaro: la famiglia", r["primary_genre"] == "Rock", r)
r = tagger.classify(song("Notte (Frenchcore Remix)", bpm=200), audio=[["Electronic---Hardcore", .5]])
check("genere scritto nel titolo", r["primary_genre"] == "Frenchcore", r)
r = tagger.classify(song("Acid Rain House"), audio=[["Hip Hop---Trap", .6]])
check("parole larghe nel titolo non contano", genres.key(r["primary_genre"]) == genres.key("Hip Hop & Trap"), r)
r = tagger.classify(song(bpm=126), audio=[["Electronic---House", .3]], discogs={"Electronic---Tech House": 3})
check("Discogs piu preciso del suono", r["primary_genre"] == "Tech House", r)
r = tagger.classify(song("Uno (Caio Remix)", bpm=160), audio=[["Electronic---Hardstyle", .4]], known=[(["caio"], "Rawstyle")] * 3 + [(["tizio"], "House")] * 9)
check("un remix segue chi lo ha fatto", r["primary_genre"] == "Rawstyle", r)

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
    lib = library.Library(work)
    store = tagger.Store(lib)

    class Ear:
        why, heard = "", 0

        def ready(self):
            return True

        def deep(self):
            return True

        def rest(self):
            pass

        def hear(self, path):
            self.heard += 1
            return [["Electronic---Schranz", .8]]

        def study(self, path):
            return [["Electronic---Schranz", .8]]
    tracks = [{**song(f"Brano {n}", bpm=150), "id": f"t{n}", "path": __file__, "error": None, "is_fx": False, "is_base": False, "genre": "House", "artists": ["Tizio"]} for n in range(90)]
    for t in tracks[:88]:
        store.auto(t["id"])
    store.manual("t0", "House")
    down = [True]

    def tags(songs):
        if down[0]:
            raise OSError("senza rete")
        return {s: [["hard techno", 3]] for s in songs}
    tagger.song_tags = tags
    seen, ear = [], Ear()
    w = tagger.Worker(lib, store, ear, lambda: tracks, lambda songs, slow: True, seen.extend)
    while w.step():
        pass
    rows = store.rows()
    check("coda: tutti gli automatici", len(set(seen)) == 87 and all(rows[f"t{n}"]["primary_genre"] == "Hard Techno" for n in range(1, 88)), len(seen))
    check("la scelta dell'utente resta", rows["t0"]["primary_genre"] == "House" and rows["t0"]["source"] == "manual")
    check("chi sta in una cartella dell'utente non si tocca", "t88" not in rows)
    check("senza rete si riprova piu tardi", all(rows[f"t{n}"]["retry"] > time.time() for n in range(1, 88)))
    down[0], n = False, store.again()
    while w.step():
        pass
    rows = store.rows()
    check("riclassificare: solo gli automatici, senza riascoltare", n == 87 and ear.heard == 87 and rows["t0"]["primary_genre"] == "House", (n, ear.heard))
    check("con la rete non resta niente da riprovare", not any(r["retry"] for r in rows.values()))
    store.save("t1", version=0)
    store.manual("t1", "Techno")
    check("scelta fatta mentre la coda lavora", not store.finish("t1", primary_genre="House") and store.rows("t1")["t1"]["primary_genre"] == "Techno")
    store.manual("t1", None)
    store.manual("t88", "Techno")
    store.manual("t88", None)
    check("togliere la scelta", store.rows("t1")["t1"]["version"] == 0 and "t88" not in store.rows())
    # le riserve: solo per i brani che le altre fonti non conoscono, nell'ordine giusto, e senza chiave non si chiede niente
    asked, keys = [], {}
    tagger.song_tags = lambda songs: {}
    tagger.discogs_styles = lambda key, a, t: asked.append("discogs") or {}
    tagger.acoustid_tags = lambda key, path: asked.append("acoustid") or []
    def lastfm(key, a, t):
        asked.append("lastfm")
        if key == "sbagliata":
            raise PermissionError("chiave di Last.fm non valida")
        return [["breakcore", 9]]
    tagger.lastfm_tags = lastfm
    def redo(**new):
        keys.clear(), keys.update(new), asked.clear()
        store.keep({f"song|{tagger.plain('Tizio')}|{tagger.plain('Brano ' + n)}": [] for n in ("5", "6")})
        store.again(["t5", "t6"])
        r = tagger.Worker(lib, store, ear, lambda: [t for t in tracks if t["id"] in ("t5", "t6")], lambda songs, slow: True, keys=lambda: keys)
        while r.step():
            pass
        return r
    redo()
    check("senza chiavi non si chiede niente", asked == [], asked)
    r = redo(lastfm="sbagliata")
    check("chiave sbagliata: una sola prova, un avviso, il genere resta", asked == ["lastfm"] and r.bad and store.rows("t5")["t5"]["primary_genre"] == "Hard Techno", (asked, r.bad))
    redo(discogs="a", acoustid="b", lastfm="c")
    check("ordine: Discogs, AcoustID, Last.fm", asked == ["discogs", "acoustid", "lastfm"] * 2, asked)
    redo(discogs="a", acoustid="b", lastfm="c")
    check("le risposte restano in memoria", asked == [], asked)
    store.copy("t2", "nuovo")
    check("il genere passa al file nuovo", store.rows("nuovo")["nuovo"]["primary_genre"] == "Hard Techno")
    lib.db.close()


# -- l'app intera, con dati veri: un aggiornamento classifica i brani gia archiviati e non sposta nessun file
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
    home, root = os.path.join(work, "App"), os.path.join(work, "Musica")
    os.makedirs(os.path.join(root, "House"))
    app = server.App(os.path.join(home, "dati"), home)
    app.set_up({"roots": [root]})
    new = app.settings["new_root"]
    for n, spot in enumerate((os.path.join(root, "House", "Mio - Zero.mp3"), os.path.join(new, "House", "Tizio", "Tizio - Uno.mp3"), os.path.join(new, "House", "Caio", "Caio - Due.mp3"))):
        os.makedirs(os.path.dirname(spot), exist_ok=True)
        subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", f"anoisesrc=d=100:seed={n + 1}", spot], check=True)
    files = lambda: sorted(os.path.join(b, f) for b, _, x in os.walk(work) for f in x if f.endswith(".mp3"))
    genre = lambda: {t["title"]: t["genre"] for t in app.tracks()}
    start = files()
    app.lib.scan([root], new)
    app.lib.put("genres_of", None)
    app.tagger.adopt(new)
    app.tagger.ear, app.tagger.learn = Ear(), lambda songs, slow: True
    app.edit({"id": next(t["id"] for t in app.tracks() if t["title"] == "Due"), "changes": {"genre": "House"}})
    for again in range(2):
        while app.tagger.step():
            pass
        app.tidy()
        check(f"brani gia archiviati: genere nuovo, scelte e cartelle dell'utente intatte ({again + 1})", genre() == {"Zero": "House", "Uno": "Hard Techno", "Due": "House"}, genre())
        check(f"nessun file spostato ({again + 1})", app.real and files() == start, files())
        app.genres_again({})
    late = os.path.join(new, "Da ordinare", "Sempronio", "Sempronio - Tre.mp3")
    os.makedirs(os.path.dirname(late), exist_ok=True)
    subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=100:seed=9", late], check=True)
    app.lib.scan([root], new)
    tid = next(t["id"] for t in app.tracks() if t["title"] == "Tre")
    app.lib.shelf.auto(tid)
    sorter.wait_genre(app.lib, tid)
    while app.tagger.step():
        pass
    app.tidy()
    check("brano nuovo di un genere mai avuto: cartella creata da sola", os.path.isfile(os.path.join(new, "Hard Techno", "Sempronio", "Sempronio - Tre.mp3")) and not os.path.exists(late), files())
    check("gli altri restano dove sono", set(start) <= set(files()), files())
    app.lib.stop.set()
    app.lib.db.close()

print("\nTutto bene" if not bad else f"\n{len(bad)} prove non riuscite")
sys.exit(bool(bad))
