"""Versioni migliori: dove trovarle, e verifica che un file scaricato sia davvero meglio.

Gli originali non si toccano: la versione nuova viene copiata a parte e prende il posto della vecchia solo nell'app.
"""
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import zlib

import numpy as np

import analysis
import discover
import mutagen
import mutagen.mp3
from library import EXTS, fingerprint, plain, read_meta, split_artists

RANK = {"bassa": 0, "media": 1, "buona": 2, "alta": 3}
STEP = 700              # Hz di acuti in piu perche valga la pena cambiare
OFFER_DAYS = 14
_apple_lock, _apple_last = threading.Lock(), [0.0]


def improvable(t):
    return not t["is_fx"] and not t.get("is_base") and not t["error"] and RANK.get(t.get("quality"), 3) <= 1


# -- negozi -----------------------------------------------------------------
def apple(term, limit=25, wait=3.1):
    """Ricerca pubblica del catalogo Apple: accetta circa 20 richieste al minuto."""
    q = urllib.parse.urlencode({"term": term[:200], "entity": "song", "country": "IT", "limit": limit})
    with _apple_lock:
        time.sleep(max(0, min(wait, _apple_last[0] + wait - time.time())))
        try:
            return discover.fetch("https://itunes.apple.com/search?" + q).get("results", [])
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise ValueError("Limite di richieste del catalogo Apple raggiunto: riprova tra un minuto.") from None
            raise
        finally:
            _apple_last[0] = time.time()


OTHER = {"instrumental", "acapella", "karaoke", "cover", "remix", "bootleg", "flip", "mashup", "live", "vip", "sped", "slowed", "nightcore", "acoustic"}
IGNORE = {"original", "mix", "version", "feat", "ft", "with", "the", "and", "a"}


def _parts(title):
    """Titolo vero e parole della versione: 'Titolo (Remix) [feat. X]' -> ('titolo', {'remix'})."""
    title = re.sub(r"[(\[]\s*(?:feat|ft|with|prod)\b[^)\]]*[)\]]", " ", title or "", flags=re.I)
    title = re.sub(r"\s(?:feat|ft)\.?\s.*?(?=[(\[]|$)", " ", title, flags=re.I)
    extra = " ".join(re.findall(r"[(\[]([^)\]]*)[)\]]", title))
    base = re.sub(r"[(\[].*?[)\]]", " ", title)
    if " - " in base:
        base, more = base.split(" - ", 1)
        extra += " " + more
    return " ".join(w for w in plain(base).split()), set(plain(extra).split()) - IGNORE


def same_song(t, title, artist, seconds):
    """'uguale', 'altra' (stesso brano, versione o durata diversa) oppure None."""
    b1, v1 = _parts(t["title"])
    b2, v2 = _parts(title)
    if not b1 or b1.replace(" ", "") != b2.replace(" ", ""):
        return None
    mine = {plain(a) for a in split_artists(t["artist"])} - {""}
    theirs = f" {plain(artist)} {plain(title)} "
    gap = abs(seconds - t["duration"]) if seconds and t["duration"] else 99
    if mine and not any(f" {a} " in theirs for a in mine):
        return None
    if not mine and gap > 3:
        return None
    return "uguale" if gap <= 4 and (v1 == v2 or gap <= 1.5 and not (v1 ^ v2) & OTHER) else "altra"


def offers(t, rows):
    out, seen = [], set()
    for r in rows:
        seconds = (r.get("trackTimeMillis") or 0) / 1000
        kind = same_song(t, r.get("trackName"), r.get("artistName"), seconds)
        key = (plain(r.get("trackName")), round(seconds))
        price = r.get("trackPrice") or -1
        if not kind or key in seen:
            continue
        seen.add(key)
        out.append({"title": r["trackName"], "artist": r["artistName"], "seconds": round(seconds), "same": kind == "uguale",
                    "price": price if price > 0 else None, "currency": r.get("currency", "EUR"),
                    "preview": r.get("previewUrl", ""), "cover": r.get("artworkUrl100", ""),
                    "genre": r.get("primaryGenreName", ""), "url": r.get("trackViewUrl", "")})
    out.sort(key=lambda o: (not o["same"], o["price"] is None, abs(o["seconds"] - t["duration"])))
    return out[:5]


def listen(t):
    """Copertina e anteprima dal catalogo pubblico di Deezer: {cover, deezer}. L'anteprima solo se e proprio questa versione."""
    who, (base, version), cover = split_artists(t["artist"]), _parts(t["title"]), ""
    first = who[0] if who else ""
    asks = [f'artist:"{first}" track:"{base or t["title"]}"', f"{first} {t['title']}"]
    if t.get("kind") in ("EP", "album"):                    # il nome e quello del disco: va bene un suo brano qualsiasi
        asks = [f'artist:"{first}" album:"{t["title"]}"']
    for q in asks:
        for x in discover.deezer("search", q=q, limit=15).get("data") or []:
            if t.get("kind") in ("EP", "album"):
                same = plain(x["album"]["title"]) == plain(t["title"]) and plain(x["artist"]["name"]) in f"{plain(t['artist'])}"
                kind = "uguale" if same else None
            else:
                kind = same_song(t, x["title"], x["artist"]["name"], x["duration"])
                same = kind == "uguale" or kind and _parts(x["title"])[1] == version
            if not kind:
                continue
            cover = cover or x["album"].get("cover_medium") or ""
            if same and x.get("preview"):
                return {"cover": x["album"].get("cover_medium") or cover, "deezer": x["id"]}
    return {"cover": cover, "deezer": 0}


def find(lib, t, force=False):
    """Cerca il brano nel catalogo Apple e ricorda la risposta per due settimane."""
    cache = lib.get("offers", {})
    hit = cache.get(t["id"])
    if hit and not force and time.time() - hit["ts"] < OFFER_DAYS * 86400:
        return hit["rows"]
    base = _parts(t["title"])[0] or plain(t["title"])
    who = split_artists(t["artist"])
    words = re.sub(r"[(\[\])]", " ", re.sub(r"[(\[]\s*(?:feat|ft)\b[^)\]]*[)\]]", " ", t["title"], flags=re.I))
    rows = offers(t, apple(f"{who[0] if who else ''} {words}".strip()))
    if not any(r["same"] for r in rows) and who:
        # Con il titolo completo a volte non trova nulla: secondo tentativo piu largo.
        more = offers(t, apple(f"{who[0]} {base}"))
        known = {(r["title"], r["seconds"]) for r in rows}
        rows = sorted(rows + [r for r in more if (r["title"], r["seconds"]) not in known], key=lambda o: not o["same"])[:5]
    cache = lib.get("offers", {})
    cache[t["id"]] = {"ts": time.time(), "rows": rows}
    lib.put("offers", cache)
    return rows


# -- confronto --------------------------------------------------------------
def _attacks(detail):
    """Dai punti dell'onda (100 al secondo) agli attacchi: contano i colpi, non il volume del file."""
    a = np.frombuffer(zlib.decompress(detail), np.uint8).reshape(-1, 3).astype("f4")
    d = np.maximum(0, np.diff(np.log1p(a[:, :2]), axis=0)).sum(axis=1)
    return d - d.mean()


def compare(old, new):
    """Quanto due versioni coincidono (0-1) e di quanti secondi la nuova e spostata."""
    x, y = _attacks(old), _attacks(new)
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    corr = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)
    lag = int(np.argmax(corr))
    if lag > n // 2:
        lag -= n
    a, b = x[max(0, -lag):], y[max(0, lag):]
    m = min(len(a), len(b))
    if m < 1000:
        return 0.0, 0.0
    a, b = a[:m], b[:m]
    like = float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9))
    # A pezzi: due versioni montate in modo diverso combaciano solo in alcuni tratti.
    size = max(500, m // 12)
    hits = [float((a[s:s + size] * b[s:s + size]).sum()
                  / (np.sqrt((a[s:s + size] ** 2).sum() * (b[s:s + size] ** 2).sum()) + 1e-9))
            for s in range(0, m - size + 1, size)]
    hits = [h for h in hits if h == h]
    solid = sum(h > 0.35 for h in hits) / max(1, len(hits))
    return round(like * solid ** 0.5, 3), round(lag / analysis.FPS, 3)


def cut_short(path, seconds):
    """Il file dichiara piu musica di quella che contiene: il download non e finito."""
    try:
        info = mutagen.File(path).info
        said = float(info.length)
    except Exception:
        return False
    if path.lower().endswith(".mp3") and info.bitrate_mode == mutagen.mp3.BitrateMode.UNKNOWN:
        return False                                         # durata solo stimata dal peso: non prova niente
    return said < analysis.MAX_SECONDS and seconds < said * 0.97 - 1


def measure(path):
    """Qualita vera di un file scaricato, prima di farlo entrare in libreria."""
    meta = read_meta(path, os.path.dirname(path))
    info = analysis.glance(path, meta["bitrate"])[0]
    return {"quality": info["quality"], "cutoff": info["cutoff"], "inflated": info["inflated"], "bitrate": meta["bitrate"],
            "seconds": round(info["seconds"]), "short": cut_short(path, info["seconds"])}


# Spettrogramma a 40 bande, dieci istanti al secondo: dice se due file suonano uguali, non solo se hanno gli stessi colpi.
SIZE, STRIDE, COMPARED = 4096, analysis.SR // 10, 8 * 60
FREQS = np.fft.rfftfreq(SIZE, 1 / analysis.SR)
EDGES = np.unique(np.searchsorted(FREQS, np.geomspace(35, 21000, 41)))
CENTERS = FREQS[EDGES[:-1]]


def _spectrogram(path, skip):
    """Bande nel tempo, larghezza stereo (dB) e parte di campioni tosati (%), saltando i primi `skip` secondi."""
    skip = max(0.0, skip)                                   # si taglia qui: con -ss ffmpeg sbaglia di 20-50 ms su M4A e Opus
    p = subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0", "-t", str(COMPARED + skip), "-ac", "2",
                        "-ar", str(analysis.SR), "-f", "f32le", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=analysis.NO_WINDOW)
    x = np.nan_to_num(np.frombuffer(p.stdout, "<f4"))
    x = x[:len(x) // 2 * 2].reshape(-1, 2)[round(skip * analysis.SR):]
    if len(x) < SIZE + STRIDE * 50:
        raise ValueError("audio troppo corto")
    mid, side = x.mean(axis=1), (x[:, 0] - x[:, 1]) / 2
    wide = 10 * np.log10((side ** 2).mean() / ((mid ** 2).mean() + 1e-12) + 1e-7)
    clipped = float((np.abs(x) >= 0.999).mean() * 100)
    view, win = np.lib.stride_tricks.sliding_window_view(mid, SIZE)[::STRIDE], np.hanning(SIZE).astype("f4")
    out = np.empty((len(view), len(CENTERS)), "f4")
    for s in range(0, len(view), 512):
        power = np.abs(np.fft.rfft(view[s:s + 512] * win, axis=1)).astype("f4") ** 2
        out[s:s + 512] = np.add.reduceat(power, EDGES, axis=1)[:, :-1]
    return out, float(wide), clipped


def _alike(a, b, still=0.0):
    """Quanto due andamenti coincidono. `still`: sotto questa variazione (dB) un suono e fermo, e fermi si somigliano."""
    a, b, c = a - a.mean(axis=0), b - b.mean(axis=0), a.size * still ** 2
    return float(((a * b).sum() + c) / (np.sqrt(((a * a).sum() + c) * ((b * b).sum() + c)) + 1e-9))


def sound(old, new, offset, cut_old, cut_new):
    """Spettrogramma ed equalizzazione a confronto, a tempo tra loro: (uguale?, quanto, perche no)."""
    (x, wide_x, clip_x), (y, wide_y, clip_y) = _spectrogram(old, -offset), _spectrogram(new, offset)
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    use = CENTERS * 1.15 < min(cut_old, cut_new)                 # sopra questo punto la copia rovinata non ha niente da confrontare
    lx, ly = 10 * np.log10(x[:, use] + 1e-9), 10 * np.log10(y[:, use] + 1e-9)
    level = lx.mean(axis=1)
    loud = level > np.percentile(level, 90) - 25
    eq = 10 * np.log10((y[loud][:, use].mean(axis=0) + 1e-9) / (x[loud][:, use].mean(axis=0) + 1e-9))
    eq -= np.median(eq)                                          # il volume diverso non conta
    top = CENTERS[use] > cut_old * 0.6
    eq[top] = np.minimum(eq[top], 0)                             # vicino al taglio e la tua che ha perso acuti: averne di piu e il miglioramento
    lx, ly = np.maximum(lx, lx.max(axis=0) - 45), np.maximum(ly, ly.max(axis=0) - 45)
    size = max(50, n // 16)
    parts = [_alike(lx[s:s + size], ly[s:s + size], 1.5) for s in range(0, n - size + 1, size)]
    like, worst, why = float(np.mean(parts)), int(np.argmin(parts)) * size, ""
    # Tre secondi per volta, dove stanno voci e strumenti: una scritta parlata o un rumore sopra la musica spunta qui.
    diff = (ly - lx)[:, (CENTERS[use] > 200) & (CENTERS[use] < 6000)]
    local = np.abs(np.add.reduceat(diff - np.median(diff, axis=0), np.arange(0, n - 30, 30), axis=0) / 30)
    local = np.sort(local, axis=1)[:, -5:].mean(axis=1)
    if like < 0.9:
        why = "lo spettro non corrisponde"
    elif like < 0.965 or min(parts) < 0.92 or local.max() > 2:
        at = round((int(np.argmax(local)) * 30 if local.max() > 2 else worst) / 10 + max(0, -offset))
        why = f"il suono è diverso intorno a {at // 60}:{at % 60:02d}"
    elif float(np.sqrt((eq ** 2).mean())) > 0.8 or np.abs(eq).max() > 2.5:
        k = int(np.argmax(np.abs(eq)))
        zone = "bassi" if CENTERS[use][k] < 250 else "medi" if CENTERS[use][k] < 4000 else "acuti"
        why = f"l'equalizzazione è diversa ({'più' if eq[k] > 0 else 'meno'} {zone})"
    elif wide_x > -35 and wide_y < wide_x - 6:
        why = "è quasi in mono"
    elif clip_y > clip_x + 3:
        why = "è distorta"
    else:
        high, below = (CENTERS > cut_old * 1.02) & (CENTERS < cut_new), (CENTERS > 5000) & (CENTERS < cut_old * 0.9)
        # Gli acuti in piu devono seguire la musica: un fruscio aggiunto non la segue.
        if high.sum() > 1 and below.any() and _alike(np.log(y[:, high].sum(axis=1) + 1e-9)[:, None], np.log(y[:, below].sum(axis=1) + 1e-9)[:, None]) < 0.1:
            why = "le frequenze aggiuntive sono solo rumore"
    return not why, round(like, 3), why


def gains(t, info):
    """Ha davvero piu acuti, e non e di qualita piu bassa."""
    return info["cutoff"] - t["cutoff"] >= STEP and RANK[info["quality"]] >= RANK[t["quality"]]


def check(lib, t, path):
    """Misura il file scaricato e lo confronta con quello che hai: colpi, durata, spettro ed equalizzazione."""
    meta = read_meta(path, os.path.dirname(path))
    info, detail = analysis.glance(path, meta["bitrate"])
    if cut_short(path, info["seconds"]):
        raise ValueError("il download non è completo")
    old = lib.raw_detail(t["id"])
    like, offset = compare(old, detail) if old else (0.0, 0.0)
    gap = info["seconds"] - min(t["duration"], analysis.MAX_SECONDS)
    if like >= 0.6:
        version = "uguale" if abs(gap) <= 6 else "durata"
    else:
        version = "diversa"
    better = gains(t, info)
    same, spectrum, why = False, 0.0, ""
    if better and version != "diversa" and os.path.isfile(t["path"]):
        same, spectrum, why = sound(t["path"], path, offset, t["cutoff"], info["cutoff"])
    return {"cutoff": info["cutoff"], "quality": info["quality"], "inflated": info["inflated"], "bitrate": meta["bitrate"],
            "seconds": round(info["seconds"]), "like": like, "offset": offset, "version": version, "better": better,
            "spectrum": spectrum, "why": why, "sure": bool(better and same and version == "uguale")}


# -- file scaricati ---------------------------------------------------------
def names(path):
    """Il nome del file e i suoi tag: basta che uno dei due corrisponda al brano."""
    base = os.path.splitext(os.path.basename(path))[0]
    meta = read_meta(path, os.path.dirname(path))
    return [re.sub(r"[_]+", " ", base), f"{meta['artist']} {meta['title']}"]


def candidates(t, files):
    """Tra i file scaricati, quelli che sembrano questo brano."""
    base, version = _parts(t["title"])
    strong = version & {"remix", "bootleg", "flip", "edit", "mashup", "live", "extended", "vip"}
    who = [plain(a).split() for a in split_artists(t["artist"])]
    out = []
    for f in files:
        for text in f["names"]:
            words = set(plain(text).split())
            if (base and set(base.split()) <= words and (not who or any(w and set(w) <= words for w in who))
                    and (not strong or version & words)):
                out.append(f)
                break
    return out


def place(src, t, folder):
    """Copia la versione nuova nella cartella dell'app, con lo stesso nome curato di quella vecchia."""
    ext = os.path.splitext(src)[1].lower()
    if ext not in EXTS:
        raise ValueError("Formato non riconosciuto.")
    target = os.path.join(folder, discover.safe_name(t["genre"], 60))
    os.makedirs(target, exist_ok=True)
    name = discover.safe_name(f"{t['artist']} - {t['title']}" if t["artist"] else t["title"])
    path = os.path.join(target, name + ext)
    if os.path.exists(path) and fingerprint(path) == fingerprint(src):
        return path
    path = discover.free_path(target, name, ext)
    part = path + ".parziale"
    try:
        shutil.copy2(src, part)
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return path
