"""Il ffmpeg compilato da strumenti/ffmpeg.py fa tutto cio che chiede Lorpbox, come quello completo di imageio-ffmpeg.

Uso: python test_ffmpeg.py <ffmpeg.exe da provare> <cartella di lavoro> [link https a un file audio]
"""
import os
import shutil
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import analysis
import convert
import exporter
import mixdown

new, work = map(os.path.abspath, sys.argv[1:3])
shutil.rmtree(work, ignore_errors=True)
os.makedirs(work)
old = analysis.ffmpeg_exe()
bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, info, flush=True)
    if not ok:
        bad.append(name)


def run(exe, *args):
    return subprocess.run([exe, "-v", "error", "-nostdin", "-y", *map(str, args)], capture_output=True)


def use(exe):
    for m in (analysis, convert, exporter, mixdown):
        m.ffmpeg_exe = lambda: exe


text = subprocess.run([new, "-version"], capture_output=True, text=True).stdout
print(text.splitlines()[0])
check("nessuna libreria oltre a quelle dichiarate", sorted(w for w in text.split() if w.startswith("--enable-lib")) == ["--enable-libmp3lame", "--enable-librubberband"])
check("nessuna cartella di chi compila nel programma", b"Lavori" not in open(new, "rb").read())

# Un brano finto: cassa, basso e un po' di fruscio.
SR = 44100
t = np.arange(40 * SR) / SR
beat = t % 0.5
x = 0.6 * np.sin(2 * np.pi * 55 * beat) * np.exp(-beat * 18) + 0.2 * np.sin(2 * np.pi * 220 * t) + 0.05 * np.random.default_rng(1).standard_normal(len(t))
master = os.path.join(work, "master.wav")
with wave.open(master, "wb") as w:
    w.setparams((2, 2, SR, 0, "NONE", ""))
    w.writeframes((np.stack([x, x * 0.9], 1) * 25000).clip(-32000, 32000).astype("<i2").tobytes())
for kind in ("png", "jpg", "webp"):
    run(old, "-f", "lavfi", "-i", "testsrc=s=640x480:d=0.1", "-frames:v", 1, os.path.join(work, "foto." + kind))
movie = ("-f", "lavfi", "-i", "testsrc=s=64x64:r=10:d=40", "-i", master)
files = {
    "cbr.mp3": ("-i", master, "-b:a", "320k"), "vbr.mp3": ("-i", master, "-q:a", 2),
    "copertina.mp3": ("-i", master, "-i", os.path.join(work, "foto.png"), "-map", 0, "-map", 1, "-c:v", "copy", "-id3v2_version", 3, "-b:a", "192k"),
    "aac.m4a": ("-i", master, "-c:a", "aac", "-b:a", "256k"), "alac.m4a": ("-i", master, "-c:a", "alac"), "nudo.aac": ("-i", master, "-c:a", "aac"),
    "a.flac": ("-i", master), "alta.flac": ("-i", master, "-ar", 96000, "-sample_fmt", "s32"), "alta.wav": ("-i", master, "-c:a", "pcm_s24le"),
    "a.aiff": ("-i", master), "a.ogg": ("-i", master, "-c:a", "libvorbis"), "a.opus": ("-i", master, "-c:a", "libopus"), "a.wma": ("-i", master, "-c:a", "wmav2"),
    "a.ac3": ("-i", master, "-c:a", "ac3"), "a.weba": ("-i", master, "-c:a", "libopus", "-f", "webm"), "a.mka": ("-i", master, "-c:a", "flac"),
    "a.mp4": (*movie, "-c:v", "libx264", "-c:a", "aac"), "a.mov": (*movie, "-c:v", "libx264", "-c:a", "aac"), "a.mkv": (*movie, "-c:v", "libx265", "-c:a", "ac3"),
    "a.webm": (*movie, "-c:v", "libvpx-vp9", "-c:a", "libopus"), "a.avi": (*movie, "-c:v", "mpeg4", "-c:a", "libmp3lame"), "a.wmv": (*movie, "-c:v", "wmv2", "-c:a", "wmav2"),
    "a.flv": (*movie, "-c:v", "flv", "-c:a", "libmp3lame"), "a.ts": (*movie, "-c:v", "libx264", "-c:a", "aac"), "a.mpg": (*movie, "-r", 25, "-c:v", "mpeg2video", "-c:a", "mp2"),
    "a.3gp": ("-i", master, "-ar", 8000, "-ac", 1, "-c:a", "libopencore_amrnb"),
}


def make(item):
    p = run(old, *item[1], os.path.join(work, item[0]))
    return item[0], p.stderr.decode("utf-8", "replace")[:150]


with ThreadPoolExecutor(6) as ex:
    broken = [r for r in ex.map(make, files.items()) if not os.path.getsize(os.path.join(work, r[0]))]
check("file di prova creati", not broken, broken)


def far(a, b):
    """Quanto sono lontani due suoni, in dB sotto il primo; None se hanno durata diversa."""
    if len(a) != len(b) or not len(a):
        return None
    d = float(np.sqrt(np.mean((a - b) ** 2)))
    return -999.0 if d == 0 else 20 * np.log10(d / float(np.sqrt(np.mean(a ** 2))))


def read(exe, path):
    p = run(exe, "-i", path, "-map", "0:a:0", "-ac", 2, "-ar", 44100, "-f", "f32le", "-")
    return np.frombuffer(p.stdout, "<f4")


with ThreadPoolExecutor(4) as ex:
    pairs = list(ex.map(lambda n: (n, read(old, os.path.join(work, n)), read(new, os.path.join(work, n))), files))
for name, a, b in pairs:
    d = far(a, b)
    check("legge " + name, len(a) > 39 * SR * 2 and d is not None and d < -80, f"{len(a)} e {len(b)} campioni, differenza {d if d is None else round(d)} dB")

use(new)
for kind in exporter.CODEC:                                   # esportazione, con la copertina dentro
    out = os.path.join(work, "esporta." + kind)
    exporter.convert(os.path.join(work, "copertina.mp3"), out, kind)
    d = far(read(old, os.path.join(work, "copertina.mp3")), read(old, out))
    check("esporta in " + kind, os.path.getsize(out) > 100000 and len(read(old, out)) > 39 * SR * 2, f"{os.path.getsize(out)} byte")
import mutagen
check("la copertina resta", any(k.startswith("APIC") for k in mutagen.File(os.path.join(work, "esporta.mp3")).keys()) and bool(mutagen.File(os.path.join(work, "esporta.flac")).pictures))
for name in ("a.mp4", "a.webm", "a.wma"):
    done = convert.run(os.path.join(work, name), os.path.join(work, "convertiti"), "Artista", "Titolo " + name.replace(".", " "), "House", "mp3")
    m = mutagen.File(done, easy=True)
    check("converte " + name, m["artist"] == ["Artista"] and m.info.bitrate == 320000 and 39 < m.info.length < 41, round(m.info.length, 2))

for name in ("cbr.mp3", "aac.m4a"):                           # cambio di tempo del mix: Rubber Band
    got = {}
    for exe in (old, new):
        use(exe)
        got[exe] = mixdown.load(os.path.join(work, name), 5, 20, 1.03, 8)
    a, b = got[old], got[new]
    n = min(len(a), len(b))
    same = float(np.corrcoef(a[:n, 0], b[:n, 0])[0, 1])
    check("cambia il tempo di " + name, abs(len(a) - len(b)) < 0.005 * SR and same > 0.95, f"{len(a)} e {len(b)} campioni, somiglianza {same:.4f}")

for exe in (new,):
    p = run(exe, "-f", "f32le", "-ar", 44100, "-ac", 2, "-i", os.path.join(work, "alta.wav"), "-af", "volume=0.5,alimiter=limit=0.95:attack=1:release=40:level=false",
            "-metadata", "title=x", "-metadata", "TBPM=120", "-b:a", "320k", os.path.join(work, "loop.mp3"))
    check("salva un loop", not p.returncode, p.stderr.decode()[:200])
    for kind in ("png", "jpg", "webp"):
        out = os.path.join(work, f"da-{kind}.jpg")
        p = run(exe, "-i", os.path.join(work, "foto." + kind), "-frames:v", 1, "-vf", "crop='min(iw,ih)':'min(iw,ih)',scale='min(500,iw)':-2", "-q:v", 4, out)
        check("copertina da " + kind, not p.returncode and os.path.getsize(out) > 2000, p.stderr.decode()[:200])
    if len(sys.argv) > 3:
        out = os.path.join(work, "rete.mp3")
        p = run(exe, "-headers", "User-Agent: Mozilla/5.0\r\n", "-ss", 0, "-t", 30, "-i", sys.argv[3], "-vn", "-b:a", "128k", out)
        check("ascolto da Internet (https)", not p.returncode and os.path.getsize(out) > 2000, p.stderr.decode()[:300])

print("FALLITI:", ", ".join(bad) or "nessuno")
sys.exit(1 if bad else 0)
