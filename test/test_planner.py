"""Verifica le regole della scaletta sulla libreria gia analizzata."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import library
import planner as P
import taste as T

lib = library.Library(sys.argv[1])
tracks = lib.tracks(full=True)
by = {t["id"]: t for t in tracks}
taste = T.Taste(tracks, [], sorted({t["artists"][0] for t in tracks if t["artists"]})[:5])
failures = []


def check(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name, info)
    if not ok:
        failures.append(name)


def plan(show=False, **kw):
    t0 = time.time()
    p = P.Planner(tracks, kw, taste)
    rows = p.build()
    dt = time.time() - t0
    if show:
        for r in rows:
            t = by[r["id"]]
            tr = r.get("trans", {})
            print(f"   {int(r['at'] // 60):3}:{int(r['at'] % 60):02} {r['bpm']:6.1f} {t['camelot']:>3} E{t['energy']:<4}"
                  f"{r['play']:5.0f}s {tr.get('level', ''):10} {t['genre'][:12]:12} {t['artist'][:22]} - {t['title'][:32]}")
    return p, rows, dt


def length(rows):
    return (rows[-1]["at"] + rows[-1]["play"]) / 60 if rows else 0


p, rows, dt = plan(show=True, minutes=60, bpm_min=160, bpm_max=180)
check("60 minuti, 160-180", 57 <= length(rows) <= 66, f"{length(rows):.1f} min in {dt:.1f}s")
check("BPM nel limite", all(159.5 <= r["bpm"] <= 180.5 for r in rows))
check("nessun doppione", len({by[r["id"]]["same_as"] for r in rows}) == len(rows))
check("niente effetti sonori", not any(by[r["id"]]["is_fx"] for r in rows))
drop = max(1 - b["bpm"] / a["bpm"] for a, b in zip(rows, rows[1:]))
check("andamento in salita", rows[-1]["bpm"] >= 175 and drop < 0.03, f"{rows[0]['bpm']} -> {rows[-1]['bpm']}, calo massimo {drop:.0%}")
check("tratto dentro il brano", all(0 <= r["start"] < r["end"] <= by[r["id"]]["duration"] + 0.01 for r in rows))
good = sum(r["trans"]["level"] == "facile" for r in rows[1:])
print(f"   passaggi facili {good}/{len(rows) - 1}")

p, rows, dt = plan(show=True, minutes=45, auto=True, play_min=60, play_max=90, transition=8)
good = sum(r["trans"]["level"] == "facile" for r in rows[1:])
check("auto 45 minuti", 43 <= length(rows) <= 48, f"{length(rows):.1f} min, facili {good}/{len(rows) - 1}, {dt:.1f}s")
harmonic = sum(P.key_step(by[a["id"]]["camelot"], by[b["id"]]["camelot"])[0] < 0.5 for a, b in zip(rows, rows[1:]))
check("auto varia i BPM", rows[-1]["bpm"] - rows[0]["bpm"] >= 15, f"{rows[0]['bpm']} -> {rows[-1]['bpm']}")
check("auto segue le tonalita", harmonic >= 0.75 * (len(rows) - 1), f"{harmonic}/{len(rows) - 1}")

crowd, before, tail = P.Crowd(p, p.pool), rows[3]["id"], p.seg(rows[3]["id"])[3]
for n, i in enumerate(p.pool):
    crowd.heads[n], crowd.tails[n] = p.seg(i)[2:]
check("conto veloce uguale a quello di un brano solo", all(crowd.cost(x, 900, 2700, tail, whole=True).tolist() == [p.step_cost(x, i, 900, 2700, tail) for i in p.pool] for x in (before, None)))
least = sorted((p.step_cost(before, i, 900, 2700, tail), i) for i in p.pool)[:10]
check("i meno cari trovati senza guardarli tutti", P.Crowd(p, p.pool).best(10, before, 900, 2700, tail) == least)

p, rows, dt = plan(minutes=30, bpm_min=0, bpm_max=10000, curve=[1, 0.5, 0])
check("in discesa con 0-10000", rows[0]["bpm"] > rows[-1]["bpm"], f"{rows[0]['bpm']} -> {rows[-1]['bpm']}")
p, rows, dt = plan(minutes=20, bpm_min=5000, bpm_max=10000)
check("BPM impossibili: avviso, nessun errore", rows == [] and p.warnings, p.warnings)
p, rows, dt = plan(minutes=300, genres=["Frenchcore"])
check("pochi brani: avviso", bool(p.warnings) and all(by[r["id"]]["genre"] == "Frenchcore" for r in rows), p.warnings)
lock = next(t["id"] for t in tracks if 150 <= t["bpm"] <= 170 and not t["is_fx"])
p, rows, dt = plan(minutes=30, bpm_min=150, bpm_max=170, locked=[{"pos": 2, "id": lock}])
check("brano bloccato al suo posto", rows[2]["id"] == lock)
p, rows, dt = plan(minutes=20, full_tracks=True, bpm_min=155, bpm_max=165)
check("brani interi", all(r["play"] > 0.85 * by[r["id"]]["duration"] for r in rows))
a = [r["id"] for r in plan(minutes=30, seed=1)[1]]
b = [r["id"] for r in plan(minutes=30, seed=2)[1]]
check("rigenera cambia la scaletta", a != b)
seq = [{"id": i} for i in a]
p = P.Planner(tracks, {"minutes": 30}, taste)
alts = p.alternatives(seq, 3)
check("alternative", len(alts) == 8 and not set(alts) & set(a))
moved = p.describe([seq[4]] + seq[:4] + seq[5:])
check("riordino a mano", moved[0]["id"] == a[4] and moved[1]["at"] > 0)
check("tonalita", P.key_step("5A", "5A")[0] == 0 and P.key_step("12A", "1A")[0] == 0.1
      and P.key_step("8A", "8B")[0] < 0.2 and P.key_step("5A", "10A")[0] == 1)
songs = [t for t in tracks if not t["is_fx"]]
fake = [dict(t, is_new=n % 3 == 0) for n, t in enumerate(songs)]
for pct in (0, 30, 100):
    rows = P.Planner(fake, {"minutes": 30, "new_pct": pct}, taste).build()
    share = 100 * sum(songs.index(by[r["id"]]) % 3 == 0 for r in rows) / len(rows)
    check(f"brani nuovi {pct}%", abs(share - pct) <= 10, f"ottenuto {share:.0f}%")
one = [dict(t, is_new=t["id"] == songs[40]["id"]) for t in songs]
p = P.Planner(one, {"minutes": 30, "new_pct": 50}, taste)
rows = p.build()
check("un solo brano nuovo: usato e avviso", songs[40]["id"] in [r["id"] for r in rows] and bool(p.warnings), p.warnings)
dis = dict(by[a[0]], vote=-1)
t2 = [dis if t["id"] == a[0] else t for t in tracks]
rows = P.Planner(t2, {"minutes": 30}, T.Taste(t2, [])).build()
check("un voto negativo esclude il brano", a[0] not in [r["id"] for r in rows])
print("FALLITI:", failures or "nessuno")
sys.exit(bool(failures))
