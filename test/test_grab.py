"""Prova scaricatore e archivio senza internet: un sito finto, brani fatti al momento, cartelle di prova.

Uso: python test/test_grab.py <cartella di lavoro>
"""
import hashlib
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import types
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import analysis
import discover
import grab
import library
import lang
import sorter
import upgrade
from server import App, NewGenre

lang.system = lambda: "it"      # i testi attesi sono italiani, qualunque lingua abbia Windows

work = os.path.join(os.path.abspath(sys.argv[1]), "scarica")
shutil.rmtree(work, ignore_errors=True)
music, soul = os.path.join(work, "Musica"), os.path.join(work, "Soulseek download", "complete")
bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, info)
    if not ok:
        bad.append(name)


def song(path, seconds, tone, codec=(), **tags):
    """Un brano finto: cassa e una nota."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    meta = [x for k, v in tags.items() for x in ("-metadata", f"{k}={v}")]
    subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"aevalsrc='0.5*sin(2*PI*60*t)*exp(-9*mod(t,0.4))+0.2*sin(2*PI*{tone}*t)+0.05*random(0)':d={seconds}:s=44100", *codec, *meta, path],
                   check=True, creationflags=analysis.NO_WINDOW)
    return path


song(os.path.join(music, "Rawstyle", "Norvel - Vecchio Pezzo.mp3"), 60, 330)
song(os.path.join(music, "Hardcore & Uptempo", "Oskar V - Tuono.mp3"), 60, 350)
song(os.path.join(music, "Tekno", "Tizio - Giostra.mp3"), 60, 370)
low = song(os.path.join(music, "Rawstyle", "Pelmo - Basso.mp3"), 60, 390, ("-af", "lowpass=f=13000:p=2,lowpass=f=13000:p=2,lowpass=f=13000:p=2", "-b:a", "128k"))
stream = song(os.path.join(work, "sito", "audio.m4a"), 62, 410, ("-b:a", "160k"))
high = song(os.path.join(work, "sito", "alto.m4a"), 60, 390, ("-b:a", "256k"))
DULL = "lowpass=f=13000:p=2,lowpass=f=13000:p=2,lowpass=f=13000:p=2"
for k, n in enumerate(("Nebbia (feat. Ospite)", "Pioggia", "Vento", "Neve", "Grandine", "Tempesta")):       # note diverse: file uguali contano una volta
    song(os.path.join(music, "Rawstyle", f"Meteo - {n}.mp3"), 50, 391 + k, ("-af", DULL, "-b:a", "128k"))
poor = song(os.path.join(work, "sito", "povero.m4a"), 50, 390, ("-af", DULL.replace("13000", "9000"), "-b:a", "128k"))
fine = song(os.path.join(work, "sito", "buono.m4a"), 50, 390, ("-b:a", "256k"))
late = song(os.path.join(work, "sito", "tardi.m4a"), 50, 390, ("-af", "adelay=12000:all=1", "-b:a", "256k"))
full = song(os.path.join(work, "sito", "originale.mp3"), 50, 390, ("-b:a", "320k"))
wide = song(os.path.join(work, "sito", "lungo.m4a"), 110, 430, ("-b:a", "160k"))
whole = song(os.path.join(work, "sito", "originale.wav"), 50, 390)

SITE = {
    "aaaaaaaaaaa": {"title": "Norvel - Fuoco (Official Video)", "channel": "Norvel", "duration": 62, "tags": ["hardstyle"]},
    "bbbbbbbbbbb": {"title": "Nessun Altro - Fuoco (Frenchcore Remix) [Free Download]", "channel": "Boh", "duration": 62},
    "ccccccccccc": {"title": "Sconosciuto - Senza Indizi", "channel": "Boh", "duration": 62},
    "ddddddddddd": {"title": "Tizio - Giostra", "channel": "Tizio", "duration": 60},
    "eeeeeeeeeee": {"title": "Caio - Anteprima", "channel": "Caio", "duration": 200},
    "fffffffffff": {"title": "Pelmo - Basso", "channel": "Pelmo - Topic", "duration": 60, "file": high},
    "ggggggggggg": {"title": "Daft Prova - Una Volta (Live)", "channel": "Fan", "duration": 62},
    "hhhhhhhhhhh": {"title": "Una Volta", "channel": "Daft Prova - Topic", "duration": 62, "tags": ["french house"]},
    "iiiiiiiiiii": {"title": "Raver - Boom", "channel": "Raver", "duration": 62, "tags": ["music", "hardtek", "party"]},
}
SITE.update({f"nebbia{n:05d}": {"title": "Meteo - Nebbia", "channel": "Boh", "duration": 50, "file": poor} for n in range(4)})
SITE.update({f"pioggia{n:04d}": {"title": "Meteo - Pioggia", "channel": "Boh", "duration": 50 + n, "file": poor} for n in range(10)})
SITE.update({
    "nebbiabuona": {"title": "Meteo - Nebbia", "channel": "Meteo - Topic", "duration": 50, "file": fine, "only": "official audio"},
    "vento000000": {"title": "Meteo - Vento", "channel": "Meteo", "duration": 50, "file": full, "format_id": "download"},
    "neve0000000": {"title": "Meteo - Neve", "channel": "Meteo", "duration": 50, "file": whole, "format_id": "download"},
    "grandine000": {"title": "Meteo - Grandine", "channel": "Meteo", "duration": 62, "file": late},
    "tempesta000": {"title": "Meteo - Tempesta", "channel": "Meteo", "duration": 50, "file": poor},
    "tempesta001": {"title": "Meteo - Tempesta", "channel": "Boh", "duration": 50, "fail": "HTTP Error 429: Too Many Requests"},
    "protetta000": {"title": "Vetro - Lastra", "channel": "Vetro", "duration": 62, "fail": "This video is DRM protected"},
    "libera00000": {"title": "Vetro - Lastra", "channel": "Boh", "duration": 62},
    "chiusa00000": {"title": "Vetro - Specchio", "channel": "Vetro", "duration": 62, "fail": "This video is DRM protected"},
    "aperta00000": {"title": "Vetro - Specchio", "channel": "Boh", "duration": 62},
    "nascosta000": {"title": "Vetro - Finestra", "channel": "Vetro - Topic", "duration": 62, "only": "official audio"},
    "lunga000000": {"title": "Vetro - Cristallo", "channel": "Vetro", "duration": 110, "file": wide},
    "rifatta0000": {"title": "Vetro - Porta (Caio Remix)", "channel": "Boh", "duration": 62},
    "diretta0000": {"title": "Vetro - Maniglia", "channel": "Vetro", "duration": 0, "is_live": True},
    "maniglia000": {"title": "Vetro - Maniglia", "channel": "Boh", "duration": 62},
    "tardi000000": {"title": "Ignoto - Arriva Dopo | Bella Etichetta", "channel": "Ignoto", "duration": 62},
    "simboli0000": {"title": 'Tizio Due - Chi? / Io: "Boh"', "channel": "Tizio Due", "duration": 62},
})
CLOUD = []                                                             # SoundCloud
MUSIC = {}                                                             # YouTube Music: titolo e indirizzo, niente altro
seen, taken = [], []


class FakeDL:
    def __init__(self, options):
        self.o = options

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def one(self, code):
        if code not in SITE:
            raise RuntimeError("Video unavailable")
        return {"id": code, "webpage_url": "https://www.youtube.com/watch?v=" + code, **SITE[code]}

    def extract_info(self, what, download=False):
        seen.append(what)
        if what.startswith(("ytsearch", "scsearch")):
            head, text = what.split(":", 1)
            words = set(text.lower().split())
            hits = [(len(words & set(s["title"].lower().split())), c) for c, s in SITE.items() if s.get("only", "") in text]
            hits = sorted((h for h in hits if h[0]), key=lambda h: -h[0])[:int(head[8:])]           # come i siti: prima i piu vicini, e non di piu
            rows = [self.one(c) for _, c in hits] if head.startswith("yt") else [s for s in CLOUD if words & set(s["title"].lower().split())]
            return {"_type": "playlist", "entries": rows}
        if "music.youtube.com/search" in what:
            return {"_type": "playlist", "entries": [{"title": t, "url": "https://music.youtube.com/watch?v=" + c} for c, t in MUSIC.items()]}
        if what.endswith("@canale"):
            return {"_type": "playlist", "title": "Canale", "entries": [{"_type": "playlist", "title": "Video", "webpage_url": what + "/videos"}]}
        if "list=" in what or what.endswith("@canale/videos"):
            return {"_type": "playlist", "title": "La mia lista", "entries": [self.one("aaaaaaaaaaa"), self.one("iiiiiiiiiii")]}
        return next(({"id": "nuvola", **s} for s in CLOUD if s["url"] == what), None) or self.one(what[-11:])

    def process_info(self, info):
        taken.append(info["id"])
        if info.get("fail"):
            raise RuntimeError(info["fail"])
        for k in range(5):
            for h in self.o["progress_hooks"]:
                h({"total_bytes": 5, "downloaded_bytes": k + 1})
            time.sleep(0.05)
        src = info.get("file", stream)
        shutil.copyfile(src, self.o["outtmpl"].replace("%(ext)s", src.rsplit(".", 1)[1]))


real_load, grab.Engine.load = grab.Engine.load, lambda self: types.SimpleNamespace(YoutubeDL=FakeDL)
discover.musicbrainz = lambda *a, **k: {"artists": []}
discover.artist_tags = lambda songs: (time.sleep(1.5), {"ignoto": ["gabber"]} if any(a == "Ignoto" for a, _ in songs) else {})[1]
data = os.path.join(work, "dati")
app = App(data, work)
app.set_up({"roots": [music]})
app.save_settings({"watch": [os.path.dirname(soul)], "auto_better": False})
app.lib.scan([music], app.settings["new_root"])


def wait():
    for _ in range(600):
        if not app.grabber.active():
            return {i["title"]: i for i in app.grabber.rows()}
        time.sleep(0.1)
    raise SystemExit("la coda non finisce")


yt = "https://youtu.be/"
# -- link e nomi
check("link riconosciuti", [grab.source(u) for u in ("https://music.youtube.com/watch?v=x", "https://m.soundcloud.com/a/b", "https://open.spotify.com/track/1", "https://youtube.com.finto.it/x", "https://example.com/a")]
      == ["youtube", "soundcloud", "spotify", None, None])
check("piu link insieme", len(grab.links("youtu.be/aaaaaaaaaaa e https://soundcloud.com/a/b\nhttps://soundcloud.com/a/b")) == 2)
check("un titolo non e un link", not grab.links("Norvel - Fuoco vol.2"))
check("pubblicita tolta dal titolo", grab.clean("Tizio - Bomba [FREE DL] - OUT NOW!", "x") == ("Tizio", "Bomba"), grab.clean("Tizio - Bomba [FREE DL] - OUT NOW!", "x"))
check("parentesi intere", grab.clean("Konnichiwa! (Creative Commons&Free Download)", "MADARA") == ("MADARA", "Konnichiwa!"))
check("titolo e artista al contrario", grab.clean("Bomba - Tizio", "Tizio") == ("Tizio", "Bomba"))
near = [grab.score({"title": "Prova", "artist": "Tizio", "seconds": 200}, {"raw": "Tizio - Prova", "channel": "Boh", "seconds": 200 + g}) for g in (0, 5, 10, 15, 20, 30, -20, 31)]
check("durata: la piu vicina vince, fino a 30 secondi resta in gioco", near[:6] == sorted(near[:6], reverse=True) and len(set(near[:6])) == 6
      and near[4] == near[6] >= 60 and near[7] is None, near)
check("parentesi inutili tolte, la versione resta", [grab.bare(x) for x in ("Bomba (feat. Tizio) [FREE DL]", "Bomba (Original Mix)", "Bomba (Caio Remix) [Official Video]", "(Intro)")]
      == ["Bomba", "Bomba", "Bomba (Caio Remix)", "(Intro)"])
try:
    app.grab({"text": "https://example.com/a"})
    check("altri siti rifiutati", False)
except ValueError as e:
    check("altri siti rifiutati", "YouTube" in str(e))

r = app.grab({"text": "https://example.com/a https://soundcloud.com/non/esiste " + yt + "aaaaaaaaaaa"})
check("un link rotto non ferma gli altri", r["of"] == 1 and r["added"] == 1 and r["failed"] == ["https://example.com/a", "https://soundcloud.com/non/esiste"] and "YouTube" in r["why"], r)

# -- download, genere, cartelle
app.grab({"text": " ".join(yt + c for c in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd", "eeeeeeeeeee", "iiiiiiiiiii", "zzzzzzzzzzz"))})
r = wait()
new = app.settings["new_root"]
check("genere dagli altri brani dell'artista", r["Fuoco"]["genre"] == "Rawstyle" and os.path.isfile(os.path.join(new, "Rawstyle", "Norvel", "Norvel - Fuoco.mp3")), r["Fuoco"]["note"])
check("un remix sta con chi lo ha fatto", sorter.guess(app.lib, app.tracks(), "Oskar V", "Tuono (Norvel Remix)")[0] == "Rawstyle" and sorter.guess(app.lib, app.tracks(), "Oskar V", "Tuono (Extended Mix)")[0] == "Hardcore & Uptempo")
check("un canale: i suoi video", len(app.grabber._flat("https://www.youtube.com/@canale", "youtube")) == 2)
remix = r.get("Fuoco (Frenchcore Remix)", {})
check("genere mai avuto: la cartella si crea da sola", remix.get("genre") == "Frenchcore" and not remix["suggest"] and os.path.isfile(os.path.join(new, "Frenchcore", "Nessun Altro", "Nessun Altro - Fuoco (Frenchcore Remix).mp3")), remix)
check("genere dalle etichette, nella cartella che c'e gia", r["Boom"]["genre"] == "Tekno", (r["Boom"]["genre"], r["Boom"]["why"]))
check("senza indizi: da ordinare", r["Senza Indizi"]["genre"] == "To Sort" and os.path.isfile(os.path.join(new, "Da ordinare", "Sconosciuto", "Sconosciuto - Senza Indizi.mp3")))
check("doppione riconosciuto", r["Giostra"]["state"] == "doppio" and r["Giostra"]["have"])
check("anteprima rifiutata", r["Anteprima"]["state"] == "scegli" and "anteprima" in r["Anteprima"]["note"], r["Anteprima"])
check("video tolto: errore chiaro", any(i["state"] == "errore" and "privato" in i["note"] for i in r.values()))
check("temporanei puliti", not [n for n in os.listdir(os.path.join(data, "temp")) if n.startswith("scarica-")] if os.path.isdir(os.path.join(data, "temp")) else True)
t = next(t for t in app.tracks() if t["title"] == "Fuoco")
check("in libreria come nuovo, qualita misurata", t["is_new"] and t["bitrate"] == 256 and r["Fuoco"]["quality"] == t["quality"], (t["bitrate"], t["quality"]))

# -- lo stesso brano da due link insieme
SITE["insieme0001"] = {"title": "Coppia - Gemelli", "channel": "Coppia", "duration": 62}
SITE["insieme0002"] = {"title": "Coppia - Gemelli", "channel": "Coppia", "duration": 62}
app.grab({"text": f"{yt}insieme0001 {yt}insieme0002"})
wait()
twins = [i for i in app.grabber.rows() if i["title"] == "Gemelli"]
check("due download dello stesso brano: una copia sola", sorted(i["state"] for i in twins) == ["doppio", "fatto"] and sum(t["title"] == "Gemelli" for t in app.tracks()) == 1 and not app.grabber.saving, twins)

# -- scaricarlo lo stesso, elenco da Spotify, ricerca
app.grab_do({"key": r["Giostra"]["key"], "do": "anyway"})
check("scarica lo stesso", wait()["Giostra"]["state"] == "fatto")
app.grab({"songs": [{"title": "Una Volta", "artist": "Daft Prova", "seconds": 61}]})
r = wait()
check("da un titolo: la copia giusta, non quella dal vivo", r["Una Volta"]["url"].endswith("hhhhhhhhhhh"), r["Una Volta"])
app.grab({"songs": [{"title": "Fuoco Lento", "artist": "Mai Sentito", "seconds": 300}]})
i = wait()["Fuoco Lento"]
others = app.grab_others({"key": i["key"]})["rows"]
check("nel dubbio sceglie l'utente", i["state"] == "scegli" and others, i["note"])
app.grab_do({"key": i["key"], "do": "pick", "url": others[0]["url"]})
check("copia scelta a mano", wait()["Fuoco Lento"]["state"] == "fatto")
check("parole: risultati da scegliere", len(app.grab({"text": "fuoco norvel"})["results"]) >= 2)
check("playlist", app.grab({"text": "https://www.youtube.com/playlist?list=PL1"})["of"] == 2)
wait()

# -- copia protetta: prova da sola quella dopo; il genere arriva anche dopo il brano
app.grab({"songs": [{"title": "Lastra", "artist": "Vetro", "seconds": 62}]})
i = wait()["Lastra"]
check("copia protetta: prende la successiva", i["state"] == "fatto" and i["url"].endswith("libera00000"), (i["state"], i["note"], i["url"]))
app.grab({"text": yt + "chiusa00000"})
i = wait()["Specchio"]
check("link protetto: lo prende da un altro canale", i["state"] == "fatto" and i["url"].endswith("aperta00000") and i["artist"] == "Vetro", (i["state"], i["note"], i["url"]))
app.grab({"songs": [{"title": n, "artist": "Vetro", "seconds": 62} for n in ("Finestra", "Cristallo", "Porta (Caio Edit)")]})
app.grab({"text": yt + "diretta0000"})
r = wait()
check("trovata con la seconda ricerca", r["Finestra"]["state"] == "fatto" and r["Finestra"]["url"].endswith("nascosta000"), r["Finestra"])
check("solo con un'altra durata: la prende e lo dice", r["Cristallo"]["url"].endswith("lunga000000") and "1:50 invece di 1:02" in r["Cristallo"]["note"], (r["Cristallo"]["state"], r["Cristallo"]["note"]))
check("edit e remix della stessa persona", r["Porta (Caio Edit)"]["state"] == "fatto", r["Porta (Caio Edit)"])
check("una diretta non diventa un altro brano", any(i["state"] == "errore" and "diretta" in i["note"] for i in app.grabber.items) and "maniglia000" not in taken)
i = app.grabber._item(r["Specchio"]["key"])                            # come li lasciava la versione di prima
app.trash_put({"id": i["id"]})
i.update(state="errore", known=True, id=None, url=yt + "chiusa00000", note="Questa copia è protetta: scegline un'altra.")
shut = app.grabber._item(r["Finestra"]["key"])
shut.update(state="fermato", note="")
app.lib.put("grab_retried", False)
check("all'apertura riprova da sola quelli bloccati", app.grabber.resume() >= 1 and wait()["Specchio"]["state"] == "fatto", i["note"])
check("quello fermato a mano resta fermo", shut["state"] == "fermato")
i.update(state="errore")
check("una volta sola", app.grabber.resume() == 0)
i.update(state="fatto")
app.grab_do({"key": shut["key"], "do": "drop"})
app.grab({"text": yt + "tardi000000 " + yt + "simboli0000"})
r = wait()
for _ in range(300):
    if not app.grabber.learning:
        break
    time.sleep(0.1)
i = next(i for i in app.grabber.rows() if i["title"] == "Arriva Dopo")
check("il genere arriva dopo: il file va da solo nella cartella giusta", i["genre"] == "Hardcore & Uptempo" and os.path.isfile(os.path.join(new, "Hardcore & Uptempo", "Ignoto", "Ignoto - Arriva Dopo.mp3")), (i["genre"], i["why"]))
hit = [(t["artist"], t["title"]) for t in app.tracks() if t["artist"] == "Tizio Due"]
check("titolo con simboli vietati nei nomi dei file", hit == [("Tizio Due", 'Chi? / Io: "Boh"')], hit)
check("il sito chiede una pausa: riconosciuto in ogni forma", [grab.explain(RuntimeError(x))[0] for x in ("Video unavailable. This content isn't available, try again later. The current session has been rate-limited by YouTube", "HTTP Error 429")] == [grab.PAUSE] * 2)

# -- tanti insieme: in ordine, tutti, e l'elenco resta leggero
order, real_take = [], app.grabber._take
app.grabber._take = lambda i, folder: (order.append(i["title"]), time.sleep(0.01), i.update(state="fatto"))
app.grab({"songs": [{"title": f"Tanti {n}", "artist": "Fila"} for n in range(300)]})
top = app.grab_list({})
wait()
rows = [i for i in app.grabber.rows() if i["title"].startswith("Tanti")]
check("300 in coda: partono dal primo e finiscono tutti", max(int(x.split()[1]) for x in order[:4]) < 8 and len(rows) == 300 and all(i["state"] == "fatto" for i in rows), (order[:3], len(rows)))
check("avanzamento", top["batch"] == 300, top["batch"])
app.grabber._take = lambda i, folder: (_ for _ in ()).throw(RuntimeError("HTTP Error 429: Too Many Requests"))
app.grab({"songs": [{"title": f"Pausa {n}", "artist": "Fila"} for n in range(20)]})
wait()
states = [i["state"] for i in app.grabber.rows() if i["title"].startswith("Pausa")]
app.grab_do({"do": "clear"})
check("togliere i finiti non cancella la coda ferma", len([i for i in app.grabber.rows() if i["title"].startswith("Pausa")]) == 20)
app.grabber._take = lambda i, folder: i.update(state="fatto")
again = app.grab_do({"do": "all-again"})["count"]
wait()
check("pausa: la coda si ferma, e riparte tutta con un pulsante", states.count("errore") <= grab.WORKERS and states.count("fermato") >= 20 - grab.WORKERS and again >= 20
      and all(i["state"] == "fatto" for i in app.grabber.rows() if i["title"].startswith("Pausa")), (states.count("errore"), states.count("fermato"), again))
app.grabber._take = real_take
app.grab_do({"do": "clear"})

# -- al massimo 240 video di YouTube in 60 minuti, contati anche dopo aver riaperto l'app
now, waits = time.time(), 0
app.grabber.asked = [now - 3000 + n for n in range(grab.HOURLY - 1)]
app.grabber._pace(yt + "a")
try:
    app.grabber._pace(yt + "b")
except grab.Later:
    waits += 1
check("oltre il limite aspetta, e il conto resta scritto", waits == 1 and len(app.grabber.asked) == len(app.lib.get("tube_asked")) == grab.HOURLY, (waits, len(app.grabber.asked)))
rapid = {"url": "https://soundcloud.com/vetro/tetto", "webpage_url": "https://soundcloud.com/vetro/tetto", "title": "Vetro - Tetto", "channel": "Vetro", "duration": 62}
SITE["tetto000000"] = {"title": "Vetro - Tetto", "channel": "Vetro - Topic", "duration": 62}
SITE["lento000000"] = {"title": "Vetro - Lento", "channel": "Vetro", "duration": 62}
CLOUD.append(rapid)
started = time.time()
app.grabber.asked = [started - 3590 + n / 1000 for n in range(grab.HOURLY)]
app.save_settings({"auto_better": True})
app.grab({"songs": [{"title": n, "artist": "Vetro", "seconds": 62} for n in ("Lento", "Tetto")]})
while app.grabber._item(next(i["key"] for i in app.grabber.items if i["title"] == "Tetto"))["state"] != "fatto" and time.time() - started < 9:
    time.sleep(0.1)
r = {i["title"]: i for i in app.grabber.rows()}
check("YouTube al limite: intanto prende da SoundCloud, chi ha solo YouTube aspetta senza fermare gli altri", r["Tetto"]["state"] == "fatto" and r["Tetto"]["url"] == rapid["url"] and r["Lento"]["state"] == "attesa", (r["Tetto"]["state"], r["Tetto"]["url"], r["Lento"]["state"], round(time.time() - started, 1)))
time.sleep(1.2)
check("e dice quando riparte", "ripresa automatica alle" in next(i["note"] for i in app.grabber.rows() if i["title"] == "Lento"))
app.save_settings({"auto_better": False})
for i in [i for i in app.grabber.items if i["better"] and i["state"] == "attesa"]:
    app.grab_do({"key": i["key"], "do": "drop"})
r = wait()
check("liberato il posto riparte da solo", r["Lento"]["state"] == "fatto" and not r["Lento"]["note"], (r["Lento"]["state"], r["Lento"]["note"]))
app.grabber.asked = []

# -- YouTube chiede una pausa su un video: un'ora senza chiedergliene altri, ma la coda non si ferma e riparte da sola
SITE["stop0000000"] = {"title": "Vetro - Stop", "channel": "Vetro", "duration": 62, "fail": "This content isn't available, try again later. The current session has been rate-limited by YouTube for up to an hour"}
CLOUD.append({**rapid, "url": "https://soundcloud.com/vetro/scala", "webpage_url": "https://soundcloud.com/vetro/scala", "title": "Vetro - Scala"})
app.grab({"songs": [{"title": "Stop", "artist": "Vetro", "seconds": 62}]})
started = time.time()
while app.grabber._room() > 0 and time.time() - started < 9:
    time.sleep(0.1)
app.save_settings({"auto_better": True})
asked = len(taken)
app.grab({"songs": [{"title": "Scala", "artist": "Vetro", "seconds": 62}]})
while next(i for i in app.grabber.items if i["title"] == "Scala" and not i["better"])["state"] != "fatto" and time.time() - started < 20:
    time.sleep(0.1)
time.sleep(1.5)
r = {i["title"]: i for i in app.grabber.rows() if not i["better"]}
check("pausa di YouTube: aspetta da solo e intanto prende il resto", r["Scala"]["state"] == "fatto" and r["Stop"]["state"] == "attesa" and "ripresa automatica" in r["Stop"]["note"] and len(taken) == asked + 1, (r["Scala"]["state"], r["Stop"]["state"], r["Stop"]["note"], len(taken) - asked))
again = library.Library(data).get("tube_asked")
check("la pausa vale anche riaprendo l'app", len(again) == grab.HOURLY, len(again))
app.save_settings({"auto_better": False})
for i in [i for i in app.grabber.items if i["better"] and i["state"] == "attesa"]:
    app.grab_do({"key": i["key"], "do": "drop"})
SITE["stop0000000"].pop("fail")
app.grabber.asked = []
r = wait()
check("finita la pausa lo scarica", r["Stop"]["state"] == "fatto" and not r["Stop"]["note"], (r["Stop"]["state"], r["Stop"]["note"]))

# -- canale automatico senza artista: si guarda la pagina, e un altro artista con lo stesso titolo non passa
SITE["senzanome00"] = {"title": "Muro Alto", "channel": "Release - Topic", "duration": 62, "artists": ["Un Altro"]}
SITE["senzanome01"] = {"title": "Muro Alto", "channel": "Release - Topic", "duration": 63, "artists": ["Mattone", "Vetro"]}
app.grab({"songs": [{"title": "Muro Alto", "artist": "Mattone", "seconds": 62}]})
i = wait()["Muro Alto"]
check("canale senza artista: riconosce quello giusto", i["state"] == "fatto" and i["url"].endswith("senzanome01"), (i["state"], i["note"], i["url"]))

# -- genere: la fonte lenta occupata non ferma quella veloce
box = library.Library(os.path.join(work, "generi"))
real_tags, real_names, asks = discover.artist_tags, discover.artist_tags_by_name, []
discover.artist_tags = lambda songs: asks.append(len(songs)) or {library.plain(a): ["hardstyle"] for a, _ in songs if a.startswith("Noto")}


def stuck(names):
    raise ValueError("occupato")


discover.artist_tags_by_name = stuck
done = [sorter.learn(box, [("Ignoto1", "a"), ("Noto1", "b")]), sorter.learn(box, [("Ignoto1", "a"), ("Noto2", "c")], slow=False)]
cache = box.get("artist_genre")
check("fonte lenta occupata: quella veloce va avanti e non ripete le domande", done == [False, False] and cache.get("noto1") and cache.get("noto2") and asks == [2, 1], (done, cache, asks))
discover.artist_tags, discover.artist_tags_by_name = real_tags, real_names

# -- scambi da due lavori insieme: non se ne perde nessuno
box = library.Library(os.path.join(work, "scambi"))
jobs = [threading.Thread(target=lambda k=k: [box.supersede(f"v{k}-{n}", f"n{k}-{n}", 0.0) or box.toggle("stay", [f"v{k}-{n}"], True) for n in range(40)]) for k in range(3)]
[j.start() for j in jobs], [j.join() for j in jobs]
check("scambi insieme: restano tutti", len(box.get("better")) == 120 and len(box.get("stay")) == 120, (len(box.get("better")), len(box.get("stay"))))

# -- copertine: "occupato" non vuol dire "non c'e", e dopo una pausa chiesta dal sito Scopri non insiste
real_deezer, real_search, asks = discover.deezer, app.grabber.search, []
disc = {"data": [{"id": 5, "title": "Copertina", "duration": 0, "preview": "x", "artist": {"name": "Tizio"}, "album": {"title": "P", "cover_medium": "c.jpg"}}]}
song_ = {"title": "Copertina", "artist": "Tizio"}


def crowded(*a, **k):
    raise OSError("occupato")


def paused(*a, **k):
    asks.append(1)
    raise ValueError(grab.PAUSE)


discover.deezer = crowded
first = app.dress({"songs": [song_]})["covers"]
discover.deezer = lambda *a, **k: disc
check("copertina: se il catalogo e occupato si richiede", first == [""] and app.dress({"songs": [song_]})["covers"] == ["c.jpg"], first)
looks = app.lib.get("looks")
for v in looks.values():
    v.update(ts=time.time() - 40 * 86400, cover="", deezer=0)
app.lib.put("looks", looks)
check("copertina: dopo un mese si ricerca", app.dress({"songs": [song_]})["covers"] == ["c.jpg"])
discover.deezer, app.grabber.search, app.grabber.quiet = (lambda *a, **k: {"data": []}), paused, 0
for n in range(5):
    app.dress({"deep": True, "songs": [{"title": f"Pezzo {n}{k}", "artist": "Boh"} for k in range(3)]})
check("copertine: dopo una pausa chiesta dal sito non insiste", 1 <= len(asks) <= 2, len(asks))
discover.deezer, app.grabber.search, app.grabber.quiet = real_deezer, real_search, 0

# -- fermare
app.grab({"text": yt + "ccccccccccc"})
app.grab_do({"do": "all-stop"})
check("fermare", bool(wait()) and app.grabber.rows()[0]["state"] in ("fermato", "doppio"), app.grabber.rows()[0]["state"])

# -- cambiare genere e nome sposta il file, il brano resta lo stesso
try:
    app.edit({"id": t["id"], "changes": {"genre": "shit", "vote": 1}})
    check("genere nuovo: prima la conferma", False)
except NewGenre as e:
    app.tidy()
    now = app._track(t["id"])
    check("genere nuovo: prima la conferma, e intanto non cambia niente", e.name == "shit" and now["path"] == t["path"] and now["genre"] == "Rawstyle" and not now.get("vote") and not os.path.exists(os.path.join(new, "shit")))
app.edit({"id": t["id"], "changes": {"genre": "hardtechno"}, "genre_ok": True})
time.sleep(1)
app.tidy()
moved = app._track(t["id"])
check("genere corretto: il file si sposta", moved["path"] == os.path.join(new, "Hard Techno", "Norvel", "Norvel - Fuoco.mp3") and os.path.isfile(moved["path"]), moved["path"])
app.rename({"id": t["id"], "artist": "Norvel", "title": "Fuoco Vero"})
check("nome corretto", app._track(t["id"])["title"] == "Fuoco Vero" and app._track(t["id"])["path"].endswith("Norvel - Fuoco Vero.mp3"))
try:
    app.rename({"id": next(x["id"] for x in app.tracks() if x["title"] == "Tuono"), "artist": "a", "title": "b"})
    check("la libreria dell'utente non si tocca", False)
except ValueError:
    check("la libreria dell'utente non si tocca", os.path.isfile(os.path.join(music, "Hardcore & Uptempo", "Oskar V - Tuono.mp3")))

# -- file finiti in Soulseek: copiati da soli, una volta sola
mine = song(os.path.join(soul, "Oskar V - Lampo.mp3"), 58, 440)
song(os.path.join(soul, "Tizio - Giostra (copia).mp3"), 60, 370, title="Giostra", artist="Tizio")
song(os.path.join(os.path.dirname(soul), "downloading", "Oskar V - A meta.mp3"), 58, 450)
song(os.path.join(soul, "altra cartella", "Oskar V - Saetta.mp3"), 57, 460, ("-b:a", "192k"))
song(os.path.join(soul, "Oskar V - Saetta.mp3"), 57, 460)
for p in (os.path.join(b, f) for b, _, fs in os.walk(os.path.dirname(soul)) for f in fs):
    os.utime(p, (time.time() - 60,) * 2)
reads, real_tracks = [], app.lib.tracks
app.lib.tracks = lambda *a, **k: (k.get("only") or reads.append(sys._getframe(1).f_code.co_name), real_tracks(*a, **k))[1]
app.tidy()
check("libreria letta una volta per giro, non per ogni file", reads.count("take") == 1 and len(reads) <= 8, reads)
app.lib.tracks = real_tracks
check("due copie nello stesso giro: ne entra una", sum(t["title"] == "Saetta" for t in app.tracks()) == 1)
there = os.path.join(new, "Hardcore & Uptempo", "Oskar V", "Oskar V - Lampo.mp3")
check("archiviato da solo", os.path.isfile(there) and os.path.isfile(mine) and not [t for t in app.tracks() if "meta" in t["title"]], app.filed)
app.trash_put({"id": next(t["id"] for t in app.tracks() if t["title"] == "Lampo")})
app.tidy()
check("se lo butti non ritorna", not os.path.exists(there))

# -- migliora
b = next(t for t in app.tracks() if t["title"] == "Basso")
app.grab_better({"ids": [b["id"]]})
i = wait()["Basso"]
spare = os.path.join(new, "Rawstyle", "Pelmo", "Pelmo - Basso.mp3")
check("copia migliore trovata: va subito tra i brani, nessuna cartella Download", i["state"] == "fatto" and os.path.isfile(spare) and not os.path.exists(os.path.join(work, "Download")), (b["quality"], i["note"]))
app.tidy()
two = [t["id"] for t in app.tracks() if t["title"] == "Basso"]
check("la copia migliore si vede accanto alla tua e aspetta te", len(two) == 2 and b["id"] in two, two)
rows = app.upgrades({"id": b["id"]})["rows"]
check("pronta da sostituire", len(rows) == 1 and rows[0]["better"], rows and rows[0].get("version"))
app.replace({"id": b["id"], "path": rows[0]["path"]})
now = [t for t in app.tracks() if t["title"] == "Basso"]
check("sostituita senza copiarla altrove", len(now) == 1 and now[0]["instead_of"] == b["id"] and now[0]["path"] == spare and not any(f for _, _, f in os.walk(app.settings["better_root"])), now)
app.restore({"id": now[0]["id"]})
check("torna a prima: si vedono di nuovo tutte e due", {t["id"] for t in app.tracks() if t["title"] == "Basso"} == set(two))
app.lib.put("stay", [])
app.grab_better({"ids": [b["id"]]})
wait()
i = app.grabber.rows()[0]
check("cercata di nuovo: non se ne scarica un'altra", "già in libreria" in i["note"] and os.listdir(os.path.dirname(spare)) == ["Pelmo - Basso.mp3"], (i["note"], os.listdir(os.path.dirname(spare))))
o = next(t for t in app.tracks() if t["title"] == "Tuono")
app.grab_better({"ids": [o["id"]]})
check("nessuna copia: lo dice e lo segna", wait()["Tuono"]["state"] == "niente" and o["id"] in app.lib.get("nofree"))


def sound(path):
    """Impronta dell'audio cosi com'e nel file, senza decodificarlo: cambia se viene ricompresso."""
    return subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-i", path, "-map", "0:a", "-c", "copy", "-f", "md5", "-"],
                          check=True, capture_output=True, creationflags=analysis.NO_WINDOW).stdout


def kept(title):
    path = os.path.join(new, "Rawstyle", "Meteo", f"Meteo - {title}.mp3")
    return path if os.path.isfile(path) else None


seen.clear(), taken.clear()
ids = {t["title"]: t["id"] for t in app.tracks() if t["artist"] == "Meteo"}
app.grab_better({"ids": [v for k, v in ids.items() if k != "Tempesta"]})
r = wait()
check("dieci risultati per sito", {w.split(":")[0] for w in seen if w[2:8] == "search"} == {"ytsearch10", "scsearch10"}, seen[:2])
i, tries = r["Nebbia (feat. Ospite)"], [c for c in taken if c.startswith("nebbia")]
check("seconda ricerca pulita: trova quella buona", i["state"] == "fatto" and len(tries) == 4 and tries[-1] == "nebbiabuona" and kept("Nebbia (feat. Ospite)")
      and "ytsearch10:Meteo Nebbia official audio" in seen, (i["note"], tries))
tries = [c for c in taken if c.startswith("pioggia")]
check("tre copie, poi altre cinque, mai due volte la stessa", r["Pioggia"]["state"] == "niente" and len(tries) == len(set(tries)) == 8 and ids["Pioggia"] in app.lib.get("nofree"), (r["Pioggia"]["note"], tries))
check("trovata subito: niente seconda ricerca", not [w for w in seen if "Vento official" in w or "Neve official" in w])
check("MP3 originale: copiato senza ricomprimerlo", kept("Vento") and sound(kept("Vento")) == sound(full), r["Vento"]["note"])
rate = upgrade.measure(kept("Neve"))["bitrate"] if kept("Neve") else 0
check("originale senza perdita: MP3 a 320", rate == 320, (rate, r["Neve"]["note"]))
rate = upgrade.measure(kept("Nebbia (feat. Ospite)"))["bitrate"] if kept("Nebbia (feat. Ospite)") else 0
check("copia normale: MP3 a 256", rate == 256, rate)
rows = app.upgrades({"id": ids["Grandine"]})["rows"]
check("12 secondi di silenzio in testa: trovata, e lo dice", r["Grandine"]["state"] == "fatto" and "dura 12 secondi in più" in r["Grandine"]["note"]
      and rows and rows[0]["version"] == "durata" and rows[0]["better"], (r["Grandine"]["note"], rows and rows[0]["version"]))
seen.clear(), taken.clear()
app.grab_better({"ids": [ids["Tempesta"]]})
for _ in range(150):
    i = next(i for i in app.grabber.rows() if i["better"] == ids["Tempesta"])
    if i["state"] == "attesa" and i["note"]:
        break
    time.sleep(0.1)
check("YouTube chiede una pausa: il confronto aspetta, niente seconda ricerca", i["state"] == "attesa" and "ripresa automatica" in i["note"] and taken == ["tempesta000", "tempesta001"]
      and not [w for w in seen if "official" in w] and ids["Tempesta"] not in app.lib.get("nofree"), (i["note"], taken))
app.grab_do({"key": i["key"], "do": "drop"})
app.grabber.asked = []

# -- nel cestino: la copia tenuta per "Migliora" e un brano a parte
def titles():
    app.tidy()
    return [t["title"] for t in app.tracks()]


def arrives(name, seconds, tone):
    os.utime(song(os.path.join(soul, name), seconds, tone), (time.time() - 60,) * 2)


arrives("Pelmo - Basso (Quarzo Remix).mp3", 66, 480)
key = app.trash_put({"id": b["id"]})["key"]
got = titles()
check("buttata: resta solo la copia che le stava accanto", got.count("Basso") == 1 and b["id"] not in [t["id"] for t in app.tracks()], got)
check("buttata: un remix e un altro brano ed entra", "Basso (Quarzo Remix)" in got, got)
app.trash_restore({"key": key})
check("ripristinata: la copia migliore si puo ancora scegliere", [r["better"] for r in app.upgrades({"id": b["id"]})["rows"]].count(True) == 1)
app.trash_put({"id": next(t["id"] for t in app.tracks() if t["path"] == spare)})
check("buttata la copia: non si ricerca da sola", b["id"] in app.lib.get("nofree") and titles().count("Basso") == 1)
real_check = upgrade.check
upgrade.check = lambda *a: (app.trash_put({"id": b["id"]}), real_check(*a))[1]
app.grab_better({"ids": [b["id"]]})
wait()
i = app.grabber.rows()[0]
upgrade.check = real_check
check("buttata durante la ricerca: niente copia nuova", not os.path.exists(spare) and i["state"] == "errore" and "Basso" not in titles(), (i["state"], i["note"]))
arrives("Pelmo - Basso.mp3", 63, 500)
check("scaricata di nuovo dopo: entra", "Basso" in titles())

# -- migliora da sola: scambia solo se e lo stesso brano e suona uguale
def of(tone, path, *codec):
    """Copie diverse della stessa registrazione. Senza `aac_pns` ffmpeg non rifa il fruscio a caso, come nella musica vera."""
    master = os.path.join(work, "sito", f"nastro{tone}.wav")
    if not os.path.isfile(master):
        song(master, 50, tone)
    subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-i", master, *codec, path], check=True, creationflags=analysis.NO_WINDOW)
    return path


def low_copy(name, tone):
    return of(tone, os.path.join(music, "Rawstyle", f"Auto - {name}.mp3"), "-af", DULL, "-b:a", "128k")


app.save_settings({"auto_better": True})
src = low_copy("Uguale", 398), low_copy("Bassi", 399), low_copy("Musica", 400), low_copy("Cartella", 401)
SITE.update({
    "autobuona00": {"title": "Auto - Uguale", "channel": "Auto", "duration": 50, "file": of(398, os.path.join(work, "sito", "a1.m4a"), "-aac_pns", "0", "-b:a", "256k")},
    "autobassi00": {"title": "Auto - Bassi", "channel": "Auto", "duration": 50, "file": of(399, os.path.join(work, "sito", "a2.m4a"), "-af", "bass=g=7:f=110,volume=-6dB", "-aac_pns", "0", "-b:a", "256k")},
    "automusica0": {"title": "Musica", "channel": "Auto - Topic", "duration": 50, "only": "mai", "file": of(400, os.path.join(work, "sito", "a3.m4a"), "-aac_pns", "0", "-b:a", "256k")},
    "autoaltro00": {"title": "Musica", "channel": "Un Altro", "duration": 50, "only": "mai", "file": fine}})
MUSIC.update({"autoaltro00": "Musica", "automusica0": "Musica"})
app.lib.scan([music, app.settings["better_root"]], new)
ids = {t["title"]: t["id"] for t in app.tracks() if t["artist"] == "Auto"}
seen.clear(), taken.clear()
app.grab_better({"ids": [ids[k] for k in ("Uguale", "Bassi", "Musica")]})
r, now = wait(), {t["title"]: t for t in app.tracks() if t["artist"] == "Auto"}
check("uguale e migliore: scambiato da solo, l'originale resta", r["Uguale"]["state"] == "fatto" and now["Uguale"]["instead_of"] == ids["Uguale"] and now["Uguale"]["quality"] in ("buona", "alta")
      and r["Uguale"]["new"] == now["Uguale"]["id"] and os.path.isfile(src[0]), (r["Uguale"]["state"], r["Uguale"]["note"]))
check("equalizzato in un altro modo: non si scambia, si propone", ids["Bassi"] in {t["id"] for t in app.tracks()} and "equalizzazione" in r["Bassi"]["note"] and kept("x") is None
      and os.path.isfile(os.path.join(new, "Rawstyle", "Auto", "Auto - Bassi.mp3")), (r["Bassi"]["state"], r["Bassi"]["note"]))
check("trovata solo su YouTube Music, senza scaricare quella di un altro", now["Musica"].get("instead_of") == ids["Musica"] and "autoaltro00" not in taken and "automusica0" in taken, (r["Musica"]["state"], r["Musica"]["note"], taken))
back = app.restore({"id": now["Uguale"]["id"]})["id"]
check("torna a prima", back == ids["Uguale"] and app._track(back)["path"] == src[0])
os.utime(of(398, os.path.join(soul, "Auto - Uguale.mp3"), "-b:a", "320k"), (time.time() - 60,) * 2)
os.utime(of(401, os.path.join(soul, "Auto - Cartella.mp3"), "-b:a", "320k"), (time.time() - 60,) * 2)
app.grab_list({"on": [ids["Cartella"]]})
app.tidy()
check("mentre lo ascolti non si cambia", app._track(ids["Cartella"])["path"] == src[3])
app.grab_list({"on": []})
app.tidy()
now = {t["title"]: t for t in app.tracks() if t["artist"] == "Auto"}
check("copia migliore arrivata nella cartella dei download: si usa da sola", now["Cartella"].get("instead_of") == ids["Cartella"], app.bettered)
check("chi e tornato a prima non viene piu cambiato da solo", now["Uguale"]["id"] == ids["Uguale"])
app.save_settings({"auto_better": False})

# -- riapertura, e dati copiati per una prova
app.grabber.items[0]["state"] = "scarico"
app.lib.put("grabs", app.grabber.items)
again = App(data, work)
check("riaperto a meta: si puo riprovare", again.grabber.items[0]["state"] == "fermato" and len(again.grabber.items) == len(app.grabber.items))
check("versione piu recente del motore", grab.Engine.number("2026.12.12") > grab.Engine.number("2026.9.30"))
outside = App(os.path.join(work, "dati"), os.path.join(work, "altrove"))
outside.tidy()
check("con dati di prova non si sposta niente", outside.tidy() is None)

# -- copia della libreria all'avvio
backup = os.path.join(data, "backup")
copies = os.listdir(backup) if os.path.isdir(backup) else []
check("copia della libreria fatta all'avvio", copies == [time.strftime("library-%Y-%m-%d.db")], copies)
if copies:
    today = os.path.join(backup, copies[0])
    db = sqlite3.connect(today)
    check("la copia si apre ed e completa", db.execute("SELECT count(*) FROM tracks").fetchone() == app.lib.db.execute("SELECT count(*) FROM tracks").fetchone())
    db.close()
    before = os.stat(today).st_mtime_ns
    App(data, work)
    check("una sola volta al giorno", os.stat(today).st_mtime_ns == before)
    os.remove(today)
    for n in range(1, 8):
        shutil.copyfile(app.lib.db.execute("PRAGMA database_list").fetchone()[2], os.path.join(backup, f"library-2025-01-0{n}.db"))
    open(os.path.join(backup, "nota mia.txt"), "w").close()
    App(data, work)
    left = sorted(os.listdir(backup))
    check("restano le ultime cinque, e i file non suoi", left == [f"library-2025-01-0{n}.db" for n in (4, 5, 6, 7)] + [os.path.basename(today), "nota mia.txt"], left)

for text, want in (("raw hardstyle", "Rawstyle"), ("Drum & Bass", "Drum & Bass"), ("tech house", "Tech House"), ("uptempo hardcore", "Hardcore & Uptempo")):
    own = sorter.mine(app.tracks())
    hit = sorter.find(text, own)
    check("etichetta " + text, hit and sorter.folder(hit[0], own) == want, hit)
# -- motore dei download mancante: lo dice chiaro, e "Aggiorna il motore" lo rimette
def failure(fn):
    try:
        fn()
        return "nessun errore"
    except Exception as e:
        return f"{type(e).__name__ if not isinstance(e, ValueError) else ''}{e}"


MISSING = "Downloader mancante: premi “Aggiorna il downloader”."
app.grabber.items[0]["state"] = "fermato"
grab.Engine.load, sys.modules["yt_dlp"] = real_load, None              # come nel programma, dove yt_dlp non c'e
app.grabber.engine = grab.Engine(data, work)
said = [failure(lambda: app.grab({"text": x})) for x in ("fuoco norvel", "https://www.youtube.com/playlist?list=PL1")] + [failure(lambda: app.grab_taste({"url": yt + "aaaaaaaaaaa"}))]
check("motore mancante: messaggio chiaro", said == [MISSING] * 3, said)
app.grab({"text": yt + "iiiiiiiiiii"})
wait()
i = app.grabber.rows()[0]
check("motore mancante: in coda c'e il pulsante per rimetterlo", i["state"] == "errore" and i["note"] == MISSING and i["stale"], (i["note"], i["stale"]))


def wheel(files):
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return box.getvalue()


wheels = {"yt_dlp-2099.1.2-py3-none-any.whl": wheel({"yt_dlp/__init__.py": "from . import version", "yt_dlp/version.py": "__version__ = '2099.1.2'"}),
          "yt_dlp_ejs-9.9.9-py3-none-any.whl": wheel({"yt_dlp_ejs/__init__.py": ""})}
listing = {n: [{"filename": n, "url": n, "digests": {"sha256": hashlib.sha256(b).hexdigest()}}] for n, b in wheels.items()}
discover.fetch = lambda url, *a: ({"urls": listing["yt_dlp_ejs-9.9.9-py3-none-any.whl"]} if "ejs" in url else
                                  {"info": {"version": "2099.1.2", "requires_dist": ["yt-dlp-ejs==9.9.9; extra == 'default'"]}, "urls": listing["yt_dlp-2099.1.2-py3-none-any.whl"]})
grab.urllib.request.urlopen = lambda url, timeout=0: io.BytesIO(wheels[url])
got = []
said = failure(lambda: got.append(app.grab_update(None)))
check("motore mancante: si rimette dal pulsante", got == [{"version": "2099.1.2", "new": True}], got or said)
print("FALLITI:", ", ".join(bad) or "nessuno")
sys.exit(bool(bad))
