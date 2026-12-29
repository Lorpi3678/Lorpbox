"""Analisi audio: BPM, tonalita (Camelot), energia, qualita reale, forma d'onda.

Legge soltanto i file: non li modifica mai.
"""
import os
import subprocess
import sys
import zlib

import numpy as np

import dsp

SR = 44100
HOP = 441            # 100 fotogrammi al secondo
FPS = SR / HOP
NFFT = 2048
MAX_SECONDS = 20 * 60
WAVE_POINTS = 1200
TOP_BPM = 340        # lo speedcore piu veloce: si cerca fin li solo se il genere ci arriva, altrove si conterebbero gli ottavi
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

NOTE = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Profili di tonalita ricavati da musica elettronica (Faraldo et al., "bgate").
MAJOR = np.array([1.00, 0.00, 0.42, 0.00, 0.53, 0.37, 0.00, 0.77, 0.00, 0.38, 0.21, 0.30])
MINOR = np.array([1.00, 0.00, 0.36, 0.39, 0.00, 0.38, 0.00, 0.74, 0.27, 0.00, 0.42, 0.23])

# Intervalli tipici: servono solo a scegliere tra un BPM e il suo doppio/meta.
GENRE_BPM = [
    ("happy hardcore", 155, 190), ("speedcore", 200, 320), ("gabber", 150, 230), ("breakcore", 155, 230),
    ("jumpstyle", 138, 155), ("schranz", 145, 175), ("psytrance", 136, 152), ("hard trance", 138, 156),
    ("eurodance", 125, 152), ("electro swing", 105, 132), ("synthwave", 80, 128), ("nightcore", 145, 200),
    ("amapiano", 106, 118), ("moombahton", 98, 114), ("reggaeton", 86, 108), ("baile funk", 122, 152),
    ("jersey club", 128, 152), ("garage", 126, 140), ("jungle", 156, 178), ("breakbeat", 120, 148),
    ("future bass", 128, 162), ("phonk", 105, 165),
    ("uptempo", 170, 250), ("hardcore", 155, 230), ("frenchcore", 180, 225),
    ("j-core", 160, 225), ("rawstyle", 145, 168), ("hardstyle", 145, 162),
    ("hard techno", 138, 175), ("hard dance", 138, 170), ("tekno", 160, 200),
    ("techno", 122, 155), ("hyperflip", 125, 200), ("dariacore", 125, 200),
    ("dubstep", 135, 155), ("drum", 165, 180), ("complextro", 108, 135),
    ("house", 110, 134), ("disco", 105, 134), ("dance", 118, 140),
    ("edm", 118, 140), ("latin", 85, 130), ("trance", 128, 150),
]


def ffmpeg_exe():
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "ffmpeg.exe")
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def decode(path):
    cmd = [ffmpeg_exe(), "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0",
           "-t", str(MAX_SECONDS), "-af", "aresample=ochl=mono:rematrix_maxval=1.0", "-ac", "1",
           "-ar", str(SR), "-f", "f32le", "-"]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    x = np.frombuffer(p.stdout, dtype="<f4")
    if x.size < SR // 20:
        text = p.stderr.decode("utf-8", "replace").strip()       # i casi comuni si dicono in chiaro, senza il testo tecnico di ffmpeg
        if "matches no streams" in text:
            raise ValueError("nel file non c'è audio")
        if "Invalid data found" in text:
            raise ValueError("file danneggiato o in un formato non supportato")
        raise ValueError(text[:300] or "audio vuoto")
    return np.nan_to_num(x)


def genre_range(genre):
    g = (genre or "").lower()
    for word, lo, hi in GENRE_BPM:
        if word in g:
            return lo, hi
    return None


def _frames(x):
    """Energia per banda, elaborata a blocchi per non occupare troppa memoria."""
    if len(x) < NFFT:
        x = np.pad(x, (0, NFFT - len(x)))
    count = 1 + (len(x) - NFFT) // HOP
    view = np.lib.stride_tricks.sliding_window_view(x, NFFT)[::HOP][:count]
    win = np.hanning(NFFT).astype("f4") / (NFFT / 2)
    freqs = np.fft.rfftfreq(NFFT, 1 / SR)
    idx = np.unique(np.searchsorted(freqs, np.geomspace(30, 16000, 37)))
    centers = freqs[idx[:-1]]
    bands = np.empty((count, len(idx) - 1), "f4")
    spectrum = np.zeros(len(freqs))
    for s in range(0, count, 2048):
        power = np.abs(np.fft.rfft(view[s:s + 2048] * win, axis=1)).astype("f4") ** 2
        bands[s:s + 2048] = np.add.reduceat(power, idx, axis=1)[:, :-1]
        spectrum += power.sum(axis=0)
    return bands, centers, freqs, spectrum / count


def _onsets(bands, centers):
    level = np.log1p(200 * np.sqrt(bands))
    flux = np.maximum(level[2:] - level[:-2], 0)
    flux = np.vstack([np.zeros((2, flux.shape[1]), "f4"), flux])
    low = flux[:, centers < 160].mean(axis=1)
    full = flux.mean(axis=1)
    env = full / (full.std() + 1e-9) + low / (low.std() + 1e-9)
    env = np.maximum(env - dsp.uniform(env, int(FPS)), 0)
    return env, full


RATIOS = (0.5, 2, 2 / 3, 1.5, 0.75, 4 / 3, 0.8, 1.25)


def _spectrum(env, size):
    """Ampiezza della periodicita a un certo BPM."""
    spec = np.abs(np.fft.rfft((env - env.mean()) * np.hanning(len(env)), size))
    per_bpm = size / FPS / 60

    def mag(b):
        p = np.minimum(np.asarray(b) * per_bpm, len(spec) - 2)
        i = p.astype(int)
        return spec[i] + (spec[i + 1] - spec[i]) * (p - i)
    return mag


def _near(mag, b):
    return float(mag(np.linspace(b * 0.994, b * 1.006, 61)).max())


def _top(genre):
    rng = genre_range(genre)
    return TOP_BPM if rng and rng[1] > 260 else 260


def _estimate(env, genre, size=1 << 20, step=0.02):
    mag = _spectrum(env, size)
    rng = genre_range(genre)
    grid = np.arange(60, _top(genre), step)
    lo, hi = rng or (95, 210)
    score = mag(grid) + 0.6 * mag(2 * grid) + 0.25 * mag(3 * grid) + 0.4 * mag(4 * grid)
    outside = np.maximum(np.log2(lo / grid), 0) + np.maximum(np.log2(grid / hi), 0)
    floor = 0.35 if rng else 0.6
    weighted = score * (floor + (1 - floor) * np.exp(-0.5 * (outside / 0.12) ** 2))
    best = float(grid[int(np.argmax(weighted))])
    # Oltre 230 BPM, fuori dal genere, di solito si stanno contando gli ottavi.
    if best > 230 and not (rng and lo <= best <= hi) and _near(mag, best / 2) > 0.35 * _near(mag, best):
        best /= 2
    return best, mag, grid, weighted, rng


def _refine(mag, best, spread=0.006):
    fine = np.arange(best * (1 - spread), best * (1 + spread), 0.002)
    bpm = float(fine[int(np.argmax(mag(fine) + mag(2 * fine) + mag(4 * fine)))])
    return float(round(bpm)) if abs(bpm - round(bpm)) < 0.06 else round(bpm, 2)


def _phase(env, bpm):
    """Istante del primo battito. L'attacco cade circa 19 ms dopo l'inizio della finestra."""
    f = bpm / 60
    angle = np.angle(np.sum(env * np.exp(-2j * np.pi * f * np.arange(len(env)) / FPS)))
    return round(float((-angle / (2 * np.pi * f) + 0.019) % (1 / f)), 3)


def tempo(env, genre=None):
    """BPM, primo battito in secondi e affidabilita 0-1."""
    if len(env) < 4 * FPS or env.max() <= 0:
        return 0.0, 0.0, 0.0
    best, mag, grid, weighted, rng = _estimate(env, genre)
    fast = 130 < best <= TOP_BPM / 2 and _near(mag, best) < 0.1 * _near(mag, 2 * best)      # a questo BPM non c'e quasi niente: e la meta di quello vero
    if fast:
        best *= 2
    bpm = _refine(mag, best)
    far = np.abs(np.log2(grid / best)) > 0.03
    conf = float(np.clip((weighted.max() / (weighted[far].max() + 1e-9) - 1) / 0.6, 0, 1))
    if rng and not rng[0] * 0.9 <= best <= rng[1] * 1.1:
        conf = min(conf, 0.5)
    if fast:
        conf = min(conf, 0.5)
    return bpm, _phase(env, bpm), round(conf, 2)


def _attacks(x, n=256, hop=88):
    """Ogni 2 ms: quanto salgono di colpo medi e acuti, e il livello dei bassi."""
    count = 1 + (len(x) - n) // hop
    view = np.lib.stride_tricks.sliding_window_view(x, n)[::hop][:count]
    win = np.hanning(n).astype("f4")
    level = np.empty((count, 3), "f4")
    for s in range(0, count, 8192):
        p = np.abs(np.fft.rfft(view[s:s + 8192] * win, axis=1)) ** 2
        level[s:s + 8192] = np.sqrt(np.stack([p[:, 0], p[:, 1:7].sum(axis=1), p[:, 18:70].sum(axis=1)], axis=1))
    total = np.vstack([np.zeros((1, 3)), np.cumsum(level, axis=0, dtype="f8")])
    up, k = np.zeros((count, 2)), np.arange(3, count - 3)
    up[k] = np.maximum(total[k + 3] - 2 * total[k] + total[k - 3], 0)[:, 1:]
    return (np.arange(count) * hop + n / 2) / SR, np.minimum(up / (np.percentile(up, 99, axis=0) + 1e-9), 1), level[:, 0]


def _fold(at, values, size, soft):
    """Media dei valori in ogni punto del battito (`at` in battiti)."""
    i = ((at % 1) * size).astype(int) % size
    p = np.bincount(i, weights=values, minlength=size) / np.maximum(np.bincount(i, minlength=size), 1)
    k = np.hanning(2 * soft + 1)
    return np.convolve(np.concatenate([p[-soft:], p, p[:soft]]), k / k.sum(), "valid")


def kick_grid(x, bpm, first, keep=False):
    """Porta la griglia sull'attacco della cassa, al millisecondo, e corregge i BPM che col tempo scivolano.

    La sola fase del ritmo cade dove capita tra cassa, basso e piatti (fino a 6 centesimi di differenza da un brano
    all'altro): due brani "allineati" cosi suonano sfasati. `keep`: i BPM li ha scelti l'utente e non si toccano.
    """
    if not 20 <= bpm <= 400 or len(x) < 20 * SR:
        return bpm, first
    t, up, low = _attacks(x)
    hit = up[:, 0] + 0.4 * up[:, 1] + np.sqrt(up[:, 0] * up[:, 1])
    beat, zero = 60 / bpm, first
    size = int(round(beat * 500))
    reach = max(2, int(size * 0.12))
    for _ in range(0 if keep else 2):
        whole = _fold((t - zero) / beat, hit, size, 2)
        whole = whole - whole.mean()
        points = []
        for a in np.arange(0, t[-1] - 8, 16):               # di quanto si sposta ogni pezzo di 16 secondi
            ok = slice(*np.searchsorted(t, [a, a + 16]))
            part = _fold((t[ok] - zero) / beat, hit[ok], size, 2)
            part = part - part.mean()
            c = np.fft.irfft(np.fft.rfft(part) * np.conj(np.fft.rfft(whole)), size)
            lag = int(np.argmax(np.roll(c, reach)[:2 * reach + 1])) - reach
            alike = c[lag] / (np.linalg.norm(part) * np.linalg.norm(whole) + 1e-9)
            points.append((a + 8, lag / size * beat, max(alike, 0) ** 2 * part.std()))
        at, off, weight = map(np.array, zip(*points))
        strong = weight > 0.15 * weight.max()
        good, slope = strong, 0.0
        for _ in range(3):
            if good.sum() < 4:
                break
            slope, base = np.polyfit(at[good], off[good], 1, w=np.sqrt(weight[good]))
            gap = np.abs(off - slope * at - base)
            good = strong & (gap < max(0.006, 2 * np.median(gap[good])))
        if good.sum() < 4 or good.sum() < 0.6 * strong.sum() or abs(slope) > 6e-4:
            break                                            # suonato a mano o con pezzi fuori tempo: resta com'era
        zero, beat = zero + base, beat * (1 + slope)
    whole_bpm = round(60 / beat)
    if not keep and abs(60 / beat / whole_bpm - 1) * t[-1] < 0.005:
        zero, beat = zero + (t[-1] / 2 - zero) * (1 - 60 / whole_bpm / beat), 60 / whole_bpm
    tune = (t - zero) / beat
    mid, high, bass = (_fold(tune, v, size, s) for v, s in ((up[:, 0], 2), (up[:, 1], 2), (low, 4)))
    hits = _fold(tune, hit, size, 2)
    flat = np.median(hits)
    if hits.max() < 1.8 * flat:
        return bpm, first                                    # niente colpi netti: non c'e una cassa da seguire
    sharp = np.maximum((hits - flat) / (hits.max() - flat), 0)
    ms = 1 / (beat * 1000) * size

    def around(a, b):
        return sum(np.roll(bass, -d) for d in range(int(a * ms), int(b * ms))) / max(1, int(b * ms) - int(a * ms))
    body = (around(20, 110) - around(-40, 0)) / (np.ptp(bass) + 1e-9)
    away = ((np.arange(size) / size + 0.5) % 1 - 0.5) * beat * 1000 + (zero - first) * 1000
    near = np.exp(-0.5 * (np.maximum(np.abs(away + 22) - 55, 0) / (90 * beat)) ** 2)
    click = np.maximum((high - np.median(high)) / (np.ptp(high) + 1e-9), 0)
    kick = int((sharp * (0.6 + np.clip(body, -0.4, 0.8)) * near * (1 + click)).argmax())
    # Nei generi duri prima c'e il colpo secco e il corpo arriva qualche centesimo dopo: conta il primo.
    start = kick
    for d in range(int(6 * ms), int(55 * ms)):
        i = (kick - d) % size
        if sharp[i] >= max(sharp[i - 1], sharp[(i + 1) % size], 0.6 * sharp[kick]) and high[i] >= 0.8 * high[kick]:
            start = i
    move = ((start + 0.5) / size + 0.5) % 1 - 0.5
    return (bpm if keep else round(60 / beat, 3)), round(float((zero + move * beat) % beat), 4)


def _same(a, b, tol=0.02):
    return abs(np.log2(a / b)) < tol


def tempo_check(env, genre, bpm, conf):
    """Riascolta il brano a pezzi: il BPM regge ovunque? Cambia? Quali altri sono possibili?"""
    win, hop = int(24 * FPS), int(12 * FPS)
    found = []
    for s in range(0, max(1, len(env) - win + 1), hop):
        e = env[s:s + win]
        if e.mean() > 0.35 * env.mean():      # le pause senza ritmo non votano
            found.append((s / FPS, _estimate(e, genre, 1 << 17, 0.1)[0]))
    out = {"bpm_conf": conf, "bpm_alts": [], "bpm_parts": []}
    if not bpm:
        return out
    if len(found) >= 3:
        agree = float(np.mean([_same(b, bpm) for _, b in found]))
        sure = float(np.clip((agree - 0.5) / 0.35, 0, 1))
        out["bpm_conf"] = round(min(1.0, max(conf, sure) if agree >= 0.6 else conf * 0.8), 2)
        # Un cambio di BPM vero dura almeno due pezzi e non e un multiplo di quello principale.
        runs = []
        for at, b in found:
            if runs and _same(runs[-1][2], b, 0.05):
                runs[-1][1] += 1
            else:
                runs.append([at, 1, b])
        other = [r for r in runs if r[1] >= 2 and not _same(r[2], bpm, 0.05)
                 and not any(_same(r[2], bpm * k) for k in RATIOS)]
        if other:
            parts = []
            for at, size, b in runs:
                if size >= 2 and not (parts and _same(parts[-1][1], b, 0.05)):
                    parts.append([round(at), round(b, 1)])
            out["bpm_parts"] = parts
    mag = _spectrum(env, 1 << 20)
    ref = _near(mag, bpm)
    options = [(_near(mag, bpm * k), bpm * k) for k in RATIOS if 60 <= bpm * k <= _top(genre)]
    options += [(_near(mag, b), b) for b in {round(p[1], 1) for p in out["bpm_parts"]}]
    for power, b in sorted(options, reverse=True):
        if power > 0.3 * ref and not any(_same(b, a) for a in out["bpm_alts"] + [bpm]):
            out["bpm_alts"].append(_refine(mag, b))
    out["bpm_alts"] = out["bpm_alts"][:3]
    return out


def structure_grid(bands, centers, bpm, first):
    """Battute, frasi da 16 battiti e punti chiave (drop, pausa, cambio).

    I cambi di sezione cadono quasi sempre su un "uno": votano loro dove comincia la battuta.
    """
    out = {"bar": first, "phrase": first, "bar_conf": 0.0, "cues": []}
    if not bpm:
        return out
    beat = 60 / bpm
    count = int((len(bands) / FPS - first) / beat)
    if count < 48:
        return out
    edges = np.round((first - 0.02 + beat * np.arange(count + 1)) * FPS).astype(int)
    edges = np.maximum.accumulate(np.clip(edges, 0, len(bands) - 1))
    size = np.maximum(np.diff(edges), 1)[:, None]
    level = np.add.reduceat(np.log1p(200 * np.sqrt(bands)), edges[:-1], axis=0) / size
    power = np.sqrt(bands.sum(axis=1))
    low = np.sqrt(bands[:, centers < 180].sum(axis=1))
    energy = sum(0.5 * v / (np.percentile(v, 95) + 1e-9) for v in
                 (np.add.reduceat(x, edges[:-1]) / size[:, 0] for x in (power, low)))
    total = np.vstack([np.zeros((1, level.shape[1])), np.cumsum(level, axis=0)])

    def novelty(w):
        n = np.zeros(count)
        k = np.arange(w, count - w)
        n[k] = np.abs(total[k + w] - 2 * total[k] + total[k - w]).sum(axis=1) / w
        return n
    sharp = novelty(1)

    def changes(w, floor):
        """Dove il suono cambia: il punto esatto e lo scatto piu netto entro due battiti."""
        n = novelty(w)
        if not n.any():
            return n, []
        ks = np.nonzero((n == dsp.maximum(n, 2 * w - 1)) & (n > floor * np.median(n[n > 0])))[0]
        return n, [int(k - 2 + np.argmax(sharp[k - 2:k + 3])) for k in ks if 2 <= k < count - 2]
    # L'uno lo dicono i tanti piccoli cambi (stacchi, accordi), la frase i cambi di sezione.
    small, hits = changes(3, 1.0)
    nov, peaks = changes(8, 1.35)
    bars, votes = np.zeros(4), np.zeros(16)
    for k in hits:
        bars[k % 4] += small[k]
    for k in peaks:
        votes[k % 16] += nov[k]
    if bars.sum() <= 0:
        return out
    bars = bars / bars.sum() + 0.5 * votes.reshape(4, 4).sum(axis=0) / max(votes.sum(), 1e-9)
    bar = int(bars.argmax())
    phrase = bar + 4 * int(votes[bar::4].argmax())
    out.update(bar=round(first + bar * beat, 3), phrase=round(first + phrase * beat, 3),
               bar_conf=round(float(bars[bar] / bars.sum()), 2))
    marks = {}
    for k in peaks:
        k = bar + 4 * round((k - bar) / 4)
        if not 8 <= k <= count - 8:
            continue
        gain = float(energy[k:k + 16].mean() - energy[max(0, k - 8):k].mean())
        kind = "drop" if gain > 0.15 and energy[k:k + 16].mean() > 0.6 else "pausa" if gain < -0.15 else "cambio"
        if k not in marks or nov[k] > marks[k][0]:
            marks[k] = (float(nov[k]), kind)
    best = []
    for kind, most in (("drop", 4), ("pausa", 3), ("cambio", 3)):
        best += sorted((k for k in marks if marks[k][1] == kind), key=lambda k: -marks[k][0])[:most]
    out["cues"] = [[round(first + k * beat, 2), marks[k][1]] for k in sorted(best)]
    return out


def regrid(path, bpm, refine=False):
    """Rifa griglia e punti chiave per un BPM corretto a mano (o battuto a tempo, se `refine`)."""
    x = decode(path)
    bands, centers, *_ = _frames(x / (np.abs(x).max() + 1e-9))
    env, _ = _onsets(bands, centers)
    if refine:
        bpm = _refine(_spectrum(env, 1 << 20), bpm, 0.02)
    bpm, first = kick_grid(x, bpm, _phase(env, bpm), keep=not refine)
    return {"bpm": bpm, "first_beat": first, **structure_grid(bands, centers, bpm, first)}


def musical_key(x):
    """Tonalita dai soli picchi dello spettro, con correzione dell'accordatura."""
    y = dsp.quarter(x)
    sr, n, hop = SR // 4, 8192, 4096
    if len(y) < n:
        return None
    view = np.lib.stride_tricks.sliding_window_view(y, n)[::hop]
    freqs = np.fft.rfftfreq(n, 1 / sr)
    lo, hi = np.searchsorted(freqs, [90, 2600])
    win = np.hanning(n).astype("f4")
    pitches, weights = [], []
    for s in range(0, len(view), 256):
        full = np.abs(np.fft.rfft(view[s:s + 256] * win, axis=1)).astype("f4")
        m = full[:, lo - 1:hi + 1]
        local = dsp.maximum(m, 9, axis=1)
        keep = (m == local) & (m > 0.06 * m.max(axis=1, keepdims=True)) & (m > 1e-3)
        keep[:, [0, -1]] = False
        r, c = np.nonzero(keep)
        if not len(r):
            continue
        a, b, d = (np.log(m[r, c + k] + 1e-9) for k in (-1, 0, 1))
        shift = np.clip(0.5 * (a - d) / (a - 2 * b + d + 1e-9), -0.5, 0.5)
        f = (c + lo - 1 + shift) * sr / n
        pitches.append(69 + 12 * np.log2(f / 440))
        # Sotto i 200 Hz la coda della cassa fa un picco largo: non e una nota e non deve scegliere la tonalita.
        side = np.maximum(full[r, c + lo - 4], full[r, c + lo + 2]) / m[r, c]
        weights.append(np.sqrt(m[r, c]) * np.where(f < 200, np.clip((1 - side) / 0.3, 0, 1), 1))
    if not pitches:
        return None
    p, w = np.concatenate(pitches), np.concatenate(weights)
    tuning = np.angle(np.sum(w * np.exp(2j * np.pi * p))) / (2 * np.pi)
    p = p - tuning
    near = np.maximum(1 - 2.2 * np.abs(p - np.round(p)), 0)
    chroma = np.bincount(np.round(p).astype(int) % 12, w * near, 12)
    if chroma.sum() <= 0:
        return None
    chroma = chroma / chroma.max()
    res = []
    for minor, prof in ((False, MAJOR), (True, MINOR)):
        for tonic in range(12):
            # Tra due relative quasi pari vince la minore, di gran lunga la piu usata nella dance.
            res.append((np.corrcoef(chroma, np.roll(prof, tonic))[0, 1] + 0.03 * minor, tonic, minor))
    res.sort(reverse=True)
    best, name = res[0], camelot(res[0][1], res[0][2])
    # Confonderla con una tonalita che si mixa comunque bene non e un problema.
    rival = next((r[0] for r in res[1:] if not _friends(name, camelot(r[1], r[2]))), -1)
    conf = float(np.clip((best[0] - rival) / 0.2, 0, 1) * np.clip(best[0] / 0.7, 0, 1))
    return {"key": NOTE[best[1]] + ("m" if best[2] else ""), "camelot": name, "key_conf": round(conf, 2),
            "key_alts": [camelot(r[1], r[2]) for r in res[1:3]]}


def _friends(a, b):
    d = (int(b[:-1]) - int(a[:-1])) % 12
    return d == 0 or (a[-1] == b[-1] and d in (1, 11))


def camelot(tonic, minor):
    major = (tonic + 3) % 12 if minor else tonic
    return f"{(major * 7 % 12 + 7) % 12 + 1}{'A' if minor else 'B'}"


def real_quality(freqs, spectrum, ext, bitrate):
    """Dove si interrompono gli acuti: smaschera i file "gonfiati"."""
    db = 10 * np.log10(dsp.uniform(spectrum, 9) + 1e-14)
    ref = db[(freqs > 9000) & (freqs < 13000)].mean()
    mids = db[(freqs > 200) & (freqs < 4000)].mean()
    if mids - ref > 45:                                      # li non c'e niente: confrontato con il vuoto, tutto sembrerebbe vivo
        ref = mids - 20
    alive = np.nonzero((db > ref - 32) & (freqs < 21500))[0]
    cut = float(freqs[alive[-1]]) if len(alive) else 0.0
    if cut >= 19000:
        label = "alta"
    elif cut >= 17200:
        label = "buona"
    elif cut >= 15300:
        label = "media"
    else:
        label = "bassa"
    lossless = ext in (".wav", ".flac", ".aif", ".aiff")
    suspicious = cut < 17200 and (lossless or (bitrate or 0) >= 256)
    return {"cutoff": round(cut), "quality": label, "inflated": bool(suspicious)}


def _wave(bands, centers, whole=1.0):
    """`whole`: quante volte il brano e piu lungo della parte letta; il resto dell'onda resta vuoto, cosi il disegno non si allarga."""
    lows = np.sqrt(bands[:, centers < 180].sum(axis=1))
    mids = np.sqrt(bands[:, (centers >= 180) & (centers < 2500)].sum(axis=1))
    highs = np.sqrt(bands[:, centers >= 2500].sum(axis=1))
    size = min(WAVE_POINTS, len(lows))
    n = max(1, round(size / whole))
    edges = np.linspace(0, len(lows), n + 1).astype(int)[:-1]
    out = []
    for b in (lows, mids, highs):
        v = np.maximum.reduceat(b, edges)
        out.append(np.clip(255 * v / (np.percentile(v, 99) + 1e-9), 0, 255).astype(np.uint8))
        out[-1] = np.pad(out[-1], (0, size - n))
    return np.concatenate(out).tobytes()


def _detail(bands, centers):
    """Onda a 100 punti al secondo per la vista ravvicinata, tre bande intrecciate."""
    out = np.empty((len(bands), 3), np.uint8)
    for k, m in enumerate((centers < 180, (centers >= 180) & (centers < 2500), centers >= 2500)):
        v = np.sqrt(bands[:, m].sum(axis=1))
        out[:, k] = np.clip(255 * v / (np.percentile(v, 99.5) + 1e-9), 0, 255)
    return zlib.compress(out.tobytes(), 6)


def _structure(bands, centers, duration):
    """Energia al secondo, inizio e fine della parte piena."""
    total = np.sqrt(bands.sum(axis=1))
    low = np.sqrt(bands[:, centers < 180].sum(axis=1))
    step = int(FPS)
    n = max(1, len(total) // step)
    sec = total[:n * step].reshape(n, -1).mean(axis=1) if len(total) >= step else total[:1]
    lsec = low[:n * step].reshape(n, -1).mean(axis=1) if len(low) >= step else low[:1]
    mix = sec / (sec.max() + 1e-9) * 0.5 + lsec / (lsec.max() + 1e-9) * 0.5
    smooth = dsp.uniform(mix, 5)
    loud = np.nonzero(smooth > 0.6 * np.percentile(smooth, 80))[0]
    sound = np.nonzero(sec > 0.02 * sec.max())[0]
    return {
        "sec_energy": [int(v) for v in np.clip(mix * 100, 0, 100)],
        "sound_start": float(sound[0]) if len(sound) else 0.0,
        "sound_end": float(min(duration, sound[-1] + 1)) if len(sound) and sound[-1] + 1 < n else duration,
        "full_start": float(loud[0]) if len(loud) else 0.0,
        "full_end": float(loud[-1] + 1) if len(loud) else duration,
    }


def energy_score(x, bands, centers, flux, bpm):
    rms = np.sqrt(bands.sum(axis=1))
    loud = 20 * np.log10(np.percentile(rms, 75) + 1e-6)
    drive = float(np.percentile(flux, 90))
    bright = float(bands[:, centers > 2500].sum() / (bands.sum() + 1e-9))
    parts = (
        0.40 * np.clip((loud + 26) / 18, 0, 1)
        + 0.25 * np.clip(drive / 0.9, 0, 1)
        + 0.10 * np.clip(bright / 0.12, 0, 1)
        + 0.25 * np.clip((bpm - 90) / 110, 0, 1)
    )
    return round(float(1 + 9 * parts), 1), {"loud": round(float(loud), 1),
                                            "drive": round(drive, 3), "bright": round(bright, 3)}


def glance(path, bitrate=None):
    """Solo qualita e onda di un file, senza BPM e tonalita: basta per confrontarlo con un altro."""
    x = decode(path)
    peak = float(np.abs(x).max())
    if peak < 1e-4:
        raise ValueError("il file e muto")
    bands, centers, freqs, spectrum = _frames(x / peak)
    return {**real_quality(freqs, spectrum, os.path.splitext(path)[1].lower(), bitrate), "seconds": len(x) / SR}, _detail(bands, centers)


def analyze(path, genre=None, bitrate=None, seconds=0):
    """`seconds`: durata vera del file. Dei brani lunghissimi si leggono solo i primi venti minuti."""
    x = decode(path)
    peak = float(np.abs(x).max())
    if peak < 1e-4:
        raise ValueError("il file e muto")
    x = x / peak
    duration = len(x) / SR
    bands, centers, freqs, spectrum = _frames(x)
    env, flux = _onsets(bands, centers)
    bpm, first, conf = tempo(env, genre)
    check = tempo_check(env, genre, bpm, conf)
    if bpm:
        bpm, first = kick_grid(x, bpm, first)
    energy, raw = energy_score(x, bands, centers, flux, bpm)
    result = {"bpm": bpm, "first_beat": first, "bpm_conf": conf, "energy": energy,
              "raw": raw, "analyzed_seconds": round(duration, 2),
              "volume": round(raw["loud"] + 20 * float(np.log10(peak)), 1)}
    result.update(check)
    result.update(structure_grid(bands, centers, bpm, first))
    result.update(musical_key(x) or {"key": "", "camelot": "", "key_conf": 0.0})
    result.update(real_quality(freqs, spectrum, os.path.splitext(path)[1].lower(), bitrate))
    result.update(_structure(bands, centers, duration))
    whole = seconds / duration if duration > MAX_SECONDS - 1 and seconds > duration + 1 else 1.0
    if whole > 1:                                            # quello che c'e dopo non e stato letto: si considera musica
        result.update(sound_end=float(seconds), full_end=float(seconds))
    return result, _wave(bands, centers, whole), _detail(bands, centers)
