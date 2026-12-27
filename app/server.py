"""Server locale: risponde solo a questo PC e solo all'interfaccia dell'app."""
import glob
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import mutagen

import analysis
import bases
import convert
import discover
import exporter
import genres
import grab as grabs
import lang
import library
import planner
import sorter
import trash
import upgrade
from taste import Taste

VERSION = "1.0"          # la legge anche strumenti/installatore.ps1
WEB = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "web")
PLAYABLE = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav",
            ".flac": "audio/flac", ".ogg": "audio/ogg", ".opus": "audio/ogg"}


class App:
    def __init__(self, data_dir, home):
        self.data_dir = data_dir
        self.lib = library.Library(data_dir)
        self.lib.backup(os.path.join(data_dir, "backup"))    # prima che qualcosa la cambi
        self.token = secrets.token_urlsafe(24)
        self.pick_folder = self.pick_file = self.pick_media = None            # impostate dalla finestra
        self.live_window = None
        self.export_state = {"running": False}
        self.lock = threading.Lock()
        defaults = {"roots": [], "new_root": os.path.join(home, "Musica nuova"),
                    "out_root": os.path.join(home, "Scalette"), "seeds": [], "listens_on": False,
                    "listens_user": "", "names": "dj", "format": "auto",
                    "level": True, "rekordbox": False, "mix": False,
                    "better_root": os.path.join(home, "Versioni migliori"), "watch": [],
                    "free_via": "app", "paid": False, "soulseek": "", "auto_sort": True, "auto_better": True, "widths": {}, "theme": "auto", "lang": lang.system()}
        saved = self.lib.get("settings", {})
        self.settings = {**defaults, **{k: v for k, v in saved.items() if k in defaults}}
        self.lang_chosen = "lang" in saved          # finche non la scegli, la lingua segue Windows
        lang.use(self.settings["lang"])
        self.download_root = os.path.join(home, "Download")
        self.torrent_root = os.path.join(self.download_root, "Torrent")
        self.checked, self.by_hand = {}, set()     # confronti gia fatti; file scelti a mano
        self.measured = {}                         # qualita dei file scaricati
        self.media = {}                            # file scelti da convertire
        self.check_lock, self.hear_lock, self.swap_lock, self.rescan = threading.Lock(), threading.Lock(), threading.Lock(), False
        self.exact_lock = threading.Lock()
        self.home, self.bases, self.base_lock = home, {}, threading.Lock()    # basi di prova, non ancora salvate
        self._follow_home(home)
        for old in glob.glob(os.path.join(glob.escape(os.path.join(data_dir, "temporanei")), "base-*")):
            os.remove(old)                                   # prove dell'ultima volta, mai salvate
        for kind in ("*.mp3", "*.wav"):
            for old in glob.glob(os.path.join(glob.escape(os.path.join(data_dir, "ascolto")), kind)):
                os.remove(old)
        self.lib.skip = os.path.join(home, "Cestino")
        self.trash = trash.Trash(self.lib, self.lib.skip)
        self.expired = self.trash.expire()                   # uscite da sole dal cestino, da dire una volta
        self.grabber = grabs.Grabber(self)
        self.filed, self.tidy_lock = [], threading.Lock()    # brani archiviati da soli, da dire una volta
        self.bettered, self.on_air = [], (0.0, set())        # brani migliorati da soli; brani che stai ascoltando
        if self.lib.get("nofree_of") != 2:                   # con YouTube Music e lo scambio automatico vale la pena ricercarli
            self.lib.put("nofree", [])
            self.lib.put("nofree_of", 2)

    # -- archivio automatico --------------------------------------------------
    def keep_tidy(self, pause=12):
        """Mentre l'app e aperta: copia i brani finiti nelle cartelle dei download e tiene ogni genere nella sua cartella."""
        def loop():
            while not self.lib.stop.wait(pause):
                try:
                    self.tidy()
                except Exception:
                    continue                                 # disco staccato o file occupato: ci riprova dopo
        threading.Thread(target=loop, daemon=True).start()

    def resume(self):
        if library.within(self.data_dir, self.home):         # con dati copiati per una prova non si scarica niente da soli
            self.grabber.resume()

    def tidy(self):
        if not library.within(self.data_dir, self.home):
            return                                           # dati copiati per una prova: le cartelle vere non si toccano
        if self.lib.status["running"] or not self.tidy_lock.acquire(blocking=False):
            return
        try:
            if self.settings["auto_sort"]:
                self.filed += sorter.take(self.lib, self._files(windows=False), self.settings["new_root"], self.lib.get("wanted", []))
            if self.settings["auto_better"]:
                try:
                    self._better_files()
                except (OSError, ValueError):
                    pass                                     # un file che non va non deve fermare il resto dell'archivio
            sorter.tidy(self.lib, self.settings["new_root"])
            waiting = sorter.unsorted(self.lib, self.tracks())
            if waiting:
                self.grabber.settle()
            if sorter.unknown(self.lib, [(t["artist"], t["title"]) for t in waiting]):
                self.grabber.learn()
        finally:
            self.tidy_lock.release()

    def _better_files(self):
        """Nelle cartelle dei download c'e una copia migliore dello stesso brano, e suona uguale: si usa da sola."""
        stay, tracks = set(self.lib.get("stay", [])), self.tracks()
        files = [f for f in discover.list_downloads(self._files(windows=False), tracks, []) if not f["have"]]
        for t in tracks if files else ():
            if t["id"] in stay or not upgrade.improvable(t):
                continue
            rows = [r for r in (self._check(t, f["path"]) for f in upgrade.candidates(t, files)) if r.get("sure")]
            if rows and not self.playing(t["id"]):
                best = max(rows, key=lambda r: r["cutoff"])
                self.swap(t, best["path"], best)
                self.bettered.append(t["title"])

    def playing(self, tid):
        """L'interfaccia dice cosa sta suonando: quel file non si cambia sotto le orecchie."""
        return time.time() - self.on_air[0] < 15 and tid in self.on_air[1]

    def rename(self, body):
        t = self._track(body["id"])
        sorter.rename(self.lib, t, self.settings["new_root"], body.get("artist") or "", body.get("title") or "")
        return {}

    # -- scaricatore ------------------------------------------------------------
    def grab(self, body):
        """Un link o un titolo scritto dall'utente; oppure un brano preciso scelto in un elenco dell'app."""
        genre = (body.get("genre") or "").strip()
        if body.get("songs"):
            songs = [{"title": s["title"].strip()[:200], "artist": (s.get("artist") or "").strip()[:200], "seconds": s.get("seconds") or 0, "hint": s.get("hint") or "",
                      **({k: s.get(k) or "" for k in ("url", "source", "cover")} if grabs.source(s.get("url") or "") in ("youtube", "soundcloud") else {})}
                     for s in body["songs"][:grabs.LIST_MAX] if (s.get("title") or "").strip()]
            return {"added": self.grabber.add(songs, genre), "of": len(songs)}
        return self.grabber.open(body.get("text"), genre)

    def grab_better(self, body):
        """Cerca copie migliori dei brani indicati: in coda, una dopo l'altra."""
        by = {t["id"]: t for t in self.tracks()}
        if len(body["ids"]) == 1:                            # chiesto proprio per questo: il "torna a prima" di una volta non conta piu
            self.lib.toggle("stay", body["ids"], False)
        stay = self.lib.get("stay", [])
        songs = [{"title": t["title"], "artist": t["artist"], "seconds": round(t["duration"]), "better": t["id"], "genre": t["genre"]}
                 for t in (by.get(i) for i in body["ids"]) if t and t["id"] not in stay]
        return {"added": self.grabber.add(songs, low=len(songs) > 1)}

    def grab_list(self, body):
        self.on_air = (time.time(), set(body.get("on") or []))
        filed, self.filed = self.filed, []
        bettered, self.bettered = self.bettered, []
        return {"rows": self.grabber.rows(), "active": self.grabber.active(), "batch": self.grabber.batch, "stamp": self.grabber.stamp, "filed": filed, "bettered": bettered}

    def grab_do(self, body):
        do = body["do"]
        if do == "all-stop":
            return self.grabber.stop_all()
        if do == "all-again":
            return self.grabber.again_all()
        if do == "clear":
            return self.grabber.clear()
        if do == "clear-stopped":
            return self.grabber.clear(True)
        return self.grabber.act(body["key"], do, body.get("url"))

    def grab_others(self, body):
        return self.grabber.others(body["key"])

    def grab_taste(self, body):
        return self.grabber.taste(body["url"])

    def grab_update(self, _):
        return self.grabber.update()

    def found_wanted(self, name):
        """Il brano e arrivato: esce da "Da cercare"."""
        with self.lock:
            self.lib.put("wanted", [w for w in self.lib.get("wanted", []) if not discover.fits(w, name)])

    def _follow_home(self, home):
        """Se la cartella dell'app cambia nome o disco, i percorsi al suo interno la seguono."""
        if not library.within(self.data_dir, home):
            return
        before = self.lib.get("home")
        if not before and os.path.basename(self.settings["new_root"]) == "Musica nuova":
            before = os.path.dirname(self.settings["new_root"])
        if before and os.path.normcase(before) != os.path.normcase(home):
            def move(p):
                return home + p[len(before):] if library.within(p, before) else p
            changes = {k: move(self.settings[k]) for k in ("new_root", "out_root", "better_root")}
            changes.update({k: [move(p) for p in self.settings[k]] for k in ("roots", "watch")})
            self.lib.move_home(before, home)
            self.lib.put("better_old", [move(p) for p in self.lib.get("better_old", [])])
            self.lib.put("trash", [{**r, "files": [{**f, "from": move(f["from"]), "root": move(f["root"])} for f in r["files"]]} for r in self.lib.get("trash", [])])
            self.lib.put("sorted", [os.path.normcase(move(k)) for k in self.lib.get("sorted", [])])
            self.save_settings(changes)
        self.lib.put("home", home)

    def save_settings(self, changes):
        for k, v in changes.items():
            if k in self.settings and type(v) is type(self.settings[k]):
                self.settings[k] = v
        self.lang_chosen = self.lang_chosen or "lang" in changes
        self.lib.put("settings", {k: v for k, v in self.settings.items() if k != "lang" or self.lang_chosen})

    def tracks(self, full=False):
        return self.lib.tracks(self.settings["new_root"], full)

    def taste(self, tracks):
        listens = self.lib.get("listens", {}) if self.settings["listens_on"] else {}
        return Taste(tracks, self.lib.events(), self.settings["seeds"], listens)

    # -- risposte -----------------------------------------------------------
    def state(self, _):
        tracks = self.tracks()
        taste, nofree = self.taste(tracks), {*self.lib.get("nofree", []), *self.lib.get("stay", [])}
        for t in tracks:
            t["taste"] = round(taste.score(t), 2)
            t["nofree"] = t["id"] in nofree
            t.pop("path")
        return {"tracks": tracks, "settings": self.settings, "scan": self.lib.status, "sets": self.lib.sets(),
                "taste": {"artists": taste.top_artists(12), "genres": taste.top_genres(), "signals": taste.signals},
                "listens": len(self.lib.get("listens", {})), "desktop": bool(self.pick_folder),
                "wanted": self.lib.get("wanted", []), "genres": genres.catalogue(),
                "downloads": discover.downloads_folder(), "download_root": self.download_root,
                "qbittorrent": bool(discover.qbittorrent_exe()),
                "soulseek": discover.soulseek_exe(self.home, self.settings["soulseek"]),
                "offers": {k: self._offer(v["rows"]) for k, v in self.lib.get("offers", {}).items()},
                "draft": self.lib.get("draft"), "trash": len(self.lib.get("trash", [])), "expired": self._expired()}

    def _expired(self):
        gone, self.expired = self.expired + self.trash.expire(), []
        return gone

    # -- cestino ------------------------------------------------------------
    def _roots(self):
        return [*self.settings["roots"], self.settings["better_root"], *self.lib.get("better_old", []), self.settings["new_root"]]

    def trash_list(self, _):
        self.expired += self.trash.expire()
        return {"rows": self.trash.items(), "days": trash.DAYS, "folder": self.trash.folder}

    def _calm(self):
        if self.lib.status["running"]:
            raise ValueError("Analisi della libreria in corso: riprova al termine.")

    def trash_put(self, body):
        self._calm()
        t = self._track(body["id"])
        sorter.forget(self.lib, t, self._files(windows=False))
        r = self.trash.put(t, self._roots())
        return {"key": r["key"], "title": r["title"], "count": len(r["files"])}

    def trash_restore(self, body):
        self._calm()
        return {"title": self.trash.restore(body["key"], self.settings["roots"], self.settings["new_root"])["title"]}

    def trash_erase(self, body):
        """Definitivo: solo le voci che l'utente ha confermato, una per una o tutte quelle che vedeva."""
        self._calm()
        for key in body["keys"]:
            self.trash.erase(key)
        return {"count": len(body["keys"])}

    # -- convertitore -----------------------------------------------------------
    def media_pick(self, _):
        """File scelti dall'utente: si convertono solo questi."""
        rows = []
        for path in (self.pick_media() if self.pick_media else None) or []:
            path = os.path.abspath(path)
            try:
                info = convert.look(path)
            except (ValueError, OSError) as e:
                rows.append({"name": os.path.basename(path), "error": str(e)})
                continue
            key = secrets.token_urlsafe(9)
            self.media[key] = path
            rows.append({**info, "key": key, "genre": info["genre"] or discover.guess_genre(f"{info['artist']} - {info['title']}", self.tracks())})
        return {"rows": rows}

    def _media(self, key):
        path = self.media.get(key)
        if not path or not os.path.isfile(path):
            raise ValueError("File non trovato: selezionalo di nuovo.")
        return path

    def media_measure(self, body):
        path = self._media(body["key"])
        with self.check_lock:
            return convert.measure(path)

    def media_convert(self, body):
        path = convert.run(self._media(body["key"]), self.settings["new_root"], body.get("artist", ""), body["title"],
                           (body.get("genre") or "").strip(), body.get("format", "mp3"))
        tid = self.lib.add_file(path, self.settings["new_root"])
        if not tid:
            raise ValueError("Impossibile leggere il file convertito.")
        return {"id": tid}

    def scan(self, _):
        self.rescan = True                                   # se una lettura e in corso, ne parte un'altra appena finisce
        if self.lib.status["running"]:
            return {}
        for k in ("new_root", "better_root"):
            os.makedirs(self.settings[k], exist_ok=True)

        def go():
            while self.rescan and not self.lib.stop.is_set():
                self.rescan = False
                if not self.lib.scan(self.settings["roots"] + [self.settings["better_root"], *self.lib.get("better_old", [])], self.settings["new_root"]):
                    return
        job = threading.Thread(target=go, daemon=True)
        job.start()
        for _ in range(100):                                 # l'interfaccia chiede subito a che punto e
            if self.lib.status["running"] or not job.is_alive():
                break
            time.sleep(0.01)
        return {}

    def _planner(self, body):
        tracks = self.tracks(full=True)
        params = planner.public(body.get("params", {}))
        self.lib.follow(body.get("seq"))
        self.lib.follow(body.get("params", {}).get("locked"))
        return planner.Planner(tracks, params, self.taste(tracks))

    def plan(self, body):
        p = self._planner(body)
        return {"rows": p.build(), "warnings": p.warnings, "range": [p.lo, p.hi], "pool": len(p.pool)}

    def describe(self, body):
        p = self._planner(body)
        return {"rows": p.describe(body["seq"]), "range": [p.lo, p.hi]}

    def alternatives(self, body):
        p = self._planner(body)
        return {"ids": p.alternatives(body["seq"], int(body["index"]))}

    def arrange(self, body):
        p = self._planner(body)
        return {"rows": p.arrange(body["seq"]), "range": [p.lo, p.hi]}

    def match(self, body):
        p = self._planner({})
        if body["id"] not in p.all:
            raise ValueError("Brano non trovato.")
        return {"rows": p.matches(body["id"])}

    def pair(self, body):
        """Due brani di fila, per ascoltare il passaggio senza toccare la scaletta."""
        return {"rows": self._planner(body).describe([{"id": body["a"]}, {"id": body["b"]}])}

    GRID = ("bpm", "first_beat", "bar", "phrase", "bar_conf", "cues")

    def edit(self, body):
        c, body["id"] = body["changes"], self.lib.newest(body["id"])
        if body.get("reset"):
            c = {k: None for k in (*self.GRID, "camelot")}
        if c.get("bpm") is not None:
            c["bpm"] = min(10000.0, max(0.0, float(c["bpm"])))
            path = self.lib.path_of(body["id"])
            # Con un altro BPM cambiano anche battiti, battute e drop.
            if 20 <= c["bpm"] <= 400 and path and os.path.isfile(path):
                c.update(analysis.regrid(path, c["bpm"], bool(body.get("tap"))))
        if "shift" in c:
            t = next(x for x in self.tracks() if x["id"] == body["id"])
            move, only_bar = float(c.pop("shift")), c.pop("only_bar", False)
            for k in ("bar", "phrase") if only_bar else ("first_beat", "bar", "phrase"):
                c[k] = round(t.get(k, t.get("first_beat", 0)) + move, 3)
        if c.get("camelot"):
            k = planner.parse_key(c["camelot"])
            if not k:
                raise ValueError("Tonalità non valida: usa per esempio 5A o 10B.")
            c["camelot"] = f"{k[0]}{k[1]}"
        if "format" in c and not exporter.valid_format(c["format"]):
            raise ValueError("Formato non valido.")
        self.lib.edit(body["id"], c)
        if "genre" in c:
            threading.Thread(target=self.tidy, daemon=True).start()      # il file va nella cartella del genere nuovo
        t = next((x for x in self.tracks() if x["id"] == body["id"]), {})
        keep = (*self.GRID, "camelot", "fixed_bpm", "fixed_key", "vote", "genre")
        return {"track": {k: t[k] for k in keep if k in t}}

    def event(self, body):
        self.lib.event(body["id"], body["kind"])
        return {}

    def draft(self, body):
        with self.lib.lock:
            self.lib.follow(body.get("rows"))
            self.lib.put("draft", {k: body.get(k) for k in ("rows", "name", "setId", "params")})
        return {}

    def set_save(self, body):
        name = exporter.clean_name(body["name"])[:80]
        self.lib.follow(body["body"].get("rows"))
        return {"id": self.lib.save_set(name, body["body"], body.get("id")), "sets": self.lib.sets()}

    def set_delete(self, body):
        self.lib.delete_set(int(body["id"]))
        return {"sets": self.lib.sets()}

    def estimate(self, body):
        by = {t["id"]: t for t in self.tracks()}
        rows = [r for r in self.lib.follow(body["rows"]) if r["id"] in by]
        size = exporter.estimate([by[r["id"]] for r in rows],
                                 [r.get("format") or self.settings["format"] for r in rows])
        if self.settings["mix"] and rows:
            size += int(40_000 * (rows[-1]["at"] + rows[-1]["play"]))
        base = self.settings["out_root"]
        while base and not os.path.exists(base) and os.path.dirname(base) != base:
            base = os.path.dirname(base)
        return {"size": size, "free": shutil.disk_usage(base).free}

    def export(self, body):
        with self.lock:
            if self.export_state["running"]:
                raise ValueError("Un'esportazione è già in corso.")
            self.export_state = {"running": True, "done": 0, "total": len(body["rows"]), "current": ""}
        by = {t["id"]: t for t in self.tracks()}
        name = exporter.clean_name(body["name"])
        self.lib.follow(body["rows"])

        def progress(done, total, current):
            self.export_state.update(done=done, total=total, current=current)

        def work():
            try:
                res = exporter.export(body["rows"], by, name, self.settings["out_root"],
                                      self.settings["roots"] + [self.settings["new_root"], self.settings["better_root"],
                                                                self.download_root],
                                      self.settings["names"], self.settings["format"], progress,
                                      self.settings["rekordbox"], self.settings["mix"], self.settings["level"])
                for r in body["rows"]:
                    self.lib.event(r["id"], "exported")
                self.export_state = {"running": False, "result": res}
            except Exception as e:
                self.export_state = {"running": False, "error": str(e)}
        threading.Thread(target=work, daemon=True).start()
        return {}

    def progress(self, _):
        return {"scan": self.lib.status, "export": self.export_state}

    THEMES = {"auto": "light dark", "light": "light", "dark": "dark"}    # colori dell'interfaccia, come li vuole il CSS

    def set_settings(self, body):
        for k in ("new_root", "out_root", "better_root"):
            if k in body and not os.path.isabs(body[k]):
                raise ValueError("Inserisci il percorso completo della cartella.")
        for k in ("roots", "watch"):
            if k in body:
                body[k] = [os.path.abspath(r) for r in body[k] if r.strip()]
                for r in body[k]:
                    if not os.path.isdir(r):
                        raise ValueError(f"Cartella non trovata: {r}")
        if "roots" in body:                                  # una cartella dentro un'altra cambierebbe genere ai brani a ogni lettura
            uniq = list({os.path.normcase(r): r for r in body["roots"]}.values())
            body["roots"] = [r for r in uniq if not any(r is not o and library.within(r, o) for o in uniq)]
        now = {**self.settings, **body}
        moved = any(k in body and body[k] != self.settings[k] for k in ("roots", "new_root", "better_root"))
        for k, what in (("new_root", "dei brani nuovi"), ("better_root", "delle versioni migliori")):
            other = now["better_root" if k == "new_root" else "new_root"]
            if moved and any(library.within(now[k], r) or library.within(r, now[k]) for r in [*now["roots"], other]):
                raise ValueError(f"La cartella {what} deve essere separata dalle altre cartelle musicali.")
        slsk = body.get("soulseek")
        if slsk and not (os.path.isabs(slsk) and os.path.basename(slsk).lower() == "soulseekqt.exe" and os.path.isfile(slsk)):
            raise ValueError("Soulseek: inserisci il percorso completo di SoulseekQt.exe o lascia il campo vuoto.")
        if body.get("free_via", "app") not in ("app", "qbittorrent", "browser"):
            raise ValueError("Scelta non valida.")
        if body.get("theme", "auto") not in self.THEMES or body.get("lang", "it") not in lang.LANGS:
            raise ValueError("Scelta non valida.")
        if now["better_root"] != self.settings["better_root"] and os.path.isdir(self.settings["better_root"]):
            self.lib.toggle("better_old", [self.settings["better_root"]], True)      # le versioni gia messe li restano in uso
        self.save_settings(body)
        lang.use(self.settings["lang"])
        return {"settings": self.settings}

    def live(self, body):
        """Finestra piccola e sempre in primo piano, da tenere accanto al programma con cui mixi."""
        if self.live_window:
            self.live_window(bool(body.get("on")))
        return {"window": bool(self.live_window)}

    def pick(self, _):
        return {"path": self.pick_folder() if self.pick_folder else None}

    def open_folder(self, body):
        allowed = [self.settings["out_root"], self.settings["new_root"], self.settings["better_root"], self.download_root,
                   *self.settings["roots"]]
        path = os.path.abspath(body["path"])
        if os.path.isdir(path) and any(exporter.inside(path, a) for a in allowed):
            subprocess.Popen(["explorer", path])
        return {}

    def link(self, body):
        """Apre un negozio nel browser di Windows: succede solo con i negozi a pagamento accesi."""
        url = body.get("url") or discover.shop_url(body["shop"], body["query"])
        if urllib.parse.urlparse(url).scheme != "https":
            raise ValueError("Indirizzo non valido.")
        webbrowser.open(url)
        return {}

    # -- scopri -------------------------------------------------------------
    def similar(self, _):
        tracks = self.tracks()
        return discover.similar_artists(self.lib, self.taste(tracks), tracks)

    def news(self, _):
        tracks = self.tracks()
        return discover.news(self.lib, self.taste(tracks), tracks)

    def want(self, body):
        """Lista dei brani da cercare."""
        with self.lock:
            rows = self.lib.get("wanted", [])
            title, artist = body["title"].strip()[:200], (body.get("artist") or "").strip()[:200]
            rows = [w for w in rows if (w["title"], w["artist"]) != (title, artist)]
            if not body.get("remove"):
                if not title:
                    raise ValueError("Inserisci almeno il titolo.")
                rows.insert(0, {"title": title, "artist": artist})
            self.lib.put("wanted", rows[:500])
        return {"wanted": rows[:500]}

    def hide_artist(self, body):
        self.lib.put("hidden_artists", sorted({*self.lib.get("hidden_artists", []), library.plain(body["name"])}))
        return {}

    def artist_tracks(self, body):
        return {"tracks": discover.artist_tracks(body["mbid"])}

    def listens(self, body):
        user = (body.get("user") or "").strip()
        if not body.get("on"):
            self.save_settings({"listens_on": False})
            return {"count": 0}
        count, found = discover.listens(user)      # un account senza ascolti va bene: si riempie dopo
        self.lib.put("listens", found)
        self.save_settings({"listens_on": True, "listens_user": user})
        return {"count": len(found), "listened": count}

    def free_search(self, body):
        return discover.free_music(body["genre"], body.get("page", 1))

    def free_tracks(self, body):
        return {"tracks": discover.free_tracks(body["id"])}

    def free_download(self, body):
        path = discover.download_free(body["id"], body["file"], body.get("artist"), body.get("title"),
                                      self.settings["new_root"], body.get("genre"))
        self.scan(None)
        return {"name": os.path.basename(path)}

    def free_album(self, body):
        """Tutto l'album fuori dall'app: con qBittorrent, oppure la sua pagina nel browser."""
        via = body["via"]
        if via == "browser":
            if not discover.IA_ID.fullmatch(body["id"]):
                raise ValueError("album non valido")
            webbrowser.open("https://archive.org/details/" + body["id"])
            return {"via": via}
        files = discover.send_torrent(body["id"], self.torrent_root)
        with self.lock:
            self.lib.put("torrents", {**self.lib.get("torrents", {}), body["id"]: files})
        return {"via": via, "count": len(files), "folder": self.torrent_root}

    def explore(self, body):
        tracks = self.tracks()
        return discover.explore(self.lib, self.taste(tracks), tracks, body["genre"], body.get("kind", "chart"))

    def _look(self, song, deep=False):
        """Copertina e anteprima di un brano che non hai: prima dal catalogo di Deezer, con `deep` anche da YouTube e SoundCloud."""
        t = {"title": song["title"], "artist": song.get("artist") or "", "duration": song.get("seconds") or 0, "seconds": song.get("seconds") or 0, "kind": song.get("kind") or ""}
        key = f"{library.plain(t['artist'])}|{library.plain(t['title'])}" + (f"|{t['kind']}" if t["kind"] in ("EP", "album") else "")
        look = self.lib.get("looks", {}).get(key)
        if look and time.time() - look["ts"] > 30 * 86400:
            look = None                                      # si richiede tutto: nel frattempo puo essere arrivata
        if look and (look["deep"] or not deep):
            return look
        look = {**(look or {"url": "", **upgrade.listen(t)}), "ts": time.time(), "deep": deep}
        if deep and not (look["cover"] and look["deezer"]):
            if time.time() < self.grabber.quiet:
                raise ValueError(grabs.PAUSE)
            try:
                found = self.grabber.search(f"{t['artist']} {t['title']}".strip(), 6, strict=True)
            except ValueError as e:
                if str(e) == grabs.PAUSE:
                    self.grabber.quiet = time.time() + grabs.QUIET
                raise
            rows = [(grabs.score(t, r) or 0, r) for r in found]
            score, best = max(rows, key=lambda x: x[0], default=(0, None))
            if score >= 60:
                look.update(url=best["url"], cover=look["cover"] or best["cover"])
        with self.lib.lock:
            box = {**self.lib.get("looks", {}), key: look}
            self.lib.put("looks", dict(sorted(box.items(), key=lambda x: x[1]["ts"])[-3000:]))
        return look

    def dress(self, body):
        """Le copertine che mancano negli elenchi di Scopri, pochi brani per volta: quelli che stai guardando."""
        def one(song):
            try:
                return self._look(song, bool(body.get("deep")))["cover"]
            except (OSError, ValueError, KeyError, TypeError):
                return ""                                    # senza copertina l'elenco resta usabile
        with ThreadPoolExecutor(2 if body.get("deep") else 5) as ex:
            return {"covers": list(ex.map(one, body["songs"][:12]))}

    def preview(self, body):
        """Mezzo minuto di un brano consigliato: dai cataloghi ufficiali, e se non c'e da una copia su YouTube o SoundCloud."""
        try:
            deezer = self._look(body)["deezer"]
            link = deezer and discover.deezer(f"track/{deezer}").get("preview")
            if link:
                return {"found": {"preview": link}}
        except (OSError, ValueError):
            pass
        t = {"title": body["title"], "artist": body.get("artist") or "", "duration": body.get("seconds") or 0}
        try:
            rows = [r for r in upgrade.offers(t, upgrade.apple(f"{t['artist']} {t['title']}", 10, 1.0)) if r["preview"] and r["same"]]
            if rows:
                return {"found": rows[0]}
        except (OSError, ValueError):
            pass
        url = self._look(body, True)["url"]
        return {"found": {"audio": self.grabber.taste(url)["audio"]} if url else None}

    # -- file scaricati e versioni migliori ---------------------------------
    def _files(self, windows=True):
        """Download di Windows (primo livello), cartelle aggiunte da te e cartella dell'app."""
        discover.unpack(self.download_root)
        files = discover.audio_files([discover.downloads_folder()] if windows else [], [*self.settings["watch"], self.download_root])
        sent = self.lib.get("torrents", {})
        good = discover.torrent_done(self.torrent_root, sent) if sent else set()
        return [(p, st) for p, st in files if not library.within(p, self.torrent_root) or os.path.normcase(p) in good]

    def _downloads(self, tracks):
        return discover.list_downloads(self._files(), tracks, self.lib.get("wanted", []))

    def _known(self, path, tracks):
        """Si accettano solo file visti nelle cartelle controllate o scelti a mano dall'utente."""
        path = os.path.abspath(path)
        if path in self.by_hand and os.path.isfile(path):
            return path
        if any(os.path.normcase(f["path"]) == os.path.normcase(path) for f in self._downloads(tracks)):
            return path
        raise ValueError("File non trovato tra i download.")

    def downloads(self, _):
        tracks = self.tracks()
        files = self._downloads(tracks)
        for f in files:
            hit = next((t for t in tracks if upgrade.improvable(t) and not f["have"] and upgrade.candidates(t, [f])), None)
            f["better_for"] = {"id": hit["id"], "title": hit["title"]} if hit else None
            f.pop("names")
        return {"folder": discover.downloads_folder(), "files": files[:300]}

    def measure(self, body):
        """Qualita misurata di un file scaricato; resta in memoria finche il file non cambia."""
        path = self._known(body["path"], self.tracks())
        st = os.stat(path)
        key = (path, st.st_mtime, st.st_size)
        with self.check_lock:
            if key not in self.measured:
                try:
                    self.measured[key] = upgrade.measure(path)
                except ValueError as e:
                    self.measured[key] = {"error": str(e)}
            return self.measured[key]

    def soulseek(self, _):
        """Apre soltanto il programma: le ricerche e i download li fai tu li dentro."""
        exe = discover.soulseek_exe(self.home, self.settings["soulseek"])
        if not exe:
            raise ValueError("SoulseekQt.exe non trovato: inserisci il percorso in Impostazioni, Download.")
        return {"state": discover.open_soulseek(exe)}

    def import_files(self, body):
        tracks = self.tracks()
        known = {f["path"]: f["names"] for f in self._downloads(tracks)}
        done = discover.import_files([i for i in body["items"] if i["path"] in known], self.settings["new_root"])
        with self.lock:
            left = [w for w in self.lib.get("wanted", [])
                    if not any(discover.fits(w, x) for p in done for x in known[p["path"]])]
            self.lib.put("wanted", left)
        self.scan(None)
        return {"count": len(done), "wanted": left}

    @staticmethod
    def _offer(rows):
        """In breve, per la tabella: prezzo se c'e la stessa versione."""
        best = next((r for r in rows if r["same"]), None)
        return {"same": bool(best), "price": best["price"] if best else None, "other": bool(rows)}

    def _track(self, tid):
        t = next((x for x in self.tracks() if x["id"] == tid), None)
        if not t:
            raise ValueError("Brano non trovato.")
        return t

    def offers(self, body):
        rows = upgrade.find(self.lib, self._track(body["id"]), bool(body.get("force")))
        return {"rows": rows, "short": self._offer(rows)}

    def set_nofree(self, tid, on):
        """Brani di cui e gia stata cercata, senza trovarla, una copia migliore: cosi non si ricercano ogni volta."""
        with self.lock:
            ids = set(self.lib.get("nofree", [])) - {tid}
            self.lib.put("nofree", sorted(ids | ({tid} if on else set())))

    def nofree(self, body):
        self.set_nofree(self._track(body["id"])["id"], bool(body.get("on")))
        return {}

    def _check(self, t, path):
        """Confronto con il brano che hai; il risultato resta in memoria finche il file non cambia."""
        st = os.stat(path)
        key = (t["id"], path, st.st_mtime, st.st_size)
        with self.check_lock:
            if key not in self.checked:
                try:
                    res = upgrade.check(self.lib, t, path)
                except ValueError as e:
                    res = {"error": str(e)}
                self.checked[key] = {**res, "key": secrets.token_urlsafe(9), "path": path, "id": t["id"]}
            res = self.checked[key]
        return {**res, "name": os.path.basename(path), "ext": os.path.splitext(path)[1][1:].lower(), "size": st.st_size}

    def upgrades(self, body):
        """File gia scaricati che possono migliorare un brano (o tutti). Risponde a rate: `left` dice quanti ne mancano."""
        tracks = self.tracks()
        files = [f for f in self._downloads(tracks) if not f["have"]]
        one = body.get("id")
        jobs = [(t, f["path"]) for t in tracks if (t["id"] == one if one else upgrade.improvable(t))
                for f in upgrade.candidates(t, files)]
        if one:
            jobs += [(t, p) for t in tracks if t["id"] == one for p in self.by_hand if os.path.isfile(p)
                     and p == os.path.abspath(body.get("path") or "")]
        rows, stop = [], time.time() + 3
        for n, (t, path) in enumerate(jobs):
            rows.append(self._check(t, path))
            if time.time() > stop:
                break
        done = len(rows)
        if not one:
            rows = [r for r in rows if r.get("better") and r["version"] == "uguale"]
        return {"rows": rows, "left": len(jobs) - done}

    def pick_audio(self, _):
        path = self.pick_file() if self.pick_file else None
        if path:
            self.by_hand.add(os.path.abspath(path))
        return {"path": path and os.path.abspath(path)}

    def replace(self, body):
        """La versione scaricata prende il posto della tua: copia a parte, originale intatto, sempre reversibile."""
        t = self._track(body["id"])
        path = self._known(body["path"], self.tracks())
        res = self._check(t, path)
        if res.get("error"):
            raise ValueError("File non leggibile: " + res["error"])
        return {"id": self.swap(t, path, res), "title": t["title"]}

    def swap(self, t, path, res):
        """Mette `path` al posto di `t` nell'app, uno scambio per volta. Torna il codice del brano nuovo."""
        with self.swap_lock:
            return self._swap(t, path, res)

    def _swap(self, t, path, res):
        if not any(x["id"] == t["id"] for x in self.tracks()):
            raise ValueError("Il brano non è più in libreria.")
        if any(x["id"] == library.fingerprint(path) for x in self.tracks()):
            raise ValueError("Il file è già in libreria.")
        copy = upgrade.place(path, t, self.settings["better_root"])
        new = self.lib.add_file(copy, self.settings["better_root"])
        if not new:
            raise ValueError("Impossibile leggere il file copiato.")
        if new == t["id"]:
            if os.path.normcase(copy) != os.path.normcase(t["path"]):
                os.remove(copy)                              # la copia appena fatta: e identica a quella che c'e gia
            raise ValueError("Il file è già in libreria.")
        mine, offset = self.lib.user_data(t["id"]), res["offset"] if res["version"] != "diversa" else None
        keep = {k: mine[k] for k in ("vote", "genre", "format", "camelot") if k in mine}
        if offset is not None:
            if any(k in mine for k in ("first_beat", "bar", "phrase")):      # griglia corretta a mano: segue il file nuovo
                keep.update({k: mine[k] for k in ("bpm", "bar_conf") if k in mine})
                keep.update({k: round(mine[k] + offset, 3) for k in ("first_beat", "bar", "phrase") if k in mine})
                if "cues" in mine:
                    keep["cues"] = [[round(max(0.0, c[0] + offset), 3), *c[1:]] for c in mine["cues"]]
            elif "bpm" in mine:
                keep.update(analysis.regrid(copy, mine["bpm"]) if 20 <= mine["bpm"] <= 400 else {"bpm": mine["bpm"]})
        was = f"{t['ext'].upper()} {t['bitrate']} kbps, frequenze fino a {t['cutoff'] / 1000:.1f} kHz".replace(".", ",")
        self.lib.supersede(t["id"], new, offset, was, keep)
        sorter.remember(self.lib, {"id": new}, t["artist"], t["title"])
        self.lib.toggle("stay", [t["id"]], False)
        self.set_nofree(t["id"], False)
        self.set_nofree(new, res["quality"] in ("bassa", "media"))      # meglio di cosi non si e trovato
        return new

    def restore(self, body):
        with self.swap_lock:
            new = self._track(body["id"])
            old = new.get("instead_of")
            if old and not os.path.isfile(self.lib.path_of(old) or ""):
                raise ValueError("Il file originale non c'è più.")
            olds = self.lib.restore(old) if old else []
            if not olds:
                raise ValueError("Questo brano non ha una versione precedente.")
            mine = self.lib.user_data(new["id"])             # voto e genere dati nel frattempo valgono ancora
            self.lib.edit(old, {k: mine[k] for k in ("vote", "genre", "format", "camelot") if k in mine})
            self.lib.toggle("stay", olds, True)             # l'hai voluto tu: non si cambia piu da solo
        return {"id": old}

    # -- basi con dj-claude ---------------------------------------------------
    def base_styles(self, _):
        if not bases.engine(self.home):
            return {"ready": False, "styles": []}
        return {"ready": True, "styles": bases.styles(self.home, self.data_dir)}

    def base_make(self, body):
        folder = os.path.join(self.data_dir, "temporanei")
        os.makedirs(folder, exist_ok=True)
        key = secrets.token_urlsafe(9)
        path = os.path.join(folder, f"base-{key}.mp3")
        with self.base_lock:                                 # una alla volta, per non appesantire il PC mentre suoni
            res = {**bases.make(self.home, self.data_dir, body, path), "key": key}
            self.bases[key] = {**res, "path": path}
            for old in list(self.bases)[:-12]:
                gone = self.bases.pop(old)["path"]
                if os.path.exists(gone):
                    os.remove(gone)
        return res

    def base_save(self, body):
        b = self.bases.get(body["key"])
        if not b or not os.path.isfile(b["path"]):
            raise ValueError("Loop non più disponibile: crealo di nuovo.")
        folder = os.path.join(self.settings["new_root"], bases.GENRE)
        os.makedirs(folder, exist_ok=True)
        path = discover.free_path(folder, discover.safe_name("dj-claude - " + b["title"]), ".mp3")
        shutil.copyfile(b["path"], path)
        tid = self.lib.add_file(path, self.settings["new_root"])
        if not tid:
            raise ValueError("Impossibile leggere il loop salvato.")
        # BPM, tonalita e prima battuta si sanno gia con esattezza: niente stime.
        self.edit({"id": tid, "changes": {"bpm": b["bpm"], **({"camelot": b["camelot"]} if b["camelot"] else {})}})
        self.lib.edit(tid, {"first_beat": 0.0, "bar": 0.0, "phrase": 0.0})
        return {"id": tid}

    ROUTES = {"bases": base_styles, "base": base_make, "base-save": base_save, "state": state, "scan": scan, "plan": plan, "describe": describe, "alternatives": alternatives,
              "edit": edit, "event": event, "arrange": arrange, "match": match, "pair": pair, "live": live,
              "news": news, "want": want, "draft": draft, "set-save": set_save, "set-delete": set_delete, "estimate": estimate,
              "export": export, "progress": progress, "settings": set_settings, "pick": pick, "open": open_folder,
              "link": link, "similar": similar, "hide-artist": hide_artist, "artist-tracks": artist_tracks,
              "listens": listens, "free-search": free_search, "free-tracks": free_tracks,
              "free-download": free_download, "downloads": downloads, "import": import_files, "measure": measure, "soulseek": soulseek, "trash": trash_list, "trash-put": trash_put, "trash-restore": trash_restore, "trash-erase": trash_erase,
              "media-pick": media_pick, "media-measure": media_measure, "media-convert": media_convert, "grab": grab, "grab-better": grab_better, "grab-list": grab_list, "grab-do": grab_do, "grab-others": grab_others, "grab-update": grab_update, "grab-taste": grab_taste, "rename": rename,
              "free-album": free_album, "explore": explore, "preview": preview, "dress": dress, "offers": offers,
              "nofree": nofree, "upgrades": upgrades, "pick-file": pick_audio, "replace": replace, "restore": restore}

    # -- file audio ---------------------------------------------------------
    def exact(self, tid):
        """Lo stesso brano in WAV: spostandosi in un MP3 il lettore sbaglia anche di 26 ms, troppi per mettere due casse insieme."""
        path = self.lib.path_of(tid)
        if not path or not os.path.isfile(path) or os.path.splitext(path)[1].lower() in (".wav", ".flac", ".m4a"):
            return self.audio_file(tid)
        folder = os.path.join(self.data_dir, "ascolto")
        wav = os.path.join(folder, tid + ".wav")
        with self.exact_lock:
            if not os.path.exists(wav):
                os.makedirs(folder, exist_ok=True)
                try:
                    exporter.convert(path, wav + ".parziale.wav", "wav")
                    os.replace(wav + ".parziale.wav", wav)
                except (OSError, RuntimeError, ValueError):
                    return self.audio_file(tid)
            os.utime(wav)
            for old in sorted(glob.glob(os.path.join(glob.escape(folder), "*.wav")), key=os.path.getmtime)[:-6]:
                try:
                    os.remove(old)                           # ne restano sei: circa 40 MB l'uno
                except OSError:
                    pass                                     # sta ancora suonando
        return wav, PLAYABLE[".wav"]

    def audio_file(self, tid):
        if tid.startswith("esatto-"):
            return self.exact(tid[7:])
        if tid.startswith("new-"):                  # versione scaricata, da ascoltare prima di sostituire
            path = next((r["path"] for r in list(self.checked.values()) if "new-" + r["key"] == tid), None)
        elif tid.startswith("trash-"):
            path = self.trash.path(tid[6:])
        elif tid.startswith("assaggio-"):
            path = self.grabber.taste_file(tid[9:])
        elif tid.startswith("conv-"):
            path = self.media.get(tid[5:])
        elif tid.startswith("base-"):
            path = self.bases.get(tid[5:], {}).get("path")
        else:
            path = self.lib.path_of(tid)
        if not path or not os.path.isfile(path):
            return None, None
        ext = os.path.splitext(path)[1].lower()
        if ext in PLAYABLE:
            return path, PLAYABLE[ext]
        cached = os.path.join(self.data_dir, "ascolto", tid + ".mp3")
        if not os.path.exists(cached):
            os.makedirs(os.path.dirname(cached), exist_ok=True)
            with self.hear_lock:                             # il lettore chiede lo stesso file piu volte insieme
                if not os.path.exists(cached):
                    exporter.convert(path, cached + ".parziale.mp3", "mp3")
                    os.replace(cached + ".parziale.mp3", cached)
        return cached, "audio/mpeg"

    def cover(self, tid):
        path = self.lib.path_of(tid)
        try:
            f = mutagen.File(path)
        except Exception:
            return None
        if f is None:
            return None
        if getattr(f, "pictures", None):
            return f.pictures[0].data
        tags = f.tags or {}
        for k in tags.keys():
            if k.startswith("APIC"):
                return tags[k].data
            if k == "covr" and tags[k]:
                return bytes(tags[k][0])
        return None


def make_server(app, port=0):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def allowed(self, given):
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost") and secrets.compare_digest(given or "", app.token)

        def reply(self, code, body=b"", kind="application/json", extra=()):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            q = dict(urllib.parse.parse_qsl(url.query))
            parts = url.path.strip("/").split("/")
            try:
                if url.path == "/":
                    if (self.headers.get("Host") or "").split(":")[0] not in ("127.0.0.1", "localhost"):
                        return self.reply(403)
                    with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
                        page = f.read().replace("%TOKEN%", app.token).replace("%VERSION%", VERSION).replace("%THEME%", app.THEMES.get(app.settings["theme"], "light dark")).replace("%LANG%", lang.now)
                    csp = ("default-src 'self'; img-src 'self' data: https://*.mzstatic.com https://*.ytimg.com https://*.sndcdn.com https://*.scdn.co https://*.spotifycdn.com https://*.dzcdn.net "
                           "https://coverartarchive.org https://archive.org https://*.archive.org; media-src 'self' https://archive.org "
                           "https://*.archive.org https://*.itunes.apple.com https://*.dzcdn.net; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
                    return self.reply(200, page.encode(), "text/html; charset=utf-8",
                                      [("Cache-Control", "no-store"), ("Content-Security-Policy", csp)])
                if parts[0] in ("english.js", "say.js", "lang.js", "icons.js", "base.js", "player.js", "better.js", "explore.js", "bases.js", "get.js", "extra.js", "sizes.js", "app.js", "style.css", "icon.svg") and len(parts) == 1:
                    with open(os.path.join(WEB, parts[0]), "rb") as f:
                        kind = {"js": "text/javascript", "css": "text/css", "svg": "image/svg+xml"}[parts[0].split(".")[1]]
                        return self.reply(200, f.read(), kind + "; charset=utf-8", [("Cache-Control", "no-store")])
                if not self.allowed(q.get("k")) or len(parts) != 2:
                    return self.reply(404)
                if parts[0] == "wave":
                    data = app.lib.wave(parts[1])
                    return self.reply(200 if data else 404, data or b"", "application/octet-stream",
                                      [("Cache-Control", "max-age=3600")])
                if parts[0] == "detail":
                    data = app.lib.detail(parts[1])
                    return self.reply(200 if data else 204, data or b"", "application/octet-stream",
                                      [("Cache-Control", "max-age=3600")])
                if parts[0] == "cover":
                    data = app.cover(parts[1])
                    kind = "image/png" if data and data[:4] == b"\x89PNG" else "image/jpeg"
                    return self.reply(200 if data else 204, data or b"", kind, [("Cache-Control", "max-age=3600")])
                if parts[0] == "audio":
                    return self.audio(parts[1])
                self.reply(404)
            except (ConnectionError, TimeoutError):
                pass
            except Exception:                                # file rovinato o sparito: il lettore lo dice, il server va avanti
                try:
                    self.reply(404)
                except OSError:
                    pass

        do_HEAD = do_GET

        def audio(self, tid):
            path, kind = app.audio_file(tid)
            if not path:
                return self.reply(404)
            size = os.path.getsize(path)
            start, end, code = 0, size - 1, 200
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes=") and "," not in rng:
                a, _, b = rng[6:].partition("-")
                try:
                    if a:
                        start, end = int(a), min(int(b) if b else size - 1, size - 1)
                    else:
                        start = max(0, size - int(b))
                    code = 206
                except ValueError:
                    pass
                if start > end or start >= size:
                    return self.reply(416, extra=[("Content-Range", f"bytes */{size}")])
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(262144, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(min(size, 5_000_000))
                name = self.path.removeprefix("/api/")
                if not self.allowed(self.headers.get("X-Token")) or name not in app.ROUTES:
                    return self.reply(404)
                try:
                    out, code = app.ROUTES[name](app, json.loads(raw or b"{}")), 200
                except ValueError as e:
                    out, code = {"error": str(e)}, 400
                except OSError as e:
                    out, code = {"error": f"Operazione non riuscita: {getattr(e, 'reason', None) or e.strerror or e}"}, 502
                except Exception as e:
                    out, code = {"error": f"Errore interno: {type(e).__name__}: {e}"}, 500
                self.reply(code, json.dumps(lang.out(out)).encode())
            except (ConnectionError, TimeoutError):
                pass

    mimetypes.init()
    # Di serie ne aspettano 5: col computer occupato le altre vengono rifiutate e la finestra si apre vuota.
    ThreadingHTTPServer.request_queue_size = 128
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


assert analysis.SR  # il modulo serve anche al pacchetto finale
