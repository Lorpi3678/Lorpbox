"""Aggiornamento dell'app: chiede a GitHub se c'e una versione nuova e la scarica; si installa solo quando l'utente preme il tasto.

L'installatore si prende solo dalle versioni pubblicate di questo progetto e si usa solo se dimensione e impronta sono quelle dichiarate da GitHub.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.request

import discover
import folders
import lang

RELEASES = "https://api.github.com/repositories/1514069832/releases"      # il progetto con il suo numero: resta quello anche se cambia nome
EVERY, RETRY = 24 * 3600, 3600
BIGGEST = 600_000_000
RESULT = "esito.txt"         # lo scrive l'installatore: "ok" oppure perche non ci e riuscito


def number(text):
    """1.10 viene dopo 1.9, e 1.0 e 1.0.0 sono la stessa versione. None se non e un numero di versione."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", text or "")
    if not m:
        return None
    parts = [int(x) for x in m[1].split(".")]
    while parts and not parts[-1]:
        parts.pop()
    return tuple(parts)


def newest():
    """L'ultima versione pubblicata, se ha un installatore che si puo controllare."""
    r = discover.fetch(RELEASES + "/latest")
    version = (r.get("tag_name") or "").removeprefix("v")
    if not number(version):
        raise ValueError("Versione pubblicata non riconosciuta.")
    name = f"Lorpbox-Setup-{version}.exe"
    a = next((a for a in r.get("assets") or [] if a.get("name") == name), None)
    digest = re.fullmatch(r"sha256:([0-9a-f]{64})", (a or {}).get("digest") or "")
    if not digest or not 0 < a["size"] <= BIGGEST:
        raise ValueError("La versione nuova non ha un installatore verificabile.")
    page = r.get("html_url") or ""
    return {"version": version, "name": name, "size": a["size"], "sha256": digest[1],
            "url": f"{RELEASES}/assets/{int(a['id'])}", "page": page if page.startswith("https://github.com/") else ""}


def whole(path, info):
    """Il file e proprio quello pubblicato?"""
    try:
        if os.path.getsize(path) != info["size"]:
            return False
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == info["sha256"]
    except OSError:
        return False


class Updater:
    def __init__(self, app, version, on, beta=False):
        """`on`: e il programma installato con i dati veri; dal codice e nelle prove non si aggiorna niente."""
        self.app, self.version, self.on, self.beta = app, version, on, beta
        self.folder = folders.inner(app.data_dir, "update")
        self.lock = threading.Lock()
        self.info, self.phase, self.percent, self.news = None, "", 0, None
        self.quit = None                                     # impostata dalla finestra: chiude il programma
        if on:
            self._last_time()

    def _newer(self, version):
        """La 1.1 pubblicata viene dopo la 1.1 (beta)."""
        there, here = number(version), number(self.version)
        return there > here or self.beta and there == here

    def _last_time(self):
        """Com'e andata l'installazione di prima; via i file che non servono piu."""
        path = os.path.join(self.folder, RESULT)
        try:
            with open(path, encoding="utf-8-sig") as f:
                text = f.read().strip()
            os.remove(path)
            self.news = {"done": self.version} if text == "ok" else {"error": text[:300]}
        except OSError:
            pass
        self.info = self.app.lib.get("update")
        if self.info and not self._newer(self.info["version"]):
            self.info = None
            self.app.lib.put("update", None)

    def _tidy(self):
        """Restano solo l'installatore pronto e l'esito. L'installatore appena usato puo essere ancora aperto: ci si riprova dopo."""
        for name in os.listdir(self.folder) if os.path.isdir(self.folder) else ():
            path = os.path.join(self.folder, name)
            if name == RESULT or self.info and name == self.info["name"]:
                continue
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def start(self, first=15):
        """Poco dopo l'apertura e poi una volta al giorno; senza rete ci riprova dopo un'ora, in silenzio."""
        def loop():
            wait = first
            while not self.app.lib.stop.wait(wait):
                wait = RETRY
                if self.app.settings["auto_update"]:
                    try:
                        self.look()
                        wait = EVERY
                    except Exception:
                        pass
        if self.on:
            threading.Thread(target=loop, daemon=True).start()

    def look(self):
        """Cerca la versione nuova e la scarica. Un controllo per volta."""
        with self.lock:
            if self.phase == "install":
                return
            try:
                self._tidy()
                if self.info and whole(self._file(), self.info):
                    self.phase = "ready"                     # gia scaricata: si propone anche senza rete
                else:
                    self.phase = "check"
                info = newest()
                if not self._newer(info["version"]):
                    self.phase, self.info = "", None
                    self.app.lib.put("update", None)
                elif self.phase != "ready" or info != self.info:
                    self._fetch(info)
            finally:
                if self.phase in ("check", "download"):
                    self.phase = ""

    def _file(self):
        return os.path.join(self.folder, self.info["name"])

    def _fetch(self, info):
        self.info, self.phase, self.percent = info, "download", 0
        os.makedirs(self.folder, exist_ok=True)
        self._tidy()
        if not whole(self._file(), info):
            if shutil.disk_usage(self.folder).free < info["size"] * 2:
                raise ValueError("Spazio su disco insufficiente per l'aggiornamento.")
            part, got = self._file() + ".parziale", 0
            req = urllib.request.Request(info["url"], headers={"User-Agent": discover.AGENT, "Accept": "application/octet-stream"})
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as out:
                while got <= info["size"] and (block := r.read(1 << 18)):
                    out.write(block)
                    got += len(block)
                    self.percent = min(100, got * 100 // info["size"])
            if not whole(part, info):
                os.remove(part)
                raise ValueError("File ricevuto danneggiato: riprova.")
            os.replace(part, self._file())
        self.app.lib.put("update", info)
        self.phase = "ready"

    def state(self):
        ready = self.phase == "ready"
        return {"phase": self.phase, "percent": self.percent, "version": self.info["version"] if self.info and self.phase else "", "page": bool(ready and self.info["page"])}

    def tell(self):
        """Per l'interfaccia: lo stato e, una volta sola, com'e andata l'ultima installazione."""
        news, self.news = self.news, None
        return {**self.state(), "news": news}

    def check(self):
        """Chiesto dall'utente: qui gli errori si dicono, e si aspetta solo la risposta, non il download."""
        if not self.on:
            raise ValueError("Gli aggiornamenti funzionano solo nel programma installato.")
        if self.phase in ("ready", "download", "install"):
            return self.state()
        failed, seen = [], threading.Event()

        def work():
            try:
                self.look()
            except Exception as e:
                failed.append(e)
            seen.set()
        threading.Thread(target=work, daemon=True).start()
        while not seen.wait(0.1) and self.phase != "download":
            pass
        if failed:
            e = failed[0]
            raise e if isinstance(e, ValueError) and not isinstance(e, json.JSONDecodeError) else ValueError("GitHub non risponde: riprova più tardi.")
        return self.state()

    def install(self, working):
        """Avvia l'installatore, che aspetta la chiusura, prova la versione nuova, la mette al posto della vecchia e riapre."""
        if working:
            raise ValueError("Download o conversione in corso: aggiorna al termine.")
        if not self.quit:
            raise ValueError("Per aggiornare da qui serve WebView2: scarica l'installatore dalla pagina del progetto.")
        if not self.lock.acquire(blocking=False):
            raise ValueError("Controllo degli aggiornamenti in corso: riprova tra poco.")
        try:
            if self.phase != "ready":
                raise ValueError("Nessun aggiornamento pronto.")
            if not whole(self._file(), self.info):           # ricontrollato adesso: e un programma che sta per partire
                self.phase = ""
                raise ValueError("File ricevuto danneggiato: riprova.")
            trial = os.path.join(self.folder, "prova")
            shutil.rmtree(trial, ignore_errors=True)
            os.makedirs(trial)
            self._copy(os.path.join(trial, self.app.lib.name))
            self._copy(os.path.join(self.app.data_dir, self.app.lib.name[:-3] + "-previous.db"))
            subprocess.Popen([self._file(), "/aggiorna", f"/cartella={self.app.home}", f"/attendi={os.getpid()}", f"/dati={trial}",
                              f"/esito={os.path.join(self.folder, RESULT)}", f"/lingua={lang.now}"], cwd=self.folder, close_fds=True,
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})      # il programma riaperto non e figlio di questo
            self.phase = "install"
        finally:
            self.lock.release()
        threading.Timer(0.5, self.quit).start()
        return self.state()

    def _copy(self, path):
        """Una copia della libreria, anche mentre e in uso."""
        copy = sqlite3.connect(path)
        try:
            with self.app.lib.lock:
                self.app.lib.db.backup(copy)
        finally:
            copy.close()
