"""Libreria: legge le cartelle, conserva le analisi, i voti e le preferenze.

I file musicali dell'utente vengono solo letti.
"""
import functools
import glob
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import unicodedata
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import mutagen

import analysis
import djlib
import genres

DB, OLD_DB = "library.db", "libreria.db"      # il secondo e delle versioni di prima: se c'e resta in uso
EXTS = {".mp3", ".m4a", ".wav", ".flac", ".aif", ".aiff", ".ogg", ".opus", ".wma", ".aac"}
ANALYSIS_VERSION = 9
SHORT_SECONDS = 45      # sotto questa durata e un effetto, non un brano
WORKERS = max(2, min(6, (os.cpu_count() or 4) - 2))
GUEST = "x"             # davanti al codice dei brani delle cartelle trascinate: gli altri sono esadecimali, quindi non si confondono mai


def fingerprint(path):
    """Identita del file: resta uguale se lo sposti o lo rinomini."""
    size = os.path.getsize(path)
    h = hashlib.sha1(str(size).encode())
    with open(path, "rb") as f:
        f.seek(size // 2)
        h.update(f.read(131072))
    return h.hexdigest()[:16]


def within(path, folder):
    """Il percorso sta dentro quella cartella?"""
    path, folder = (os.path.normcase(os.path.abspath(p)).rstrip("\\/") for p in (path, folder))
    return path == folder or path.startswith(folder + os.sep)


@functools.lru_cache(1 << 17)              # gli stessi nomi si chiedono migliaia di volte
def plain(text):
    t = unicodedata.normalize("NFKD", (text or "").replace("ø", "o").replace("Ø", "O"))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[\W_]+", " ", t).strip()                 # lettere di ogni alfabeto: un titolo giapponese non deve sparire


def split_artists(text):
    parts = re.split(r"\s*(?:,|&|(?<=\s)x(?=\s)|\bvs\.?|\bfeat\.?|\bft\.?|/|;)\s*", text or "", flags=re.I)
    return [p.strip() for p in parts if p.strip()]


def remixers(title):
    """'Titolo (Nome Remix)' -> ['Nome']: per i gusti conta anche chi remixa."""
    found = re.findall(r"[(\[]([^()\[\]]+?)\s+(?:remix|bootleg|flip|edit|mashup|vip|rework|mix)\b", title or "", re.I)
    skip = {"radio", "extended", "original", "club", "harder", "bass boosted", "haunted", "st mary"}
    return [a for f in found for a in split_artists(f) if plain(a) not in skip]


def song_key(artist, title):
    """Radio, extended, live edit... sono lo stesso brano: in scaletta ne basta uno."""
    base = re.sub(r"[(\[][^()\[\]]*\b(?:radio|extended|original|live|full|short|club)\b[^()\[\]]*[)\]]", " ",
                  title or "", flags=re.I)
    return " ".join(sorted(plain(artist).split())) + "|" + plain(base)


def _tag(tags, *names):
    for n in names:
        try:
            v = tags.get(n)
        except (KeyError, ValueError):
            v = None
        if v:
            v = v[0] if isinstance(v, (list, tuple)) else v
            return str(v).strip()
    return ""


TRACK_NO = re.compile(r"^(?:0\d|\d{1,2}[.)]|\d{1,2}\s+-)\s*[-.]?\s*(?=\D)")      # "01 Titolo", "3. Titolo", "12 - Titolo"


def read_meta(path, root):
    name = os.path.splitext(os.path.basename(path))[0]
    meta = {"title": "", "artist": "", "album": "", "tag_genre": "", "duration": 0.0, "bitrate": 0}
    try:
        f = mutagen.File(path, easy=True)
    except Exception:
        f = None
    if f is not None:
        meta["duration"] = round(float(getattr(f.info, "length", 0) or 0), 2)
        meta["bitrate"] = int((getattr(f.info, "bitrate", 0) or 0) / 1000)
        if f.tags:
            meta["title"] = _tag(f.tags, "title")
            meta["artist"] = _tag(f.tags, "artist")
            meta["album"] = _tag(f.tags, "album")
            meta["tag_genre"] = _tag(f.tags, "genre")
    # Il nome "Artista - Titolo" curato a mano vale piu dei tag dei download.
    bare = TRACK_NO.sub("", name)
    tags = f"{meta['artist']} - {meta['title']}" if meta["artist"] and meta["title"] else ""
    # Coi tag si leggono i simboli che nel nome di un file non possono stare, e gli album numerati.
    if " - " in name and not (tags and (bare != name or re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", tags).strip(" .") == name)):
        a, t = bare.split(" - ", 1) if " - " in bare else (meta["artist"], bare)
        meta["artist"], meta["title"] = a.strip(), t.strip()
    meta["title"] = meta["title"] or bare
    rel = os.path.relpath(path, root)
    parts = rel.split(os.sep)
    meta["genre"] = parts[0] if len(parts) > 1 else (meta["tag_genre"] or genres.NO_GENRE)
    return meta


def guest_genre(path, root, tag):
    """La cartella trascinata puo essere una libreria intera, un genere solo o un album: conta solo una cartella che si chiama come un genere."""
    names = [os.path.basename(root), *os.path.relpath(path, root).split(os.sep)[:-1]]
    return next((g for g in map(genres.resolve, names) if genres.listed(g)), None) or genres.resolve(tag) or genres.NO_GENRE


class Library:
    def __init__(self, data_dir):
        os.makedirs(data_dir, exist_ok=True)
        self.lock = threading.RLock()
        self.name = OLD_DB if os.path.isfile(os.path.join(data_dir, OLD_DB)) else DB
        self.db = sqlite3.connect(os.path.join(data_dir, self.name), check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tracks(id TEXT PRIMARY KEY, path TEXT, root TEXT, mtime REAL,
                size INTEGER, meta TEXT, analysis TEXT, wave BLOB, user TEXT DEFAULT '{}',
                version INTEGER, error TEXT, present INTEGER DEFAULT 1, added REAL);
            CREATE INDEX IF NOT EXISTS by_path ON tracks(path);
            CREATE TABLE IF NOT EXISTS events(ts REAL, track TEXT, kind TEXT);
            CREATE TABLE IF NOT EXISTS sets(id INTEGER PRIMARY KEY, name TEXT, ts REAL, body TEXT);
            CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS imported(track TEXT PRIMARY KEY, program TEXT, data TEXT);
        """)
        if "detail" not in [c[1] for c in self.db.execute("PRAGMA table_info(tracks)")]:
            self.db.execute("ALTER TABLE tracks ADD COLUMN detail BLOB")
        self.marks = Counter()                               # quante volte e cambiata ogni cosa: dice se cio che si ricorda vale ancora
        self._songs, self._stale, self._names, self._lists = {}, None, None, (None, {})
        for table, column in (("tracks", "id"), ("imported", "track")):
            self.watch(table, column, lambda tid: self._stale is not None and self._stale.add(tid))
        self.watch("events", "track")
        self.status = {"running": False, "done": 0, "total": 0, "current": "", "errors": 0}
        self.stop = threading.Event()
        self.shelf = None                                    # archivio dei generi automatici (tagger.Store)
        self.listening = False                               # il modello audio e pronto: i brani nuovi aspettano lui
        self.roots = []                                      # cartelle dell'ultima lettura
        self.skip = []                                       # cestino, download, esportazioni: mai letti come libreria
        self.settings = {}                                   # quelle dell'app: modello delle cartelle, nome di quella da ordinare
        self.guests, self.read = [], []                      # cartelle trascinate nella finestra, valgono finche il programma e aperto; quelle gia lette
        self.forget()                                        # quelle rimaste se l'ultima volta si e chiuso male

    def watch(self, table, column, tell=lambda key: None):
        """Il database stesso dice quale riga cambia, da qualunque parte arrivi la modifica: il resto si puo ricordare senza rileggerlo."""
        def changed(key):
            self.marks[table] += 1
            tell(key)
        self.db.create_function("changed_" + table, 1, changed)
        for what, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            self.db.execute(f"CREATE TEMP TRIGGER IF NOT EXISTS {table}_{what} AFTER {what} ON main.{table} BEGIN SELECT changed_{table}({row}.{column}); END")

    def backup(self, folder, keep=5):
        """Una copia al giorno, fatta all'avvio; restano le ultime `keep`. Se non riesce, l'app si apre lo stesso."""
        path = os.path.join(folder, time.strftime(self.name[:-3] + "-%Y-%m-%d.db"))
        part = path + ".parziale"
        try:
            with self.lock:
                if os.path.exists(path) or not self.db.execute("SELECT 1 FROM tracks LIMIT 1").fetchone():
                    return                                   # gia fatta oggi, o libreria ancora vuota
                os.makedirs(folder, exist_ok=True)
                copy = sqlite3.connect(part)
                try:
                    self.db.backup(copy)
                    whole = copy.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                finally:
                    copy.close()
            if not whole:
                os.remove(part)                              # una copia rovinata non deve scacciare quelle buone
                return
            os.replace(part, path)
            for old in sorted(glob.glob(os.path.join(glob.escape(folder), self.name[:-3] + "-????-??-??.db")))[:-keep]:
                os.remove(old)
        except (OSError, sqlite3.Error):
            pass

    # -- impostazioni -------------------------------------------------------
    def get(self, key, default=None):
        with self.lock:
            row = self.db.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, value):
        with self.lock, self.db:
            self.marks[key] += 1
            self.db.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                            (key, json.dumps(value)))

    def unsorted(self):
        """I nomi che ha adesso o ha avuto la cartella dei brani da ordinare."""
        return tuple(x for x in (self.settings.get("unsorted"), *self.get("unsorted_old", [])) if x)

    # -- scansione ----------------------------------------------------------
    def scan(self, roots, new_root=None):
        """Aggiorna la libreria. `roots` sono le cartelle, `new_root` quella dei brani nuovi."""
        with self.lock:
            if self.status["running"]:
                return False
            self.status = {"running": True, "done": 0, "total": 0, "current": "", "errors": 0}
        self.stop.clear()
        guests = list(self.guests)
        try:
            self._scan(list(dict.fromkeys(roots + ([new_root] if new_root else []))), guests)
        finally:
            self.read = guests
            self.status.update(running=False, current="")
        return True

    def _follow(self, roots):
        """Libreria copiata o spostata altrove: stesso file nella stessa sottocartella, e i suoi dati lo seguono."""
        with self.lock, self.db:
            for tid, path, root in self.db.execute("SELECT id,path,root FROM tracks").fetchall():
                if root in roots or tid.startswith(GUEST):
                    continue
                for new in roots:
                    there = os.path.join(new, os.path.relpath(path, root))
                    try:
                        if fingerprint(there) != tid:
                            continue
                        self.db.execute("UPDATE tracks SET path=?,root=?,mtime=? WHERE id=?",
                                        (there, new, os.stat(there).st_mtime, tid))
                        break
                    except OSError:
                        continue

    def _scan(self, own, guests=()):
        roots = [*own, *guests]
        self.roots = own
        self._follow(own)
        found, jobs, walked = set(), [], set()
        apart = {os.path.normcase(os.path.abspath(p)) for p in (*roots, *self.skip)}
        with self.lock:
            known = {(r[0], r[1].startswith(GUEST)): r[1:] for r in self.db.execute(
                "SELECT path,id,mtime,size,version,error,root FROM tracks")}
        for root in roots:
            guest = root in guests
            for base, dirs, files in os.walk(root):
                # Una cartella dell'app dentro la libreria si legge per conto suo, non due volte.
                dirs[:] = [d for d in dirs if os.path.normcase(os.path.abspath(os.path.join(base, d))) not in apart]
                for name in files:
                    path = os.path.join(base, name)
                    if os.path.splitext(name)[1].lower() not in EXTS:
                        continue
                    try:
                        st = os.stat(path)
                    except OSError:
                        continue
                    walked.add(path)
                    k = known.get((path, guest))
                    if k and k[1] == st.st_mtime and k[2] == st.st_size and k[3] == ANALYSIS_VERSION and not k[4] and k[5] == root:
                        found.add(k[0])
                        continue
                    jobs.append((path, root, st, guest))
        self.status["total"] = len(jobs)
        with ThreadPoolExecutor(WORKERS) as ex:
            futures = [ex.submit(self._load, *j) for j in jobs]
            for fut in as_completed(futures):
                if self.stop.is_set():
                    for f in futures:
                        f.cancel()
                    break
                tid = fut.result()
                if tid:
                    found.add(tid)
                self.status["done"] += 1
        if self.stop.is_set():
            return
        with self.lock, self.db:
            reachable = [r for r in roots if os.path.isdir(r)]
            for tid, root, path, there in self.db.execute("SELECT id,root,path,present FROM tracks").fetchall():
                if root in reachable and path not in walked and os.path.isfile(path):
                    continue                                 # arrivato mentre si leggevano le cartelle
                if tid in found and os.path.isfile(path):    # nel frattempo puo essere finito nel cestino
                    if not there:
                        self.db.execute("UPDATE tracks SET present=1 WHERE id=?", (tid,))
                elif there and (root in reachable or root not in roots):
                    self.db.execute("UPDATE tracks SET present=0 WHERE id=?", (tid,))
            alive = {r[0] for r in self.db.execute("SELECT id FROM tracks WHERE present=1")}
        # Se cancelli la versione migliore, torna da sola quella di prima.
        for old, r in list(self.get("better", {}).items()):
            if r["new"] not in alive and old in alive:
                self.restore(old)

    def _have(self, tid):
        """Il brano di una cartella trascinata c'e gia in libreria: si usa quello."""
        with self.lock:
            row = self.db.execute("SELECT path,root FROM tracks WHERE id=? AND present=1", (tid,)).fetchone()
        return bool(row) and row[1] in self.roots and os.path.isfile(row[0]) and tid not in self.get("dropped", [])

    def _load(self, path, root, st, guest=False):
        if guest and root not in self.guests:
            return None                                      # chiusa mentre si leggeva
        self.status["current"] = os.path.basename(path)
        try:
            tid = fingerprint(path)
        except OSError:
            self.status["errors"] += 1
            return None
        if guest:
            if self._have(tid):
                return tid
            tid = GUEST + tid
        meta = read_meta(path, root)
        if guest:
            meta["genre"] = guest_genre(path, root, meta["tag_genre"])
        with self.lock:
            row = self.db.execute("SELECT version,error,path,root FROM tracks WHERE id=?", (tid,)).fetchone()
        if row and row[0] == ANALYSIS_VERSION and not row[1]:
            if row[3] != root and tid in self.get("dropped", []):    # scartato da "torna a prima", ma ora lo hai importato tu
                self.toggle("dropped", [tid], False)
                row = (*row[:2], path, root)
            # Due copie identiche: si tiene la prima, se esiste ancora e sta in una cartella ancora in uso.
            if row[2] == path or not os.path.exists(row[2]) or not guest and self.roots and row[3] not in self.roots:
                self._rehomed(tid, meta, os.path.relpath(path, root))
                with self.lock, self.db:
                    self.db.execute("UPDATE tracks SET path=?,root=?,mtime=?,size=?,meta=? WHERE id=?",
                                    (path, root, st.st_mtime, st.st_size, json.dumps(meta), tid))
            return tid
        info, wave, detail, error = {}, None, None, None
        try:
            info, wave, detail = analysis.analyze(path, meta["genre"], meta["bitrate"], meta["duration"] or 0)
            if not meta["duration"]:
                meta["duration"] = info["analyzed_seconds"]
        except Exception as e:
            error = str(e) or type(e).__name__
            self.status["errors"] += 1
        with self.lock, self.db:
            if guest and root not in self.guests:
                return None
            self.db.execute("""INSERT INTO tracks(id,path,root,mtime,size,meta,analysis,wave,version,error,present,added,detail)
                VALUES(?,?,?,?,?,?,?,?,?,?,1,?,?) ON CONFLICT(id) DO UPDATE SET path=excluded.path,root=excluded.root,
                mtime=excluded.mtime,size=excluded.size,meta=excluded.meta,analysis=excluded.analysis,
                wave=excluded.wave,version=excluded.version,error=excluded.error,present=1,detail=excluded.detail""",
                            (tid, path, root, st.st_mtime, st.st_size, json.dumps(meta), json.dumps(info), wave,
                             ANALYSIS_VERSION, error, time.time(), detail))
            if not error and not guest:
                self._retagged(tid, path, info)
        return tid

    def _rehomed(self, tid, meta, rel):
        """L'utente ha spostato il file nella cartella di un altro genere: vale come una scelta sua, e la coda non lo cambia piu."""
        if not self.shelf or os.sep not in rel or genres.vague(meta["genre"]):
            return
        with self.lock:
            was = self.db.execute("SELECT meta FROM tracks WHERE id=?", (tid,)).fetchone()
            row = self.shelf.rows(tid).get(tid)
            moved = was and genres.key(json.loads(was[0])["genre"]) != genres.key(meta["genre"])
            if moved and row and not row["manual_override"] and genres.key(row["primary_genre"] or "") != genres.key(meta["genre"]):
                self.shelf.manual(tid, meta["genre"])

    def _retagged(self, tid, path, info):
        """Un altro programma ha cambiato i tag: stesso posto e stesso suono, quindi voti e correzioni passano al codice nuovo."""
        same = ("analyzed_seconds", "bpm", "cutoff", "camelot")
        for old, was, user in self.db.execute("SELECT id,analysis,user FROM tracks WHERE path=? AND id<>?", (path, tid)).fetchall():
            was = json.loads(was or "{}")
            if any(k not in was or was[k] != info.get(k) for k in same):
                continue
            self.db.execute("UPDATE tracks SET user=? WHERE id=? AND COALESCE(user,'{}')='{}'", (user, tid))
            self.db.execute("DELETE FROM tracks WHERE id=?", (old,))
            if self.shelf:
                self.shelf.copy(old, tid)
            self._carry(old, tid, 0)
            self._remap(old, tid, 0)
            self.put("better", {tid if k == old else k: {**r, "new": tid if r["new"] == old else r["new"]} for k, r in self.get("better", {}).items()})
            for key in ("stay", "nofree", "dropped"):
                if old in self.get(key, []):
                    self.toggle(key, [old], False)
                    self.toggle(key, [tid], True)

    # -- cartelle trascinate --------------------------------------------------
    def forget(self, folder=None):
        """Chiude le cartelle trascinate (tutte, o solo `folder`): dei loro brani non resta niente, i file non si toccano. Torna i codici tolti."""
        with self.lock, self.db:
            self.guests, self.read = ([g for g in x if folder is not None and g != folder] for x in (self.guests, self.read))
            gone = [r[0] for r in self.db.execute("SELECT id FROM tracks WHERE id LIKE ? AND root=COALESCE(?,root)", (GUEST + "%", folder))]
            if not gone:
                return []
            marks = [(tid,) for tid in gone]
            for table, column in (("tracks", "id"), ("events", "track"), ("track_genres", "track"), ("imported", "track")):
                if self.db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():      # quella dei generi la crea tagger
                    self.db.executemany(f"DELETE FROM {table} WHERE {column}=?", marks)
            out = set(gone)
            for key in ("stay", "nofree", "dropped"):
                if out & set(self.get(key, [])):
                    self.toggle(key, gone, False)
            offers, draft = self.get("offers", {}), self.get("draft")
            if out & set(offers):
                self.put("offers", {k: v for k, v in offers.items() if k not in out})
            if draft:
                draft["rows"] = [r for r in draft.get("rows") or [] if r.get("id") not in out]
                if (draft.get("params") or {}).get("excluded"):
                    draft["params"]["excluded"] = [i for i in draft["params"]["excluded"] if i not in out]
                self.put("draft", draft)
        return gone

    def guest_rows(self):
        with self.lock:
            count = dict(self.db.execute("SELECT root,COUNT(*) FROM tracks WHERE present=1 AND id LIKE ? GROUP BY root", (GUEST + "%",)).fetchall())
        return [{"path": g, "name": os.path.basename(g) or g, "count": count.get(g, 0), "read": g in self.read} for g in self.guests]

    # -- lettura ------------------------------------------------------------
    def tracks(self, new_root=None, full=False, only=None, guests=False):
        """`only`: un brano solo, senza rileggere gli altri; volume pareggiato e numero di copie li hanno solo gli elenchi interi.
        `guests`: anche i brani delle cartelle trascinate. Chi archivia, scarica o migliora non li deve contare: domani non ci sono piu."""
        with self.lock:
            self._refresh()
            if only is not None:
                out = self._listed([only] if only in self._songs else [], new_root, False)
                return out if full else [self._light(t) for t in out]
            marks = [self._names, *(self.marks[k] for k in ("tracks", "imported", "track_genres", "better", "dropped"))]
            if self._lists[0] != marks:
                self._lists = (marks, {})
            lists, key = self._lists[1], (new_root, guests and any(i.startswith(GUEST) for i in self._songs))
            if (*key, True) not in lists:
                lists[*key, True] = self._listed([i for i in self._songs if key[1] or not i.startswith(GUEST)], new_root, True)
                lists[*key, "own"] = self.shelf and self.shelf.own
            if (*key, full) not in lists:
                lists[*key, full] = [self._light(t) for t in lists[*key, True]]
            if self.shelf:
                self.shelf.own = lists[*key, "own"]
            return [t.copy() for t in lists[*key, full]]     # chi le riceve ci scrive sopra

    @staticmethod
    def _light(t):
        return {k: v for k, v in t.items() if k not in ("sec_energy", "raw")}

    def _refresh(self):
        """Rilegge solo i brani cambiati dall'ultima volta: con migliaia di canzoni rifare tutto a ogni clic costerebbe secondi."""
        unsorted, home = self.unsorted(), os.path.normcase(self.settings.get("new_root") or "")
        if self._names != (unsorted, home):                  # la cartella dei brani o quella da ordinare e un'altra: i generi vanno riletti
            self._names, self._stale = (unsorted, home), None
        stale, self._stale = self._stale, None               # se qualcosa va storto si rilegge tutto
        ask = "SELECT id,path,root,size,meta,analysis,user,error,added FROM tracks WHERE present=1"
        if stale is None:
            self._songs, rows = {}, self.db.execute(ask).fetchall()
            taken = self.db.execute("SELECT track,program,data FROM imported").fetchall()
        else:
            stale, rows, taken = list(stale), [], []
            for tid in stale:
                self._songs.pop(tid, None)
            for k in range(0, len(stale), 500):
                part = stale[k:k + 500]
                rows += self.db.execute(f"{ask} AND id IN ({','.join('?' * len(part))})", part).fetchall()
                taken += self.db.execute(f"SELECT track,program,data FROM imported WHERE track IN ({','.join('?' * len(part))})", part).fetchall()
        taken = {tid: (program, data) for tid, program, data in taken}
        for tid, path, root, size, meta, info, user, error, added in rows:
            t = {"id": tid, "path": path, "size": size, "error": error, "added": added, "guest": tid.startswith(GUEST)}
            t.update(json.loads(meta))
            t.update(json.loads(info or "{}"))
            mine = {k: v for k, v in json.loads(user or "{}").items() if v not in (None, "")}
            t["folder_genre"] = genres.canon(t["genre"], unsorted)
            theirs = {"program": taken[tid][0], **json.loads(taken[tid][1])} if tid in taken else {}
            if theirs:                                       # prima l'analisi, poi il lavoro fatto in un altro programma, poi le correzioni fatte qui
                djlib.dress(t, theirs, os.path.normcase(root) == home or genres.listed(t["folder_genre"]))
            if "bpm" in mine or "first_beat" in mine:
                t.pop("tempo", None)
            t.update(mine)
            t["genre"], t["genre_mine"] = genres.canon(t["genre"], unsorted), "genre" in mine
            t["fixed_bpm"], t["fixed_key"] = "bpm" in mine or "bpm" in theirs, "camelot" in mine or "camelot" in theirs
            t["ext"] = os.path.splitext(path)[1].lower().lstrip(".")
            t["is_base"] = t["genre"] == genres.LOOPS           # create con dj-claude: in scaletta solo se le scegli tu
            t["is_fx"] = not t["is_base"] and (t["duration"] < SHORT_SECONDS or "effett" in plain(t["genre"]))
            t["same_as"] = song_key(t["artist"], t["title"])
            t["artists"] = split_artists(t["artist"]) + remixers(t["title"])
            self._songs[tid] = (t, root)
        self._stale = set()

    def _listed(self, ids, new_root, whole):
        """I brani con cio che dipende dagli altri: versioni migliori, copie, volume e generi automatici."""
        out, here, home_of = [], self._songs, {i: root for i, (_, root) in self._songs.items()}
        better, dropped = self.get("better", {}), set(self.get("dropped", []))
        old_of = {r["new"]: old for old, r in better.items()}
        new_root = new_root and os.path.normcase(new_root)
        for tid in ids:
            if tid in dropped or (tid in better and better[tid]["new"] in here):
                continue
            t = self._songs[tid][0].copy()
            home = home_of.get(old_of.get(tid), home_of[tid])     # una versione migliore non diventa "nuova"
            t["is_new"] = bool(new_root and os.path.normcase(home) == new_root) and not t["is_base"]
            if tid in old_of:
                t["instead_of"] = old_of[tid]
                t["was"] = better[old_of[tid]].get("was", "")
                t["shift"] = better[old_of[tid]].get("offset") or 0
            out.append(t)
        songs = [t for t in out if not t["is_fx"] and not t["error"]]
        copies = Counter(t["same_as"] for t in songs)
        # Volume pareggiato: ci si allinea ai brani piu bassi, senza mai spingere oltre il massimo.
        levels = sorted(t["volume"] for t in songs if "volume" in t)
        ref = levels[len(levels) // 4] if levels else 0
        for t in out:
            t["copies"] = copies.get(t["same_as"], 1) if not t["is_fx"] else 1
            if "volume" in t:
                room = max(0.0, t["raw"]["loud"] - t["volume"])
                t["gain"] = round(min(max(ref - t["volume"], -9.0), room, 6.0), 1)
        if self.shelf:
            self.shelf.dress(out, whole)
        out.sort(key=lambda t: (plain(t["genre"]), plain(t["artist"]), plain(t["title"]), t["id"]))
        return out

    def path_of(self, tid):
        with self.lock:
            row = self.db.execute("SELECT path FROM tracks WHERE id=?", (tid,)).fetchone()
        return row[0] if row else None

    def wave(self, tid):
        with self.lock:
            row = self.db.execute("SELECT wave FROM tracks WHERE id=?", (tid,)).fetchone()
        return row[0] if row else None

    def raw_detail(self, tid):
        with self.lock:
            row = self.db.execute("SELECT detail FROM tracks WHERE id=?", (tid,)).fetchone()
        return row[0] if row else None

    def detail(self, tid):
        with self.lock:
            row = self.db.execute("SELECT detail FROM tracks WHERE id=?", (tid,)).fetchone()
        return zlib.decompress(row[0]) if row and row[0] else None

    def edit(self, tid, changes):
        allowed = {"bpm", "camelot", "genre", "artist", "title", "energy", "vote", "format", "first_beat", "bar", "phrase", "bar_conf", "cues"}
        with self.lock, self.db:
            row = self.db.execute("SELECT user FROM tracks WHERE id=?", (tid,)).fetchone()
            if not row:
                return False
            user = json.loads(row[0] or "{}")
            user.update({k: v for k, v in changes.items() if k in allowed})
            self.db.execute("UPDATE tracks SET user=? WHERE id=?", (json.dumps(user), tid))
        if self.shelf and "genre" in changes:
            self.shelf.manual(tid, changes["genre"])
        return True

    # -- versioni migliori --------------------------------------------------
    def add_file(self, path, root):
        """Analizza subito un solo file, senza rileggere tutte le cartelle."""
        tid = self._load(path, root, os.stat(path))
        if tid:
            with self.lock, self.db:
                self.db.execute("UPDATE tracks SET present=1 WHERE id=?", (tid,))
        return tid

    def _remap(self, old, new, offset):
        """Bozza, scalette salvate e gusti passano al nuovo file; i punti di entrata si spostano con lui."""
        def rows(body):
            for r in (body or {}).get("rows") or []:
                if r.get("id") == old:
                    r["id"] = new
                    for k in ("start", "end"):
                        if r.get(k) is not None:
                            r[k] = None if offset is None else round(max(0.0, r[k] + offset), 2)
            return body
        with self.lock, self.db:
            self.db.execute("UPDATE events SET track=? WHERE track=?", (new, old))
            for sid, body in self.db.execute("SELECT id,body FROM sets").fetchall():
                self.db.execute("UPDATE sets SET body=? WHERE id=?", (json.dumps(rows(json.loads(body))), sid))
            self.put("draft", rows(self.get("draft")))

    # -- dati di altri programmi --------------------------------------------
    def _carry(self, old, new, offset):
        """Lo stesso brano in un altro file: griglia e punti cue importati si spostano con l'inizio; se la versione e diversa restano genere e tonalita."""
        with self.lock, self.db:
            row = self.db.execute("SELECT program,data FROM imported WHERE track=?", (old,)).fetchone()
            if not row:
                return
            d = json.loads(row[1])
            if offset is None:
                d = {k: d[k] for k in ("genre", "camelot") if k in d}
            elif offset:
                d["tempo"] = [[round(at + offset, 4), b] for at, b in d.get("tempo") or []]
                d["hot"] = [[round(max(0.0, at + offset), 3), end and round(max(0.0, end + offset), 3), *more] for at, end, *more in d.get("hot") or []]
            self.db.execute("INSERT OR REPLACE INTO imported VALUES(?,?,?)", (new, row[0], json.dumps(d)))

    def take_in(self, program, rows, lists):
        """Quello che c'e adesso nella libreria di quel programma prende il posto di cio che si era importato prima. Il resto non cambia."""
        with self.lock, self.db:
            self.db.execute("DELETE FROM imported WHERE program=?", (program,))
            self.db.executemany("INSERT OR REPLACE INTO imported VALUES(?,?,?)", [(tid, program, json.dumps(d)) for tid, d in rows.items()])
            better = self.get("better", {})
            for old in rows:                                 # chi e stato migliorato ha un altro file: i dati seguono
                while old in better:
                    self._carry(old, better[old]["new"], better[old]["offset"])
                    old = better[old]["new"]
            had = {s["name"]: s["id"] for s in self.sets() if s["body"].get("list") == program}
            for name in set(had) - set(lists):
                self.db.execute("DELETE FROM sets WHERE id=?", (had[name],))
            for name, songs in lists.items():
                self.save_set(name, {"list": program, "rows": songs}, had.get(name))

    def newest(self, tid):
        """Il brano che oggi sta al posto di questo, se nel frattempo e stato migliorato."""
        better = self.get("better", {})
        while tid in better:
            tid = better[tid]["new"]
        return tid

    def follow(self, rows):
        """Righe di una scaletta scritte prima di uno scambio di file: passano al file nuovo, con i punti spostati."""
        better = self.get("better", {})
        for r in rows or []:
            while r.get("id") in better:
                b = better[r["id"]]
                r["id"] = b["new"]
                for k in ("start", "end"):
                    if r.get(k) is not None:
                        r[k] = None if b["offset"] is None else round(max(0.0, r[k] + b["offset"]), 2)
        return rows

    def supersede(self, old, new, offset, was="", changes=None):
        """La versione nuova prende il posto della vecchia; il file vecchio resta dov'e."""
        if old == new:
            raise ValueError("Il file è già in libreria.")
        with self.lock:                                      # gli scambi partono da piu lavori insieme
            better = self.get("better", {})
            if new in better:
                raise ValueError("Questo file è già stato sostituito da uno migliore.")
            better[old] = {"new": new, "offset": offset, "was": was}
            self.put("better", better)
            self.put("dropped", [x for x in self.get("dropped", []) if x != new])
            if self.shelf:
                self.shelf.copy(old, new)
            self.edit(new, changes or {})
            self._carry(old, new, offset)
            self._remap(old, new, offset)

    def toggle(self, key, ids, on):
        """Aggiunge o toglie dei brani da un elenco salvato, senza perdere le modifiche di un altro lavoro."""
        with self.lock:
            now = set(self.get(key, []))
            self.put(key, sorted(now | set(ids) if on else now - set(ids)))

    def present(self, ids, on):
        with self.lock, self.db:
            self.db.executemany("UPDATE tracks SET present=? WHERE id=?", [(int(on), i) for i in ids])

    def place(self, tid, path, root):
        """Il file e tornato: riprende i suoi dati, senza rianalisi."""
        with self.lock, self.db:
            self.db.execute("UPDATE tracks SET path=?,root=?,mtime=?,present=1 WHERE id=?", (path, root, os.stat(path).st_mtime, tid))

    def moved(self, tid, path, root):
        """Il file ha cambiato cartella o nome: genere, artista e titolo si rileggono da li."""
        with self.lock, self.db:
            self.db.execute("UPDATE tracks SET path=?,root=?,mtime=?,meta=? WHERE id=?",
                            (path, root, os.stat(path).st_mtime, json.dumps(read_meta(path, root)), tid))

    def user_data(self, tid):
        """Solo quello che hai corretto o votato tu."""
        with self.lock:
            row = self.db.execute("SELECT user FROM tracks WHERE id=?", (tid,)).fetchone()
        return {k: v for k, v in json.loads(row[0] or "{}").items() if v not in (None, "")} if row else {}

    def restore(self, old):
        """Torna la versione di prima, con le eventuali copie doppie sostituite dallo stesso file. Restituisce i loro codici."""
        with self.lock:
            better = self.get("better", {})
            r = better.pop(old, None)
            if not r:
                return []
            olds = [old, *(k for k, x in better.items() if x["new"] == r["new"])]
            self.put("better", {k: x for k, x in better.items() if k not in olds})
            self.put("dropped", sorted({*self.get("dropped", []), r["new"]}))
            self._remap(r["new"], old, None if r["offset"] is None else -r["offset"])
        return olds

    def move_home(self, before, after):
        """La cartella dell'app ha cambiato nome o disco: si aggiornano i percorsi di cio che contiene."""
        cut = len(before.rstrip("\\/"))
        with self.lock, self.db:
            for tid, path, root in self.db.execute("SELECT id,path,root FROM tracks").fetchall():
                if os.path.normcase(root + os.sep).startswith(os.path.normcase(before.rstrip("\\/") + os.sep)):
                    self.db.execute("UPDATE tracks SET path=?,root=? WHERE id=?",
                                    (after + path[cut:], after + root[cut:], tid))

    # -- gusti e scalette ---------------------------------------------------
    def event(self, tid, kind):
        with self.lock, self.db:
            self.db.execute("INSERT INTO events VALUES(?,?,?)", (time.time(), tid, kind))

    def events(self):
        with self.lock:
            return self.db.execute("SELECT ts,track,kind FROM events").fetchall()

    def save_set(self, name, body, set_id=None):
        with self.lock, self.db:
            if set_id:
                self.db.execute("UPDATE sets SET name=?,ts=?,body=? WHERE id=?",
                                (name, time.time(), json.dumps(body), set_id))
                return set_id
            return self.db.execute("INSERT INTO sets(name,ts,body) VALUES(?,?,?)",
                                   (name, time.time(), json.dumps(body))).lastrowid

    def sets(self):
        with self.lock:
            rows = self.db.execute("SELECT id,name,ts,body FROM sets ORDER BY ts DESC").fetchall()
        return [{"id": i, "name": n, "ts": ts, "body": json.loads(b)} for i, n, ts, b in rows]

    def set_rows(self, set_id):
        with self.lock:
            row = self.db.execute("SELECT body FROM sets WHERE id=?", (set_id,)).fetchone()
        return json.loads(row[0]).get("rows") or [] if row else []

    def delete_set(self, set_id):
        with self.lock, self.db:
            self.db.execute("DELETE FROM sets WHERE id=?", (set_id,))
