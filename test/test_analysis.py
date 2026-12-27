"""Verifica BPM e tonalita su brani sintetici con valori noti."""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import analysis as A

SR = A.SR


def synth(bpm, tonic, minor, seconds=75, seed=0):
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    out = np.zeros(n)
    beat = 60 / bpm
    t = np.arange(int(0.22 * SR)) / SR
    kick = np.sin(2 * np.pi * (48 * t + 5 * (1 - np.exp(-t * 40)))) * np.exp(-t * 14)
    hat = rng.normal(size=int(0.04 * SR)) * np.exp(-np.arange(int(0.04 * SR)) / SR * 90)
    offset = 0.137
    for i in range(int((seconds - offset) / beat)):
        s = int((offset + i * beat) * SR)
        out[s:s + len(kick)] += kick[:n - s]
        h = int((offset + (i + 0.5) * beat) * SR)
        if h < n:
            out[h:h + len(hat)] += 0.25 * hat[:n - h]
    third = 3 if minor else 4
    # i-VI-iv-i oppure I-IV-V-I: giri che non si confondono con la tonalita relativa.
    scale = [(0, third, 7), (8, 12, 15), (5, 8, 12), (0, third, 7)] if minor else \
        [(0, 4, 7), (5, 9, 12), (7, 11, 14), (0, 4, 7)]
    bar = int(4 * beat * SR)
    for b in range(n // bar + 1):
        seg = np.arange(min(bar, n - b * bar)) / SR
        if len(seg) == 0:
            break
        for semi in scale[b % 4]:
            f = 440 * 2 ** ((tonic + 48 + 12 + semi - 69) / 12)
            for k in (1, 2, 3):
                out[b * bar:b * bar + len(seg)] += 0.07 / k * np.sin(2 * np.pi * f * k * seg)
    return (out / np.abs(out).max()).astype("f4"), offset


def run(case):
    bpm, tonic, minor, genre = case
    x, offset = synth(bpm, tonic, minor)
    bands, centers, *_ = A._frames(x)
    env, _ = A._onsets(bands, centers)
    got, first, _ = A.tempo(env, genre)
    k = A.musical_key(x)
    period = 60 / bpm
    phase = abs((first - offset + period / 2) % period - period / 2)
    return case, got, k["camelot"], A.camelot(tonic, minor), phase


def sections(case):
    """Brano con sezioni da 32 battiti: la battuta trovata deve essere quella vera, i drop al posto giusto."""
    bpm, lead = case
    x, offset = synth(bpm, 9, True, seconds=150, seed=3)
    beat = 60 / bpm
    x = np.concatenate([np.zeros(int(lead * beat * SR), "f4"), x])
    start, quiet = offset + lead * beat, []
    for n in range(1, int((len(x) / SR - start) / (32 * beat)), 2):
        a = start + n * 32 * beat
        s, e = int(a * SR), int((a + 32 * beat) * SR)
        t = np.arange(len(x[s:e])) / SR
        x[s:e] = 0.12 * np.sin(2 * np.pi * 440 * t)          # pausa: solo una nota
        quiet.append(a)
    bands, centers, *_ = A._frames(x)
    env, _ = A._onsets(bands, centers)
    got, first, conf = A.tempo(env, None)
    g = A.structure_grid(bands, centers, got, first)
    miss = abs((g["bar"] - start + 2 * beat) % (4 * beat) - 2 * beat)
    drops = [c[0] for c in g["cues"] if c[1] == "drop"]
    want = [q + 32 * beat for q in quiet if q + 40 * beat < len(x) / SR]
    ok = abs(got - bpm) < 0.1 and miss < 0.03 and len(drops) >= min(4, len(want)) and all(
        min(abs(d - w) for w in want) < 0.1 for d in drops)          # se ne tengono al massimo 4, tutti veri
    return case, ok, got, round(miss, 3), drops, [round(w, 2) for w in want]


def attack(case):
    """La griglia deve cadere sull'attacco della cassa, dall'inizio alla fine, qualunque cosa le suoni intorno."""
    bpm, body, bass = case
    rng = np.random.default_rng(5)
    beat, offset, n = 60 / bpm, 0.211, int(150 * SR)
    t = np.arange(int(0.16 * SR)) / SR
    click = rng.normal(size=int(0.006 * SR)) * 0.8                          # colpo secco, poi il corpo dopo `body` secondi
    tail = np.sin(2 * np.pi * (52 * t + 3 * (1 - np.exp(-t * 45)))) * np.exp(-t * 9)
    hat = rng.normal(size=int(0.12 * SR)) * np.exp(-np.arange(int(0.12 * SR)) / SR * 22) * 0.4
    low = np.sin(2 * np.pi * 65 * t) * 0.7 * np.minimum(t / 0.012, 1)
    x = rng.normal(size=n) * 0.002
    for i in range(int((n / SR - offset) / beat)):
        for at, sound in ((0, click), (body, tail), (beat / 2, hat), (bass * beat, low)):
            s = int((offset + i * beat + at) * SR)
            x[s:s + len(sound)] += sound[:max(0, n - s)]
    x = (x / np.abs(x).max()).astype("f4")
    bands, centers, *_ = A._frames(x)
    env, _ = A._onsets(bands, centers)
    rough = A._phase(env, round(bpm, 1))
    got, first = A.kick_grid(x, round(bpm, 1), rough)

    def miss(first, bpm):
        ends = [first + k * 60 / bpm - offset for k in (0, round(140 * bpm / 60))]
        return max(abs((e + beat / 2) % beat - beat / 2) for e in ends)
    return case, round(miss(first, got) * 1000), round(miss(rough, round(bpm, 1)) * 1000), got


cases = [(b, i % 12, i % 2 == 0, g) for i, (b, g) in enumerate([
    (126, "House & Disco"), (128, None), (132.5, "Techno"), (140, "Dubstep"), (150, "Hard Techno"),
    (155, "Rawstyle"), (160, None), (174.3, None), (180, "Hardcore & Uptempo"), (200, "Frenchcore"),
    (212, "Hardcore & Uptempo"), (190, "Tekno")])]
cases += [(150, t, m, "Hard Techno") for t in range(12) for m in (True, False)]

if __name__ == "__main__":
    bad_bpm = bad_key = bad_phase = 0
    with ThreadPoolExecutor(6) as ex:
        for case, got, cam, want, phase in ex.map(run, cases):
            b, k, p = abs(got - case[0]) > 0.1, cam != want, phase > 0.012
            bad_bpm += b
            bad_key += k
            bad_phase += p
            if b or k or p:
                print("DIFF", case, "bpm", got, "key", cam, "atteso", want, "fase ms", round(phase * 1000))
        bad_bar = 0
        for case, ok, *rest in ex.map(sections, [(b, k) for b in (128, 160, 175, 200) for k in (0, 1, 2, 3)]):
            bad_bar += not ok
            if not ok:
                print("BATTUTA", case, *rest)
        bad_kick, styles = 0, [(128, 0, .5), (124, 0, .25), (160, .045, .5), (155, .03, .75), (128.06, 0, .5), (174.94, .02, .25), (200, 0, .5)]
        for case, miss, rough, got in ex.map(attack, styles):
            bad_kick += miss > 6
            print("cassa", case, "BPM", got, "scarto ms", miss, "(prima", rough, "ms)")
    print(f"battute e drop errati {bad_bar} su 16  casse mancate {bad_kick} su {len(styles)}")
    print(f"casi {len(cases)}  BPM errati {bad_bpm}  tonalita errate {bad_key}  griglia errata {bad_phase}")
    sys.exit(bool(bad_bpm or bad_key or bad_phase or bad_bar or bad_kick))
