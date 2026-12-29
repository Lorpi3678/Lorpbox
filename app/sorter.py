"""Archivio: decide il genere di un brano nuovo e tiene in ordine la cartella dei brani nuovi.

Le cartelle dell'utente e quelle dei download si leggono e basta: qui si spostano solo i file dei brani nuovi.
"""
import os
import re
import threading
import time

import convert
import discover
import folders
import trash
import upgrade
from genres import GENRES, UNSORTED, vague
import genres
from library import plain, read_meta, split_artists, within

# Parole che nei titoli dicono altro ("Acid Rain", "Pop It"): valgono solo se il sito le segna come genere.
BROAD = {"dance", "pop", "house", "techno", "trance", "disco", "funk", "trap", "soul", "dub", "latin", "acid", "wave", "breaks", "jungle",
         "minimal", "tribe", "riddim", "bassline", "boogie", "drill", "reggae", "hardcore", "edm", "uptempo", "2 step", "downtempo", "phonk"}
NEVER = {"dance", "pop", "soul", "wave", "disco", "dub", "acid", "minimal", "latin", "funk"}         # nemmeno tra parentesi
ALSO = {"hard tek": "Tekno & Tribe", "tribecore": "Tekno & Tribe", "hardtechno": "Hard Techno", "dnb": "Drum & Bass", "d b": "Drum & Bass",
        "drum n bass": "Drum & Bass", "raw hardstyle": "Rawstyle", "xtra raw": "Rawstyle", "jcore": "J-Core", "hip hop": "Hip Hop & Trap",
        "uptempo": "Uptempo", "zaag": "Uptempo", "mashcore": "Hyperflip & Dariacore", "psy trance": "Psytrance"}


def _phrases():
    out = {plain(n): n for n in GENRES}
    for name, g in GENRES.items():
        for p in g["tags"] + g["free"]:
            out.setdefault(plain(p), name)
    return {**out, **ALSO}


PHRASES = _phrases()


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
    """(genere, perche). Senza indizi resta da ordinare: meglio che nel posto sbagliato."""
    own = mine(tracks)
    inside = " ".join(re.findall(r"[(\[]([^)\]]*)[)\]]", title or ""))
    for p in find(inside, own):
        if p not in NEVER:
            return folder(p, own), "dal titolo"
    for p in find(re.sub(r"[(\[].*?[)\]]", " ", title or ""), own):
        if p not in BROAD and p in PHRASES:
            return folder(p, own), "dal titolo"
    known = [t for t in tracks if not t["is_base"] and not vague(t["genre"]) and t.get("genre_lock", True)]      # un genere automatico sbagliato non ne trascina altri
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


def choose(lib, root, tracks, *a, fresh=False, **k):
    """(genere, perche, proposta). Un genere del catalogo mai avuto prima crea da solo la sua cartella; un nome sconosciuto resta da ordinare e diventa una proposta.

    `fresh`: brano appena arrivato. Se il modello audio e pronto aspetta lui, pochi secondi, invece di finire in una cartella sbagliata.
    """
    if fresh and lib.listening:
        return UNSORTED, "ascolto in corso", ""
    genre, why = guess(lib, tracks, *a, **k)
    return (genre, why, "") if folders.usable(lib, root, genre) else (UNSORTED, "manca la cartella del genere", genre)


def wait_genre(lib, tid):
    """Questo brano lo ha messo l'app tra quelli da ordinare: quando si sa il genere puo spostarlo. Quelli che c'erano gia no."""
    lib.toggle("waiting", [tid], True)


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


def _shift(lib, t, new_root, genre):
    """Sposta un brano nuovo nella cartella di quel genere, con lo stesso nome. Il file in ascolto resta dov'e: ci si riprova al prossimo giro."""
    path = t["path"]
    base, ext = os.path.splitext(os.path.basename(path))
    try:
        there = put(path, folders.spot(lib, new_root, genre, t["artist"], t["title"])[0], base, ext)
    except (OSError, ValueError):
        return False
    lib.moved(t["id"], there, new_root)
    folders.prune(os.path.dirname(path), new_root)
    return True


def tidy(lib, new_root):
    """Se correggi il genere di un brano nuovo, il file si sposta con lui. Chi e gia nella cartella del suo genere non si tocca."""
    moved, tracks = [], lib.tracks(new_root)
    for t in tracks:
        path = t["path"]
        if t["error"] or t["is_base"] or not t["genre_mine"] or not within(path, new_root) or not os.path.isfile(path):
            continue
        parts = os.path.relpath(path, new_root).split(os.sep)
        if len(parts) > 1 and (parts[0] == t["genre"] or os.path.normcase(parts[0]) == os.path.normcase(folders.genre_folder(lib, new_root, t["genre"]))):
            continue
        if folders.known(lib, new_root, t["genre"]) and _shift(lib, t, new_root, t["genre"]):
            moved.append(t["title"])
    return moved


def unsorted(lib, tracks):
    """I brani che l'app ha lasciato da ordinare e che l'utente non ha ancora sistemato."""
    waiting = set(lib.get("waiting", []))
    return [t for t in tracks if t["id"] in waiting and vague(t["folder_genre"]) and t["is_new"] and not t["error"] and not t["genre_mine"]]


def settle(lib, new_root):
    """Il genere arriva a volte dopo il brano: chi aspettava va nella sua cartella. Torna {id: (genere, perche)} e {id: proposta}."""
    tracks, done, wish = lib.tracks(new_root), {}, {}
    rows = lib.shelf.rows() if lib.shelf else {}
    for t in unsorted(lib, tracks):
        row = rows.get(t["id"])
        if row and not row["version"] and lib.listening:
            continue                                       # e in coda: tra poco si sa
        if row and row["version"]:
            ok = vague(t["genre"]) or folders.usable(lib, new_root, t["genre"])
            genre, why, want = (t["genre"], "dal suono e dai database aperti", "") if ok else (UNSORTED, "", t["genre"])
        else:
            genre, why, want = choose(lib, new_root, tracks, t["artist"], t["title"], t.get("tag_genre", ""), online=False)
        if want:
            wish[t["id"]] = want
        if vague(genre) or not os.path.isfile(t["path"]):
            continue
        if not within(t["path"], new_root):                # gia migliorato: il file sta tra le versioni migliori
            if not row or not row["version"]:
                lib.edit(t["id"], {"genre": genre})
        elif not _shift(lib, t, new_root, genre):
            continue
        done[t["id"]] = (genre, why)
    if done:
        lib.toggle("waiting", done, False)
    return done, wish


def remember(lib, t, artist, title):
    """Windows non accetta / : ? " nei nomi dei file: il nome scritto per intero si ricorda a parte."""
    name = song_name(artist, title)
    if discover.safe_name(name) != name or {"artist", "title"} & set(lib.user_data(t["id"])):
        lib.edit(t["id"], {"artist": artist, "title": title} if discover.safe_name(name) != name else {"artist": None, "title": None})


def rename(lib, t, new_root, artist, title):
    """Il nome del file vale piu dei tag: basta cambiare quello, e il brano resta lo stesso."""
    if not within(t["path"], new_root):
        raise ValueError("Si possono rinominare solo i brani nuovi.")
    artist, title = artist.strip(), title.strip()
    if not title:
        raise ValueError("Inserisci il titolo.")
    folder_, name, ext = os.path.dirname(t["path"]), song_name(artist, title), os.path.splitext(t["path"])[1]
    if folders.main_artist(artist) != folders.main_artist(t["artist"]) and len(os.path.relpath(t["path"], new_root).split(os.sep)) == 3:
        folder_ = folders.spot(lib, new_root, t["genre"], artist, title)[0]                # la cartella dell'artista cambia con lui
    path = os.path.join(folder_, discover.safe_name(name) + ext)
    if path != t["path"]:
        if os.path.normcase(path) == os.path.normcase(t["path"]):
            os.rename(t["path"], path)                     # cambiano solo le maiuscole: e lo stesso file
        else:
            path = put(t["path"], folder_, name, ext)
            folders.prune(os.path.dirname(t["path"]), new_root)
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
                genre, why, _ = choose(lib, new_root, tracks, meta["artist"], meta["title"], meta["genre"], online=len(fresh) == 1, fresh=True)
                copy = discover.import_files(lib, [{"path": path, "genre": genre, "artist": meta["artist"], "title": meta["title"]}], new_root)
                tid = copy and lib.add_file(copy[0]["to"], new_root)
                if tid:
                    if vague(genre):
                        wait_genre(lib, tid)
                    if lib.shelf:
                        lib.shelf.auto(tid, {"site": [meta["genre"]] if meta["genre"] else []})
                    tracks += lib.tracks(new_root, only=tid)      # il prossimo file del giro lo deve conoscere
                    done.append({"id": tid, "title": meta["title"], "genre": genre, "why": why})
        except (OSError, ValueError):
            continue
        _seen(lib, [key])
    return done
