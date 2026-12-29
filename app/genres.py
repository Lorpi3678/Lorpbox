"""Catalogo dei generi: famiglia, BPM tipici, come si chiamano nei database aperti e dove conviene cercarli.

I nomi sono in inglese e uguali nelle due lingue: diventano nomi di cartelle.
"""
import functools
import re
import unicodedata

# nome, BPM tipici, etichette nei database aperti, id della classifica Apple (paese), parole per la musica libera
_H, _T, _TR, _DB = (1048, "it"), (1050, "it"), (1051, "it"), (1049, "gb")
FAMILIES = {
    "House": [
        ("House", (118, 130), ("house", "vocal house", "chicago house"), _H, ("house",)),
        ("Tech House", (123, 130), ("tech house",), None, ("tech house",)),
        ("Deep House", (115, 125), ("deep house",), None, ("deep house",)),
        ("Afro House", (118, 125), ("afro house", "afro-house"), None, ("afro house", "afrohouse")),
        ("Progressive House", (120, 130), ("progressive house",), None, ("progressive house",)),
        ("Melodic House", (118, 126), ("melodic house", "organic house"), None, ("melodic house", "organic house")),
        ("Bass House", (124, 132), ("bass house", "g-house"), None, ("bass house",)),
        ("Electro House", (125, 132), ("electro house", "complextro", "dutch house"), None, ("electro house",)),
        ("Future House", (124, 130), ("future house", "slap house"), None, ("future house",)),
        ("Funky & Disco House", (120, 128), ("funky house", "french house", "disco house"), None, ("funky house", "french house")),
        ("Acid House", (118, 128), ("acid house",), None, ("acid house",)),
        ("Latin House", (122, 130), ("latin house", "guaracha", "tribal house"), None, ("latin house", "tribal house")),
    ],
    "Techno": [
        ("Techno", (125, 145), ("techno", "detroit techno"), _T, ("techno",)),
        ("Melodic Techno", (120, 128), ("melodic techno",), None, ("melodic techno",)),
        ("Hard Techno", (145, 165), ("hard techno", "schranz", "industrial techno"), None, ("hard techno", "schranz", "hardtechno")),
        ("Acid Techno", (130, 145), ("acid techno", "acid"), None, ("acid techno",)),
        ("Minimal", (120, 130), ("minimal techno", "minimal", "microhouse"), None, ("minimal techno", "minimal")),
        ("Tekno & Tribe", (160, 200), ("tekno", "free tekno", "tribe", "hardtek", "raggatek"), None,
         ("tekno", "tribe", "freetekno", "hardtek")),
    ],
    "Trance": [
        ("Trance", (130, 142), ("trance", "uplifting trance", "vocal trance"), _TR, ("trance",)),
        ("Psytrance", (138, 150), ("psytrance", "goa trance", "psychedelic trance", "full-on"), None, ("psytrance", "goa trance")),
        ("Hard Trance", (140, 155), ("hard trance", "acid trance", "tech trance"), None, ("hard trance", "acid trance")),
        ("Eurodance", (128, 150), ("eurodance", "italodance", "hands up", "hi-nrg"), (17, "it"), ("eurodance",)),
    ],
    "Hard Dance": [
        ("Hardstyle", (145, 160), ("hardstyle", "euphoric hardstyle"), (1047, "nl"), ("hardstyle",)),
        ("Rawstyle", (150, 165), ("rawstyle", "hardstyle"), (1047, "nl"), ("rawstyle", "hardstyle")),
        ("Hardcore", (160, 200), ("hardcore techno", "gabber", "mainstream hardcore", "industrial hardcore"), (1047, "nl"),
         ("hardcore techno", "gabber", "industrial hardcore")),
        ("Uptempo", (190, 250), ("uptempo hardcore", "terrorcore", "speedcore"), None, ("speedcore", "terrorcore", "gabber")),
        ("Frenchcore", (185, 215), ("frenchcore",), None, ("frenchcore",)),
        ("Happy Hardcore", (160, 180), ("happy hardcore", "uk hardcore", "freeform hardcore"), None, ("happy hardcore", "uk hardcore")),
        ("Jumpstyle", (138, 150), ("jumpstyle", "hard house", "hard dance"), None, ("jumpstyle", "hard dance")),
    ],
    "Bass & UK": [
        ("Drum & Bass", (170, 178), ("drum and bass", "liquid funk", "neurofunk", "jump up"), _DB, ("drum and bass", "drum & bass", "dnb")),
        ("Jungle", (158, 174), ("jungle", "ragga jungle"), _DB, ("jungle",)),
        ("Dubstep", (138, 150), ("dubstep", "brostep", "riddim"), None, ("dubstep",)),
        ("UK Garage", (128, 138), ("uk garage", "2-step", "speed garage", "bassline"), (1046, "gb"), ("uk garage", "2-step")),
        ("Breakbeat", (125, 145), ("breakbeat", "big beat", "breaks", "nu skool breaks"), (1044, "gb"), ("breakbeat", "breaks")),
        ("Future Bass", (130, 160), ("future bass", "trap edm", "wave"), None, ("future bass",)),
    ],
    "Dance & Pop": [
        ("Dance & EDM", (120, 132), ("dance", "edm", "big room", "electronic dance music"), (17, "it"), ("dance", "edm")),
        ("Pop", (95, 130), ("pop", "dance-pop", "electropop"), (14, "it"), ("electropop",)),
        ("Disco & Funk", (105, 125), ("disco", "funk", "boogie"), None, ("disco", "funk")),
        ("Nu Disco", (110, 124), ("nu-disco", "nu disco", "italo-disco", "italo disco"), None, ("nu disco", "italo disco")),
        ("Synthwave", (85, 125), ("synthwave", "darksynth", "retrowave"), None, ("synthwave",)),
        ("Electro Swing", (110, 130), ("electro swing",), None, ("electro swing",)),
        ("Afterhours & Chill", (80, 115), ("downtempo", "chillout", "ambient techno"), (1057, "it"), ("downtempo", "chillout")),
    ],
    "Urban & Latin": [
        ("Hip Hop & Trap", (70, 160), ("hip hop", "trap", "drill"), (18, "it"), ("hip hop", "trap")),
        ("R&B & Soul", (65, 115), ("r&b", "contemporary r&b", "neo soul"), (15, "it"), ("soul", "rnb")),
        ("Reggaeton", (88, 105), ("reggaeton", "urbano latino", "dembow", "latin pop"), (12, "it"), ("reggaeton", "latin")),
        ("Baile Funk", (125, 150), ("funk carioca", "baile funk", "brazilian funk", "funk mandelão"), None, ("baile funk", "funk carioca")),
        ("Amapiano", (108, 116), ("amapiano", "gqom"), None, ("amapiano", "gqom")),
        ("Afrobeats", (95, 118), ("afrobeats", "afropop", "afrobeat"), None, ("afrobeat",)),
        ("Dancehall & Reggae", (75, 110), ("dancehall", "reggae", "dub"), (24, "gb"), ("dancehall", "dub")),
        ("Moombahton", (100, 112), ("moombahton", "tropical bass", "cumbia"), None, ("moombahton", "cumbia")),
    ],
    "Internet & Japan": [
        ("J-Core", (170, 200), ("j-core", "hardcore techno", "speedcore"), None, ("j-core", "happy hardcore")),
        ("Hyperflip & Dariacore", (150, 200), ("dariacore", "mashcore", "hyperflip", "jersey club"), None, ("mashcore", "breakcore")),
        ("Breakcore", (160, 220), ("breakcore", "atmospheric drum and bass"), None, ("breakcore",)),
        ("Phonk", (120, 160), ("phonk", "drift phonk", "brazilian phonk"), None, ("phonk",)),
        ("Hyperpop", (120, 170), ("hyperpop", "digicore", "bubblegum bass"), None, ("hyperpop",)),
        ("Jersey Club", (130, 150), ("jersey club", "baltimore club"), None, ("jersey club",)),
        ("Nightcore", (150, 190), ("nightcore",), None, ("nightcore",)),
    ],
}
GENRES = {name: {"family": fam, "bpm": bpm, "tags": tags, "apple": apple, "free": free}
          for fam, rows in FAMILIES.items() for name, bpm, tags, apple, free in rows}

# Oltre a quelli buoni per tutto, ogni famiglia ha i suoi negozi.
SHOPS = {
    "House": ("beatport", "traxsource", "bandcamp"), "Techno": ("beatport", "bandcamp", "qobuz"),
    "Trance": ("beatport", "bandcamp", "qobuz"), "Hard Dance": ("beatport", "qobuz", "bandcamp"),
    "Bass & UK": ("beatport", "bandcamp", "qobuz"), "Dance & Pop": ("beatport", "qobuz", "apple"),
    "Urban & Latin": ("qobuz", "apple", "bandcamp"), "Internet & Japan": ("bandcamp", "booth", "qobuz"),
}

UNSORTED, NO_GENRE, LOOPS, TO_CHECK = "To Sort", "No Genre", "dj-claude Loops", "To Check"      # nomi interni: la cartella e lo schermo hanno quello della lingua o scelto
# Nomi italiani delle versioni di prima: chi ha gia una cartella cosi la tiene, ma e lo stesso genere.
RENAMED = {"Funky e Disco House": "Funky & Disco House", "Tekno e Tribe": "Tekno & Tribe", "Disco e Funk": "Disco & Funk",
           "Afterhour e Chill": "Afterhours & Chill", "Hip Hop e Trap": "Hip Hop & Trap", "R&B e Soul": "R&B & Soul",
           "Dancehall e Reggae": "Dancehall & Reggae", "Da ordinare": UNSORTED, "Unsorted": UNSORTED, "Senza genere": NO_GENRE,
           "Basi dj-claude": LOOPS, "Loop dj-claude": LOOPS}
# Altri modi di scrivere un genere. Valgono solo se sono tutto il testo: "tech" da solo e Techno, dentro un titolo non dice niente.
ALIASES = {"techn": "Techno", "tech": "Techno", "tecno": "Techno", "tekkno": "Techno", "techno music": "Techno", "house music": "House",
           "dnb": "Drum & Bass", "d&b": "Drum & Bass", "d n b": "Drum & Bass", "drum n bass": "Drum & Bass", "drum and bass": "Drum & Bass",
           "drum e bass": "Drum & Bass", "hardtechno": "Hard Techno", "hard tek": "Tekno & Tribe", "hardtek": "Tekno & Tribe",
           "tribecore": "Tekno & Tribe", "free tekno": "Tekno & Tribe", "raw hardstyle": "Rawstyle", "raw": "Rawstyle",
           "hip hop": "Hip Hop & Trap", "hiphop": "Hip Hop & Trap", "rap": "Hip Hop & Trap", "trap": "Hip Hop & Trap",
           "rnb": "R&B & Soul", "r&b": "R&B & Soul", "soul": "R&B & Soul", "reggae": "Dancehall & Reggae", "dancehall": "Dancehall & Reggae",
           "funky house": "Funky & Disco House", "disco house": "Funky & Disco House", "disco": "Disco & Funk", "funk": "Disco & Funk",
           "chill": "Afterhours & Chill", "chillout": "Afterhours & Chill", "edm": "Dance & EDM", "dance": "Dance & EDM",
           "electronic dance music": "Dance & EDM", "psy trance": "Psytrance", "psy": "Psytrance", "goa": "Psytrance", "jcore": "J-Core",
           "ukg": "UK Garage", "garage": "UK Garage", "prog house": "Progressive House", "minimal techno": "Minimal", "italo disco": "Nu Disco",
           "happy hard": "Happy Hardcore", "gabber": "Hardcore", "gabba": "Hardcore", "dub step": "Dubstep", "synth wave": "Synthwave",
           "future rave": "Dance & EDM"}


@functools.lru_cache(1 << 15)
def _squash(text):
    """Senza maiuscole, accenti, spazi e punteggiatura; "&", "and" ed "e" non contano."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    words = [w for w in re.split(r"[\W_]+", t) if w]
    return "".join(w for w in words if w not in ("and", "e") or len(words) < 3)


_CATALOGUE = {_squash(n): n for n in GENRES}
_RENAMED = {_squash(k): v for k, v in RENAMED.items()}
_ALIASES = {**{_squash(k): v for k, v in ALIASES.items()}, **_CATALOGUE}
_VAGUE = {_squash(n) for n in (UNSORTED, NO_GENRE, TO_CHECK, "Genere da capire", "Musica da riuorganizare", "Musica da riorganizzare", "Musica libera")}


def key(name):
    """Due nomi con la stessa chiave sono lo stesso genere."""
    k = _squash(name)
    return _squash(_RENAMED[k]) if k in _RENAMED else k


def canon(name, unsorted=()):
    """Il nome interno di un genere gia salvato: cambia solo quelli delle versioni di prima e la cartella dei brani da ordinare (`unsorted`: come si chiama o si chiamava)."""
    name = name or ""
    k = _squash(name)
    if any(k == _squash(x) for x in unsorted):
        return UNSORTED
    return _RENAMED.get(k, name)


def resolve(text):
    """Quello che l'utente (o un sito) ha scritto: nome del catalogo se e un genere conosciuto, altrimenti com'e."""
    text = " ".join((text or "").split())
    k = _squash(text)
    return _RENAMED.get(k) or _ALIASES.get(k) or text


def listed(name):
    return _squash(name) in _CATALOGUE


def vague(name):
    return not name or _squash(canon(name)) in _VAGUE


def is_loop(name):
    return canon(name) == LOOPS


def catalogue():
    """Quello che serve all'interfaccia."""
    return [{"family": fam, "shops": SHOPS[fam],
             "genres": [{"name": r[0], "bpm": r[1], "chart": bool(r[3])} for r in rows]} for fam, rows in FAMILIES.items()]
