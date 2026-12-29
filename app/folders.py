"""Cartelle: l'unico posto con i nomi proposti (italiano e inglese), dove stanno i dati e dove va ogni brano.

I nomi in `NAMES` servono solo a proporre una cartella nuova. Quelle scelte si salvano con il percorso intero: cambiare lingua non le tocca.
"""
import json
import os
import re

import genres
from library import DB, OLD_DB, plain, within

NAMES = {
    "it": {"new_root": "Musica nuova", "better_root": "Versioni migliori", "out_root": "Scalette",
           "trash_root": "Cestino", "data": "Dati", "unsorted": "Da ordinare", "loops": "Loop dj-claude", "nobody": "Artista sconosciuto"},
    "en": {"new_root": "New Music", "better_root": "Upgraded Tracks", "out_root": "Playlists",
           "trash_root": "Trash", "data": "Data", "unsorted": "To Sort", "loops": "dj-claude Loops", "nobody": "Unknown Artist"},
}
KEYS = ("new_root", "better_root", "out_root", "trash_root")        # le cartelle che sceglie l'utente
LAYOUTS = ("{genre}/{artist}/{artist} - {title}", "{genre}/{artist} - {title}")
# Dentro la cartella dei dati: nome di adesso e nome delle versioni di prima, che se c'e gia resta in uso.
INNER = {"temp": ("temp", "temporanei"), "listen": ("listen", "ascolto"), "samples": ("samples", "campioni"),
         "window": ("window", "finestra"), "engine": ("engine", "motore"), "backup": ("backup", "backup"), "update": ("update", "aggiornamenti")}
OLD_DATA = "dati"
OLD_DOWNLOAD = "Download"      # prima i download passavano da una cartella loro


def names(lang):
    return NAMES.get(lang, NAMES["en"])


def default_name(key, name):
    """E il nome proposto di quella cartella, in una lingua qualsiasi?"""
    return plain(name) in {plain(n[key]) for n in NAMES.values()}


# -- dati ---------------------------------------------------------------------
def inner(data, what):
    new, old = INNER[what]
    before = os.path.join(data, old)
    return before if os.path.isdir(before) else os.path.join(data, new)


def _place_file():
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Lorpbox", "place.json")


def data_dir(home):
    """Dove stanno i dati: la variabile LORPBOX_DATA, accanto al programma se ci sono gia, dove ha scelto l'utente, altrimenti %APPDATA%\\Lorpbox."""
    if os.environ.get("LORPBOX_DATA"):
        return os.path.abspath(os.environ["LORPBOX_DATA"])
    for name in (OLD_DATA, *(n["data"] for n in NAMES.values())):
        if any(os.path.isfile(os.path.join(home, name, db)) for db in (OLD_DB, DB)):
            return os.path.join(home, name)
    try:
        with open(_place_file(), encoding="utf-8") as f:
            chosen = json.load(f)["data"]
        if os.path.isabs(chosen):
            return chosen
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return os.path.dirname(_place_file())


def set_data_dir(path):
    os.makedirs(os.path.dirname(_place_file()), exist_ok=True)
    with open(_place_file(), "w", encoding="utf-8") as f:
        json.dump({"data": os.path.abspath(path)}, f)


# -- percorsi -----------------------------------------------------------------
def base(home, packed):
    """Dove proporre le cartelle: accanto al programma installato, mai dentro il codice sorgente."""
    return home if packed else os.path.join(os.path.expanduser("~"), "Music", "Lorpbox")


def propose(where, lang):
    n = names(lang)
    return {**{k: os.path.join(where, n[k]) for k in KEYS}, "unsorted": n["unsorted"]}


def legacy(home):
    """Le cartelle delle versioni che non le facevano scegliere tutte: restano dove sono."""
    return propose(home, "it")


def subfolders(path, most=600, deep=2):
    """Le sottocartelle da proporre, fino a due livelli; quelle che non si leggono si saltano."""
    out, todo = [], [(path, 0)]
    while todo and len(out) < most:
        here, level = todo.pop(0)
        try:
            dirs = sorted((e.path for e in os.scandir(here) if e.is_dir() and not e.name.startswith((".", "$"))), key=str.lower)
        except OSError:
            continue
        out += dirs
        if level + 1 < deep:
            todo += [(d, level + 1) for d in dirs]
    return out[:most]


# -- dove va un brano -----------------------------------------------------------
_GUEST = re.compile(r"\s*[,，]\s*|\s+[(\[]?(?:feat|ft|featuring)\b\.?\s*", re.I)


def main_artist(text):
    """Il primo artista. La "x" separa solo con gli spazi attorno: Martin Garrix, Felix ed Excision restano interi."""
    first = next((p for p in _GUEST.split(text or "") if p.strip()), "")
    small = re.split(r"\s+[x×]\s+", first)                  # minuscola prima: "Lil Nas X x Avicii" e Lil Nas X
    first = small[0] if len(small) > 1 else re.split(r"\s+X\s+(?=\S)", first)[0]
    return first.strip(" -([")


def _same(parent, name, key=lambda x: plain(x).replace(" ", "")):
    """La cartella che c'e gia, se cambia solo per maiuscole, spazi o punteggiatura."""
    if key(name) and not os.path.isdir(os.path.join(parent, name)):
        try:
            return next((e.name for e in os.scandir(parent) if e.is_dir() and key(e.name) == key(name)), name)
        except OSError:
            pass
    return name


def _find(lib, root, name, key):
    """La cartella di quel genere gia presente in `root`, nella libreria dell'utente o tra le versioni migliori; None se non c'e."""
    places = [p for p in (root, *lib.settings.get("roots", []), lib.settings.get("better_root")) if p]
    tries = [(p, key) for p in places]
    if key is genres.key:                                    # solo dopo: una cartella chiamata "DnB" vale per Drum & Bass
        tries += [(p, lambda x: genres.key(genres.resolve(x))) for p in (*places[1:], root)]
    for p, k in tries:
        found = _same(p, name, k)
        if os.path.isdir(os.path.join(p, found)):
            return found
    return _wider(places, name) if key is genres.key else None


def _wider(places, name):
    """Le cartelle di prima tenevano insieme piu generi: "House & Disco" vale per House, "Tekno" per Tekno & Tribe. Cosi non nascono doppioni."""
    parts = lambda x: {genres.key(p) for p in re.split(r"\s+(?:&|e|and)\s+", x)}
    for p in places:
        for d in subfolders(p, deep=1):
            old = os.path.basename(d)
            if not genres.listed(old) and not genres.vague(old) and (genres.key(name) in parts(old) or genres.key(old) in parts(name)):
                return old
    return None


def has(lib, root, genre):
    """C'e gia una cartella con proprio quel nome?"""
    from discover import safe_name
    return bool(genre) and _find(lib, root, safe_name(genre, 60), lambda x: genres.key(x)) is not None


def known(lib, root, genre):
    """Si puo usare senza creare una cartella che l'utente non si aspetta? Con una libreria ancora senza generi vale tutto il catalogo."""
    if genres.vague(genre) or genres.is_loop(genre) or genres.key(genre) in {genres.key(g) for g in lib.get("genres_ok", [])}:
        return True
    from discover import safe_name
    if _find(lib, root, safe_name(genre, 60), genres.key):
        return True
    tops = [e for r in lib.settings.get("roots", []) for e in subfolders(r, deep=1)]
    return genres.listed(genre) and not any(genres.listed(genres.resolve(os.path.basename(d))) for d in tops)


def usable(lib, root, genre):
    """L'app puo archiviare qui da sola? Per un genere del catalogo crea la cartella che manca; un nome che non conosce lo propone soltanto."""
    return genres.listed(genre) or known(lib, root, genre)


def genre_folder(lib, root, genre):
    """Il nome della cartella: quella che c'e gia, altrimenti il nome del genere."""
    from discover import safe_name
    genre = genres.canon(genre, lib.unsorted())
    if genres.vague(genre):
        return safe_name(lib.settings.get("unsorted") or names(_lang())["unsorted"], 60)
    if genres.is_loop(genre):
        name, key = names(_lang())["loops"], lambda x: "loop" if genres.is_loop(x) else x
    else:
        name, key = safe_name(genre, 60), genres.key
    return _find(lib, root, name, key) or name


def _lang():
    import lang
    return lang.now


def spot(lib, root, genre, artist, title, name=None):
    """(cartella, nome del file senza estensione) secondo il modello scelto nelle Impostazioni. `name`: cartella del genere gia decisa."""
    from discover import safe_name
    folder = os.path.join(root, name or genre_folder(lib, root, genre))
    if lib.settings.get("layout", LAYOUTS[0]) != LAYOUTS[1]:
        folder = os.path.join(folder, _same(folder, safe_name(main_artist(artist) or names(_lang())["nobody"], 60)))
    return folder, safe_name(f"{artist} - {title}" if artist else title)


def prune(folder, root):
    """Toglie le cartelle rimaste vuote, risalendo fino a `root` esclusa."""
    while within(folder, root) and os.path.normcase(os.path.abspath(folder)) != os.path.normcase(os.path.abspath(root)):
        try:
            os.rmdir(folder)                                 # se non e vuota Windows rifiuta
        except OSError:
            return
        folder = os.path.dirname(folder)
