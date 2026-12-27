"""Il mix unico: battiti allineati durante il passaggio, BPM originale dopo, durata giusta.

Uso: python test_mix.py <cartella dati> <cartella di uscita>
"""
import os
import sys
import time
import wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import analysis as A
import library
import mixdown as M
import planner as P
from taste import Taste

data, out = sys.argv[1:3]
os.makedirs(out, exist_ok=True)
failed = []


def check(name, ok, info=""):
    print("ok  " if ok else "FAIL", name, info)
    if not ok:
        failed.append(name)


def kicks(bpm, seconds, offset=0.1):
    x = np.zeros(int(seconds * M.SR), "f4")
    t = np.arange(int(0.05 * M.SR)) / M.SR
    k = np.sin(2 * np.pi * 900 * t) * np.exp(-t * 120)
    for i in range(int((seconds - offset - 0.06) / (60 / bpm))):
        s = int((offset + i * 60 / bpm) * M.SR)
        x[s:s + len(k)] += k
    path = os.path.join(out, f"battiti-{bpm}.wav")
    with wave.open(path, "wb") as w:
        w.setparams((1, 2, M.SR, 0, "NONE", ""))
        w.writeframes((x * 30000).astype("<i2").tobytes())
    return path


def onsets(x):
    e = np.abs(x[:, 0]) > 0.3 * np.abs(x).max()
    i = np.nonzero(e)[0]
    return i[np.insert(np.diff(i) > 0.1 * M.SR, 0, True)] / M.SR


for own, other in ((165, 160), (150, 160), (174, 170)):
    ratio, hold = other / own, 12.0
    x = M.load(kicks(own, 60), 0, 60, ratio, hold)
    t = onsets(x)
    inside = t[t < hold]
    beat = 60 / other
    drift = np.abs((inside - inside[0]) - np.round((inside - inside[0]) / beat) * beat).max()
    later = t[t > hold + M.GLIDE / min(ratio, 1) + 2]
    own_beat = float(np.median(np.diff(later)))
    end = len(x) / M.SR - t[-1]
    want_end = 60 - (0.1 + (int((60 - 0.16) / (60 / own)) - 1) * 60 / own)
    check(f"{own} su {other}: battiti insieme", drift < 0.015, f"scarto massimo {1000 * drift:.0f} ms")
    check(f"{own} su {other}: primo battito", abs(inside[0] - 0.1 / ratio) < 0.02, f"{1000 * (inside[0] - 0.1 / ratio):.0f} ms")
    check(f"{own} su {other}: torna al suo BPM", abs(60 / own_beat - own) < 0.5, f"{60 / own_beat:.1f}")
    check(f"{own} su {other}: uscita precisa", abs(end - want_end) < 0.03, f"{1000 * (end - want_end):.0f} ms")

# Un brano contato al doppio e uno a meta: in scaletta sono 150 e 160, nei file 75 e 320.
ratios, real = [], M.load
M.load = lambda *a: (ratios.append(round(a[3], 4)), real(*a))[1]
M.render([({"start": 0, "end": 30, "fade": 8, "bpm": 150.0}, {"path": kicks(75, 40), "title": "a", "artist": "", "bpm": 75.0}),
          ({"start": 0, "end": 30, "fade": 0, "bpm": 160.0}, {"path": kicks(320, 40), "title": "b", "artist": "", "bpm": 320.0})], os.path.join(out, "effettivi.mp3"))
M.load = real
check("a tempo con i BPM della scaletta", ratios == [1.0, 0.9375], ratios)

lib = library.Library(data)
tracks = lib.tracks(full=True)
by = {t["id"]: t for t in tracks}
rows = P.Planner(tracks, {"minutes": 8, "bpm_min": 155, "bpm_max": 175, "play_min": 60, "play_max": 80},
                 Taste(tracks, [], ["Norvel"])).build()
dst, t0 = os.path.join(out, "mix.mp3"), time.time()
times = M.render([(r, by[r["id"]]) for r in rows], dst)
x = A.decode(dst)
length, expected = len(x) / A.SR, rows[-1]["at"] + rows[-1]["play"]
check("mix vero", abs(length - expected) < 0.03 * expected, f"{length:.0f}s su {expected:.0f}s, {len(rows)} brani in {time.time() - t0:.0f}s, "
      f"{os.path.getsize(dst) / 1e6:.0f} MB")
peak = np.abs(M.load(dst, 0, length)).max()
check("non satura", peak < 1.06, f"picco {peak:.2f}")
# Nel passaggio il ritmo deve restare uno solo: si misura il BPM proprio li dentro.
sharp = []
for r, at in zip(rows[1:], times[1:]):
    fade = rows[rows.index(r) - 1]["fade"]
    part = x[int(at * A.SR):int((at + max(fade, 10)) * A.SR)]
    env, _ = A._onsets(*A._frames(part)[:2])
    got = A.tempo(env, None)[0]
    want = by[rows[rows.index(r) - 1]["id"]]["bpm"]
    sharp.append(min(abs(got * k / want - 1) for k in (1, 2, .5, 1.5, 2 / 3, .75, 4 / 3)) < 0.02)
check("un solo ritmo nei passaggi", sum(sharp) >= len(sharp) - 1, f"{sum(sharp)}/{len(sharp)}")
print("FALLITI:", failed or "nessuno")
sys.exit(bool(failed))
