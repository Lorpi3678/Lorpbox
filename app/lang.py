"""Lingua dell'interfaccia. Il codice, i dati e le note salvate restano in italiano: si traduce solo cio che si mostra.

`say(testo)` riceve la frase italiana gia composta e la cerca in `english.TEXTS`, dove le parti variabili sono {nome}:
{x} resta com'e, {x:say} viene tradotta a sua volta, {x:num} e un numero con la virgola che in inglese prende il punto.
Le risposte del server passano da `out`, che traduce solo i campi in SHOWN: chi solleva un errore o scrive una nota non deve fare niente.
"""
import re

import english

LANGS = ("it", "en")
SHOWN = {"error", "note", "why", "tempo", "wave", "warnings", "problems", "license", "was"}
PART = re.compile(r"\{(\w+)(?::(say|num))?\}")
now = "it"
missing = None              # nelle prove e un set(): raccoglie le frasi senza traduzione


def _pattern(text):
    """La frase con le parti variabili, come espressione regolare."""
    out, at = "", 0
    for m in PART.finditer(text):
        out += re.escape(text[at:m.start()]) + (rf"(?P<{m[1]}>[+−-]?\d+(?:[.,]\d+)?)" if m[2] == "num" else f"(?P<{m[1]}>.+?)")
        at = m.end()
    return re.compile(out + re.escape(text[at:]), re.S)


# Prima le frasi con piu testo fisso: quelle generiche ("{titolo}: {errore}") solo se non c'e di meglio.
_forms = [(_pattern(k), {m[1]: m[2] for m in PART.finditer(k)}, v)
          for k, v in sorted(english.TEXTS.items(), key=lambda x: -len(PART.sub("", x[0]))) if PART.search(k)]


def system(read=None):
    """La lingua di visualizzazione di Windows, con lo stesso criterio dell'installatore; se non si legge, italiano."""
    try:
        if read is None:
            import ctypes
            read = ctypes.windll.kernel32.GetUserDefaultUILanguage
        code = read()
    except (AttributeError, OSError):
        return "it"
    return "en" if code and code & 0x3FF != 0x10 else "it"     # 0x10: italiano, di qualunque paese


def use(code):
    global now
    now = code if code in LANGS else "it"


def say(text):
    """La frase nella lingua scelta; se la traduzione manca resta l'italiano."""
    if now == "it" or not isinstance(text, str) or not text:
        return text
    if text in english.TEXTS:
        return english.TEXTS[text]
    for pattern, kinds, to in _forms:
        m = pattern.fullmatch(text)
        if m:
            parts = {k: say(v) if kinds[k] == "say" else v.replace(",", ".") if kinds[k] == "num" else v for k, v in m.groupdict().items()}
            return PART.sub(lambda p: parts[p[1]], to)
    if missing is not None and re.search(r"[^\W\d_]", text):
        missing.add(text)
    return text


def out(data):
    """Una risposta per l'interfaccia, con i testi da leggere nella lingua scelta. I dati di partenza non cambiano."""
    if now == "it":
        return data
    if isinstance(data, dict):
        return {k: _shown(v) if k in SHOWN else out(v) for k, v in data.items()}
    return [out(x) for x in data] if isinstance(data, (list, tuple)) else data


def _shown(value):
    return say(value) if isinstance(value, str) else [_shown(x) for x in value] if isinstance(value, (list, tuple)) else out(value)
