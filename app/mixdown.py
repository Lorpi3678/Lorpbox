"""Unisce la scaletta in un solo MP3: stessi passaggi che si sentono nell'app."""
import os
import subprocess

import numpy as np

import dsp
from analysis import NO_WINDOW, ffmpeg_exe

SR = 44100
GLIDE = 10.0      # secondi per tornare al BPM originale dopo il passaggio
CUT_DB = -26.0


def sync_ratio(bpm_out, bpm_in):
    """Di quanto accelerare chi entra; None se i due BPM sono troppo lontani."""
    if not bpm_out or not bpm_in:
        return None
    r = bpm_out / bpm_in
    r = r / 2 if r > 1.5 else r * 2 if r < 0.7 else r
    return r if 0.88 < r < 1.14 else None


def low_shelf(freq=180.0, db=CUT_DB):
    """Lo stesso filtro dei bassi del player (Web Audio, "lowshelf")."""
    a = 10 ** (db / 40)
    w = 2 * np.pi * freq / SR
    c, k = np.cos(w), 2 * np.sqrt(a) * np.sin(w) / np.sqrt(2)
    b = [a * ((a + 1) - (a - 1) * c + k), 2 * a * ((a - 1) - (a + 1) * c), a * ((a + 1) - (a - 1) * c - k)]
    d = [(a + 1) + (a - 1) * c + k, -2 * ((a - 1) + (a + 1) * c), (a + 1) + (a - 1) * c - k]
    return np.array(b) / d[0], np.array(d) / d[0]


def load(path, start, seconds, ratio=1.0, hold=0.0):
    """Il tratto richiesto in stereo; per `hold` secondi va a `ratio`, poi torna piano al suo tempo."""
    cmd, filters = [ffmpeg_exe(), "-v", "error", "-nostdin"], []
    if path.lower().endswith((".m4a", ".aac", ".wma")):      # qui il salto di ffmpeg sbaglia di qualche centesimo: si taglia dopo la lettura
        cmd += ["-i", path]
        filters.append(f"atrim=start={start:.4f}:duration={seconds:.4f},asetpts=PTS-STARTPTS")
    else:
        cmd += ["-ss", f"{start:.4f}", "-t", f"{seconds:.4f}", "-i", path]
    cmd += ["-map", "0:a:0"]
    if abs(ratio - 1) > 1e-4:
        held, steps = hold * ratio, 20
        orders = [f"{held + GLIDE * k / steps:.3f} rubberband@giro tempo {ratio + (1 - ratio) * (k + 1) / steps:.6f}"
                  for k in range(steps)]
        filters.append(f"aresample={SR},asetnsamples=n=512:p=0,asendcmd=c='{';'.join(orders)}',rubberband@giro=tempo={ratio:.6f}:channels=together")
    if filters:
        cmd += ["-af", ",".join(filters)]
    cmd += ["-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    x = np.frombuffer(p.stdout, "<f4").reshape(-1, 2)
    if len(x) < 0.05 * SR:
        raise RuntimeError(p.stderr.decode("utf-8", "replace").strip()[:200] or "brano troppo corto")
    if abs(ratio - 1) > 1e-4:
        x = x[:-int(0.018 * SR)]          # coda che il filtro aggiunge cambiando velocita
    return x.copy()


def ramp(n, a, b):
    """Da 0 a 1 tra i campioni a e b."""
    return np.clip((np.arange(n, dtype="f4") - a) / max(1, b - a), 0, 1)[:, None]


def render(items, dst, level=True, progress=lambda n, title: None):
    """items: [(riga, brano)]. Scrive un MP3 320 e un file .cue con i tempi veri. Restituisce i tempi."""
    enc = subprocess.Popen([ffmpeg_exe(), "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                            "-af", "alimiter=limit=0.95:level=disabled", "-c:a", "libmp3lame", "-b:a", "320k", dst],
                           stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    b, a = low_shelf()
    times, written, tail = [], 0, np.zeros((0, 2), "f4")
    try:
        for n, (r, t) in enumerate(items):
            progress(n, t["title"])
            fade = len(tail) / SR
            ratio = (sync_ratio(items[n - 1][0]["bpm"], r["bpm"]) if n and fade > 0.5 else None) or 1.0
            x = load(t["path"], r["start"], r["end"] - r["start"], ratio, fade)
            x *= 10 ** ((t.get("gain", 0) if level else 0) / 20) * 0.8
            times.append(written / SR)
            m = min(len(tail), len(x))
            if m:
                half, w = m // 2, int(0.2 * SR)
                swap = ramp(m, half - w, half + w)
                cut_in, cut_out = dsp.biquad(b, a, x[:m]), dsp.biquad(b, a, tail[:m])
                enters = (cut_in * (1 - swap) + x[:m] * swap) * ramp(m, 0, half)
                leaves = (tail[:m] * (1 - swap) + cut_out * swap) * (1 - ramp(m, half, m))
                x[:m] = (enters + leaves).astype("f4")
            last = n == len(items) - 1
            keep = 0 if last else min(int((r.get("fade") or 0) * SR), len(x) - m)
            if last:
                x *= 1 - ramp(len(x), len(x) - 2 * SR, len(x))
            body, tail = x[:len(x) - keep], x[len(x) - keep:].copy()
            enc.stdin.write(body.astype("<f4").tobytes())
            written += len(body)
        enc.stdin.close()
        error = enc.stderr.read().decode("utf-8", "replace").strip()
        if enc.wait():
            raise RuntimeError(error[:200] or "conversione non riuscita")
    except BaseException:
        enc.kill()
        enc.wait()
        if os.path.exists(dst):
            os.remove(dst)                                   # un mix a meta sembrerebbe buono
        raise
    write_cue(dst, items, times)
    return times


def write_cue(dst, items, times):
    def clean(s):
        return (s or "").replace('"', "'")
    with open(os.path.splitext(dst)[0] + ".cue", "w", encoding="utf-8-sig") as f:
        f.write(f'TITLE "{clean(os.path.splitext(os.path.basename(dst))[0])}"\nFILE "{os.path.basename(dst)}" MP3\n')
        for n, ((_, t), at) in enumerate(zip(items, times), 1):
            m, s = divmod(at, 60)
            f.write(f'  TRACK {n:02} AUDIO\n    TITLE "{clean(t["title"])}"\n    PERFORMER "{clean(t["artist"])}"\n'
                    f"    INDEX 01 {int(m):02}:{int(s):02}:{int(s % 1 * 75):02}\n")
