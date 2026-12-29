"""Convertitore: da file che hai gia (video o audio) a un brano pulito per la libreria."""
import os
import re
import subprocess
import urllib.parse

import discover
import exporter
import folders
import upgrade
from analysis import NO_WINDOW, ffmpeg_exe
from genres import vague
from library import EXTS, TRACK_NO, read_meta

VIDEO = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".wmv", ".flv", ".ts", ".mpg", ".mpeg", ".3gp", ".mka", ".weba", ".m4b", ".ac3"}
KINDS = ("mp3", "wav", "aiff", "flac", "m4a")
JUNK = re.compile(r"""\s*[(\[]\s*(?:official\s*)?(?:(?:music\s*|lyrics?\s*)?video(?:\s*clip)?|clip|audio|visuali[sz]er|lyrics?|hd|hq|4k(?:\s*remaster)?|free\s*(?:dl|download)
                  |\d+\s*k(?:bps|bit)?(?:[_ ]\w+)?|\d{3,4}p)\s*[)\]]""", re.I | re.X)


def split_name(text, channel=""):
    """'Artista – Titolo [Official Video]' -> ('Artista', 'Titolo'). Senza trattino l'artista e il canale."""
    text = re.sub(r"\s*\[[\w-]{11}\]$", "", re.sub(r"_+", " ", text or ""))          # codice che i convertitori lasciano nel nome
    text = re.sub(r"\s{2,}", " ", JUNK.sub("", text)).strip(" -–—|")
    channel = re.sub(r"\s*(?:- Topic|VEVO|Official)$", "", channel or "", flags=re.I).strip()
    parts = re.split(r"\s+[-–—]\s+", text, maxsplit=1)
    if len(parts) == 2 and all(p.strip() for p in parts):
        return parts[0].strip(), parts[1].strip()
    return channel, text


def look(path):
    """Dati di partenza, tutti da ritoccare a mano prima di convertire."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXTS | VIDEO:
        raise ValueError("Formato di file non supportato.")
    meta = read_meta(path, os.path.dirname(path))
    full = os.path.splitext(os.path.basename(path))[0]
    name = TRACK_NO.sub("", full)
    artist, title = split_name(name, meta["artist"])
    tags = f"{meta['artist']} - {meta['title']}"
    if (name != full or tags != full and discover.safe_name(tags) == full or not re.search(r"\s[-–—]\s", name)) and meta["title"] and meta["artist"]:
        artist, title = meta["artist"], meta["title"]
    return {"name": os.path.basename(path), "ext": ext[1:], "size": os.path.getsize(path), "artist": artist, "title": title,
            "genre": meta["tag_genre"]}


def run(src, folder, artist, title, genre, kind, codec=None, lib=None):
    """Crea il brano in `folder`; con `lib` nella cartella del suo genere e artista. Se il formato e gia quello giusto si copia, senza comprimere una seconda volta."""
    artist, title = artist.strip(), title.strip()
    if not title:
        raise ValueError("Inserisci il titolo.")
    if kind not in KINDS:
        raise ValueError("Formato non valido.")
    ext = os.path.splitext(src)[1].lower()
    same = ext == "." + kind or kind == "aiff" and ext == ".aif"
    target, name = folders.spot(lib, folder, genre, artist, title) if lib else (folder, discover.safe_name(f"{artist} - {title}" if artist else title))
    os.makedirs(target, exist_ok=True)
    out = "." + kind
    path = discover.free_path(target, name, out)
    part = path + ".parziale" + out
    tags = ["-metadata", "title=" + title, "-metadata", "artist=" + artist, "-metadata", "genre=" + ("" if vague(genre) else genre), "-metadata", "comment="]
    codec = ["-c:a", "copy", *(["-id3v2_version", "3"] if kind == "mp3" else ["-write_id3v2", "1"] if kind == "aiff" else [])] if same else codec or exporter.CODEC[kind]
    try:
        p = subprocess.run([ffmpeg_exe(), "-v", "error", "-nostdin", "-y", "-i", src, "-map", "0:a:0", "-vn", *tags, *codec, part],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
        if p.returncode or not os.path.isfile(part):
            text = p.stderr.decode("utf-8", "replace").strip()
            raise ValueError("Nel file non c'è audio." if "matches no streams" in text else "Conversione non riuscita: " + text[:160])
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return path


def measure(path):
    try:
        return upgrade.measure(path)
    except ValueError as e:
        text = str(e)
        return {"error": "nel file non c'è audio" if "matches no streams" in text else text[:160]}


# -- link di YouTube -----------------------------------------------------------
def video_id(link):
    """Il codice del video, oppure None se non e un link di YouTube."""
    link = (link or "").strip()
    u = urllib.parse.urlparse(link if "://" in link else "https://" + link)
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("music.")
    if host == "youtu.be":
        code = u.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        parts = u.path.strip("/").split("/")
        code = parts[1] if parts[0] in ("shorts", "live", "embed", "v") and len(parts) > 1 else dict(urllib.parse.parse_qsl(u.query)).get("v", "")
    else:
        return None
    return code if re.fullmatch(r"[\w-]{11}", code) else None
