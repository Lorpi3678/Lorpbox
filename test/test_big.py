"""Libreria grande: quanto aspetta chi ha migliaia di brani. Uso: python test/test_big.py <cartella di lavoro> [quanti brani] [--solo-crea]

Brani, artisti e file sono finti: un file e di poche lettere, l'analisi e scritta gia pronta. Con --solo-crea prepara i dati e basta,
per aprirli con `app/main.py --solo-server --dati <cartella di lavoro>/dati`.
"""
import json
import os
import random
import shutil
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
work = os.path.abspath(sys.argv[1])
count = int(next((a for a in sys.argv[2:] if a.isdigit()), 10000))
shutil.rmtree(work, ignore_errors=True)
os.makedirs(work)
os.environ["APPDATA"] = os.path.join(work, "appdata")
os.environ.pop("LORPBOX_DATA", None)
import lang
import library
import server

lang.system = lambda: "it"
data, songs = os.path.join(work, "dati"), os.path.join(work, "Brani")
GENRES = {"House": (120, 128), "Tech House": (124, 130), "Techno": (128, 145), "Trance": (134, 142), "Hardstyle": (148, 156), "Hardcore": (165, 190),
          "Drum & Bass": (170, 178), "Dubstep": (138, 146), "UK Garage": (128, 136), "Disco": (110, 124), "Breakbeat": (125, 140), "Deep House": (118, 125)}
WORDS = "Luce Notte Fuoco Vento Sabbia Onda Ferro Vetro Nebbia Strada Pioggia Orbita Cenere Marea Eco Fiume Radice Lampo Quarzo Bruma".split()


def make():
    rng = random.Random(7)
    lib = library.Library(data)
    artists = [f"{rng.choice(WORDS)} {rng.choice(WORDS)} {n}" for n in range(count // 6 + 1)]
    rows, kinds = [], []
    for n in range(count):
        genre = rng.choice(list(GENRES))
        artist, title = rng.choice(artists), f"{rng.choice(WORDS)} {rng.choice(WORDS)} {n if n % 25 else n + 1}"
        if n % 9 == 0:
            artist += ", " + rng.choice(artists)
        if n % 12 == 0:
            title += f" ({rng.choice(artists)} Remix)"
        folder = os.path.join(songs, genre, artist.split(",")[0])
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{artist} - {title}.mp3")
        with open(path, "wb") as f:
            f.write(b"finto %d" % n)
        st, seconds, bpm = os.stat(path), rng.randint(130, 420), round(rng.uniform(*GENRES[genre]), 1)
        phrase, key = 960 / bpm, f"{rng.randint(1, 12)}{rng.choice('AB')}"
        cues = [[round(k * phrase * 2, 1), ("cambio", "drop", "pausa")[k % 3]] for k in range(1, int(seconds / phrase / 2))][:12]
        info = {"bpm": bpm, "first_beat": 0.0035, "bpm_conf": rng.random(), "energy": round(rng.uniform(2, 9), 1),
                "raw": {"loud": round(rng.uniform(-14, -7), 1), "drive": rng.random() / 2, "bright": rng.random() / 10}, "analyzed_seconds": seconds,
                "volume": round(rng.uniform(-20, -9), 1), "bpm_alts": [bpm * 2, bpm / 2], "bpm_parts": [], "bar": 0.004, "phrase": 0.004, "bar_conf": 0.7,
                "cues": cues, "key": "Am", "camelot": key, "key_conf": rng.random(), "key_alts": ["8B", "7A"], "cutoff": rng.randint(15000, 20500),
                "quality": rng.choice(("alta", "alta", "alta", "buona", "media", "bassa")), "inflated": False, "sec_energy": [rng.randint(10, 90) for _ in range(seconds)],
                "sound_start": 0.0, "sound_end": float(seconds), "full_start": 20.0, "full_end": seconds - 10.0}
        meta = {"title": title, "artist": artist, "album": "", "tag_genre": "", "duration": float(seconds), "bitrate": 256, "genre": genre}
        tid = f"{n:016x}"
        rows.append((tid, path, songs, st.st_mtime, st.st_size, json.dumps(meta), json.dumps(info), json.dumps({"vote": 1} if n % 50 == 0 else {}), library.ANALYSIS_VERSION, 1.8e9 - n))
        if n % 2:
            kinds.append((tid, genre, json.dumps([[genre, .6], ["House", .3]]), .6, bpm, "maest_discogs400", json.dumps([["Electronic---" + genre, .3]] * 5), "{}", 2, 0, 1.8e9))
    server.tagger.Store(lib)
    with lib.db:
        lib.db.executemany("INSERT INTO tracks(id,path,root,mtime,size,meta,analysis,user,version,present,added) VALUES(?,?,?,?,?,?,?,?,?,1,?)", rows)
        lib.db.executemany("INSERT INTO track_genres(track,primary_genre,secondary_genres,confidence,bpm,source,audio,clues,version,retry,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?)", kinds)
    lib.put("settings", {"new_root": songs, "better_root": os.path.join(work, "Migliori"), "out_root": os.path.join(work, "Scalette"), "trash_root": os.path.join(work, "Cestino"), "unsorted": "Da ordinare", "lang": "it", "auto_update": False})
    for key, value in (("ready", True), ("genres_of", server.tagger.VERSION), ("home", work)):
        lib.put(key, value)
    lib.db.close()


started = time.perf_counter()
make()
print(f"{count} brani finti in {time.perf_counter() - started:.0f} s", flush=True)
if "--solo-crea" in sys.argv:
    sys.exit()
app, bad = server.App(data, os.path.join(work, "altrove"), False), []


def took(name, limit, fn, *a):
    """Il tempo migliore di due prove: la prima puo pagare la lettura dal disco."""
    best = 1e9
    for _ in range(2):
        t = time.perf_counter()
        out = fn(*a)
        raw = json.dumps(out)
        best = min(best, time.perf_counter() - t)
    ok = best <= limit
    print("ok  " if ok else "NO  ", f"{name:34} {best * 1000:8.0f} ms  {len(raw) / 1e6:6.2f} MB", "" if ok else f"(al massimo {limit * 1000:.0f})", flush=True)
    if not ok:
        bad.append(name)
    return out


hour = {"minutes": 60, "play_min": 90, "play_max": 150}
one = f"{1234:016x}"
took("apertura e aggiornamento", 1.0, app.state, {})
rows = took("scaletta automatica", 3.0, app.plan, {"params": {**hour, "auto": True}})["rows"]
took("scaletta di un genere", 1.0, app.plan, {"params": {**hour, "genres": ["Techno"]}})
seq = [{"id": r["id"]} for r in rows]
took("ogni modifica alla scaletta", 0.1, app.describe, {"params": hour, "seq": seq})
took("altri brani al posto di uno", 0.4, app.alternatives, {"params": hour, "seq": seq, "index": 3})
took("brani compatibili", 0.4, app.match, {"id": one})
took("ascolto di un passaggio", 0.1, app.pair, {"a": one, "b": seq[0]["id"]})
took("voto", 0.1, app.edit, {"id": one, "changes": {"vote": 1}})
took("spazio per l'esportazione", 0.1, app.estimate, {"rows": rows})
took("giro di controllo", 0.05, app.grab_list, {})


def reread():
    app.scan({})
    while app.lib.status["running"] or app.rescan:
        time.sleep(0.01)
    return len(app.tracks())


n = took("rilettura delle cartelle", 3.0, reread)
if n != count:
    bad.append("brani persi")
print("\nTutto bene." if not bad else "\nTROPPO LENTO: " + ", ".join(bad))
sys.exit(bool(bad))
