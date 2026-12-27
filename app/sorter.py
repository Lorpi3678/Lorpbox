"""Archivio: decide il genere di un brano nuovo e tiene in ordine le cartelle di "Musica nuova".

Le cartelle dell'utente e quelle dei download si leggono e basta: qui si spostano solo i file di "Musica nuova".
"""
import os
import re
import threading
import time

import convert
import discover
import trash
import upgrade
from genres import GENRES
from library import plain, read_meta, split_artists, within

UNSORTED = "Da ordinare"
VAGUE = {plain(g) for g in (UNSORTED, "Senza genere", "Genere da capire", "Musica da riuorganizare", "Musica da riorganizzare", "Musica libera")}
# Parole che nei titoli dicono altro ("Acid Rain", "Pop It"): valgono solo se il sito le segna come genere.
BROAD = {"dance", "pop", "house", "techno", "trance", "disco", "funk", "trap", "soul", "dub", "latin", "acid", "wave", "breaks", "jungle",
         "minimal", "tribe", "riddim", "bassline", "boogie", "drill", "reggae", "hardcore", "edm", "uptempo", "2 step", "downtempo", "phonk"}
NEVER = {"dance", "pop", "soul", "wave", "disco", "dub", "acid", "minimal", "latin", "funk"}         # nemmeno tra parentesi
ALSO = {"hard tek": "Tekno e Tribe", "tribecore": "Tekno e Tribe", "hardtechno": "Hard Techno", "dnb": "Drum & Bass", "d b": "Drum & Bass",
        "drum n bass": "Drum & Bass", "raw hardstyle": "Rawstyle", "xtra raw": "Rawstyle", "jcore": "J-Core", "hip hop": "Hip Hop e Trap",
        "uptempo": "Uptempo", "zaag": "Uptempo", "mashcore": "Hyperflip & Dariacore", "psy trance": "Psytrance"}


def _phrases():
    out = {plain(n): n for n in GENRES}
    for name, g in GENRES.items():
        for p in g["tags"] + g["free"]:
            out.setdefault(plain(p), name)
    return {**out, **ALSO}


PHRASES = _phrases()


def vague(genre):
    return not genre or plain(genre) in VAGUE


def pieces(genre):
    """'Hardcore & Uptempo' -> hardcore, uptempo."""
    return [p for p in (plain(x) for x in re.split(r"\s*(?:&|/|,|\se\s)\s*", genre)) if p]


def mine(tracks):
    """Le cartelle che l'utente ha gia: un genere va li, prima che in una cartella nuova."""
    out = {}
    for t in tracks:
        if not t["is_fx"] and not t["is_base"] and not vague(t["genre"]):
            whole = plain(t["genre"])                         # "Drum & Bass" e un genere solo: non insegna "bass"
            for p in (whole, *(x for x in pieces(t["genre"]) if whole not in PHRASES or x in PHRASES)):
                out.setdefault(p, t["genre"])
    return out


def find(text, own):
    """Generi nominati in un testo; 'hard techno' non conta anche come 'techno'."""
    line, hits = f" {plain(text)} ", []
    for p in sorted({*PHRASES, *own}, key=len, reverse=True):
        if f" {p} " in line:
            hits.append(p)
            line = line.replace(f" {p} ", " | ")
    return hits


def folder(phrase, own):
    if phrase in own:
        return own[phrase]
    name = PHRASES[phrase]
    return next((own[p] for p in (plain(name), *pieces(name)) if p in own), name)


_learning, _placing, _lb_rest = threading.Lock(), threading.Lock(), [0.0]


def unknown(lib, songs):
    """Tra questi (artista, titolo), quelli con un artista di cui non si e ancora chiesto il genere."""
    cache = lib.get("artist_genre", {})
    return [(a, t) for a, t in songs if not cache.get(plain(a)) and any(plain(x) and plain(x) not in cache for x in split_artists(a)[:2])]


def learn(lib, songs, slow=True):
    """Chiede insieme i generi degli artisti che non si conoscono (dati aperti di MusicBrainz) e li ricorda.

    Prima la fonte piu veloce (ListenBrainz, 40 brani in 3 secondi), poi a gruppi di dieci chi manca, da MusicBrainz: solo se `slow`,
    e un gruppo per chiamata, cosi i brani nuovi non aspettano. Torna False se resta qualcosa da riprovare dopo.
    """
    def keep(found):
        with lib.lock:
            lib.put("artist_genre", {**lib.get("artist_genre", {}), **found})
    with _learning:
        todo, asked = list(dict.fromkeys(unknown(lib, songs))), lib.__dict__.setdefault("asked_songs", set())
        fresh = [s for s in todo if s not in asked] if time.time() >= _lb_rest[0] else []
        for s in range(0, len(fresh), 40):
            try:
                keep(discover.artist_tags(fresh[s:s + 40]))
                asked.update(fresh[s:s + 40])
            except (OSError, ValueError, KeyError, TypeError):
                _lb_rest[0] = time.time() + 60
                break                                      # ListenBrainz non risponde: si prova con i soli nomi
        cache, todo = lib.get("artist_genre", {}), unknown(lib, todo)
        names = list({plain(x): x for a, _ in todo for x in split_artists(a)[:2] if plain(x) and plain(x) not in cache}.values())[:10]
        if names and not slow:
            return False
        if names:
            try:
                keep(found := discover.artist_tags_by_name(names))
                for n in names if not found else ():       # troppi omonimi in una risposta sola
                    keep(discover.artist_tags_by_name([n]))
            except (OSError, ValueError, KeyError, TypeError):
                return False
        return True


def open_genre(lib, artist, own):
    """Il genere che dicono le etichette dell'artista, se si conoscono gia."""
    return next((folder(p, own) for tag in lib.get("artist_genre", {}).get(plain(artist)) or [] for p in find(tag, own)), "")


REMIX = re.compile(r"[(\[]\s*(?!(?:original|extended|radio|club|official|full|short|vip)\b)([^)\]]+?)\s+(?:remix|rmx|bootleg|flip|edit|rework|refix)\s*[)\]]", re.I)


def guess(lib, tracks, artist, title, label="", tags=(), online=True):
    """(genere, perche). Senza indizi il brano va in "Da ordinare": meglio che nel posto sbagliato."""
    own = mine(tracks)
    inside = " ".join(re.findall(r"[(\[]([^)\]]*)[)\]]", title or ""))
    for p in find(inside, own):
        if p not in NEVER:
            return folder(p, own), "dal titolo"
    for p in find(re.sub(r"[(\[].*?[)\]]", " ", title or ""), own):
        if p not in BROAD and p in PHRASES:
            return folder(p, own), "dal titolo"
    known = [t for t in tracks if not t["is_base"] and not vague(t["genre"])]
    for who in REMIX.findall(title or ""):                  # un remix suona come chi lo ha fatto, non come l'originale
        hit = discover.guess_genre(who, known) or open_genre(lib, who, own)
        if hit:
            return hit, f"come altri brani di {who}"
    hit = discover.guess_genre(f"{artist} - {title}", known)
    if hit:
        return hit, "come altri brani dell'artista"
    score = {}
    for weight, text in [(3, label or ""), *((1, t) for t in list(tags)[:15])]:
        for p in find(text, own):
            name = folder(p, own)
            score[name] = score.get(name, 0) + weight + len(p) / 100          # a parita vince il piu preciso
    if score:
        return max(score, key=score.get), "dai tag del brano"
    if online:
        learn(lib, [(artist, title)])                      # se e occupato pazienza: si puo sempre correggere a mano
    for who in (artist, re.split(r"\s(?:feat|ft|featuring|vs)\b", artist or "", flags=re.I)[0], *split_artists(artist)[:2]):
        hit = open_genre(lib, who, own)
        if hit:
            return hit, "da MusicBrainz"
    return UNSORTED, "genere non riconosciuto"


def twin(tracks, title, artist, seconds):
    """Ce l'hai gia? Stesso titolo, artista, versione e durata."""
    rows = [t for t in tracks if not t["is_fx"] and not t["error"] and upgrade.same_song(t, title, artist, seconds) == "uguale"]
    return max(rows, key=lambda t: t.get("cutoff", 0), default=None)


def put(src, folder_, name, ext):
    """Mette il file al suo posto; nella cartella compare solo quando e intero."""
    os.makedirs(folder_, exist_ok=True)
    with _placing:                                         # due download insieme non devono scegliere lo stesso nome
        path = discover.free_path(folder_, discover.safe_name(name), ext)
        trash._move(src, path)
    return path


def song_name(artist, title):
    return f"{artist} - {title}" if artist else title


def tidy(lib, new_root):
    """Ogni brano nuovo sta nella cartella del suo genere: se lo correggi, il file si sposta con lui."""
    moved, tracks = [], lib.tracks(new_root)
    for t in tracks:
        path = t["path"]
        if t["error"] or t["is_base"] or not within(path, new_root) or not os.path.isfile(path):
            continue
        genre = t["genre"]
        if os.path.normcase(os.path.dirname(path)) == os.path.normcase(new_root) and vague(genre):
            genre = guess(lib, tracks, t["artist"], t["title"], t.get("tag_genre", ""), online=False)[0]
        target = os.path.join(new_root, discover.safe_name(genre, 60))
        if within(path, target):
            continue
        base, ext = os.path.splitext(os.path.basename(path))
        try:
            there = put(path, target, base, ext)
        except (OSError, ValueError):
            continue                                   # e in ascolto: ci riprova al prossimo giro
        lib.moved(t["id"], there, new_root)
        moved.append(t["title"])
        old = os.path.dirname(path)
        if os.path.normcase(old) != os.path.normcase(new_root) and not os.listdir(old):
            os.rmdir(old)
    return moved


def unsorted(lib, tracks):
    """I brani nuovi rimasti in "Da ordinare" senza che lo abbia scelto l'utente."""
    return [t for t in tracks if t["genre"] == UNSORTED and t["is_new"] and not t["error"] and "genre" not in lib.user_data(t["id"])]


def settle(lib, new_root):
    """Il genere arriva a volte dopo il brano: chi aspettava in "Da ordinare" va nella sua cartella. Torna {id: (genere, perche)}."""
    tracks, done = lib.tracks(new_root), {}
    for t in unsorted(lib, tracks):
        genre, why = guess(lib, tracks, t["artist"], t["title"], t.get("tag_genre", ""), online=False)
        if vague(genre) or not os.path.isfile(t["path"]):
            continue
        if not within(t["path"], new_root):                # gia migliorato: il file sta in "Versioni migliori"
            lib.edit(t["id"], {"genre": genre})
            done[t["id"]] = (genre, why)
            continue
        base, ext = os.path.splitext(os.path.basename(t["path"]))
        try:
            there = put(t["path"], os.path.join(new_root, discover.safe_name(genre, 60)), base, ext)
        except (OSError, ValueError):
            continue                                       # e in ascolto: ci riprova al prossimo giro
        lib.moved(t["id"], there, new_root)
        done[t["id"]] = (genre, why)
    return done


def remember(lib, t, artist, title):
    """Windows non accetta / : ? " nei nomi dei file: il nome scritto per intero si ricorda a parte."""
    name = song_name(artist, title)
    if discover.safe_name(name) != name or {"artist", "title"} & set(lib.user_data(t["id"])):
        lib.edit(t["id"], {"artist": artist, "title": title} if discover.safe_name(name) != name else {"artist": None, "title": None})


def rename(lib, t, new_root, artist, title):
    """Il nome del file vale piu dei tag: basta cambiare quello, e il brano resta lo stesso."""
    if not within(t["path"], new_root):
        raise ValueError("Si possono rinominare solo i brani in “Musica nuova”.")
    artist, title = artist.strip(), title.strip()
    if not title:
        raise ValueError("Inserisci il titolo.")
    folder_, name, ext = os.path.dirname(t["path"]), song_name(artist, title), os.path.splitext(t["path"])[1]
    path = os.path.join(folder_, discover.safe_name(name) + ext)
    if path != t["path"]:
        if os.path.normcase(path) == os.path.normcase(t["path"]):
            os.rename(t["path"], path)                     # cambiano solo le maiuscole: e lo stesso file
        else:
            path = put(t["path"], folder_, name, ext)
        lib.moved(t["id"], path, new_root)
    remember(lib, t, artist, title)


def _key(path, st):
    return f"{os.path.normcase(path)}|{st.st_size}|{int(st.st_mtime)}"


def _seen(lib, keys):
    with lib.lock:
        lib.put("sorted", sorted({*lib.get("sorted", []), *keys})[-5000:])


def forget(lib, t, files):
    """`t` va nel cestino: le copie della stessa versione gia scaricate, tenute per "Migliora", non devono prenderne il posto."""
    keys, mine = [], upgrade._parts(t["title"])
    for path, st in files:
        try:
            if upgrade.candidates(t, [{"names": discover.file_names(path, st)}]) and upgrade._parts(convert.look(path)["title"]) == mine:
                keys.append(_key(path, st))
        except (OSError, ValueError):
            continue
    _seen(lib, keys)


def take(lib, files, new_root, wanted):
    """Copia da sola i brani finiti nelle cartelle dei download: genere, nome pulito, niente doppioni.

    Ogni file si guarda una volta: se poi butti la copia, non ritorna.
    """
    done = []
    with lib.lock:                                     # insieme: in mezzo nessuno butta una canzone
        seen = set(lib.get("sorted", []))
        fresh = [(key, path, st) for path, st in files if (key := _key(path, st)) not in seen]
        tracks = lib.tracks(new_root) if fresh else []
    if len(fresh) > 1:                                 # i generi si chiedono tutti insieme, poi un brano alla volta
        names = []
        for key, path, st in fresh:
            try:
                meta = convert.look(path)
                names.append((meta["artist"], meta["title"]))
            except (OSError, ValueError):
                continue
        learn(lib, names)
    for key, path, st in fresh:
        row = discover.list_downloads([(path, st)], tracks, wanted)[0]
        try:
            meta = convert.look(path)
            mine = upgrade._parts(meta["title"])
            if not row["have"] and any(upgrade.improvable(t) and upgrade._parts(t["title"]) == mine and upgrade.candidates(t, [row]) for t in tracks):
                continue                               # e una versione migliore: ci pensa "Migliora"
            seconds = read_meta(path, os.path.dirname(path))["duration"]
            if not row["have"] and not twin(tracks, meta["title"], meta["artist"], seconds):
                genre, why = guess(lib, tracks, meta["artist"], meta["title"], meta["genre"], online=len(fresh) == 1)
                copy = discover.import_files([{"path": path, "genre": genre, "name": song_name(meta["artist"], meta["title"])}], new_root)
                tid = copy and lib.add_file(copy[0]["to"], new_root)
                if tid:
                    tracks += lib.tracks(new_root, only=tid)      # il prossimo file del giro lo deve conoscere
                    done.append({"id": tid, "title": meta["title"], "genre": genre, "why": why})
        except (OSError, ValueError):
            continue
        _seen(lib, [key])
    return done
