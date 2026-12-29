"""Scaricatore: da un link di YouTube, SoundCloud o Spotify, o da un titolo, a un brano in ordine nella sua cartella.

L'audio arriva sempre da YouTube o SoundCloud, con yt-dlp. Da Spotify si leggono solo titolo, artista e durata:
il suo audio e protetto e non si tocca. Niente account e niente chiavi.
"""
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import analysis
import bases
import convert
import discover
import folders
import genres
import sorter
import upgrade
from exporter import clock
from library import plain, read_meta, split_artists, within

WORKERS = 4                      # quasi tutto il tempo e attesa: YouTube fa aspettare 6 secondi prima di ogni file
HEAVY = 2                        # conversioni e analisi insieme: il PC resta libero mentre suoni
LIST_MAX = 500
LONG = 3 * 3600
KEEP = 400                       # finiti che restano in elenco; errori e brani da scegliere restano tutti
HOURLY = 240                     # YouTube si ferma verso i 300 video l'ora: oltre questi si aspetta, invece di farsi fermare
QUIET = 1800                     # dopo una pausa chiesta dal sito, Scopri non cerca piu da solo per mezz'ora
HOSTS = {"youtube.com": "youtube", "youtu.be": "youtube", "youtube-nocookie.com": "youtube", "soundcloud.com": "soundcloud",
         "on.soundcloud.com": "breve", "api.soundcloud.com": "soundcloud", "api-v2.soundcloud.com": "soundcloud", "open.spotify.com": "spotify", "spotify.link": "breve", "spotify.app.link": "breve"}
PAUSE = "Il sito chiede una pausa: riprova più tardi."
CLOSED = "Download interrotto alla chiusura di Lorpbox."
ENDLESS = "È una diretta o dura più di tre ore: download non disponibile."
OFFLINE = "Connessione a Internet assente: controllala e riprova."
BUSY = ("attesa", "cerco", "scarico", "preparo")
DONE = ("fatto", "doppio", "niente")
BROWSER = {"User-Agent": "Mozilla/5.0"}
REMAKES = {"remix", "rmx", "bootleg", "flip", "edit", "mix", "rework", "refix"}       # modi diversi di dire "rifatto da"
TWISTS = REMAKES | {"live", "cover", "karaoke", "sped", "slowed", "nightcore", "8d", "reverb", "instrumental", "acapella",
          "mashup", "edit", "vip", "extended", "loop", "hour", "hours", "reaction", "tutorial", "mix", "set", "teaser", "preview", "snippet", "unreleased", "leak"}
PLAIN = {"official", "video", "audio", "lyric", "lyrics", "visualizer", "music", "hd", "hq", "4k", "out", "now", "free", "download", "dl", "ft", "feat", "x", "the", "a"}
GIFT = re.compile(r"\s*[(\[][^()\[\]]*\bfree\s*(?:dl|download)\b[^()\[\]]*[)\]]", re.I)
AD = re.compile(r"\s*[-|/*~]*\s*\b(?:free\s*(?:dl|download)|out\s+now|buy\s*=\s*free\s*\w*|click\s+buy.*)\b\W*$", re.I)


class Stopped(Exception):
    """L'utente ha fermato questo brano."""


class Later(Exception):
    """Serve YouTube, ma per quest'ora i posti sono finiti: intanto si va avanti con gli altri brani."""


class NoEngine(ValueError):
    """Manca yt-dlp: ne tra i file del programma ne tra gli aggiornamenti."""


def source(url):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    for start in ("www.", "m.", "music."):
        host = host.removeprefix(start)
    return HOSTS.get(host)


def links(text):
    """Tutti i link in quello che e stato incollato, anche senza https davanti."""
    found = re.findall(r"(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}/[^\s<>\"']+", text or "", re.I)
    return list(dict.fromkeys(u if "://" in u else "https://" + u for u in (u.rstrip(".,;:)]}") for u in found)))


def expand(url):
    """I link corti portano altrove: si segue il giro e si accetta solo se finisce su uno dei tre siti."""
    if source(url) == "breve":
        with urllib.request.urlopen(urllib.request.Request(url, headers=BROWSER), timeout=20) as r:
            url = r.geturl()
    if source(url) in (None, "breve"):
        raise ValueError("Link non supportato: usa YouTube, SoundCloud o Spotify.")
    return url


def spotify(url):
    """Titolo, artista e durata dalla pagina pubblica da incorporare: (nome della playlist, brani)."""
    m = re.search(r"/(track|album|playlist)/(\w{22})", url)
    if not m:
        raise ValueError("Link Spotify non supportato: usa un brano, un album o una playlist.")
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://open.spotify.com/embed/{m[1]}/{m[2]}", headers=BROWSER), timeout=20) as r:
            page = r.read(5_000_000).decode("utf-8", "replace")
        data = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)[1])
        e = data["props"]["pageProps"]["state"]["data"]["entity"]
    except (TypeError, KeyError, ValueError):
        raise ValueError("Contenuto Spotify non accessibile: verifica che sia pubblico.") from None

    def song(title, artist, ms):
        return {"title": title, "artist": artist, "seconds": round((ms or 0) / 1000)}
    if m[1] == "track":
        return "", [song(e.get("title") or e["name"], ", ".join(a["name"] for a in e.get("artists") or []), e.get("duration"))]
    rows = [song(t["title"], re.sub(r"\s+", " ", t.get("subtitle") or ""), t.get("duration")) for t in e.get("trackList") or []]
    return e.get("title") or e.get("name") or "Spotify", rows


def tail(title):
    """'Artista - Titolo | Hardstyle | Etichetta': (il titolo vero, quello che viene dopo la barra)."""
    first, *more = re.split(r"\s+(?:\||//)\s+|\s*｜\s*", title)
    if not more or not re.search(r"\S\s+[-–—]\s+\S", first):
        return title, []
    keep = [m for m in more if set(plain(m).split()) & TWISTS]       # "| Caio Remix" fa parte del titolo
    return " ".join([first, *(f"({m})" for m in keep)]), [m for m in more if m not in keep]


def clean(title, channel):
    """Artista e titolo da come il brano e scritto sul sito."""
    while (short := AD.sub("", convert.JUNK.sub("", GIFT.sub("", title))).strip()) and short != title:
        title = short
    artist, name = convert.split_name(tail(title)[0], channel)
    # "Titolo - Artista": se dopo il trattino c'e il nome del canale, l'ordine e al contrario.
    return (name, artist) if plain(name) == plain(channel) != plain(artist) else (artist, name)


def bare(title):
    """Il titolo senza le parentesi che non dicono la versione: via [FREE DL], (feat. X) e (Original Mix), resta (X Remix)."""
    def keep(m):
        words = set(plain(m[0]).split())
        return m[0] if words & TWISTS and words - upgrade.IGNORE else " "
    return re.sub(r"\s+", " ", re.sub(r"[(\[][^()\[\]]*[)\]]", keep, title)).strip() or title


def score(want, c):
    """Quanto il risultato `c` e proprio il brano cercato; None se e un'altra cosa."""
    text = plain(f"{c['raw']} {c['channel']}").split()
    base, extra = upgrade._parts(want["title"])
    words = base.split()
    if not words or sum(w in text for w in words) < max(1, math.ceil(len(words) * 0.8)):
        return None
    who = [plain(a).split() for a in split_artists(want["artist"])]
    who = [w for w in who if w]
    if who and not any(all(x in text for x in w) for w in who):
        return None
    points = 100
    if want.get("seconds") and c["seconds"]:
        gap = abs(want["seconds"] - c["seconds"])
        if gap > 30:
            return None
        points -= gap * 3 if gap <= 10 else 20 + gap         # da lontano pesa meno: inizio, fine o silenzio diversi
    elif c["seconds"] and not 60 <= c["seconds"] <= 900:
        points -= 50
    asked, maker = set(plain(want["title"]).split()), extra - TWISTS - {"radio", "club", "version"}
    free = REMAKES if maker and maker <= set(text) and REMAKES & set(text) else set()   # "(Tizio Edit)" e "(Tizio Remix)" sono la stessa cosa
    if maker and REMAKES & extra and not maker <= set(text):
        points -= 60                                         # il remix e di un altro
    raw = re.sub(r"\boriginal\s+(?:mix|version)\b", " ", c["raw"], flags=re.I)       # vuol dire: nessun remix
    points -= 45 * len((TWISTS & set(plain(raw).split())) - asked - free)
    more = set(upgrade._parts(clean(c["raw"], c["channel"])[1])[0].split()) - set(plain(f"{want['title']} {want['artist']} {c['channel']}").split())
    if more - PLAIN and not (want.get("seconds") and c["seconds"] and abs(want["seconds"] - c["seconds"]) <= 3):
        points -= 45                                         # "Alive Again" non e "Alive", se nemmeno la durata coincide
    points -= 45 * len((TWISTS & extra) - set(text) - free)
    if c["channel"].endswith("- Topic") or any(plain(c["channel"]) == " ".join(w) for w in who):
        points += 15
    return points + min(8, math.log10(1 + (c.get("views") or 0)))


class Engine:
    """yt-dlp: i siti cambiano spesso, quindi si aggiorna da solo a parte, senza rifare l'app."""

    def __init__(self, data_dir, home):
        self.own, self.home = folders.inner(data_dir, "engine"), home
        self.places = [os.path.join(getattr(sys, "_MEIPASS", ""), "motore"), self.own]
        self.lock, self.mod, self.used = threading.Lock(), None, []

    @staticmethod
    def number(text):
        return tuple(int(x) for x in re.findall(r"\d+", text or ""))

    def _best(self):
        found = []
        for place in self.places:
            for name in os.listdir(place) if os.path.isdir(place) else ():
                files = [os.path.join(place, name, f) for f in os.listdir(os.path.join(place, name))] if self.number(name) else []
                files = [f for f in files if f.endswith(".whl")]
                if len(files) == 2:
                    found.append((self.number(name), files))
        return max(found, default=(None, []))[1]

    def load(self):
        with self.lock:
            if not self.mod:
                self.used = self._best()
                sys.path[:0] = self.used
                try:
                    import yt_dlp
                except ImportError:
                    if self.used:
                        raise
                    raise NoEngine("Downloader mancante: premi “Aggiorna il downloader”.") from None
                self.mod = yt_dlp
            return self.mod

    def version(self):
        return self.load().version.__version__

    def options(self, **more):
        found = bases.engine(self.home)
        node = found[1] if found else shutil.which("node")
        return {"quiet": True, "no_warnings": True, "noprogress": True, "logger": Quiet(), "fixup": "never", "socket_timeout": 20,
                "cachedir": os.path.join(self.own, "cache"), "ffmpeg_location": analysis.ffmpeg_exe(), "playlistend": LIST_MAX,
                "js_runtimes": {"node": {"path": node}} if node else {}, **more}

    def ask(self, what, **more):
        with self.load().YoutubeDL(self.options(**more)) as y:
            return y.extract_info(what, download=False)

    def update(self):
        """Versione nuova da PyPI, controllata con la sua impronta."""
        try:
            now = self.version()
        except NoEngine:
            now = ""                                         # non c'e: qualsiasi versione va bene
        info = discover.fetch("https://pypi.org/pypi/yt-dlp/json")
        new = info["info"]["version"]
        if self.number(new) <= self.number(now):
            return {"version": now, "new": False}
        need = next((m[1] for r in info["info"]["requires_dist"] or [] if (m := re.match(r"yt-dlp-ejs==([\d.]+)", r))), None)
        if not need:
            raise ValueError("Nuova versione del downloader non compatibile: aggiorna Lorpbox.")
        part = os.path.join(self.own, "arrivo")
        shutil.rmtree(part, ignore_errors=True)
        os.makedirs(part)
        for files in (info["urls"], discover.fetch(f"https://pypi.org/pypi/yt-dlp-ejs/{need}/json")["urls"]):
            f = next(f for f in files if f["filename"].endswith("-py3-none-any.whl"))
            with urllib.request.urlopen(f["url"], timeout=60) as r:
                blob = r.read(50_000_000)
            if hashlib.sha256(blob).hexdigest() != f["digests"]["sha256"]:
                raise ValueError("File ricevuto danneggiato: riprova.")
            with open(os.path.join(part, os.path.basename(f["filename"])), "wb") as out:
                out.write(blob)
        there = os.path.join(self.own, new)
        shutil.rmtree(there, ignore_errors=True)
        os.replace(part, there)
        with self.lock:
            sys.path[:] = [p for p in sys.path if p not in self.used]
            for name in [n for n in sys.modules if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
                del sys.modules[name]
            self.mod = None
        for name in os.listdir(self.own):
            if self.number(name) and name != new:
                shutil.rmtree(os.path.join(self.own, name), ignore_errors=True)
        return {"version": self.version(), "new": True}


class Quiet:
    def debug(self, _):
        pass
    info = warning = error = debug


def explain(e):
    """Il motivo in parole semplici; (testo, forse basta aggiornare il motore)."""
    if isinstance(e, NoEngine):
        return str(e), True
    text = re.sub(r"\x1b\[[\d;]*m", "", str(e))
    if text in (PAUSE, OFFLINE):
        return text, False
    for words, say in (
            (("confirm your age", "age-restricted"), "Il video richiede un account YouTube: scegli un'altra versione."),
            (("not a bot", "HTTP Error 429", "Too Many Requests", "rate-limited", "try again later"), PAUSE),
            (("Private video", "private", "removed", "unavailable", "404", "not available"), "Il brano è privato, rimosso o non disponibile nel tuo Paese."),
            (("DRM",), "Versione protetta: scegline un'altra."),
            (("getaddrinfo", "timed out", "Connection", "unreachable"), OFFLINE)):
        if any(w in text for w in words):
            return say, False
    return "Il sito è stato modificato: aggiorna il downloader e riprova.", True


class Grabber:
    SHOW = ("key", "url", "source", "title", "artist", "seconds", "cover", "state", "note", "stale", "progress", "genre", "why", "suggest", "list",
            "id", "better", "new", "have", "quality", "cutoff")

    def __init__(self, app):
        self.app, self.lib = app, app.lib
        self.engine = Engine(app.data_dir, app.home)
        self.lock, self.threads, self.stamp = threading.RLock(), 0, 0
        self.heavy, self.down, self.asked, self.quiet = threading.Semaphore(HEAVY), 0, [], 0.0
        self.landing, self.saving = threading.Condition(), []            # i brani che si stanno mettendo in libreria adesso
        self.learning, self.rest, self.asks, self.ended, self.batch = False, 0.0, 0, 0, 0
        self.temp = folders.inner(app.data_dir, "temp")
        for name in os.listdir(self.temp) if os.path.isdir(self.temp) else ():
            if name.startswith(("scarica-", "assaggio")):
                shutil.rmtree(os.path.join(self.temp, name), ignore_errors=True)
        self.asked = [x for x in self.lib.get("tube_asked", []) if x <= time.time()]
        self.tastes = {}
        self.items = self.lib.get("grabs", [])
        for i in self.items:
            i.setdefault("others", [])
            i["genre"] = genres.canon(i["genre"], self.lib.unsorted())
            if i["state"] in BUSY:
                i.update(state="fermato", note=CLOSED)

    # -- elenco ---------------------------------------------------------------
    def rows(self):
        better = self.lib.get("better", {})

        def now(tid):                                        # il brano scaricato, anche se nel frattempo e stato migliorato
            while tid in better:
                tid = better[tid]["new"]
            return tid
        with self.lock:
            return [{**{k: i.get(k) for k in self.SHOW}, "id": now(i.get("id"))} for i in self.items]

    def resume(self):
        """All'apertura riparte da sola la coda rimasta a meta. Una volta sola riprova anche quelli che la versione di prima non sapeva trovare altrove."""
        old = not self.lib.get("grab_retried")
        with self.lock:
            rows = [i for i in self.items if i["state"] in ("fermato", "errore") and i["note"] in (CLOSED, PAUSE, OFFLINE, "Lorpbox è stato chiuso a metà.") or old and i["state"] in ("errore", "scegli") and not i["better"]]
            for i in rows:
                i.update(state="attesa", note="", progress=0, retried=False)
        self.lib.put("grab_retried", True)
        if rows:
            self._save()
            self.learn()
            self._go()
        return len(rows)

    def active(self):
        with self.lock:
            return sum(i["state"] in BUSY for i in self.items)

    def _save(self):
        with self.lock:
            old = {id(i) for i in [i for i in self.items if i["state"] in DONE][KEEP:]}
            self.items = [i for i in self.items if id(i) not in old]
            self.lib.put("grabs", [{k: v for k, v in i.items() if k != "others"} for i in self.items])

    def _item(self, key):
        i = next((i for i in self.items if i["key"] == key), None)
        if not i:
            raise ValueError("Questo download non è più in elenco.")
        return i

    def add(self, songs, genre="", force=False, low=False):
        """`songs`: titolo e artista (e link, se c'e gia). Quelli gia in coda non si ripetono. `low`: solo quando non c'e altro da fare."""
        added = []
        with self.lock:
            busy = {tuple(i.get("asked") or (i["url"], plain(i["title"]), plain(i["artist"]), i.get("better"))) for i in self.items if i["state"] in BUSY}
            for s in songs:
                i = {"key": secrets.token_urlsafe(9), "url": "", "title": "", "artist": "", "seconds": 0, "cover": "", "source": "", "list": "", "better": None,
                     **s, "chosen": genre, "genre": genre, "force": force, "known": bool(s.get("title") and not s.get("url")), "state": "attesa",
                     "note": "", "progress": 0, "others": [], "id": None, "new": None, "low": low, "ts": time.time()}
                name = (i["url"], plain(i["title"]), plain(i["artist"]), i["better"])
                if name not in busy:
                    busy.add(name)
                    i["asked"] = name                        # mentre si scarica indirizzo e titolo cambiano
                    added.append(i)
            self.items = added + self.items
        self._save()
        self.learn()
        self._go()
        return len(added)

    def open(self, text, genre=""):
        """Link: vanno in coda. Parole: si cercano e sceglie l'utente."""
        text = (text or "").strip()
        if not text:
            raise ValueError("Incolla un link o inserisci artista e titolo.")
        urls = links(text)
        if not urls:
            return {"results": self.search(text[:200])}
        songs, note, failed, first = [], "", [], None
        for link in urls[:50]:
            try:
                rows, said = self._link(link)
            except Exception as e:                           # uno solo che non va non ferma gli altri
                first = first or e
                failed.append(link)
                continue
            songs += rows
            note = said or note
        if first and not songs:
            raise first
        return {"added": self.add(songs, genre), "of": len(songs), "note": note, "failed": failed, "why": str(first) if isinstance(first, ValueError) else explain(first)[0] if first else ""}

    def _link(self, url):
        """I brani di un link, e un avviso se non sono tutti."""
        url = expand(url)
        kind = source(url)
        if kind == "spotify":
            name, rows = spotify(url)
            if not rows:
                raise ValueError("In questa playlist non ci sono brani.")
            return [{**r, "source": "spotify", "list": name} for r in rows[:LIST_MAX]], "Spotify mostra solo i primi 100 brani di una playlist." if len(rows) == 100 else ""
        code = convert.video_id(url)
        if code:
            return [{"url": "https://www.youtube.com/watch?v=" + code, "source": kind}], ""
        rows = self._flat(url, kind)
        return rows, f"Aggiunti i primi {LIST_MAX} brani della playlist." if len(rows) == LIST_MAX else ""

    def _flat(self, url, kind, deep=False):
        """Un brano solo, oppure tutti quelli della playlist."""
        try:
            r = self.engine.ask(url, extract_flat="in_playlist", ignore_no_formats_error=True)       # di una copia protetta serve il titolo
        except Exception as e:
            raise ValueError(explain(e)[0]) from None
        if r.get("_type") != "playlist":
            return [{"url": r.get("webpage_url") or url, "source": kind, **self._brief(r)}]
        name = r.get("title") or "Playlist"
        out, inside = [], ""
        for n, e in enumerate((r.get("entries") or [])[:LIST_MAX]):
            link = e.get("webpage_url") or e.get("url") or ""
            inside = inside or e.get("_type") == "playlist" and source(link) == kind and link
            if source(link) == kind and e.get("_type") != "playlist":
                out.append({"url": link, "source": kind, "list": name, **(self._brief(e) if e.get("title") else {"title": f"Brano {n + 1}", "blank": True})})
        if not out and inside and inside != url and not deep:
            return self._flat(inside, kind, True)            # un canale: i suoi video sono un elenco dentro l'elenco
        if not out:
            raise ValueError("In questa playlist non ci sono brani pubblici.")
        return out

    def _brief(self, e):
        channel = e.get("channel") or e.get("uploader") or ""
        artist, title = clean(e.get("title") or "", channel)
        if e.get("track") and e.get("artist") and (" - " not in (e.get("title") or "") or plain(e["track"]) == plain(e["title"])):
            artist, title = e["artist"], e["track"]
        pics = [t["url"] for t in e.get("thumbnails") or [] if str(t.get("url", "")).startswith("https://")]
        return {"title": title, "artist": artist, "seconds": round(e.get("duration") or 0), "cover": pics[min(len(pics) - 1, 3)] if pics else ""}

    def search(self, words, each=10, strict=False, sites=("ytsearch", "scsearch")):
        """Le stesse parole su YouTube e SoundCloud insieme. `strict`: se uno dei due chiede una pausa ci si ferma."""
        def one(kind):
            r = self.engine.ask(f"{kind}{each}:{words}", extract_flat="in_playlist")
            return [{"url": e.get("webpage_url") or e.get("url"), "source": "youtube" if kind == "ytsearch" else "soundcloud", "raw": e.get("title") or "",
                     "channel": e.get("channel") or e.get("uploader") or "", "views": e.get("view_count") or 0, **self._brief(e)}
                    for e in r.get("entries") or [] if e.get("title") and source(e.get("webpage_url") or e.get("url") or "")]
        self.engine.load()
        out, errors = [], []
        with ThreadPoolExecutor(2) as ex:
            for job in [ex.submit(one, k) for k in sites]:
                try:
                    out.append(job.result())
                except Exception as e:
                    errors.append(e)
        said = [explain(e)[0] for e in errors]
        if len(errors) == len(sites) or strict and PAUSE in said:
            raise ValueError(PAUSE if PAUSE in said else said[0])
        out = out or [[]]
        rows = [r for pair in zip(*[o + [None] * (each - len(o)) for o in out]) for r in pair if r]
        return [r for r in rows if r["seconds"] <= LONG]

    def music(self, title, artist):
        """YouTube Music, solo le canzoni: l'elenco da titolo e indirizzo, chi la suona si controlla prima di scaricarla."""
        words = urllib.parse.quote_plus(f"{artist} {bare(title)}".strip())
        try:
            rows = self.engine.ask(f"https://music.youtube.com/search?q={words}#songs", extract_flat="in_playlist", playlistend=8).get("entries") or []
        except Exception as e:
            if explain(e)[0] == PAUSE:
                raise
            return []
        return [{"url": "https://www.youtube.com/watch?v=" + code, "source": "youtube", "raw": e["title"], "title": e["title"], "channel": artist, "artist": artist,
                 "views": 0, "seconds": 0, "cover": "", "blind": True}
                for e in rows if e.get("title") and (code := convert.video_id(e.get("url") or "")) and upgrade._parts(e["title"])[0] == upgrade._parts(title)[0]]

    # -- comandi --------------------------------------------------------------
    def act(self, key, do, url=None):
        with self.lock:
            i = self._item(key)
            busy = i["state"] in BUSY
            if do == "stop":
                if i["state"] == "attesa":
                    i.update(state="fermato", note="")
                elif busy:
                    i["halt"] = True
            elif do == "drop":
                if busy:
                    i["halt"] = True
                self.items.remove(i)
            elif busy:
                raise ValueError("Download in corso: attendi la fine o interrompilo.")
            elif do == "again":
                i.update(state="attesa", note="", progress=0, retried=False)
            elif do == "anyway":
                i.update(state="attesa", note="", progress=0, force=True)
            elif do == "pick":
                if not any(o["url"] == url for o in i["others"]):
                    raise ValueError("Scegli una delle versioni in elenco.")
                old = self.lib.newest(i.get("id"))
                if old and self.lib.path_of(old) and os.path.isfile(self.lib.path_of(old)):
                    self.app.trash_put({"id": old})                          # quella sbagliata si puo ancora ripescare
                i.update(url=url, state="attesa", note="", progress=0, force=True, id=None, source=source(url))
        self._save()
        self._go()
        return {}

    def stop_all(self):
        with self.lock:
            busy = [i for i in self.items if i["state"] in BUSY]
            for i in busy:
                i.update(state="fermato", note="") if i["state"] == "attesa" else i.update(halt=True)
        self._save()
        self._count()
        return {"count": len(busy)}

    def again_all(self):
        """Riprende tutti quelli fermati o non riusciti, nell'ordine di prima."""
        with self.lock:
            rows = [i for i in self.items if i["state"] in ("fermato", "errore")]
            for i in rows:
                i.update(state="attesa", note="", progress=0, retried=False)
        self._save()
        self.learn()
        self._go()
        return {"count": len(rows)}

    def clear(self, halted=False):
        """Toglie dall'elenco quelli finiti, o con `halted` quelli fermi: i brani restano in libreria."""
        with self.lock:
            self.items = [i for i in self.items if i["state"] not in (("fermato", "errore") if halted else DONE)]
        self._save()
        return {}

    def others(self, key):
        i = self._item(key)
        if not i["others"]:
            i["others"] = [r for r in self.search(f"{i['artist']} {i['title']}".strip()) if r["url"] != i["url"]]
            self._save()
        return {"rows": i["others"]}

    def taste(self, url):
        """Mezzo minuto di una copia, da ascoltare prima di sceglierla."""
        if source(url) not in ("youtube", "soundcloud"):
            raise ValueError("Anteprima disponibile solo per YouTube e SoundCloud.")
        key = next((k for k, u in self.tastes.items() if u == url), None)
        if not key:
            key, folder = secrets.token_hex(6), os.path.join(self.temp, "assaggio")
            os.makedirs(folder, exist_ok=True)
            def cut():
                try:
                    self._pace(url)
                except Later:
                    raise ValueError(self._when()) from None
                i = self.engine.ask(url, format="worstaudio[abr>=48]/bestaudio/best", noplaylist=True)
                time.sleep(min(10, max(0, (i.get("available_at") or 0) - time.time())))          # l'attesa che chiede il sito
                head = "".join(f"{k}: {v}\r\n" for k, v in (i.get("http_headers") or {}).items())
                return subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-nostdin", "-y", "-headers", head, "-ss", str(int((i.get("duration") or 0) * 0.35)),
                                       "-t", "30", "-i", i["url"], "-vn", "-b:a", "128k", os.path.join(folder, key + ".mp3")],
                                      timeout=30, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=analysis.NO_WINDOW).returncode
            try:
                if cut() and cut():                          # a volte il primo indirizzo non risponde: se ne chiede un altro
                    raise OSError
            except ValueError:
                raise
            except (OSError, KeyError, subprocess.SubprocessError):
                raise ValueError("Anteprima non disponibile per questa versione: scaricala per ascoltarla.") from None
            except Exception as e:
                if explain(e)[0] == PAUSE and source(url) == "youtube":
                    self._shut()
                raise ValueError(explain(e)[0]) from None
            self.tastes[key] = url
        return {"audio": "assaggio-" + key}

    def taste_file(self, key):
        return os.path.join(self.temp, "assaggio", key + ".mp3") if key in self.tastes else None

    def update(self):
        if self.active():
            raise ValueError("Download in corso: aggiorna al termine.")
        return self.engine.update()

    # -- lavoro ---------------------------------------------------------------
    def _count(self):
        """Quanti ne ha finiti e quanti sono in tutto, da quando la coda e ripartita."""
        with self.lock:
            busy = self.active()
            self.ended = self.ended if busy else 0
            self.batch = self.ended + busy if busy else 0

    def _go(self):
        self._count()
        with self.lock:
            waiting = sum(i["state"] == "attesa" for i in self.items)
            for _ in range(min(WORKERS - self.threads, waiting)):
                self.threads += 1
                threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            with self.lock:
                ready, room = [i for i in self.items if i["state"] == "attesa"], self._room()
                if not ready or self.lib.stop.is_set():
                    self.threads -= 1
                    return
                # Nell'ordine in cui sono stati chiesti; le ricerche di copie migliori fatte da sola dopo tutto il resto.
                i = min((i for i in ready if room > (8 if i["better"] else 0 if i.get("tube") else -HOURLY)), key=lambda i: (bool(i.get("low")), i["ts"]), default=None)
                if i:
                    i.update(state="cerco", halt=False, stale=False, tube=False, note="")
                for x in () if i else ready:
                    x["note"] = x["note"] or self._when()
            if not i:
                self.lib.stop.wait(1)
                continue
            folder, again, later = os.path.join(self.temp, "scarica-" + i["key"]), False, False
            try:
                os.makedirs(folder, exist_ok=True)
                self._improve(i, folder) if i["better"] else self._take(i, folder)
                self.down = 0
            except Stopped:
                i.update(state="fermato", note="")
            except Later:
                later = True
            except Exception as e:
                note, stale = explain(e)
                if isinstance(e, ValueError) and str(e) not in (PAUSE, OFFLINE):
                    i.update(state="scegli" if i["others"] and not i["url"] else "errore", note=str(e), stale=isinstance(e, NoEngine))
                    continue
                self.down = self.down + 1 if note == OFFLINE else 0
                if note == OFFLINE and not i.get("retried") and self.down < 4:
                    time.sleep(3)
                    again = True
                else:
                    i.update(state="errore", note=note, stale=stale)
                if note == PAUSE:
                    self.quiet = time.time() + QUIET
                if note == PAUSE or self.down >= 4:          # insistere peggiora: si ferma tutta la coda
                    with self.lock:
                        for x in self.items:
                            if x["state"] == "attesa":
                                x.update(state="fermato", note=note)
            finally:
                shutil.rmtree(folder, ignore_errors=True)
                if again or later:                           # solo adesso: un altro lavoro puo prenderlo subito
                    i.update(state="fermato" if i.get("halt") else "attesa", note="", progress=0, retried=again or i.get("retried"), tube=later)
                self.stamp += i["state"] == "fatto"
                with self.lock:
                    self.ended += i["state"] not in BUSY
                self._save()
                self._count()

    def _alive(self, i):
        if i.get("halt"):
            raise Stopped

    def _room(self):
        """Quanti video si possono ancora chiedere a YouTube in quest'ora."""
        with self.lock:
            self.asked = [x for x in self.asked if x > time.time() - 3600]
            return HOURLY - len(self.asked)

    def _when(self):
        start = self.asked[-HOURLY] if len(self.asked) >= HOURLY else self.asked[0]
        return f"Limite di YouTube raggiunto, circa 300 video all'ora: ripresa automatica alle {time.strftime('%H:%M', time.localtime(start + 3660))}."

    def _pace(self, url):
        """Al massimo `HOURLY` video in 60 minuti, contati anche se l'app si riapre: senza un account YouTube ne accetta circa 300."""
        if source(url) != "youtube":
            return
        with self.lock:
            if self._room() <= 0:
                raise Later
            self.asked.append(time.time())
            self.lib.put("tube_asked", self.asked)

    def _shut(self):
        """YouTube ha chiesto una pausa: per un'ora non gli si chiedono altri video, il resto della coda va avanti."""
        with self.lock:
            self.asked = [time.time()] * HOURLY
            self.lib.put("tube_asked", self.asked)
        self.quiet = time.time() + QUIET

    # -- genere ---------------------------------------------------------------
    def learn(self):
        """Chiede in sottofondo i generi degli artisti che non si conoscono, tutti insieme: i download non aspettano."""
        with self.lock:
            self.asks += 1
            if self.learning:
                return
            self.learning = True
        threading.Thread(target=self._learn_loop, daemon=True).start()

    def _learn_loop(self):
        failed, before = 0, None
        while True:
            slow = time.time() >= self.rest                  # MusicBrainz e lento e spesso occupato: non deve fermare ListenBrainz
            try:
                with self.lock:
                    asks = self.asks
                    songs = [(i["artist"], i["title"]) for i in self.items if i["state"] in BUSY and i["title"] and not i["better"] and not i["chosen"]]
                songs = sorter.unknown(self.lib, songs + [(t["artist"], t["title"]) for t in sorter.unsorted(self.lib, self.app.tracks())])
                ok = not songs or sorter.learn(self.lib, songs, slow)
                self.settle()
            except Exception:
                songs, ok = [], False
            if slow:
                failed = 0 if ok else failed + 1
                self.rest = 0.0 if ok else time.time() + (15 * failed if failed < 5 else 600)      # occupato: se ne riparla piu tardi
            with self.lock:
                if asks == self.asks and (ok and (not songs or songs == before) or self.rest > time.time() + 100):
                    self.learning = False
                    return
            before = songs
            while time.time() < self.rest and asks == self.asks:
                if self.lib.stop.wait(1):
                    return

    def settle(self):
        """I brani rimasti da ordinare prima che arrivasse il genere vanno nella loro cartella."""
        if not self.app.real:
            return                                           # dati copiati per una prova: le cartelle vere non si toccano
        done, wish = sorter.settle(self.lib, self.app.settings["new_root"])
        self.app.wish = wish
        with self.lock:
            for i in self.items if done or wish else ():
                if i["id"] in done:
                    i["genre"], i["why"], i["suggest"] = *done[i["id"]], ""
                    self.stamp += 1
                elif i["id"] in wish and i.get("suggest") != wish[i["id"]]:
                    i["suggest"] = wish[i["id"]]
                    self.stamp += 1

    def _rate(self, i, r):
        """Punti di una copia. I canali automatici "Release - Topic" non dicono chi suona: se titolo e durata sono quelli, si guarda la pagina."""
        points = score(i, r)
        if points is None and r["channel"].endswith("- Topic") and i["seconds"] and abs(r["seconds"] - i["seconds"]) <= 3:
            r["blind"] = True
            points = min(60, score({**i, "artist": ""}, r) or 0)
        return points or 0

    def _match(self, i):
        """Le copie da provare, dalla migliore: prima quelle sicure, poi una ricerca piu larga, poi lo stesso brano con un'altra durata."""
        if self._room() <= 0:                                # intanto SoundCloud, solo se e proprio lui: la copia migliore si cerca dopo in sottofondo
            i["state"] = "cerco"
            if self.app.settings["auto_better"] and i["seconds"]:
                rows = self.search(f"{i['artist']} {i['title']}".strip(), strict=True, sites=("scsearch",))
                yield from sorted((r for r in rows if (score(i, r) or 0) >= 100), key=lambda r: -score(i, r))
            raise Later
        found, given = {}, set()
        for step in range(3):
            self._alive(i)
            i["state"] = "cerco"
            if step == 0:
                rows = self.search(f"{i['artist']} {i['title']}".strip(), strict=True)
            elif step == 1:
                first = (split_artists(i["artist"]) or [""])[0]
                rows = self.search(f"{first} {bare(i['title'])} official audio".strip(), strict=True) + self.music(i["title"], i["artist"])
            else:
                rows = []
            for r in rows:
                found.setdefault(r["url"], r)
            # A pari merito YouTube: i suoi acuti arrivano a 20 kHz, su SoundCloud si fermano a 16.
            points = [s + 10 * (s >= 60 and r["source"] == "youtube") for r in found.values() for s in [self._rate(i, r)]]
            best = sorted(((p, -n, r) for n, (p, r) in enumerate(zip(points, found.values()))), key=lambda x: x[:2], reverse=True)
            i["others"] = [r for _, _, r in best if not r.get("blind")]
            if step < 2:
                rows = [r for p, _, r in best if p >= 60 and r["url"] not in given][:4]
            else:
                span = i["seconds"] if i["seconds"] >= 60 else 0
                rows = [r for r in i["others"] if r["url"] not in given and (score({**i, "seconds": 0}, r) or 0) >= 60 and (not span or 0.6 * span <= r["seconds"] <= 3 * span)]
                rows = sorted(rows, key=lambda r: abs(r["seconds"] - span) if span else 0)[:3]
            for r in rows:
                given.add(r["url"])
                yield r

    def _real(self, i, info):
        """Le righe di YouTube Music non dicono chi suona: si guarda la pagina del brano."""
        return (score(i, {"raw": f"{info.get('title') or ''} {' '.join(info.get('artists') or [])}", "channel": info.get("channel") or "", "seconds": info.get("duration") or 0}) or 0) >= 60

    def _fetch(self, i, url, folder, low=0.0, high=1.0):
        """Scarica l'audio migliore, senza convertirlo."""
        def hook(d):
            self._alive(i)
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            part = (d.get("downloaded_bytes") or 0) / total if total else (d.get("fragment_index") or 0) / (d.get("fragment_count") or 1)
            i["progress"] = round(low + (high - low) * min(1, part), 3)
        options = self.engine.options(format="bestaudio[audio_channels<=?2][format_id!$=drc]/bestaudio/best", outtmpl=os.path.join(folder, "audio.%(ext)s"),
                                      noplaylist=True, progress_hooks=[hook])
        self._pace(url)
        try:
            with self.engine.load().YoutubeDL(options) as y:
                info = y.extract_info(url, download=False)
                if info.get("is_live") or (info.get("duration") or 0) > LONG:
                    raise ValueError(ENDLESS)
                yield info
                self._alive(i)
                y.process_info(info)
        except Exception as e:
            if source(url) != "youtube" or explain(e)[0] != PAUSE:
                raise
            self._shut()
            raise Later from None
        raw = [os.path.join(folder, n) for n in os.listdir(folder) if n.startswith("audio.") and not n.endswith((".part", ".ytdl"))]
        if not raw:
            raise ValueError("Audio non ricevuto dal sito: riprova o scegli un'altra versione.")
        yield raw[0]

    def _mp3(self, i, raw, folder, artist, title, genre, cover, rate="256k"):
        """MP3 con titolo, artista, genere e copertina; se e gia un MP3 non si comprime una seconda volta."""
        i["state"] = "preparo"
        self._alive(i)
        path = convert.run(raw, os.path.join(folder, "pronto"), artist, title, "" if sorter.vague(genre) else genre, "mp3", ("-map_metadata", "-1", "-c:a", "libmp3lame", "-b:a", rate, "-id3v2_version", "3"))
        picture = cover if isinstance(cover, bytes) else self._cover(cover, folder)
        if picture:
            from mutagen.id3 import APIC, ID3
            tags = ID3(path)
            tags.add(APIC(encoding=3, mime="image/png" if picture[:4] == b"\x89PNG" else "image/jpeg", type=3, desc="", data=picture))
            tags.save(v2_version=3)
        return path

    @staticmethod
    def _cover(url, folder):
        """Copertina quadrata e leggera; se manca non importa."""
        if not str(url or "").startswith("https://"):
            return None
        src, out = os.path.join(folder, "foto"), os.path.join(folder, "foto.jpg")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=BROWSER), timeout=15) as r, open(src, "wb") as f:
                f.write(r.read(8_000_000))
            subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-nostdin", "-y", "-i", src, "-frames:v", "1", "-vf",
                            "crop='min(iw,ih)':'min(iw,ih)',scale='min(500,iw)':-2", "-q:v", "4", out],
                           check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=analysis.NO_WINDOW)
            with open(out, "rb") as f:
                return f.read()
        except (OSError, subprocess.CalledProcessError):
            return None

    def _take(self, i, folder):
        twin = None if i["force"] or not i["title"] or not i["seconds"] else sorter.twin(self.app.tracks(), i["title"], i["artist"], i["seconds"])
        if twin:
            i.update(state="doppio", have=twin["id"], note="Brano già in libreria.")
            return
        if i["known"] and not i["force"]:
            i["url"] = ""                                    # l'aveva scelta l'app, non tu: si sceglie di nuovo
        first, tried, say = {k: i[k] for k in ("url", "source", "cover", "seconds")}, set(), ""

        def attempt(r):
            here = os.path.join(folder, str(len(tried)))
            os.makedirs(here)
            tried.add(r["url"])
            i.update(url=r["url"], source=i["source"] or r["source"], cover=i["cover"] or r["cover"], seconds=i["seconds"] or r["seconds"], progress=0)
            try:
                self._copy(i, here, r.get("blind"))
                return ""
            except (Stopped, NoEngine, Later):
                i.update(first)
                raise
            except Exception as e:
                said = explain(e)[0] if not isinstance(e, ValueError) else str(e)
                read = r["url"] == first["url"] and "anteprima" not in said       # la durata del tuo link serve a trovarne un'altra uguale
                i.update({k: first[k] or i[k] if k == "cover" or k == "seconds" and read else first[k] for k in first})
                if said in (PAUSE, OFFLINE):
                    raise
                return said
        if i["url"]:
            say = attempt({"url": i["url"], "source": i["source"], "cover": "", "seconds": 0})
            if not say:
                return
            if say == ENDLESS:
                raise ValueError(say)
            if not i["title"] or i.get("blank"):
                try:
                    i.update({"blank": False, **{k: v for k, v in self._brief(self.engine.ask(i["url"], noplaylist=True, ignore_no_formats_error=True)).items() if v}})
                except Exception:
                    raise ValueError(say) from None          # tolta: non si sa nemmeno che brano era
            i["known"] = True                                # titolo e artista restano quelli del tuo link
        for r in self._match(i):                             # protetta, tolta o solo un'anteprima: si prova la copia dopo
            if r["url"] in tried:
                continue
            wrong = attempt(r)
            if not wrong:
                gap = r["seconds"] - (first["seconds"] or i["seconds"])
                if r["seconds"] and abs(gap) > 30:
                    i["note"] = f"Dura {clock(r['seconds'])} invece di {clock(r['seconds'] - gap)}: unica versione trovata. Per cambiarla, apri Altre versioni."
                return
            say = say if r.get("blind") else wrong
        if not i["others"]:
            raise ValueError("Brano non trovato su YouTube e SoundCloud.")
        i["url"] = "" if i["known"] and not i["force"] else i["url"]
        raise ValueError(f"{say.split(': ')[0].rstrip('.')}. Nessun'altra versione adatta: scegline una dall'elenco." if say else "Nessuna corrispondenza certa: scegli la versione dall'elenco.")

    def _copy(self, i, folder, blind=False):
        """Scarica proprio la copia in `i["url"]` e la mette in libreria."""
        app = self.app
        i["state"] = "scarico"
        work = self._fetch(i, i["url"], folder)
        info = next(work)
        if str(info.get("format_id") or "").endswith("preview"):
            raise ValueError("Disponibile solo un'anteprima del brano: scegli un'altra versione.")
        if blind and not self._real(i, info):
            raise ValueError("Brano diverso da quello richiesto.")
        brief = self._brief(info)
        if not i["known"]:
            i.update({k: v for k, v in brief.items() if v and k != "cover"}, blank=False)
        i["cover"] = i["cover"] or info.get("thumbnail") or ""
        twin = None if i["force"] else sorter.twin(app.tracks(), i["title"], i["artist"], brief["seconds"])
        if twin:
            i.update(state="doppio", have=twin["id"], note="Brano già in libreria.")
            return
        if not i["chosen"] and sorter.unknown(self.lib, [(i["artist"], i["title"])]):
            self.learn()                                     # intanto che arriva l'audio
        raw = next(work)
        i["state"] = "preparo"
        with self.heavy:
            tags = [*(str(t) for t in info.get("tags") or []), *tail(info.get("title") or "")[1]]
            genre, why, i["suggest"] = (i["chosen"], "scelto da te", "") if i["chosen"] else sorter.choose(
                self.lib, app.settings["new_root"], app.tracks(), i["artist"], i["title"], info.get("genre") or i.get("hint") or "", tags, online=False, fresh=True)
            ready = self._mp3(i, raw, folder, i["artist"], i["title"], genre, info.get("thumbnail") or i["cover"])
            seconds = read_meta(ready, folder)["duration"]
            if brief["seconds"] and seconds < brief["seconds"] * 0.9 - 2:
                raise ValueError("Disponibile solo un'anteprima del brano: scegli un'altra versione.")
            self._alive(i)
            mine = {"title": i["title"], "artist": i["artist"], "duration": seconds, "is_fx": False, "error": ""}
            with self.landing:                               # lo stesso brano da due link: il secondo aspetta e poi si accorge del primo
                while not i["force"] and sorter.twin(self.saving, i["title"], i["artist"], seconds):
                    self.landing.wait(1)
                    self._alive(i)
                twin = None if i["force"] else sorter.twin(app.tracks(), i["title"], i["artist"], seconds)
                if twin:
                    i.update(state="doppio", have=twin["id"], note="Brano già in libreria.")
                    return
                self.saving.append(mine)
            try:
                root = app.settings["new_root"]
                path = sorter.put(ready, *folders.spot(self.lib, root, genre, i["artist"], i["title"]), ".mp3")
                tid = self.lib.add_file(path, root)
            finally:
                with self.landing:
                    self.saving = [s for s in self.saving if s is not mine]
                    self.landing.notify_all()
        t = next((t for t in app.tracks() if t["id"] == tid), None)
        better = self.lib.newest(tid) if tid else None
        if not t and better != tid:                          # identico a quello che avevi prima di migliorarlo
            os.remove(path)
            i.update(state="doppio", have=better, note="Brano già in libreria.")
            return
        if not t or t["error"]:
            raise ValueError("File scaricato non leggibile: riprova o scegli un'altra versione.")
        sorter.remember(self.lib, t, i["artist"], i["title"])
        if not i["chosen"] and self.lib.shelf:
            self.lib.shelf.auto(tid, {"site": [x for x in (info.get("genre") or i.get("hint"), *tags[:15]) if x]})
            app.tagger.wake.set()
        i.update(state="fatto", id=tid, genre=genre, why=why, quality=t["quality"], cutoff=t["cutoff"], progress=1, note="")
        if sorter.vague(genre) and not i["chosen"]:
            sorter.wait_genre(self.lib, tid)
            self.settle()                                    # il genere puo essere arrivato mentre si convertiva
        app.found_wanted(sorter.song_name(i["artist"], i["title"]))
        if app.settings["auto_better"] and upgrade.improvable(t):
            self.add([{"title": t["title"], "artist": t["artist"], "seconds": round(t["duration"]), "better": tid, "cover": i["cover"]}], low=True)

    def _improve(self, i, folder):
        """Cerca una copia migliore, la confronta da sola con la tua (colpi, durata, spettro, equalizzazione) e la mette al suo posto.

        Tre copie da YouTube e SoundCloud; se non bastano, altre cinque con una ricerca piu pulita e con YouTube Music.
        """
        if not any(x["id"] == i["better"] for x in self.app.tracks()):
            with self.lock:                                  # buttato o gia sostituito: non c'e piu niente da migliorare
                self.items = [x for x in self.items if x is not i]
            return
        if i["better"] in self.lib.get("stay", []):
            i.update(state="niente", progress=1, note="Hai ripristinato l'originale: non viene più cambiato da solo.")
            return
        t, auto = self.app._track(i["better"]), self.app.settings["auto_better"]
        if any(x["id"] == t["id"] for x, _ in self.app._kept(self.app.tracks())):
            i.update(state="fatto", progress=1, note="Copia di qualità superiore già in libreria: ascoltala e sostituisci.")
            return
        found, tried, failed, best, spare = {}, 0, None, None, None
        with self.lock:
            done = {x["url"] for x in self.items if t["id"] in (x.get("id"), x.get("new")) and x["url"]}      # la copia da cui viene il tuo file
        good = lambda hit: hit and (not auto or upgrade.RANK[hit[2]["quality"]] >= 2)
        for words, most in ((f"{i['artist']} {i['title']}", 3), (f"{i['artist']} {bare(i['title'])} official audio", 5)):
            self._alive(i)
            i.update(state="cerco", progress=0)
            for r in self.search(words.strip(), strict=True) + (self.music(i["title"], i["artist"]) if most == 5 else []):
                found.setdefault(r["url"], r)
            rows = [(self._rate(i, r), r) for url, r in found.items() if url not in done]
            rows, used = [r for s, r in sorted(rows, key=lambda x: -x[0]) if s >= 60][:most + 3], 0
            for r in rows:
                if used == most or good(best):
                    break
                done.add(r["url"])
                i.update(state="scarico", url=r["url"], cover=i["cover"] or r["cover"])
                here = os.path.join(folder, str(len(done)))
                os.makedirs(here)
                try:
                    work = self._fetch(i, r["url"], here, used / most, (used + 1) / most)
                    info = next(work)
                    if r.get("blind") and not self._real(i, info):
                        continue
                    # "download" e l'originale che l'artista lascia scaricare su SoundCloud, spesso senza perdita.
                    original = info.get("format_id") == "download"
                    if r["source"] == "soundcloud" and not original and t["cutoff"] > 15500:
                        tried += 1                               # li gli acuti si fermano a 16 kHz: inutile scaricarla
                        continue
                    used += 1
                    raw = next(work)
                    with self.heavy:
                        self._alive(i)
                        res = upgrade.check(self.lib, t, raw)
                    tried += 1
                except (Stopped, Later):
                    raise
                except Exception as e:
                    if explain(e)[0] in (PAUSE, OFFLINE):
                        raise                                    # niente seconda ricerca: si ferma tutta la coda
                    failed = e
                    continue
                hit = (raw, original, res, r)
                if res["sure"] if auto else res["better"] and res["version"] == "uguale":
                    best = hit if not best or res["cutoff"] > best[2]["cutoff"] else best
                elif res["better"] and res["version"] != "diversa":
                    spare = spare or hit                         # stesso brano, ma dura o suona in un altro modo: decide l'utente
            if good(best) or spare and not auto:
                break
        if (best and auto and self._use(i, t, folder, *best)) or ((spare if auto else best or spare) and self._keep(i, t, folder, *(spare if auto else best or spare))):
            return
        if failed and not tried:
            raise failed                                         # non ha potuto provare: non vuol dire che non esista
        self.app.set_nofree(t["id"], True)
        i.update(state="niente", progress=1, note=f"{'1 copia verificata' if tried == 1 else f'{tried} copie verificate'}: nessuna di qualità superiore." if tried else "Nessun'altra copia di questa versione trovata.")

    def _ready(self, i, t, folder, raw, original, res, r):
        """Solo la copia scelta diventa un MP3, con la copertina che avevi. None se comprimendola perde quello che aveva in piu."""
        with self.heavy:
            path = self._mp3(i, raw, folder, t["artist"], t["title"], t["genre"], self.app.cover(t["id"]) or r["cover"], "320k" if original else "256k")
            now = upgrade.measure(path)
        res.update({k: now[k] for k in ("cutoff", "quality", "inflated", "bitrate")})
        return path if upgrade.gains(t, now) else None

    def _use(self, i, t, folder, raw, original, res, r):
        """La copia e lo stesso brano e suona uguale, solo meglio: prende il posto della tua, che resta dov'e."""
        ready = self._ready(i, t, folder, raw, original, res, r)
        if not ready:
            return False
        new = None
        while not new:
            while self.app.playing(t["id"]):
                self._alive(i)
                i["note"] = "Pronta: la sostituzione avviene al termine dell'ascolto."
                time.sleep(1)
            with self.heavy:
                self._alive(i)
                if not self.app.playing(t["id"]):            # puo essere partito mentre si aspettava il turno
                    new = self.app.swap(t, ready, res)
        khz = [f"{x / 1000:.1f}".replace(".", ",") for x in (t["cutoff"], res["cutoff"])]
        i.update(state="fatto", new=new, quality=res["quality"], cutoff=res["cutoff"], progress=1, note=f"Stesso suono, frequenze da {khz[0]} a {khz[1]} kHz.")
        return True

    def _keep(self, i, t, folder, raw, original, res, r):
        """Migliore ma non identica: entra tra i brani accanto alla tua, e lo scambio lo decide l'utente."""
        ready = self._ready(i, t, folder, raw, original, res, r)
        if not ready:
            return False
        if not any(x["id"] == t["id"] for x in self.app.tracks()):
            raise ValueError("Il brano non è più in libreria.")
        root = self.app.settings["new_root"]
        path = sorter.put(ready, *folders.spot(self.lib, root, t["genre"], t["artist"], t["title"]), ".mp3")
        new = self.lib.add_file(path, root)
        if not new or os.path.normcase(self.lib.path_of(new)) != os.path.normcase(path):      # questa copia c'e gia, identica
            os.remove(path)
            folders.prune(os.path.dirname(path), root)
            return False
        if self.lib.shelf:
            self.lib.shelf.copy(t["id"], new)
        mine = self.lib.user_data(t["id"])                  # con la tua accanto il nome del file finisce in "(2)", il titolo no
        self.lib.edit(new, {"artist": t["artist"], "title": t["title"], **({"genre": mine["genre"]} if "genre" in mine else {})})
        if t["id"] in self.lib.get("waiting", []):
            sorter.wait_genre(self.lib, new)
        with self.lib.lock:
            self.lib.put("kept", {**self.lib.get("kept", {}), new: t["id"]})
        self.app.set_nofree(t["id"], False)
        gap = round(res["seconds"] - t["duration"])
        but = f", ma dura {abs(gap)} secondi in {'più' if gap > 0 else 'meno'}" if res["version"] != "uguale" else f", ma {res['why']}" if res["why"] else ""
        i.update(state="fatto", quality=res["quality"], cutoff=res["cutoff"], progress=1, note=f"Copia di qualità superiore trovata{but}: ascoltala e sostituisci.")
        return True
