"""Basi fatte in casa con dj-claude: batteria, basso e melodia negli stessi BPM e tonalita di un brano.

dj-claude e un programma a parte (AGPL-3.0), nella cartella `dj-claude` accanto all'app: qui lo si avvia e basta.
Gira senza chiavi a pagamento e chiuso in una gabbia: puo leggere e scrivere solo nelle proprie cartelle.
"""
import json
import os
import shutil
import subprocess
import sys
import threading

import analysis
import lang
import folders
import genres
import planner

GENRE = genres.LOOPS
BARS = (4, 8, 16, 32, 64, 128)
PARTS = ("drums", "bass", "melody")
HERE = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "basi")
_styles, _lock = [], threading.Lock()


def engine(home):
    """(cartella di dj-claude, node) oppure None se non c'e."""
    for root in (os.path.join(home, "dj-claude"), os.path.join(home, "strumenti", "dj-claude")):
        if os.path.isdir(os.path.join(root, "node_modules", "dj-claude")):
            own = os.path.join(root, "node.exe")
            node = own if os.path.isfile(own) else shutil.which("node")
            if node:
                return root, node
    return None


def ask(home, data, request, out=None):
    found = engine(home)
    if not found:
        raise ValueError("dj-claude non è nella cartella dell'app.")
    root, node = found
    cache = folders.inner(data, "samples")
    os.makedirs(cache, exist_ok=True)
    cage = ["--no-warnings", "--permission", "--allow-addons", "--allow-net", f"--allow-fs-read={root}",
            f"--allow-fs-read={HERE}", f"--allow-fs-read={cache}", f"--allow-fs-write={cache}"]
    if out:
        cage.append(f"--allow-fs-write={out}")
    try:
        p = subprocess.run([node, *cage, os.path.join(HERE, "basi.mjs"), root, cache], input=json.dumps(request).encode(),
                           capture_output=True, timeout=180, creationflags=analysis.NO_WINDOW)
        res = json.loads(p.stdout or b"{}")
    except subprocess.TimeoutExpired:
        raise ValueError("Tempo scaduto: riduci il numero di battute.") from None
    except ValueError:
        res = {}
    if res.get("error") or not res:
        raise ValueError(res.get("error") or "dj-claude non ha risposto.")
    return res


def styles(home, data):
    with _lock:
        if not _styles:
            res = ask(home, data, {"list": True})
            _styles.extend([{**s, "id": "style:" + s["name"]} for s in res["styles"]]
                           + [{**s, "family": "dj-claude", "id": "preset:" + s["name"]} for s in res["presets"]])
        return _styles


def make(home, data, body, target):
    """Crea la base in un MP3 di prova; torna durata, titolo e tonalita vera."""
    bpm, key = float(body.get("bpm") or 0), planner.parse_key(body.get("camelot"))
    bars, shape = int(body.get("bars") or 16), body.get("shape") or "loop"
    parts = [p for p in PARTS if p in (body.get("parts") or PARTS)]
    code = (body.get("code") or "").strip()
    if not 0 < bpm <= 10000:
        raise ValueError("Inserisci un valore BPM da 1 a 10000.")
    if body.get("camelot") and not key:
        raise ValueError("Tonalità non valida: usa per esempio 5A o 10B.")
    if bars not in BARS or shape not in ("loop", "intro", "outro") or not parts:
        raise ValueError("Scegli lunghezza, struttura e almeno un elemento.")
    if bars * 240 / bpm > 900:
        raise ValueError("Durata superiore a 15 minuti con questi BPM: riduci il numero di battute.")
    kind, _, name = (body.get("style") or "").partition(":")
    if not code and not any(s["id"] == body.get("style") for s in styles(home, data)):
        raise ValueError("Scegli uno stile.")
    raw = target + ".f32"
    request = {"bpm": bpm, "key": key and key[0], "bars": bars, "tail": 2, "parts": parts, "shape": shape, "out": raw,
               **({"code": code[:20000]} if code else {kind: name})}
    label = lang.say("Codice") if code else lang.say(name[:1].upper() + name[1:])
    title = f"{label} {bpm:g}" + (f" {key[0]}{key[1]}" if key else "") + {"loop": "", "intro": " intro", "outro": " outro"}[shape]
    if len(parts) < 3:
        title += " " + "+".join(lang.say({"drums": "batteria", "bass": "basso", "melody": "melodia"}[p]) for p in parts)
    try:
        res = ask(home, data, request, raw)
        # Volume pieno senza gracchiare: si porta il picco al massimo e un limitatore tiene i colpi piu forti.
        subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-nostdin", "-y", "-f", "f32le", "-ar", "44100", "-ac", "2", "-i", raw,
                        "-af", f"volume={1.5 / res['peak']:.5f},alimiter=limit=0.95:attack=1:release=40:level=false",
                        "-metadata", f"title={title}", "-metadata", "artist=dj-claude", "-metadata", f"TBPM={bpm:g}",
                        "-b:a", "320k", target], check=True, creationflags=analysis.NO_WINDOW)
    finally:
        if os.path.exists(raw):
            os.remove(raw)
    return {"title": title, "seconds": round(res["seconds"], 5), "bpm": bpm, "camelot": f"{key[0]}{key[1]}" if key else ""}
