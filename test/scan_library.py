"""Analizza una cartella vera (sola lettura) e stampa un riepilogo."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import library

root, data = sys.argv[1], sys.argv[2]
lib = library.Library(data)
t0 = time.time()
lib.scan([root])
rows = lib.tracks()
print(f"{len(rows)} file in {time.time() - t0:.1f}s, errori {lib.status['errors']}")
for t in rows:
    if t["error"]:
        print("ERRORE", os.path.basename(t["path"]), t["error"])
songs = [t for t in rows if not t["is_fx"] and not t["error"]]
near = sum(abs(t["bpm"] - round(t["bpm"])) < 0.001 for t in songs)
print(f"brani {len(songs)}, BPM interi {near}")
for t in songs:
    print(f"{t['genre'][:18]:18} {t['bpm']:7.2f} {t['bpm_conf']:.2f} {t['camelot']:>3} {t['key_conf']:.2f} "
          f"E{t['energy']:<4} {t['quality']:5} {t['cutoff'] // 100 / 10:4} {t['bitrate']:4} "
          f"{'GONFIO' if t['inflated'] else '      '} {int(t['duration'])}s {t['artist'][:28]} - {t['title'][:40]}")
