"""Generi: ascolta ogni brano, chiede ai database aperti e mette insieme le risposte. Se non bastano dice "da verificare".

Le fonti: il suono (due modelli dei laboratori di Essentia sui 400 stili di Discogs, che girano qui sul computer: EffNet, veloce, e MAEST,
piu preciso), gli stili di Discogs (con il codice gratuito dell'utente), le etichette di ListenBrainz e MusicBrainz per brano, disco e
artista, e i brani dello stesso artista che l'utente ha gia messo a posto. Se del brano non si sa niente: AcoustID (lo riconosce
dall'impronta) e Last.fm, anche loro con la chiave gratuita dell'utente. I BPM pesano sul risultato. Quello che decide l'utente non si tocca mai.
"""
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import analysis
import discover
import genres
from genres import GENRES, TO_CHECK, vague
from library import plain, remixers, split_artists

VERSION = 2                      # aumentarla fa riclassificare tutti i brani automatici
EARS = (.5, .5)                  # quanto pesano il primo e il secondo modello audio insieme
RARE = {"Electronic---Breakcore": 1.5}    # i modelli lo sentono, ma sempre un po' meno dei generi vicini piu comuni
SURE = 0.42                      # sotto questa fiducia il genere non si assegna
SITE = "https://essentia.upf.edu/models/music-style-classification/discogs-effnet/"
# Il modello e CC BY-NC-SA 4.0: non si distribuisce con Lorpbox, si scarica dal sito di chi lo ha fatto e si controlla l'impronta.
FILES = {"discogs-effnet-bsdynamic-1.onnx": "a280825b334797cf677939db8cd5762c0392aedd0ca6415dbc1cd083f045e43c",
         "discogs-effnet-bsdynamic-1.json": "1e140159496f7f932e4267b478e246bd60fbd526a7a67d3e12684a2978916420"}
# Il secondo modello (genre_discogs400, versione MAEST da 30 secondi): stessi stili nello stesso ordine, 348 MB, circa 5 secondi a brano.
DEEP = "https://essentia.upf.edu/models/feature-extractors/maest/"
DEEP_FILE, DEEP_SHA = "discogs-maest-30s-pw-2.onnx", "f914b27f066cbdfdf450bf2d373ff084c7bb7145812ef994f1c058cbdef79354"
DEEP_PATCH, DEEP_MEAN, DEEP_STD = 1876, 2.06755686098554, 1.268292820667291

# -- stili di Discogs ---------------------------------------------------------
# I 400 stili del modello audio e di Discogs, portati ai generi di qui. Chi manca tiene il suo nome (Punk, Hard Bop, Ambient...).
# Uno stile largo ne indica piu d'uno: a scegliere sono i BPM e le altre fonti.
_ELECTRONIC = {
    "House": "House", "Garage House": "House", "Ghetto House": "House", "Italo House": "House", "Hip-House": "House", "Tech House": "Tech House",
    "Deep House": "Deep House", "Progressive House": "Progressive House", "Electro House": "Electro House", "Acid House": "Acid House",
    "Tribal House": "Latin House", "Tropical House": {"Dance & EDM": .7, "Deep House": .4}, "Euro House": {"Eurodance": .7, "House": .4},
    "Bassline": {"Bass House": .7, "UK Garage": .4, "House": .3}, "Speed Garage": "UK Garage", "UK Garage": "UK Garage",
    "Techno": "Techno", "Deep Techno": "Techno", "Dub Techno": "Techno", "Minimal": "Minimal", "Minimal Techno": "Minimal", "Acid": "Acid Techno",
    "Hard Techno": "Hard Techno", "Schranz": "Hard Techno", "Tribal": {"Tekno & Tribe": .6, "Techno": .3},
    "Trance": "Trance", "Progressive Trance": "Trance", "Tech Trance": {"Trance": .5, "Hard Trance": .5, "Techno": .3}, "Hard Trance": "Hard Trance",
    "Psy-Trance": "Psytrance", "Goa Trance": "Psytrance", "Eurodance": "Eurodance", "Italodance": "Eurodance", "Hands Up": "Eurodance",
    "Hi NRG": "Eurodance", "Eurobeat": "Eurodance", "Dance-pop": {"Dance & EDM": .6, "Pop": .5},
    "Hardstyle": {"Hardstyle": 1, "Rawstyle": .7, "Hard Techno": .3}, "Jumpstyle": "Jumpstyle", "Hard House": "Jumpstyle", "Donk": "Jumpstyle",
    "Makina": {"Hard Trance": .5, "Happy Hardcore": .5}, "Happy Hardcore": "Happy Hardcore", "Gabber": "Hardcore", "Speedcore": {"Uptempo": 1, "Hardcore": .3},
    "Hardcore": {"Hardcore": 1, "Frenchcore": .7, "Uptempo": .6, "Rawstyle": .5, "Hard Techno": .3, "J-Core": .4},
    "Breakcore": {"Breakcore": 1, "Hyperflip & Dariacore": .5}, "Drum n Bass": "Drum & Bass", "Halftime": {"Drum & Bass": .5, "Dubstep": .5},
    "Jungle": "Jungle", "Dubstep": "Dubstep", "Breakbeat": "Breakbeat", "Breaks": "Breakbeat", "Big Beat": "Breakbeat", "Progressive Breaks": "Breakbeat",
    "Disco": "Disco & Funk", "Euro-Disco": "Nu Disco", "Italo-Disco": "Nu Disco", "Nu-Disco": "Nu Disco", "Synthwave": "Synthwave",
    "Downtempo": "Afterhours & Chill", "Chillwave": "Afterhours & Chill", "Ghetto": "Jersey Club", "Juke": "Jersey Club",
    "Hip Hop": "Hip Hop & Trap", "Dub": "Dancehall & Reggae", "Latin": {"Latin House": .5, "Reggaeton": .3}, "Grime": {"Hip Hop & Trap": .5, "UK Garage": .4},
}
_FAMILY = {"Hip Hop": "Hip Hop & Trap", "Reggae": "Dancehall & Reggae", "Pop": "Pop"}      # qui ogni stile finisce nello stesso genere
_OTHERS = {
    "Hip Hop---Trip Hop": "Afterhours & Chill", "Hip Hop---Electro": "Electro", "Hip Hop---Miami Bass": {"Baile Funk": .4, "Hip Hop & Trap": .6},
    "Funk / Soul---Afrobeat": "Afrobeats", "Jazz---Afrobeat": "Afrobeats", "Latin---Reggaeton": "Reggaeton", "Latin---Cumbia": "Moombahton",
    "Latin---Guaracha": {"Latin House": .4, "Guaracha": .6}, "Electronic---Hardcore": _ELECTRONIC["Hardcore"],
    **{f"Funk / Soul---{s}": "Disco & Funk" for s in ("Disco", "Boogie", "Funk", "P.Funk", "Free Funk")},
    **{f"Funk / Soul---{s}": "R&B & Soul" for s in ("Contemporary R&B", "Neo Soul", "New Jack Swing", "Rhythm & Blues", "Soul", "Swingbeat", "UK Street Soul")},
}
# Dicono com'e il suono, non che genere e: da soli non bastano.
_TEXTURE = {"Noise", "Rhythmic Noise", "Experimental", "Industrial", "Leftfield", "Abstract", "Glitch", "Power Electronics", "Electro", "Sound Collage", "IDM"}


_NAMED = {genres.key(n): n for n in GENRES}               # il nome che il catalogo usa oggi


def from_style(style):
    """'Electronic---Schranz' -> {'Hard Techno': 1}."""
    family, name = style.split("---", 1)
    hit = _OTHERS.get(style) or (_ELECTRONIC.get(name) if family == "Electronic" else _FAMILY.get(family))
    if hit is None:
        return {name: .5 if name in _TEXTURE else 1}
    return {_NAMED.get(genres.key(g), g): w for g, w in (hit if isinstance(hit, dict) else {hit: 1}).items()}


_TIGHTER = {"Hardcore": (165, 200)}      # a 160 Discogs chiama "Hardcore" anche l'Hard Techno e la Rawstyle di oggi


def bpm_fit(name, bpm):
    """1 se il brano sta nei BPM del genere, poi scende: e un peso, non un divieto. Meta e doppio valgono quasi come il BPM giusto."""
    if name not in GENRES or not bpm:
        return 1.0
    lo, hi = _TIGHTER.get(name) or GENRES[name]["bpm"]
    best = 0.0
    for k, worth in ((1, 1.0), (2, .8), (.5, .8)):
        far = max(math.log2(lo / (bpm * k)), math.log2(bpm * k / hi), 0)
        best = max(best, worth * math.exp(-.5 * (far / .06) ** 2))
    return .08 + .92 * best


# I generi fuori dal catalogo (rock, jazz, classica...): lo stile se e chiaro, altrimenti la famiglia.
PARENTS = {"Rock": "Rock", "Jazz": "Jazz", "Blues": "Blues", "Classical": "Classical", "Folk, World, & Country": "Folk & World", "Latin": "Latin",
           "Stage & Screen": "Soundtrack", "Brass & Military": "Brass & Marches", "Children's": "Children's Music", "Non-Music": "Spoken Word"}
_NAMES = {
    "Blues": "Boogie Woogie|Chicago Blues|Country Blues|Delta Blues|Electric Blues|Harmonica Blues|Jump Blues|Louisiana Blues|Modern Electric Blues|Piano Blues|Rhythm & Blues|Texas Blues",
    "Brass & Military": "Brass Band|Marches|Military",
    "Children's": "Educational|Nursery Rhymes|Story",
    "Classical": "Baroque|Choral|Classical|Contemporary|Impressionist|Medieval|Modern|Neo-Classical|Neo-Romantic|Opera|Post-Modern|Renaissance|Romantic",
    "Folk, World, & Country": "African|Bluegrass|Cajun|Canzone Napoletana|Catalan Music|Celtic|Country|Fado|Flamenco|Folk|Gospel|Highlife|Hillbilly|Hindustani|Honky Tonk|Indian Classical|Laïkó|Nordic|Pacific|Polka|Raï|Romani|Soukous|Séga|Volksmusik|Zouk|Éntekhno",
    "Jazz": "Afro-Cuban Jazz|Afrobeat|Avant-garde Jazz|Big Band|Bop|Bossa Nova|Contemporary Jazz|Cool Jazz|Dixieland|Easy Listening|Free Improvisation|Free Jazz|Fusion|Gypsy Jazz|Hard Bop|Jazz-Funk|Jazz-Rock|Latin Jazz|Modal|Post Bop|Ragtime|Smooth Jazz|Soul-Jazz|Space-Age|Swing",
    "Latin": "Afro-Cuban|Baião|Batucada|Beguine|Bolero|Boogaloo|Bossanova|Cha-Cha|Charanga|Compas|Cubano|Cumbia|Descarga|Forró|Guaguancó|Guajira|Guaracha|MPB|Mambo|Mariachi|Merengue|Norteño|Nueva Cancion|Pachanga|Porro|Ranchera|Reggaeton|Rumba|Salsa|Samba|Son|Son Montuno|Tango|Tejano|Vallenato",
    "Non-Music": "Audiobook|Comedy|Dialogue|Education|Field Recording|Interview|Monolog|Poetry|Political|Promotional|Radioplay|Religious|Spoken Word",
    "Rock": "AOR|Acid Rock|Acoustic|Alternative Rock|Arena Rock|Art Rock|Atmospheric Black Metal|Avantgarde|Beat|Black Metal|Blues Rock|Brit Pop|Classic Rock|Coldwave|Country Rock|Crust|Death Metal|Deathcore|Deathrock|Depressive Black Metal|Doo Wop|Doom Metal|Dream Pop|Emo|Ethereal|Experimental|Folk Metal|Folk Rock|Funeral Doom Metal|Funk Metal|Garage Rock|Glam|Goregrind|Goth Rock|Gothic Metal|Grindcore|Grunge|Hard Rock|Hardcore|Heavy Metal|Indie Rock|Industrial|Krautrock|Lo-Fi|Lounge|Math Rock|Melodic Death Metal|Melodic Hardcore|Metalcore|Mod|Neofolk|New Wave|No Wave|Noise|Noisecore|Nu Metal|Oi|Parody|Pop Punk|Pop Rock|Pornogrind|Post Rock|Post-Hardcore|Post-Metal|Post-Punk|Power Metal|Power Pop|Power Violence|Prog Rock|Progressive Metal|Psychedelic Rock|Psychobilly|Pub Rock|Punk|Rock & Roll|Rockabilly|Shoegaze|Ska|Sludge Metal|Soft Rock|Southern Rock|Space Rock|Speed Metal|Stoner Rock|Surf|Symphonic Rock|Technical Death Metal|Thrash|Twist|Viking Metal|Yé-Yé",
    "Stage & Screen": "Musical|Score|Soundtrack|Theme",
}
STYLES_ELSEWHERE = [f"{f}---{n}" for f, names in _NAMES.items() for n in names.split("|")] + [f"{f}---{f}" for f in ("Rock", "Jazz", "Blues", "Classical")]
STYLE_PARENT = {n: PARENTS[f] for f, n in (s.split("---") for s in STYLES_ELSEWHERE) if f"{f}---{n}" not in _OTHERS}


# -- ascolto ------------------------------------------------------------------
RATE, SIZE, STEP, PATCH, PATCHES = 16000, 512, 256, 128, 48      # quelli con cui il modello e stato addestrato; 48 pezzi da 2 secondi


def _mel():
    """Le 96 bande (scala di Slaney, area uno) che si aspetta il modello."""
    hz = lambda m: np.where(m < 15, m * 200 / 3, 1000 * np.exp((m - 15) * np.log(6.4) / 27))
    edge = hz(np.linspace(0, 15 + np.log(8) / np.log(6.4) * 27, 98))
    freq = np.linspace(0, RATE / 2, SIZE // 2 + 1)
    up, down = (freq - edge[:-2, None]) / np.diff(edge)[:-1, None], (edge[2:, None] - freq) / np.diff(edge)[1:, None]
    return (np.maximum(0, np.minimum(up, down)) * 2 / (edge[2:] - edge[:-2])[:, None]).astype("f4")


class Ear:
    """Il modello audio. Si scarica la prima volta che serve e si carica una volta sola."""

    def __init__(self, folder):
        self.folder, self.session, self.why, self.again = folder, None, "", 0
        self.second, self.again2 = None, 0

    def _fetch(self, name, site=SITE, sha=None):
        path = os.path.join(self.folder, name)
        if os.path.isfile(path):
            return path
        os.makedirs(self.folder, exist_ok=True)
        part, h = path + ".parziale", hashlib.sha256()
        with urllib.request.urlopen(urllib.request.Request(site + name, headers={"User-Agent": discover.AGENT}), timeout=60) as r, open(part, "wb") as f:
            while block := r.read(262144):
                h.update(block)
                f.write(block)
        if h.hexdigest() != (sha or FILES[name]):
            os.remove(part)
            raise OSError("il modello audio scaricato non è quello atteso")
        os.replace(part, path)
        return path

    def ready(self):
        """Vero se si puo ascoltare; altrimenti `why` dice perche e si va avanti con le altre fonti."""
        if self.session or time.time() < self.again:
            return bool(self.session)
        try:
            import onnxruntime
            model, info = (self._fetch(n) for n in FILES)
            with open(info, encoding="utf-8") as f:
                self.styles = json.load(f)["classes"]
            opt = onnxruntime.SessionOptions()
            opt.intra_op_num_threads = 2                     # in sottofondo: il PC serve anche ad altro
            self.session = onnxruntime.InferenceSession(model, opt, providers=["CPUExecutionProvider"])
            self.mel, self.window, self.why = _mel(), np.hanning(SIZE).astype("f4"), ""
        except Exception as e:
            self.why, self.again = str(e) or type(e).__name__, time.time() + 600
        return bool(self.session)

    def deep(self):
        """Vero se c'e anche il secondo modello. La prima volta lo scarica: finche manca si decide con il primo e poi si torna sul brano."""
        if self.second or time.time() < self.again2 or not self.ready():
            return bool(self.second)
        try:
            import onnxruntime
            model = self._fetch(DEEP_FILE, DEEP, DEEP_SHA)
            opt = onnxruntime.SessionOptions()
            opt.intra_op_num_threads = max(2, min(5, (os.cpu_count() or 4) // 3))
            self.second, self.why = onnxruntime.InferenceSession(model, opt, providers=["CPUExecutionProvider"]), ""
        except Exception as e:
            self.why, self.again2 = str(e) or type(e).__name__, time.time() + 600
        return bool(self.second)

    def rest(self):
        """Coda finita: il secondo modello occupa mezzo giga di memoria."""
        self.second = None

    def _sound(self, path):
        p = subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0", "-t", str(analysis.MAX_SECONDS),
                            "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           stdin=subprocess.DEVNULL, creationflags=analysis.NO_WINDOW)
        return np.nan_to_num(np.frombuffer(p.stdout, "<f4"))

    def _bands(self, x, s, size):
        frames = np.lib.stride_tricks.sliding_window_view(x[s * STEP:(s + size - 1) * STEP + SIZE], SIZE)[::STEP]
        power = np.abs(np.fft.rfft(frames * self.window, axis=1)).astype("f4") ** 2
        return np.log10(1 + 10000 * (power @ self.mel.T))

    def _best(self, score):
        return [[self.styles[i], round(float(score[i]), 3)] for i in np.argsort(-score)[:12] if score[i] >= .03]

    def hear(self, path):
        """[[stile, punti]] dal piu probabile: la media di 48 pezzi presi lungo il brano, senza inizio e fine."""
        x = self._sound(path)
        count = (len(x) - SIZE) // STEP + 1
        if count < PATCH:
            return []
        first, last = (count * .1, count * .9 - PATCH) if count > PATCH * 2 else (0, count - PATCH)
        out = [self._bands(x, s, PATCH) for s in np.unique(np.linspace(first, max(first, last), PATCHES).astype(int))]
        return self._best(self.session.run(["activations"], {"melspectrogram": np.stack(out).astype("f4")})[0].mean(axis=0))

    def study(self, path):
        """Come `hear`, con il secondo modello: tre pezzi da 30 secondi. Un brano piu corto si ripete."""
        x = self._sound(path)
        if len(x) < SIZE + PATCH * STEP:
            return []
        if len(x) < SIZE + DEEP_PATCH * STEP:
            x = np.tile(x, (SIZE + DEEP_PATCH * STEP) // len(x) + 1)
        count = (len(x) - SIZE) // STEP + 1
        out = []
        for s in np.unique(np.linspace(min(count * .1, count - DEEP_PATCH), max(count * .9 - DEEP_PATCH, min(count * .1, count - DEEP_PATCH)), 3).astype(int)):
            bands = (self._bands(x, s, DEEP_PATCH) - DEEP_MEAN) / (2 * DEEP_STD)
            out.append(self.second.run(["activations"], {"melspectrogram": bands.astype("f4")[None]})[0][0])
        return self._best(np.mean(out, axis=0))


# -- Discogs e ListenBrainz -----------------------------------------------------
_dg_lock, _dg_last = threading.Lock(), [0.0]


def discogs_styles(token, artist, title):
    """{stile: peso} dai dischi di Discogs con quel brano. Serve il codice personale gratuito; al massimo 55 richieste al minuto."""
    name = re.sub(r"\s*[(\[](?:feat|ft|original|extended|radio|official)\b.*?[)\]]", "", title, flags=re.I).strip()
    who = (split_artists(artist) or [artist])[0]
    url = "https://api.discogs.com/database/search?" + urllib.parse.urlencode({"type": "release", "artist": who, "track": name, "per_page": 15})
    req = urllib.request.Request(url, headers={"User-Agent": discover.AGENT, "Authorization": f"Discogs token={token}"})
    for attempt in range(2):
        with _dg_lock:
            time.sleep(max(0, 1.1 - (time.time() - _dg_last[0])))
            _dg_last[0] = time.time()
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                rows = json.loads(r.read(5_000_000).decode("utf-8", "replace")).get("results") or []
            break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise PermissionError("codice di Discogs non valido") from None
            if e.code != 429 or attempt:
                raise
            time.sleep(60)
    out = Counter()
    for r in rows:
        by = plain(re.sub(r"\s*\(\d+\)|\*", "", (r.get("title") or "").split(" - ")[0]))
        if plain(who) not in by:                             # raccolte e omonimi: gli stili sono quelli di altri brani
            continue
        styles, families = r.get("style") or [], r.get("genre") or []
        for s in styles:
            out[f"{_family(s, families)}---{s}"] += 1 / len(styles)
    return dict(out)


def _family(style, families):
    if style in _ELECTRONIC and "Electronic" in families:
        return "Electronic"
    return next((f for f in families if f"{f}---{style}" in _OTHERS), next((f for f in families if f != "Electronic"), "Electronic"))


def song_tags(songs):
    """{(artista, titolo): [[etichetta, voti]]} del brano e del disco, fino a 40 per volta (ListenBrainz, dati aperti). Solo per chi ha riconosciuto."""
    rows = discover.fetch("https://labs.api.listenbrainz.org/acr-lookup/json", 30,
                          [{"artist_credit_name": a, "recording_name": t} for a, t in songs])
    of = {r["recording_mbid"]: (r["artist_credit_arg"], r["recording_arg"]) for r in rows if r.get("recording_mbid")}
    return {of[k]: v for k, v in _recording_tags(of).items()}


def _recording_tags(ids):
    """{codice MusicBrainz: [[etichetta, voti]]} per le registrazioni chieste."""
    out, ids = {}, list(ids)
    if not ids:
        return out
    for mbid, r in discover.listenbrainz("metadata/recording/", 40, recording_mbids=",".join(ids), inc="tag").items():
        tags = Counter()
        for part, worth in (("recording", 1.5), ("release_group", 1)):      # del brano valgono piu che del disco
            for x in (r.get("tag") or {}).get(part) or []:
                tags[x["tag"]] += worth * max(0, x.get("count") or 0)
        if mbid in ids:
            out[mbid] = [[t, round(n, 1)] for t, n in tags.most_common(12) if n > 0]
    return out


# -- riserve: AcoustID e Last.fm --------------------------------------------------
_wait_lock, _wait_last = threading.Lock(), {}


def _polite(site, pause):
    with _wait_lock:
        time.sleep(max(0, pause - (time.time() - _wait_last.get(site, 0))))
        _wait_last[site] = time.time()


def _ask(url, data=None):
    """La risposta JSON anche quando il sito segnala un errore: il motivo e scritto li."""
    req = urllib.request.Request(url, data and urllib.parse.urlencode(data).encode(), {"User-Agent": discover.AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read(5_000_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read(100_000).decode("utf-8", "replace"))
        except ValueError:
            raise e from None


def fpcalc():
    """Il programma di AcoustID che calcola l'impronta: dentro Lorpbox, o tra gli strumenti quando si lavora sul codice."""
    if getattr(sys, "frozen", False):
        path = os.path.join(sys._MEIPASS, "fpcalc.exe")
    else:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "strumenti", "cache", "fpcalc", "fpcalc.exe")
    return path if os.path.isfile(path) else None


def acoustid_tags(key, path):
    """[[etichetta, voti]] del brano riconosciuto dall'impronta del suono, anche se nome e titolo sono sbagliati. Al massimo 3 richieste al secondo."""
    exe = fpcalc()
    if not exe:
        return []
    p = subprocess.run([exe, "-json", path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=analysis.NO_WINDOW, timeout=60)
    try:
        mark = json.loads(p.stdout.decode("utf-8", "replace"))
    except ValueError:
        return []                                            # file che fpcalc non sa leggere
    _polite("acoustid", .4)
    r = _ask("https://api.acoustid.org/v2/lookup", {"format": "json", "client": key, "meta": "recordingids", "duration": round(mark["duration"]), "fingerprint": mark["fingerprint"]})
    if r.get("status") != "ok":
        if (r.get("error") or {}).get("code") == 4:
            raise PermissionError("chiave di AcoustID non valida")
        raise ValueError("AcoustID non risponde")
    ids = [x["id"] for hit in r.get("results") or [] if hit.get("score", 0) >= .85 for x in hit.get("recordings") or []][:10]
    out = Counter()
    for tags in _recording_tags(dict.fromkeys(ids)).values():
        out.update(dict(tags))
    return [[t, round(n, 1)] for t, n in out.most_common(12)]


def lastfm_tags(key, artist, title):
    """[[etichetta, voti]] da Last.fm: quelle del brano o, se non ne ha, quelle dell'artista, che valgono meno. I punti vanno da 0 a 100."""
    who = (split_artists(artist) or [artist])[0]
    for method, names, worth in (("track.gettoptags", {"artist": who, "track": title}, 20), ("artist.gettoptags", {"artist": who}, 60)):
        _polite("lastfm", .25)
        r = _ask("https://ws.audioscrobbler.com/2.0/?" + urllib.parse.urlencode({"method": method, **names, "autocorrect": 1, "api_key": key, "format": "json"}))
        if r.get("error") in (4, 10, 26):
            raise PermissionError("chiave di Last.fm non valida")
        if r.get("error") not in (None, 6):                  # 6: non lo conosce
            raise ValueError("Last.fm non risponde")
        rows = (r.get("toptags") or {}).get("tag") or []
        tags = [[x["name"], round(int(x.get("count") or 0) / worth, 1)] for x in (rows if isinstance(rows, list) else [rows]) if int(x.get("count") or 0) >= 10][:12]
        if any(named(t) or plain(t) in _STYLE_WORDS for t, _ in tags):
            return tags
    return []


# -- decisione ----------------------------------------------------------------
# "electronic" e simili non dicono niente; queste parole nei titoli vogliono dire altro.
_WORDS = {plain(p): n for n, g in reversed(GENRES.items()) for p in (*g["tags"], *g["free"], n)}
_WORDS.update({plain(k): _NAMED[genres.key(v)] for k, v in genres.ALIASES.items() if genres.key(v) in _NAMED and len(k) > 3})
_STYLE_WORDS = {plain(s.split("---")[1]): s for s in STYLES_ELSEWHERE}
NOT_IN_TITLES = {"dance", "pop", "house", "techno", "trance", "disco", "funk", "trap", "soul", "dub", "latin", "acid", "wave", "breaks", "jungle", "minimal",
                 "tribe", "riddim", "bassline", "boogie", "drill", "reggae", "hardcore", "edm", "uptempo", "2 step", "downtempo", "phonk", "garage", "tech",
                 "chill", "music", "psy", "rap", "gabber"}


def aliases():
    """Come si puo scrivere un genere nella ricerca: "hard-techno", "hardtechno" e "schranz" sono Hard Techno."""
    out = {plain(p).replace(" ", ""): g for p, g in _WORDS.items() if p not in NOT_IN_TITLES}
    out.update({plain(n).replace(" ", ""): n for n in STYLE_PARENT})
    out.update({plain(k).replace(" ", ""): _NAMED[genres.key(v)] for k, v in genres.ALIASES.items() if genres.key(v) in _NAMED})
    return {**out, **{plain(n).replace(" ", ""): n for n in GENRES}}


def named(text, words=None):
    """Generi scritti in un testo, dal nome piu lungo: "hard techno" non conta anche come "techno"."""
    line, found = f" {plain(text)} ", []
    for p in sorted(words or _WORDS, key=len, reverse=True):
        if f" {p} " in line:
            found.append(p)
            line = line.replace(f" {p} ", " | ")
    return found


def _share(votes):
    total = sum(votes.values())
    return {k: v / total for k, v in votes.items()} if total else {}


def _from_tags(tags):
    """[[etichetta, voti]] -> quote per genere."""
    out = Counter()
    for tag, n in tags:
        hits = {_WORDS[p]: 1 for p in named(tag)} or (from_style(_STYLE_WORDS[plain(tag)]) if plain(tag) in _STYLE_WORDS else {})
        for g, w in hits.items():
            out[g] += w * n
    return _share(out)


def _from_styles(styles):
    out = Counter()
    for s, n in styles:
        for g, w in from_style(s).items():
            out[g] += w * n
    return out


def classify(t, audio=(), discogs=None, tags=(), artists=None, site=(), known=(), audio2=()):
    """Il genere di `t` ({artist, title, bpm, bpm_conf}) con i punteggi. `known`: [(artisti, genere)] messi a posto dall'utente."""
    votes, by = Counter(), Counter()                         # `by`: quanto ha contato ogni fonte per ogni genere

    def add(source, shares, worth):
        for g, v in shares.items():
            votes[g] += worth * v
            by[source, g] += worth * v
    title = t.get("title") or ""
    inside = " ".join(re.findall(r"[(\[]([^)\]]*)[)\]]", title))
    said = [p for p in named(inside) if p not in NOT_IN_TITLES] or [p for p in named(title) if p not in NOT_IN_TITLES]
    add("title", _share(Counter(_WORDS[p] for p in said)), 1.2)
    add("discogs", _share(_from_styles((discogs or {}).items())), 1.2)
    first, second = EARS if audio and audio2 else (1.0, 1.0)            # quando ci sono tutti e due i modelli decidono insieme
    add("essentia_discogs400", _from_styles((s, n * RARE.get(s, 1)) for s, n in audio), first)
    add("maest_discogs400", _from_styles((s, n * RARE.get(s, 1)) for s, n in audio2), second)
    add("listenbrainz", _from_tags(tags), .5 * min(1, sum(n for _, n in tags) / 5))
    add("site", _from_tags([[s, 1] for s in site]), .25)
    remix = [plain(a) for a in remixers(title)]              # un remix suona come chi lo ha fatto, non come l'originale
    who = remix or [plain(a) for a in split_artists(t.get("artist"))[:3]]
    mine = Counter(g for names, g in known if set(who) & set(names))
    add("library", _share(mine), .9 * min(1, sum(mine.values()) / 3))
    near = Counter()
    for a in who:
        near.update(_from_tags([[x, 1 / (n + 2)] for n, x in enumerate((artists or {}).get(a) or [])]))
    add("artist_tags", _share(near), .35)

    trust = min(1.0, max(0.0, t.get("bpm_conf", 1.0)))       # con BPM incerti il controllo pesa meno
    for g in votes:
        votes[g] *= 1 - trust * (1 - bpm_fit(g, t.get("bpm")))
    top = [(g, v) for g, v in votes.most_common(6) if v > .02]
    if not top:
        return {"primary_genre": None, "secondary_genres": [], "confidence": 0.0, "source": ""}
    total = sum(v for _, v in top[:3])
    name = top[0][0]
    kin = sum(v for g, v in top[1:3] if name in genres.FAMILIES and g in GENRES and GENRES[g]["family"] == name)
    confidence = (top[0][1] + kin / 2) / total * min(1, top[0][1] / .3)       # House contro Bass House non e un dubbio: House resta vero
    if confidence < SURE and name in STYLE_PARENT:           # Punk o Grunge? Di sicuro e Rock
        homes = Counter()
        for g, v in top:
            homes[STYLE_PARENT.get(g, g)] += v
        parent, v = homes.most_common(1)[0]
        if parent not in GENRES and v / sum(homes.values()) >= .6 and v >= .3:
            name, confidence = parent, round(v / sum(homes.values()) * .8, 3)
            top = [(parent, v), *top]
    source = max((s for s, g in by if g == top[0][0]), key=lambda s: by[s, top[0][0]], default="essentia_discogs400")
    return {"primary_genre": name if confidence >= SURE else None, "confidence": round(confidence, 3), "source": source,
            "secondary_genres": [[g, round(v / sum(x for _, x in top), 3)] for g, v in top]}


# -- archivio dei generi --------------------------------------------------------
class Store:
    """Una riga per brano. Chi non ha riga sta nella cartella che ha scelto l'utente, e quella vale.

    `version` 0: da classificare (o da rifare). `manual_override` 1: deciso dall'utente, la coda non lo guarda.
    """
    COLUMNS = ("primary_genre", "secondary_genres", "confidence", "bpm", "source", "manual_override", "audio", "audio2", "clues", "version", "retry", "ts")

    def __init__(self, lib):
        self.lib, self.own, self._rows, self._stale = lib, {}, {}, None
        with lib.lock, lib.db:
            lib.db.executescript("""
                CREATE TABLE IF NOT EXISTS track_genres(track TEXT PRIMARY KEY, primary_genre TEXT, secondary_genres TEXT DEFAULT '[]',
                    confidence REAL DEFAULT 0, bpm REAL, source TEXT DEFAULT '', manual_override INTEGER DEFAULT 0, audio TEXT,
                    clues TEXT DEFAULT '{}', version INTEGER DEFAULT 0, retry REAL DEFAULT 0, ts REAL);
                CREATE INDEX IF NOT EXISTS by_genre ON track_genres(primary_genre);
                CREATE TABLE IF NOT EXISTS genre_cache(k TEXT PRIMARY KEY, v TEXT, ts REAL);
            """)
            if "audio2" not in {r[1] for r in lib.db.execute("PRAGMA table_info(track_genres)")}:
                lib.db.execute("ALTER TABLE track_genres ADD COLUMN audio2 TEXT")
            lib.watch("track_genres", "track", lambda tid: self._stale is not None and self._stale.add(tid))

    def rows(self, only=None):
        """Tutti o uno solo. Dalla seconda volta si rileggono solo quelli cambiati; chi li riceve non ci scrive sopra."""
        with self.lib.lock:
            stale, self._stale = self._stale, set()
            if stale is None:
                self._rows = self._read()
            else:
                for tid in stale:
                    self._rows.pop(tid, None)
                    self._rows.update(self._read(tid))
            if only is not None:
                return {only: self._rows[only]} if only in self._rows else {}
            return dict(self._rows)

    def _read(self, only=None):
        out = {}
        for tid, *r in self.lib.db.execute(f"SELECT track,{','.join(self.COLUMNS)} FROM track_genres" + (" WHERE track=?" if only else ""), (only,) if only else ()).fetchall():
            r = dict(zip(self.COLUMNS, r))
            out[tid] = {**r, "secondary_genres": json.loads(r["secondary_genres"] or "[]"), "clues": json.loads(r["clues"] or "{}"),
                        **{k: json.loads(r[k]) if r[k] else None for k in ("audio", "audio2")}}
        return out

    def named(self, genre):
        """Il genere con il nome della cartella che l'utente usa gia: House sta in "House & Disco"."""
        return self.own.get(genres.key(genre), genre)

    def dress(self, tracks, whole):
        """Mette nei brani il genere automatico. Chi e deciso dall'utente, a mano o con la sua cartella, resta com'e."""
        rows = self.rows()
        for t in tracks:
            r = rows.get(t["id"])
            t["genre_lock"] = t["genre_mine"] or not r or bool(r["manual_override"])
        if whole:
            own = {}
            for t in tracks:
                if t["genre_lock"] and not t["is_fx"] and not t["is_base"] and not vague(t["genre"]):
                    for part in (t["genre"], *(p for p in re.split(r"\s*[&/,]\s*", t["genre"]) if not genres.listed(t["genre"]) and genres.listed(p))):
                        own.setdefault(genres.key(part), t["genre"])
            self.own = own
        for t in tracks:
            r = rows.get(t["id"])
            if t["genre_lock"] or not (r["version"] or r["primary_genre"]):
                continue
            t["genre"] = self.named(r["primary_genre"]) if r["primary_genre"] else TO_CHECK
            t["genre_conf"], t["genre_from"] = r["confidence"], r["source"]
            t["genre_alts"] = [g for g in dict.fromkeys(self.named(g) for g, _ in r["secondary_genres"]) if g != t["genre"]][:2]

    def save(self, tid, **new):
        """Scrive solo quello che riceve."""
        new = {k: json.dumps(v) if k in ("secondary_genres", "clues", "audio", "audio2") and v is not None else v for k, v in {**new, "ts": time.time()}.items()}
        with self.lib.lock, self.lib.db:
            self.lib.db.execute("INSERT OR IGNORE INTO track_genres(track) VALUES(?)", (tid,))
            self.lib.db.execute(f"UPDATE track_genres SET {','.join(k + '=?' for k in new)} WHERE track=?", (*new.values(), tid))

    def finish(self, tid, **new):
        """Il risultato della coda: se intanto l'utente ha deciso lui, non si scrive."""
        with self.lib.lock:
            row = self.rows(tid).get(tid)
            if not row or row["manual_override"]:
                return False
            self.save(tid, **new)
        return True

    def manual(self, tid, genre):
        """Scelto dall'utente. Con un genere vuoto si torna a quello automatico, o alla cartella per chi non ne ha mai avuto uno."""
        with self.lib.lock:
            row = self.rows(tid).get(tid)
            if genre:
                self.save(tid, primary_genre=genre, confidence=1.0, source="manual", manual_override=1, version=row["version"] if row else -1)
            elif row and row["version"] < 0:
                with self.lib.db:
                    self.lib.db.execute("DELETE FROM track_genres WHERE track=?", (tid,))
            elif row:
                self.save(tid, primary_genre=None, confidence=0.0, source="", manual_override=0, version=0, retry=0)

    def auto(self, tid, clues=None):
        """Un brano messo in archivio dall'app: il genere lo decide la coda."""
        with self.lib.lock:
            if tid not in self.rows(tid):
                self.save(tid, clues=clues or {})

    def copy(self, old, new):
        """Stesso brano in un file nuovo (versione migliore, tag cambiati): il genere passa con lui."""
        with self.lib.lock, self.lib.db:
            names = ",".join(self.COLUMNS)
            self.lib.db.execute(f"INSERT OR REPLACE INTO track_genres(track,{names}) SELECT ?,{names} FROM track_genres WHERE track=?", (new, old))

    def again(self, ids=None):
        """Rimette in coda i brani automatici, tutti o solo quelli indicati. Quelli decisi dall'utente restano come sono."""
        with self.lib.lock, self.lib.db:
            marks = f" AND track IN ({','.join('?' * len(ids))})" if ids is not None else ""
            return self.lib.db.execute(f"UPDATE track_genres SET version=0,retry=0 WHERE manual_override=0{marks}", tuple(ids or ())).rowcount

    def cached(self, key, days, make):
        """Le risposte dei siti restano nel database: un brano non si chiede due volte."""
        with self.lib.lock:
            hit = self.lib.db.execute("SELECT v,ts FROM genre_cache WHERE k=?", (key,)).fetchone()
        if hit and time.time() - hit[1] < days * 86400:
            return json.loads(hit[0])
        value = make()
        self.keep({key: value})
        return value

    def keep(self, found):
        with self.lib.lock, self.lib.db:
            self.lib.db.executemany("INSERT OR REPLACE INTO genre_cache VALUES(?,?,?)", [(k, json.dumps(v), time.time()) for k, v in found.items()])


# -- coda ---------------------------------------------------------------------
class Worker:
    """Classifica in sottofondo, in due giri: prima tutti in fretta (primo modello e fonti veloci), poi a pochi per volta con tutto il resto.

    I brani appena arrivati fanno subito il giro completo, perche dopo prendono la loro cartella. `tracks()` da i brani, `learn(brani, lente)`
    chiede le etichette degli artisti, `done(ids)` avvisa, `keys()` da le chiavi dell'utente {discogs, acoustid, lastfm}.
    """

    def __init__(self, lib, store, ear, tracks, learn, done=lambda ids: None, keys=dict, busy=lambda: False):
        self.lib, self.store, self.ear, self.tracks, self.learn, self.done, self.keys, self.busy = lib, store, ear, tracks, learn, done, keys, busy
        self.refused, self.bad = set(), ""                   # chiavi sbagliate: non si riprovano a ogni brano
        self.wake, self.status = threading.Event(), {"left": 0, "done": 0, "note": ""}

    def adopt(self, new_root):
        """Una volta sola: i brani archiviati dall'app nelle versioni di prima entrano in coda. Le cartelle con un nome dato dall'utente no."""
        lib = self.lib
        if lib.get("genres_of"):
            return
        with lib.lock:
            better = {r["new"]: old for old, r in lib.get("better", {}).items()}
            db = {r[0]: r[1:] for r in lib.db.execute("SELECT id,root,meta,user FROM tracks")}
            chosen = {i.get("id") for i in lib.get("grabs", []) if i.get("chosen")}
            mine = {genres.key(json.loads(m or "{}").get("genre", "")) for root, m, _ in db.values() if root in lib.settings.get("roots", [])}
            for tid, (root, meta, user) in db.items():
                first = tid
                while first in better:
                    first = better[first]
                if first not in db or os.path.normcase(db[first][0]) != os.path.normcase(new_root) or first in chosen:
                    continue
                folder = genres.canon(json.loads(meta or "{}").get("genre"), lib.unsorted())
                if genres.is_loop(folder) or not (vague(folder) or genres.listed(folder) or genres.key(folder) in mine):
                    continue
                self.store.auto(tid)
                if json.loads(user or "{}").get("genre"):
                    self.store.manual(tid, json.loads(user)["genre"])
            lib.put("genres_of", VERSION)

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        self.lib.listening = self.ear.ready()
        while not self.lib.stop.is_set():
            try:
                more = not self.busy() and self.step()
            except Exception as e:                           # disco staccato o file occupato: ci riprova dopo
                more, self.status["note"] = False, str(e) or type(e).__name__
            if not more:
                self.wake.wait(8)
                self.wake.clear()

    def waiting(self, tracks, rows):
        now = time.time()
        out = [t for t in tracks if (r := rows.get(t["id"])) and not r["manual_override"] and not t["error"] and not t["is_fx"] and not t["is_base"]
               and (0 <= r["version"] < VERSION or r["retry"] and r["retry"] < now)]
        fresh = set(self.lib.get("waiting", []))
        return sorted(out, key=lambda t: (t["id"] not in fresh, rows[t["id"]]["version"]))          # prima i brani appena arrivati, poi chi non ha ancora un genere

    def step(self, size=20):
        """Un gruppo. Torna falso quando non c'e piu niente da fare."""
        tracks, rows = self.tracks(), self.store.rows()
        todo = self.waiting(tracks, rows)
        self.status["left"] = len(todo)
        if not todo:
            self.status["done"] = 0
            self.ear.rest()
            return False
        fresh = set(self.lib.get("waiting", []))
        quick = lambda t: not rows[t["id"]]["version"] and t["id"] not in fresh
        first = quick(todo[0])                               # al primo giro niente fonti lente: si torna dopo a completare
        batch = [t for t in todo[:size] if quick(t) == first][:size if first else 4]
        tags, complete = self._tags(batch, not first)
        artists = self.lib.get("artist_genre", {})
        # Contano solo i brani messi a posto dall'utente: un errore automatico non deve tirarsene dietro altri.
        known = [([plain(a) for a in t["artists"]], g) for t in tracks if not t["is_base"] and not t["is_fx"]
                 and (t["id"] not in rows or rows[t["id"]]["manual_override"]) and (g := _NAMED.get(genres.key(genres.resolve(t["genre"]))))]
        listening = self.lib.listening = self.ear.ready()
        both = not first and self.ear.deep()
        self.status["note"] = self.ear.why or self.bad

        def hear(t, part, ok, how):
            old = rows[t["id"]][part]
            return old if old is not None or not ok or self.lib.stop.is_set() or not os.path.isfile(t["path"]) else how(t["path"])
        with ThreadPoolExecutor(2) as ex:                    # due brani insieme: meta del tempo, e il PC resta libero
            sounds = list(ex.map(lambda t: hear(t, "audio", listening, self.ear.hear), batch))
        for t, audio in zip(batch, sounds):
            if self.lib.stop.is_set() or self.busy():
                return False
            row, styles, said = rows[t["id"]], {}, tags.get(_song(t), ())
            audio2, whole = hear(t, "audio2", both, self.ear.study), complete and listening and both
            if not first:
                styles, good = self._key("discogs", t, lambda key: discogs_styles(key, t["artist"], t["title"])) if t["artist"] else ({}, True)
                whole = whole and good
                if not styles and not said:                  # le riserve, solo per i brani che le altre fonti non conoscono
                    said, good = self._key("acoustid", t, lambda key: acoustid_tags(key, t["path"])) if os.path.isfile(t["path"]) else ([], True)
                    whole = whole and good
                    if not said and t["artist"]:
                        said, good = self._key("lastfm", t, lambda key: lastfm_tags(key, t["artist"], t["title"]))
                        whole = whole and good
            found = classify(t, audio or (), styles, said or (), artists, row["clues"].get("site", ()), known, audio2 or ())
            again = 1 if first and listening else 0 if whole else time.time() + 1800          # 1: subito, appena finito il primo giro
            self.store.finish(t["id"], **found, bpm=t.get("bpm"), audio=audio, audio2=audio2, version=VERSION, retry=again)
            self.status.update(left=self.status["left"] - (not first), done=self.status["done"] + 1)
        self.done([t["id"] for t in batch])
        return True

    def renew(self):
        """L'utente ha cambiato le chiavi: l'avviso di prima non vale piu."""
        self.bad = ""

    def _key(self, site, t, ask):
        """(risposta, completa) di un sito che vuole la chiave dell'utente. Senza chiave, o se e sbagliata, si va avanti con le altre fonti."""
        key = (self.keys().get(site) or "").strip()
        if not key or (site, key) in self.refused:
            return {}, True
        try:
            what = t["id"] if site == "acoustid" else f"{plain(t['artist'])}|{plain(t['title'])}"
            return self.store.cached(f"{site}|{what}", 60, lambda: ask(key)), True
        except PermissionError as e:
            self.refused.add((site, key))
            self.status["note"] = self.bad = str(e)
            return {}, True
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return {}, False

    def _tags(self, batch, slow):
        """Etichette dei brani, dalla memoria o da ListenBrainz tutte insieme. Senza rete si va avanti col suono e si richiede piu tardi."""
        songs, out, ask = {_song(t): (t["artist"], t["title"]) for t in batch if t["artist"]}, {}, []
        for k in songs:
            with self.lib.lock:
                hit = self.lib.db.execute("SELECT v FROM genre_cache WHERE k=? AND ts>?", (k, time.time() - 60 * 86400)).fetchone()
            if hit:
                out[k] = json.loads(hit[0])
            else:
                ask.append(k)
        try:
            if ask:
                found = {f"song|{plain(a)}|{plain(t)}": v for (a, t), v in song_tags([songs[k] for k in ask]).items()}
                self.store.keep({k: found.get(k, []) for k in ask})
                out.update(found)
            return out, self.learn(list(songs.values()), slow) is not False
        except (OSError, ValueError, KeyError, TypeError):
            return out, False


def _song(t):
    return f"song|{plain(t['artist'])}|{plain(t['title'])}"
