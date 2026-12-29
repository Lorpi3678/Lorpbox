"""Esporta la scaletta: copia numerata dei brani, conversione dove serve, playlist."""
import os
import re
import shutil
import subprocess
import urllib.parse

import mutagen
from mutagen.id3 import ID3, ID3NoHeaderError, TBPM, TKEY, TIT2, TPE1

from analysis import NO_WINDOW, ffmpeg_exe
import lang
from discover import safe_name

# Peso indicativo in KB al secondo, per la stima prima di esportare.
KBPS = {"mp3": 40, "wav": 172, "aiff": 172, "flac": 115, "m4a": 32}
CODEC = {
    "mp3": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"],
    "wav": ["-c:a", "pcm_s16le"],
    "aiff": ["-c:a", "pcm_s16be", "-write_id3v2", "1"],
    "flac": ["-c:a", "flac", "-sample_fmt", "s16", "-compression_level", "8"],
    "m4a": ["-c:a", "aac", "-b:a", "256k"],
}
SAME = {"aif": "aiff"}


def choose(ext, wanted):
    """'auto': gli MP3 si copiano identici, il resto diventa MP3 320."""
    ext = SAME.get(ext, ext)
    if wanted == "originale" or wanted == ext:
        return None
    if wanted in (None, "", "auto"):
        return None if ext == "mp3" else "mp3"
    return wanted


def estimate(tracks, formats):
    total = 0
    for t, f in zip(tracks, formats):
        kind = choose(t["ext"], f)
        total += t["size"] if kind is None else KBPS[kind] * 1000 * t["duration"]
    return int(total)


def file_name(n, t, names):
    parts = {"num": f"{n:02}", "bpm": f"{t['bpm']:.0f}" if t.get("bpm") else "",
             "key": t.get("camelot", "")}
    head = " - ".join(p for p in ([parts["num"]] + ([parts["bpm"], parts["key"]] if names == "dj" else [])) if p)
    who = f"{t['artist']} - {t['title']}" if t["artist"] else t["title"]
    return safe_name(f"{head} - {who}", 140)


def convert(src, dst, kind):
    cmd = [ffmpeg_exe(), "-v", "error", "-nostdin", "-y", "-i", src, "-map", "0:a:0"]
    if kind in ("mp3", "flac"):
        cmd += ["-map", "0:v:0?", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
    cmd += ["-map_metadata", "0", *CODEC[kind], dst]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       creationflags=NO_WINDOW)
    if p.returncode or not os.path.exists(dst):
        # Alcune copertine rovinate bloccano la conversione: si riprova senza.
        cmd = [ffmpeg_exe(), "-v", "error", "-nostdin", "-y", "-i", src, "-map", "0:a:0",
               "-map_metadata", "0", *CODEC[kind], dst]
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           creationflags=NO_WINDOW)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8", "replace").strip()[:200] or "conversione non riuscita")


def write_tags(path, t):
    """BPM e tonalita dentro la copia, cosi li leggono anche gli altri programmi."""
    ext = os.path.splitext(path)[1].lower()
    bpm, key = str(round(t.get("bpm") or 0)), t.get("camelot", "")
    if ext == ".mp3":
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()
        tags.setall("TBPM", [TBPM(encoding=3, text=bpm)])
        if key:
            tags.setall("TKEY", [TKEY(encoding=3, text=key)])
        if t["artist"]:
            tags.setall("TPE1", [TPE1(encoding=3, text=t["artist"])])
        tags.setall("TIT2", [TIT2(encoding=3, text=t["title"])])
        tags.update_to_v23()                                 # cosi l'anno resta leggibile anche ai programmi vecchi
        tags.save(path, v2_version=3)
        return
    f = mutagen.File(path)
    if f is None:
        return
    if ext == ".flac":
        f["BPM"], f["INITIALKEY"], f["TITLE"], f["ARTIST"] = bpm, key, t["title"], t["artist"]
    elif ext == ".m4a":
        f["tmpo"], f["\xa9nam"], f["\xa9ART"] = [int(bpm)], t["title"], t["artist"]
        if key:
            f["----:com.apple.iTunes:initialkey"] = [key.encode()]
    elif ext in (".wav", ".aif", ".aiff"):
        if f.tags is None:
            f.add_tags()
        for frame in (TBPM(encoding=3, text=bpm), TKEY(encoding=3, text=key),
                      TIT2(encoding=3, text=t["title"]), TPE1(encoding=3, text=t["artist"])):
            f.tags.setall(frame.FrameID, [frame])
    f.save()


def new_folder(base, name):
    folder, n = os.path.join(base, safe_name(name, 80)), 2
    while os.path.exists(folder):
        folder, n = os.path.join(base, f"{safe_name(name, 80)} ({n})"), n + 1
    os.makedirs(folder)
    return folder


def inside(path, folder):
    path, folder = (os.path.normcase(os.path.abspath(p)) for p in (path, folder))
    return path == folder or path.startswith(folder.rstrip("\\/") + os.sep)


def clock(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def export(rows, tracks, name, base, protected, names="dj", default_format="auto", progress=lambda *a: None,
           rekordbox=False, mix=False, level=True):
    """rows: righe della scaletta. Non sovrascrive mai cartelle esistenti."""
    for root in protected:
        if inside(base, root):
            raise ValueError("Scegli una cartella esterna alla libreria: gli originali non vengono modificati.")
    items = [(r, tracks[r["id"]]) for r in rows if r["id"] in tracks]
    if not items:
        raise ValueError("La scaletta è vuota.")
    os.makedirs(base, exist_ok=True)
    formats = [r.get("format") or default_format for r, _ in items]
    need = estimate([t for _, t in items], formats)
    free = shutil.disk_usage(base).free
    if need * 1.1 > free:
        raise ValueError(f"Spazio insufficiente: richiesti circa {need // 1_000_000} MB, disponibili {free // 1_000_000} MB.")
    folder = new_folder(base, name)
    written, problems = [], []
    for n, ((r, t), fmt) in enumerate(zip(items, formats), 1):
        progress(n - 1, len(items), t["title"])
        try:
            kind = choose(t["ext"], fmt)
            dst = os.path.join(folder, file_name(n, t, names) + "." + (kind or t["ext"]))
            if kind is None:
                shutil.copyfile(t["path"], dst)
            else:
                convert(t["path"], dst, kind)
            try:
                write_tags(dst, t)
            except Exception:
                problems.append(f"{t['title']}: copiato, ma senza BPM e tonalità nei tag")
            written.append((r, t, dst))
        except Exception as e:
            problems.append(f"{t['title']}: {e}")
    progress(len(items), len(items), "")
    with open(os.path.join(folder, safe_name(name, 80) + ".m3u8"), "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for _, t, dst in written:
            f.write(f"#EXTINF:{round(t['duration'])},{t['artist']} - {t['title']}\n{os.path.basename(dst)}\n")
    with open(os.path.join(folder, "Scaletta.txt"), "w", encoding="utf-8-sig") as f:
        f.write(f"{name}\n\n")
        for n, (r, t, _) in enumerate(written, 1):
            f.write(f"{n:02}  {clock(r['at']):>7}  {r['bpm']:6.1f} BPM  {t.get('camelot', ''):>3}  "
                    f"{t['artist']} - {t['title']}\n")
            f.write("      " + lang.say(f"suona da {clock(r['start'])} a {clock(r['end'])}"))
            if r.get("trans"):
                grade = lang.say({"facile": "passaggio facile", "attenzione": "passaggio medio", "difficile": "passaggio difficile"}[r["trans"]["level"]])
                f.write(f"  |  {grade}: {lang.say(r['trans']['tempo'])}, {lang.say(r['trans']['why'])}")
            f.write("\n")
    if rekordbox and written:
        with open(os.path.join(folder, "rekordbox.xml"), "w", encoding="utf-8") as f:
            f.write(rekordbox_xml(name, written))
    if mix and written:
        import mixdown
        progress(0, len(items), lang.say("Creazione del mix"))
        try:
            mixdown.render([(r, t) for r, t, _ in written], os.path.join(folder, f"Mix - {safe_name(name, 80)}.mp3"),
                           level, lambda n, title: progress(n, len(items), "mix, " + title))
        except Exception as e:
            problems.append(f"Mix unico non riuscito: {e}")
    size = sum(e.stat().st_size for e in os.scandir(folder))
    return {"folder": folder, "count": len(written), "size": size, "problems": problems}


def rekordbox_xml(name, written):
    """Raccolta e playlist per Rekordbox, con griglia dei battiti, entrata, uscita e drop."""
    from xml.sax.saxutils import quoteattr as q
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<DJ_PLAYLISTS Version="1.0.0">',
           '  <PRODUCT Name="Lorpbox" Version="3.0" Company=""/>', f'  <COLLECTION Entries="{len(written)}">']
    kinds = {"mp3": "MP3 File", "m4a": "M4A File", "wav": "WAV File", "aiff": "AIFF File", "aif": "AIFF File",
             "flac": "FLAC File"}
    for n, (r, t, path) in enumerate(written, 1):
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        place = "file://localhost/" + urllib.parse.quote(path.replace("\\", "/"), safe="/:")
        out.append(f'    <TRACK TrackID="{n}" Name={q(t["title"])} Artist={q(t["artist"])} Genre={q(t["genre"])} '
                   f'Kind="{kinds.get(ext, "MP3 File")}" Size="{os.path.getsize(path)}" TotalTime="{round(t["duration"])}" '
                   f'AverageBpm="{t.get("bpm") or 0:.2f}" Tonality={q(t.get("camelot", ""))} Location={q(place)}>')
        if t.get("bpm"):
            first = t.get("bar", t.get("first_beat", 0))
            first = first if first >= 0 else first % (240 / t["bpm"])
            for at, bpm in t.get("tempo") or [(first, t["bpm"])]:
                at, bpm = at if at >= 0 else at % (240 / bpm), bpm
                out.append(f'      <TEMPO Inizio="{at:.3f}" Bpm="{bpm:.2f}" Metro="4/4" Battito="1"/>')
        own = t.get("hot") or []                             # i punti cue del DJ tornano dove li aveva messi, i nostri nei posti liberi
        for at, end, n, label, color in own:
            rgb = "".join(f' {c}="{int(color[k:k + 2], 16)}"' for c, k in (("Red", 1), ("Green", 3), ("Blue", 5))) if color else ""
            out.append(f'      <POSITION_MARK Name={q(label)} Type="{4 if end else 0}" Start="{at:.3f}"' + (f' End="{end:.3f}"' if end else "") + f' Num="{n}"{rgb}/>')
        marks = [(lang.say("Entrata"), r["start"]), (lang.say("Uscita"), r["end"] - (r.get("fade") or 0))]
        marks += [("Drop", c[0]) for c in t.get("cues") or [] if c[1] == "drop"] if not own else []
        free = [k for k in range(8) if k not in {c[2] for c in own}]
        for k, (label, at) in enumerate(marks[:8]):
            out.append(f'      <POSITION_MARK Name="{label}" Type="0" Start="{at:.3f}" Num="{free[k] if k < len(free) else -1}"/>')
        out.append("    </TRACK>")
    out += ["  </COLLECTION>", "  <PLAYLISTS>", '    <NODE Type="0" Name="ROOT" Count="1">',
            f'      <NODE Name={q(name)} Type="1" KeyType="0" Entries="{len(written)}">']
    out += [f'        <TRACK Key="{n}"/>' for n in range(1, len(written) + 1)]
    return "\n".join(out + ["      </NODE>", "    </NODE>", "  </PLAYLISTS>", "</DJ_PLAYLISTS>", ""])


def valid_format(value):
    return value in (None, "", "auto", "originale") or value in CODEC


def clean_name(text):
    return re.sub(r"\s+", " ", text or "").strip() or "Scaletta"
