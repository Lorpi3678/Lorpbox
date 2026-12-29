"""Le librerie degli altri programmi: Rekordbox (XML esportato), Traktor (collection.nml) e Serato (cartella _Serato_). Si leggono soltanto.

`read` da la stessa forma per tutti: brani con BPM, griglia, tonalita e punti cue, e playlist come elenchi di percorsi.
`dress` mette quei dati sopra l'analisi dell'app: chi ha preparato i brani a mano ha ragione lui.
"""
import base64
import os
import re
import struct
import threading
import xml.etree.ElementTree as ET
from urllib.parse import unquote

import mutagen

import analysis
import genres

NAMES = {"rekordbox": "Rekordbox", "traktor": "Traktor", "serato": "Serato"}
PITCH = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
NEAR = 0.04          # sotto i 40 ms due griglie dicono lo stesso battito: i programmi leggono l'inizio degli MP3 in modo diverso


def key(text):
    """"8A", "Am", "1m" (Open Key), "C# min" -> Camelot; None se non si capisce."""
    text = (text or "").strip()
    m = re.fullmatch(r"0?(1[0-2]|[1-9])\s*([ABab])", text)
    if m:
        return m[1] + m[2].upper()
    m = re.fullmatch(r"0?(1[0-2]|[1-9])\s*([dm])", text)
    if m:
        return f"{(int(m[1]) + 6) % 12 + 1}{'A' if m[2] == 'm' else 'B'}"
    m = re.fullmatch(r"([A-Ga-g])\s*([#♯b♭]?)\s*(m|min|minor|maj|major|)", text) or re.fullmatch(r"([A-G])([#♯b♭]?)(M)", text)
    if not m:
        return None
    tone = PITCH[m[1].lower()] + (m[2] in ("#", "♯")) - (m[2] in ("b", "♭"))
    return analysis.camelot(tone % 12, m[3] in ("m", "min", "minor"))


def kind(path):
    """Di che programma e questo file o questa cartella; None se non e una libreria."""
    if os.path.isdir(path):
        inner = path if os.path.isfile(os.path.join(path, "database V2")) else os.path.join(path, "_Serato_")
        return "serato" if os.path.isfile(os.path.join(inner, "database V2")) else None
    return {".xml": "rekordbox", ".nml": "traktor"}.get(os.path.splitext(path)[1].lower()) if os.path.isfile(path) else None


def read(path, progress=lambda done, total: None, stop=lambda: False):
    """{"program", "tracks": [...], "lists": [{"name", "paths"}]}. Un file rovinato da ValueError."""
    what = kind(path)
    if not what:
        raise ValueError("Scegli l'XML esportato da Rekordbox, il file collection.nml di Traktor o la cartella _Serato_.")
    try:
        tracks, lists = {"rekordbox": _rekordbox, "traktor": _traktor, "serato": _serato}[what](path, progress, stop)
    except (ET.ParseError, OSError, struct.error, UnicodeDecodeError):
        raise ValueError(f"Il file di {NAMES[what]} non si legge: esportalo di nuovo.") from None
    if not tracks:
        raise ValueError(f"Nessun brano in questa libreria di {NAMES[what]}.")
    return {"program": what, "tracks": tracks, "lists": [x for x in lists if x["paths"]]}


def _number(text, other=0.0):
    try:
        v = float(str(text).replace(",", "."))
        return v if abs(v) < 1e9 else other                  # anche "nan" e "inf" non sono numeri buoni
    except (TypeError, ValueError):
        return other


def _track(path, title="", artist="", genre="", seconds=0.0, bpm=0.0, camelot=None, tempo=(), hot=()):
    """`tempo`: tratti [secondo del primo uno, BPM]; `hot`: [secondo, fine o None, numero o -1, nome, colore]."""
    tempo = sorted([round(a, 4), round(b, 3)] for a, b in tempo if 20 <= b <= 1000)
    if tempo:                                                # il BPM e quello del tratto piu lungo
        ends = [t[0] for t in tempo[1:]] + [max(seconds, tempo[-1][0] + 1)]
        long = {}
        for (at, b), end in zip(tempo, ends):
            long[round(b, 1)] = long.get(round(b, 1), 0) + end - at
        most = max(long, key=long.get)
        bpm = next(b for _, b in tempo if round(b, 1) == most)
    return {"path": path, "title": title or "", "artist": artist or "", "genre": genre or "", "seconds": seconds,
            "bpm": round(bpm, 3) if 20 <= bpm <= 1000 else None, "camelot": camelot, "tempo": tempo,
            "hot": sorted(([round(max(0.0, a), 3), round(b, 3) if b and b > a else None, n if 0 <= n < 8 else -1, (name or "")[:60], color] for a, b, n, name, color in hot), key=lambda c: c[0])}


# -- Rekordbox ----------------------------------------------------------------
def _place(url):
    """file://localhost/C:/Musica/Brano%20uno.mp3 -> C:\\Musica\\Brano uno.mp3"""
    path = unquote(re.sub(r"^file://(localhost)?", "", url or ""))
    return os.path.normpath(path.lstrip("/")) if re.match(r"/[A-Za-z]:", path) else path


def _rekordbox(path, progress, stop):
    tracks, by_id, above, lists = [], {}, [], []
    for event, e in ET.iterparse(path, events=("start", "end")):
        if event == "start":
            above.append(e.tag)
            if len(above) == 1 and e.tag != "DJ_PLAYLISTS":
                raise ValueError("Questo XML non viene da Rekordbox: usa File, Esporta raccolta in formato xml.")
            continue
        above.pop()
        if e.tag == "TRACK" and above[-1:] == ["COLLECTION"]:
            place, tempo, hot = _place(e.get("Location")), [], []
            for x in e.iter("TEMPO"):
                b = _number(x.get("Bpm"))
                if b > 0:                                    # Battito: quale dei quattro battiti e questo
                    tempo.append((_number(x.get("Inizio")) + (5 - int(_number(x.get("Battito"), 1))) % 4 * 60 / b, b))
            for x in e.iter("POSITION_MARK"):
                color = [int(_number(x.get(c), -1)) for c in ("Red", "Green", "Blue")]
                hot.append((_number(x.get("Start")), _number(x.get("End")) if x.get("Type") == "4" else None, int(_number(x.get("Num"), -1)), x.get("Name"),
                            "#%02x%02x%02x" % tuple(color) if all(0 <= c < 256 for c in color) else None))
            if place:
                by_id[e.get("TrackID")] = place
                tracks.append(_track(place, e.get("Name"), e.get("Artist"), e.get("Genre"), _number(e.get("TotalTime")), _number(e.get("AverageBpm")), key(e.get("Tonality")), tempo, hot))
            e.clear()
        elif e.tag == "PLAYLISTS":
            _nodes(e, "", lambda n: [by_id.get(t.get("Key")) if n.get("KeyType") != "1" else _place(t.get("Key")) for t in n.findall("TRACK")], lists)
    return tracks, lists


def _nodes(parent, above, paths, lists):
    for n in parent.findall("NODE"):
        name = n.get("Name") or ""
        if n.get("Type") == "0":
            _nodes(n, above if parent.tag == "PLAYLISTS" else f"{above}{name} / ", paths, lists)
        else:
            lists.append({"name": above + name, "paths": [p for p in paths(n) if p]})


# -- Traktor ------------------------------------------------------------------
def _native(volume, folder, name):
    """C: + /:Musica/:House/: + brano.mp3; sul Mac il volume e un nome e non fa parte del percorso."""
    if re.fullmatch(r"[A-Za-z]:", volume or ""):
        return volume + folder.replace("/:", "\\") + name
    return folder.replace("/:", "/") + name


def _traktor(path, progress, stop):
    tracks, known, above, lists = [], {}, [], []
    for event, e in ET.iterparse(path, events=("start", "end")):
        if event == "start":
            above.append(e.tag)
            if len(above) == 1 and e.tag != "NML":
                raise ValueError("Questo file non viene da Traktor: scegli collection.nml.")
            continue
        above.pop()
        if e.tag == "ENTRY" and above[-1:] == ["COLLECTION"]:
            at, info = e.find("LOCATION"), e.find("INFO")
            if at is not None and at.get("FILE"):
                place = _native(at.get("VOLUME"), at.get("DIR") or "", at.get("FILE"))
                known[(at.get("VOLUME") or "") + (at.get("DIR") or "") + at.get("FILE")] = place
                info = info if info is not None else {}
                tone, speed = e.find("MUSICAL_KEY"), e.find("TEMPO")
                tone = int(_number(tone.get("VALUE"), -1)) if tone is not None else -1
                bpm, tempo, hot = _number(speed.get("BPM")) if speed is not None else 0.0, [], []
                for c in e.findall("CUE_V2"):
                    start, size, grid = _number(c.get("START")) / 1000, _number(c.get("LEN")) / 1000, c.get("TYPE") == "4"
                    name = "" if c.get("NAME") in (None, "n.n.", "AutoGrid", "Beat Marker") else c.get("NAME")
                    if grid:
                        own = c.find("GRID")
                        tempo.append((start, _number(own.get("BPM")) if own is not None else bpm))
                    if not grid or name and int(_number(c.get("HOTCUE"), -1)) >= 0:
                        hot.append((start, start + size if c.get("TYPE") == "5" else None, int(_number(c.get("HOTCUE"), -1)), name, None))
                tracks.append(_track(place, e.get("TITLE"), e.get("ARTIST"), info.get("GENRE"), _number(info.get("PLAYTIME_FLOAT") or info.get("PLAYTIME")), bpm,
                                     analysis.camelot(tone % 12, tone >= 12) if 0 <= tone < 24 else key(info.get("KEY")), tempo, hot))
            e.clear()
        elif e.tag == "PLAYLISTS":
            _folders(e, "", known, lists)
    return tracks, lists


def _folders(parent, above, known, lists):
    for n in parent.findall("NODE"):
        name = n.get("NAME") or ""
        if n.get("TYPE") == "FOLDER":
            for sub in n.findall("SUBNODES"):
                _folders(sub, above if name == "$ROOT" else f"{above}{name} / ", known, lists)
        elif n.get("TYPE") == "PLAYLIST":
            keys = [k.get("KEY") or "" for k in n.iter("PRIMARYKEY") if k.get("TYPE") == "TRACK"]
            lists.append({"name": above + name, "paths": [known[k] for k in keys if k in known]})


# -- Serato -------------------------------------------------------------------
def _fields(data):
    """Pezzi [nome di 4 lettere][lunghezza][contenuto], uno dopo l'altro."""
    at = 0
    while at + 8 <= len(data):
        name, size = data[at:at + 4].decode("ascii", "replace"), struct.unpack(">I", data[at + 4:at + 8])[0]
        yield name, data[at + 8:at + 8 + size]
        at += 8 + size


def _serato(path, progress, stop):
    folder = path if os.path.isfile(os.path.join(path, "database V2")) else os.path.join(path, "_Serato_")
    disk = os.path.dirname(os.path.abspath(folder)) if os.name != "nt" else os.path.splitdrive(os.path.abspath(folder))[0] + "\\"
    place = lambda raw: os.path.normpath(os.path.join(disk, raw.decode("utf-16-be").strip("\0").replace("/", os.sep)))
    rows, tracks, lists = [], [], []
    with open(os.path.join(folder, "database V2"), "rb") as f:
        for name, data in _fields(f.read()):
            if name == "otrk":
                r = dict(_fields(data))
                if r.get("pfil"):
                    rows.append((place(r["pfil"]), {k: r[k].decode("utf-16-be", "replace").strip("\0") for k in ("tsng", "tart", "tgen", "tbpm", "tkey", "tlen") if k in r}))
    for n, (where, r) in enumerate(rows):                    # cue e griglia stanno nei file, non nel database
        if stop():
            break
        progress(n, len(rows))
        tempo, hot = serato_tags(where) if os.path.isfile(where) else ([], [])
        clock = [_number(x) for x in re.split(r"[:.]", r.get("tlen", ""))[:2]]
        tracks.append(_track(where, r.get("tsng"), r.get("tart"), r.get("tgen"), clock[0] * 60 + clock[1] if len(clock) == 2 else 0.0, _number(r.get("tbpm")), key(r.get("tkey")), tempo, hot))
    crates = os.path.join(folder, "Subcrates")
    for name in sorted(os.listdir(crates) if os.path.isdir(crates) else [], key=str.lower):
        if name.lower().endswith(".crate"):
            with open(os.path.join(crates, name), "rb") as f:
                inside = [dict(_fields(d)).get("ptrk") for k, d in _fields(f.read()) if k == "otrk"]
            lists.append({"name": name[:-6].replace("%%", " / "), "paths": [place(p) for p in inside if p]})
    return tracks, lists


def serato_tags(path):
    """(tratti di tempo, punti cue) che Serato ha scritto dentro il file."""
    try:
        tags = mutagen.File(path).tags or {}
        blocks = {}
        if hasattr(tags, "getall"):
            blocks = {g.desc: bytes(g.data) for g in tags.getall("GEOB")}
        else:
            for name, keys in (("Serato Markers2", ("serato_markers_v2", "----:com.serato.dj:markersv2")), ("Serato BeatGrid", ("serato_beatgrid", "----:com.serato.dj:beatgrid"))):
                raw = next((tags[k][0] for k in keys if k in tags), None)
                if raw:
                    whole = _base64(raw if isinstance(raw, bytes) else raw.encode())
                    blocks[name] = whole.split(name.encode() + b"\0", 1)[-1]
        return _grid(blocks.get("Serato BeatGrid", b"")), _marks(blocks.get("Serato Markers2", b""))
    except Exception:                                        # un tag rovinato non deve fermare gli altri brani
        return [], []


def _base64(raw):
    raw = re.sub(rb"[^A-Za-z0-9+/]", b"", raw.split(b"\0", 1)[0])
    if len(raw) % 4 == 1:                                    # a volte Serato ne scrive uno di troppo
        raw += b"A"
    return base64.b64decode(raw + b"=" * (-len(raw) % 4))


def _grid(data):
    if len(data) < 6:
        return []
    count, out = struct.unpack(">I", data[2:6])[0], []
    marks = [data[6 + 8 * k:14 + 8 * k] for k in range(min(count, (len(data) - 6) // 8))]
    starts = [struct.unpack(">f", m[:4])[0] for m in marks]
    for k, m in enumerate(marks):
        if k == len(marks) - 1:
            out.append((starts[k], struct.unpack(">f", m[4:])[0]))
        elif starts[k + 1] > starts[k]:                      # gli altri dicono quanti battiti ci sono fino al prossimo
            out.append((starts[k], struct.unpack(">I", m[4:])[0] * 60 / (starts[k + 1] - starts[k])))
    return out


def _marks(data):
    data, out, at = _base64(data[2:]) if len(data) > 2 else b"", [], 2
    while at < len(data) and data[at]:
        end = data.index(b"\0", at)
        name, size = data[at:end], struct.unpack(">I", data[end + 1:end + 5])[0]
        d, at = data[end + 5:end + 5 + size], end + 5 + size
        if name == b"CUE":
            out.append((struct.unpack(">I", d[2:6])[0] / 1000, None, d[1], d[12:].split(b"\0")[0].decode("utf-8", "replace"), "#" + d[7:10].hex()))
        elif name == b"LOOP":                                # i loop hanno posti loro: fuori da Serato diventano cue senza numero
            start, stop = struct.unpack(">II", d[2:10])
            out.append((start / 1000, stop / 1000, -1, d[20:].split(b"\0")[0].decode("utf-8", "replace"), "#" + d[15:18].hex()))
    return out


# -- dove stanno i file ---------------------------------------------------------
def homes(paths):
    """Le poche cartelle che contengono questi file: la piu bassa in comune, ma mai un disco intero o la cartella dell'utente."""
    high = {os.path.normcase(os.path.expanduser("~")), os.path.normcase(os.path.dirname(os.path.expanduser("~")))}

    def split(files):
        top = os.path.commonpath([os.path.dirname(f) for f in files])
        if os.path.dirname(top) != top and os.path.normcase(top) not in high:
            return [(top, len(files))]
        below = {}
        for f in files:
            step = os.path.relpath(f, top).split(os.sep)
            if len(step) > 1:                                # i file sciolti sul disco non hanno una cartella loro
                below.setdefault(os.path.normcase(step[0]), []).append(f)
        return [x for group in below.values() for x in split(group)]
    disks = {}
    for p in paths:
        disks.setdefault(os.path.splitdrive(os.path.normcase(p))[0], []).append(p)
    return sorted((x for group in disks.values() for x in split(group)), key=lambda x: -x[1])


# -- sopra l'analisi dell'app ---------------------------------------------------
def dress(t, d, listed):
    """Mette i dati importati in un brano appena letto dal database. `listed`: la sua cartella ha gia il nome di un genere."""
    t["from"] = d["program"]
    if d.get("camelot"):
        t["camelot"], t["key_conf"] = d["camelot"], 1
    if d.get("hot"):
        t["hot"] = d["hot"]
    if d.get("genre") and not listed and genres.listed(genres.resolve(d["genre"])):
        t["genre"] = genres.resolve(d["genre"])
    if d.get("bpm"):
        t.update(_beat(t, d["bpm"], d.get("tempo") or []))


def _beat(t, bpm, tempo):
    """La griglia del DJ nell'orologio dell'app: l'uno lo dice lui, l'istante preciso la nostra analisi se parla dello stesso battito."""
    beat, own, first = 60 / bpm, t.get("bpm") or 0, t.get("first_beat", 0.0)
    same = own and abs(own / bpm - 1) < 0.0005
    out = {"bpm": bpm, "bpm_conf": 1, "bpm_parts": []}
    if len(tempo) > 1:
        parts = []
        for at, b in tempo:
            if not parts or abs(b / parts[-1][1] - 1) > 0.01:
                parts.append([round(max(0.0, at)), round(b, 1)])
        out["bpm_parts"], out["tempo"] = parts[:12] if len(parts) > 1 else [], tempo
    if not tempo:
        if not same:                                         # solo un numero: battiti della nostra analisi, se vanno d'accordo
            out.update(first_beat=round(first % beat, 4), bar=round(t.get("bar", first) % (4 * beat), 3), phrase=round(t.get("phrase", first) % (16 * beat), 3))
        return out
    one = next(at for at, b in tempo if round(b, 1) == round(bpm, 1))
    if same:
        off = (one - first + beat / 2) % beat - beat / 2
        if abs(off) <= NEAR:
            one -= off
    bar = one % (4 * beat)
    phrase = bar + 4 * beat * (round((t.get("phrase", one) - bar) / (4 * beat)) % 4 if same else round((one - bar) / (4 * beat)) % 4)
    out.update(first_beat=round(one % beat, 4), bar=round(bar, 3), phrase=round(phrase, 3), bar_conf=1)
    return out


# -- importazione ---------------------------------------------------------------
class Importer:
    """Prima si legge e si dice cosa si e trovato, poi l'utente conferma. I file della musica e la libreria dell'altro programma non si toccano."""

    def __init__(self, app):
        self.app, self.lib, self.found, self.dropped = app, app.lib, None, None
        self.status = {"running": False, "done": 0, "total": 0, "error": "", "saved": False}

    def _work(self, job, *args):
        with self.lib.lock:
            if self.status["running"]:
                raise ValueError("Importazione in corso: attendi la fine.")
            self.status = {"running": True, "done": 0, "total": 0, "error": "", "saved": False}

        def go():
            try:
                job(*args)
            except ValueError as e:
                self.status["error"] = str(e)
            except Exception as e:
                self.status["error"] = f"Errore interno: {e}"
            self.status["running"] = False
        threading.Thread(target=go, daemon=True).start()
        return {}

    def _step(self, done, total):
        self.status.update(done=done, total=total)

    def read(self, body):
        path = os.path.abspath(body["path"]) if body.get("path") else self.dropped
        if not path or not kind(path):
            raise ValueError("Scegli l'XML esportato da Rekordbox, il file collection.nml di Traktor o la cartella _Serato_.")
        self.found = None
        return self._work(self._read, path)

    def _read(self, path):
        import library
        found = read(path, self._step, self.lib.stop.is_set)
        norm = lambda p: os.path.normcase(os.path.normpath(p))
        with self.lib.lock:
            here = {norm(p): i for i, p in self.lib.db.execute("SELECT id,path FROM tracks WHERE present=1 AND id NOT LIKE ?", (library.GUEST + "%",))}
        songs = {}
        for t in self.app.tracks():
            songs.setdefault(t["same_as"], []).append(t)
        ids, outside, missing = {}, [], 0
        for t in found["tracks"]:
            p = norm(t["path"])
            if p in here:
                ids[p] = here[p]
            elif os.path.splitext(p)[1] in library.EXTS and os.path.isfile(t["path"]):
                outside.append(t["path"])
            else:                                            # spostato o su un altro computer: vale lo stesso titolo con la stessa durata
                twin = next((x for x in songs.get(library.song_key(t["artist"], t["title"]), []) if t["title"] and t["seconds"] and abs(x["duration"] - t["seconds"]) < 1.5), None)
                if twin:
                    ids[p] = twin["id"]
                missing += not twin
        own = [*self.app.trash.folders(), self.app.data_dir]
        outside = [p for p in outside if not any(library.within(p, x) for x in own)]
        self.found = {**found, "ids": ids, "outside": outside, "missing": missing, "homes": homes(outside)}

    def state(self, _=None):
        f, found = self.found, None
        if f and not self.status["running"]:
            found = {"name": NAMES[f["program"]], "tracks": len(f["tracks"]), "lists": len(f["lists"]), "cues": sum(len(t["hot"]) for t in f["tracks"]), "here": len(f["ids"]),
                     "missing": f["missing"], "folders": [{"path": p, "count": n} for p, n in f["homes"]]}
        with self.lib.lock:
            before = self.lib.db.execute("SELECT program,COUNT(*) FROM imported GROUP BY program").fetchall()
        return {**self.status, "found": found, "before": [{"program": p, "name": NAMES.get(p, p), "count": n} for p, n in before]}

    def go(self, body):
        if not self.found:
            raise ValueError("Scegli prima la libreria da importare.")
        return self._work(self._save, [p for p, _ in self.found["homes"] if p in (body.get("folders") or [])])

    def _save(self, folders):
        import library
        f = self.found
        norm = lambda p: os.path.normcase(os.path.normpath(p))
        if folders:
            self.app.set_settings({"roots": [*self.app.settings["roots"], *folders]})
        ids, new = dict(f["ids"]), [p for p in f["outside"] if any(library.within(p, x) for x in folders)]
        for n, p in enumerate(new):                          # il codice del file si sa gia prima di analizzarlo
            self._step(n, len(new))
            try:
                ids[norm(p)] = library.fingerprint(p)
            except OSError:
                continue
        rows = {ids[norm(t["path"])]: {k: t[k] for k in ("genre", "bpm", "camelot", "tempo", "hot") if t[k]} for t in f["tracks"] if norm(t["path"]) in ids}
        lists = {x["name"]: [{"id": self.lib.newest(i)} for i in dict.fromkeys(ids[norm(p)] for p in x["paths"] if norm(p) in ids)] for x in f["lists"]}
        self.lib.take_in(f["program"], rows, {k: v for k, v in lists.items() if v})
        self.found, self.status["saved"] = None, True
        if folders:
            self.app.scan({})

    def remove(self, body):
        """Toglie dati e playlist presi da un programma: i brani tornano all'analisi di Lorpbox."""
        if self.status["running"]:
            raise ValueError("Importazione in corso: attendi la fine.")
        self.lib.take_in(str(body["program"]), {}, {})
        return self.state()
