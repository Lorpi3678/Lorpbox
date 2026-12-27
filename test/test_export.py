import sys, os, glob, shutil, hashlib, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import library, exporter, mutagen
lib = library.Library(sys.argv[1]); MUSICA = lib.get("settings")["roots"]; by = {t["id"]: t for t in lib.tracks()}
pick = {}
for t in by.values():
    if not t["is_fx"]: pick.setdefault(t["ext"], t)
rows = [{"id": t["id"], "at": 60*i, "start": 0, "end": 60, "bpm": t["bpm"]} for i, t in enumerate(pick.values())]
mp3 = pick["mp3"]
for f in ("wav", "aiff", "flac", "m4a"): rows.append({"id": mp3["id"], "at": 0, "start": 0, "end": 60, "bpm": mp3["bpm"], "format": f})
before = {t["path"]: (os.path.getmtime(t["path"]), hashlib.md5(open(t["path"], "rb").read()).hexdigest()) for t in pick.values()}
base = sys.argv[2]; bad = 0
t0 = time.time(); r = exporter.export(rows, by, 'Prova: "uno"/due?', base, MUSICA); print(r["count"], len(rows), r["problems"], f"{time.time()-t0:.1f}s")
bad += r["count"] != len(rows) or bool(r["problems"])
for p in sorted(os.listdir(r["folder"])):
    full = os.path.join(r["folder"], p); f = mutagen.File(full) if not p.endswith(("txt", "m3u8")) else None
    print("  ", p, os.path.getsize(full)//1000, "KB", round(f.info.length, 1) if f else "")
print(mutagen.File(os.path.join(r["folder"], sorted(os.listdir(r["folder"]))[0]))["TBPM"], mutagen.File(os.path.join(r["folder"], sorted(os.listdir(r["folder"]))[0]))["TKEY"])
r2 = exporter.export(rows[:1], by, 'Prova: "uno"/due?', base, []); print("seconda cartella", os.path.basename(r2["folder"])); bad += r2["folder"] == r["folder"]
try: exporter.export(rows[:1], by, "x", os.path.join(MUSICA[0], "Techno"), MUSICA); bad += 1; print("FAIL protezione")
except ValueError as e: print("protezione ok:", e)
same = all(before[p] == (os.path.getmtime(p), hashlib.md5(open(p, "rb").read()).hexdigest()) for p in before); print("originali intatti", same); bad += not same
import planner, taste, xml.etree.ElementTree as ET
full = lib.tracks(full=True); seq = planner.Planner(full, {"minutes": 6, "play_min": 60, "play_max": 70}, taste.Taste(full, [])).build()
r3 = exporter.export(seq, {t["id"]: t for t in full}, "Set completo", base, MUSICA, rekordbox=True, mix=True)
names = os.listdir(r3["folder"]); root = ET.parse(os.path.join(r3["folder"], "rekordbox.xml")).getroot(); locs = [t.get("Location") for t in root.iter("TRACK") if t.get("Location")]
import urllib.parse; found = all(os.path.exists(urllib.parse.unquote(l.replace("file://localhost/", ""))) for l in locs)
marks = [len(t.findall("POSITION_MARK")) for t in root.iter("TRACK") if t.get("Location")]
print("mix e rekordbox:", [n for n in names if n.startswith("Mix") or n.endswith("xml")], "file trovati", found, "segni", marks, r3["problems"], round(r3["size"]/1e6), "MB")
print(open(os.path.join(r3["folder"], "Mix - Set completo.cue"), encoding="utf-8-sig").read()[:330])
bad += not found or bool(r3["problems"]) or len(locs) != len(seq) or not any(n.endswith(".cue") for n in names)
print("ESITO", "ok" if not bad else "FALLITO")
sys.exit(bool(bad))
