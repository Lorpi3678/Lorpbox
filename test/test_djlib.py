"""Importazione da Rekordbox, Traktor e Serato: lettura, abbinamento ai brani, precedenze, playlist, ritorno in Rekordbox.

Uso: python test/test_djlib.py <cartella di lavoro>. Librerie e canzoni sono finte, scritte qui secondo i formati pubblici dei tre programmi.
"""
import base64
import os
import shutil
import struct
import subprocess
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr as q

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
work = os.path.abspath(sys.argv[1])
shutil.rmtree(work, ignore_errors=True)
os.makedirs(work)
os.environ["APPDATA"] = os.path.join(work, "appdata")
os.environ.pop("LORPBOX_DATA", None)
import analysis
import djlib
import exporter
import lang
import library
from mutagen.flac import FLAC
from mutagen.id3 import GEOB, ID3
from mutagen.mp4 import MP4
from server import App

lang.system = lambda: "it"
bad = []


def check(name, ok, info=""):
    print("ok  " if ok else "NO  ", name, "" if ok else info, flush=True)
    if not ok:
        bad.append(name)


def fails(name, fn, word):
    try:
        fn()
        check(name, False, "nessun errore")
    except ValueError as e:
        check(name, word in str(e), e)


def song(path, n, bpm=120):
    """Una cassa a tempo, diversa per ogni brano: comincia a 0,25 s."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    beat = 60 / bpm
    codec = {".mp3": ["-b:a", "128k"], ".flac": [], ".m4a": ["-c:a", "aac", "-b:a", "128k"]}[os.path.splitext(path)[1]]
    subprocess.run([analysis.ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"aevalsrc='if(gte(t,0.25),0.7*sin(2*PI*55*mod(t-0.25,{beat}))*exp(-18*mod(t-0.25,{beat})),0)+0.05*sin(2*PI*{300 + 40 * n}*t)':d=64:s=44100", *codec, path], check=True)
    return path


def wait(app):
    end = time.time() + 90
    while time.time() < end:
        if not app.dj.status["running"] and not app.lib.status["running"] and not app.rescan:
            return
        time.sleep(0.05)
    raise SystemExit("non finisce")


# -- tonalita -----------------------------------------------------------------
for text, want in (("8A", "8A"), ("Am", "8A"), ("C", "8B"), ("1m", "8A"), ("1d", "8B"), ("6m", "1A"), ("G#m", "1A"), ("Abm", "1A"), ("F#", "2B"), ("Gb", "2B"), ("Bbm", "3A"), ("B", "1B"),
                   ("A minor", "8A"), ("Dmaj", "10B"), ("CM", "8B"), ("12b", "12B"), ("", None), ("boh", None), ("13A", None)):
    if djlib.key(text) != want:
        check(f"tonalita {text!r}", False, djlib.key(text))
check("tonalita scritte in tutti i modi", True)

# -- canzoni e librerie finte ----------------------------------------------------
home, crate = os.path.join(work, "Brani"), os.path.join(work, "Dischi")
one, two, three = (song(os.path.join(home, "House", f"Fiume {n} - Vento {n}.mp3"), n) for n in (1, 2, 3))
four, five = song(os.path.join(crate, "Promo 2019", "Quarzo - Marea.flac"), 4), song(os.path.join(crate, "Promo 2020", "Bruma - Lampo.m4a"), 5, 128)
url = lambda p: "file://localhost/" + urllib.parse.quote(p.replace("\\", "/"), safe="/:")
rekord = os.path.join(work, "raccolta & prova.xml")
beat = 0.5
with open(rekord, "w", encoding="utf-8") as f:
    f.write(f"""<?xml version="1.0" encoding="UTF-8"?>
<DJ_PLAYLISTS Version="1.0.0"><PRODUCT Name="rekordbox" Version="6.8.5" Company="AlphaTheta"/><COLLECTION Entries="5">
<TRACK TrackID="11" Name="Vento 1" Artist="Fiume 1" Genre="Techno" TotalTime="64" AverageBpm="120.00" Tonality="Am" Location={q(url(one))}>
<TEMPO Inizio="0.776" Bpm="120.00" Metro="4/4" Battito="2"/>
<POSITION_MARK Name="Parti &amp; vai" Type="0" Start="8.276" Num="0" Red="40" Green="226" Blue="20"/><POSITION_MARK Name="" Type="0" Start="16.276" Num="-1"/>
<POSITION_MARK Name="Giro" Type="4" Start="24.276" End="28.276" Num="3" Red="255" Green="140" Blue="0"/></TRACK>
<TRACK TrackID="12" Name="Vento 2" Artist="Fiume 2" TotalTime="64" AverageBpm="121.00" Tonality="11d" Location={q(url(two))}>
<TEMPO Inizio="0.250" Bpm="120.00" Metro="4/4" Battito="1"/><TEMPO Inizio="40.250" Bpm="126.00" Metro="4/4" Battito="1"/></TRACK>
<TRACK TrackID="13" Name="Vento 3" Artist="Fiume 3" TotalTime="64" AverageBpm="0.00" Tonality="" Location="file://localhost/Z:/altro%20disco/vecchio%20nome.mp3"/>
<TRACK TrackID="14" Name="Marea" Artist="Quarzo" Genre="Deep House" TotalTime="64" AverageBpm="120.00" Tonality="5A" Location={q(url(four))}/>
<TRACK TrackID="15" Name="Mai visto" Artist="Nessuno" TotalTime="300" AverageBpm="100.00" Tonality="" Location="file://localhost/Z:/perso.mp3"/>
</COLLECTION><PLAYLISTS><NODE Type="0" Name="ROOT" Count="2"><NODE Name="Sabato" Type="1" KeyType="0" Entries="3"><TRACK Key="12"/><TRACK Key="11"/><TRACK Key="15"/></NODE>
<NODE Type="0" Name="Locali" Count="1"><NODE Name="Apertura" Type="1" KeyType="1" Entries="2"><TRACK Key={q(url(four))}/><TRACK Key={q(url(one))}/></NODE><NODE Name="Vuota" Type="1" KeyType="0" Entries="0"/></NODE></NODE></PLAYLISTS></DJ_PLAYLISTS>""")
split = lambda p: (os.path.splitdrive(p)[0], "/:" + os.path.dirname(os.path.splitdrive(p)[1]).strip("\\").replace("\\", "/:") + "/:", os.path.basename(p))
place = lambda p: 'DIR=%s FILE=%s VOLUME=%s' % (q(split(p)[1]), q(split(p)[2]), q(split(p)[0]))
trak = os.path.join(work, "collection.nml")
with open(trak, "w", encoding="utf-8") as f:
    f.write(f"""<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<NML VERSION="19"><HEAD COMPANY="www.native-instruments.com" PROGRAM="Traktor"/><COLLECTION ENTRIES="2">
<ENTRY TITLE="Vento 1" ARTIST="Fiume 1"><LOCATION {place(one)} VOLUMEID="x"/><INFO GENRE="House" PLAYTIME="64" PLAYTIME_FLOAT="64.0" KEY="8m"/><TEMPO BPM="120.000000" BPM_QUALITY="100"/><MUSICAL_KEY VALUE="21"/>
<CUE_V2 NAME="AutoGrid" DISPL_ORDER="0" TYPE="4" START="1250.0" LEN="0.0" REPEATS="-1" HOTCUE="0"><GRID BPM="120.000000"/></CUE_V2><CUE_V2 NAME="Via" DISPL_ORDER="0" TYPE="0" START="9250.0" LEN="0.0" REPEATS="-1" HOTCUE="1"/>
<CUE_V2 NAME="n.n." DISPL_ORDER="0" TYPE="5" START="17250.0" LEN="4000.0" REPEATS="-1" HOTCUE="2"/></ENTRY>
<ENTRY TITLE="Marea" ARTIST="Quarzo"><LOCATION {place(four)} VOLUMEID="x"/><INFO PLAYTIME="64" KEY="1d"/><TEMPO BPM="120.0"/></ENTRY></COLLECTION>
<PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="1"><NODE TYPE="FOLDER" NAME="Estate"><SUBNODES COUNT="1"><NODE TYPE="PLAYLIST" NAME="Spiaggia"><PLAYLIST ENTRIES="2" TYPE="LIST" UUID="y">
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY={q("".join(split(one)))}/></ENTRY><ENTRY><PRIMARYKEY TYPE="TRACK" KEY={q("".join(split(four)))}/></ENTRY></PLAYLIST></NODE></SUBNODES></NODE></SUBNODES></NODE></PLAYLISTS></NML>""")

# Serato: database e casse a pezzi [nome][lunghezza][contenuto], cue e griglia dentro i file.
field = lambda name, data: name.encode() + struct.pack(">I", len(data)) + data
text = lambda s: s.encode("utf-16-be")
raw = lambda p: text(os.path.splitdrive(p)[1].lstrip("\\").replace("\\", "/"))
cue = lambda n, ms, name: b"CUE\0" + struct.pack(">I", 13 + len(name)) + b"\0" + bytes([n]) + struct.pack(">I", ms) + b"\0\xcc\0\0\0\0" + name + b"\0"
loop = b"LOOP\0" + struct.pack(">I", 21) + b"\0\0" + struct.pack(">II", 20250, 24250) + b"\xff\xff\xff\xff\0\x27\xaa\xe1\0\0" + b"\0"
coded = base64.b64encode(b"\1\1COLOR\0\0\0\0\4\0\xff\xff\xff" + cue(0, 8250, "Là".encode()) + cue(4, 12250, b"") + loop + b"BPMLOCK\0\0\0\0\1\0\0").rstrip(b"=")
marks = b"\1\1" + b"\n".join(coded[k:k + 72] for k in range(0, len(coded), 72)) + b"\0" * 40
grid = b"\1\0" + struct.pack(">I", 2) + struct.pack(">fI", 0.25, 64) + struct.pack(">ff", 32.25, 120.0) + b"\x37"
tags = ID3(three)
tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=marks))
tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato BeatGrid", data=grid))
tags.save(three)
wrap = lambda name, data: base64.b64encode(b"application/octet-stream\0\0" + name + b"\0" + data).rstrip(b"=")
flac = FLAC(four)
flac["serato_markers_v2"], flac["serato_beatgrid"] = wrap(b"Serato Markers2", marks).decode(), wrap(b"Serato BeatGrid", grid).decode()
flac.save()
mp4 = MP4(five)
mp4["----:com.serato.dj:markersv2"], mp4["----:com.serato.dj:beatgrid"] = [wrap(b"Serato Markers2", marks)], [wrap(b"Serato BeatGrid", b"\1\0" + struct.pack(">I", 1) + struct.pack(">ff", 0.25, 128.0) + b"\0")]
mp4.save()
serato = os.path.join(work, "Musica finta", "_Serato_")
os.makedirs(os.path.join(serato, "Subcrates"))
with open(os.path.join(serato, "database V2"), "wb") as f:
    f.write(field("vrsn", text("2.0/Serato Scratch LIVE Database")))
    for p, title, artist, bpm, tone in ((three, "Vento 3", "Fiume 3", "120.00", "Am"), (four, "Marea", "Quarzo", "120.00", "C"), (five, "Lampo", "Bruma", "128.00", "")):
        f.write(field("otrk", field("ttyp", text("mp3")) + field("pfil", raw(p)) + field("tsng", text(title)) + field("tart", text(artist)) + field("tbpm", text(bpm)) + field("tkey", text(tone)) + field("tlen", text("01:04.00")) + field("bmis", b"\0")))
with open(os.path.join(serato, "Subcrates", "Notte%%Tardi.crate"), "wb") as f:
    f.write(field("vrsn", text("1.0/Serato ScratchLive Crate")) + b"".join(field("otrk", field("ptrk", raw(p))) for p in (five, three)))

# -- lettura --------------------------------------------------------------------
near = lambda a, b, by=0.002: a is not None and abs(a - b) <= by
r = djlib.read(rekord)
a, b = r["tracks"][:2]
check("Rekordbox: brani, percorsi con spazi e tonalita", len(r["tracks"]) == 5 and a["path"] == one and [t["camelot"] for t in r["tracks"]] == ["8A", "6B", None, "5A", None], r["tracks"])
check("Rekordbox: l'uno si ricava dal battito", near(a["tempo"][0][0], 0.776 + 1.5) and a["bpm"] == 120, a["tempo"])
check("Rekordbox: punti cue, memoria, loop e colori", a["hot"] == [[8.276, None, 0, "Parti & vai", "#28e214"], [16.276, None, -1, "", None], [24.276, 28.276, 3, "Giro", "#ff8c00"]], a["hot"])
check("Rekordbox: tempo variabile, vale il tratto piu lungo", b["bpm"] == 120 and len(b["tempo"]) == 2, b)
check("Rekordbox: playlist dentro le cartelle", [(x["name"], len(x["paths"])) for x in r["lists"]] == [("Sabato", 3), ("Locali / Apertura", 2)], r["lists"])
r = djlib.read(trak)
a = r["tracks"][0]
check("Traktor: percorso, BPM, tonalita, griglia", a["path"] == one and a["bpm"] == 120 and a["camelot"] == "8A" and a["tempo"] == [[1.25, 120]] and r["tracks"][1]["camelot"] == "8B", r["tracks"])
check("Traktor: la griglia automatica non e un punto cue", a["hot"] == [[9.25, None, 1, "Via", None], [17.25, 21.25, 2, "", None]], a["hot"])
check("Traktor: playlist", r["lists"] == [{"name": "Estate / Spiaggia", "paths": [one, four]}], r["lists"])
r = djlib.read(os.path.dirname(serato))
want = [[8.25, None, 0, "Là", "#cc0000"], [12.25, None, 4, "", "#cc0000"], [20.25, 24.25, -1, "", "#27aae1"]]
check("Serato: cue e loop da MP3, FLAC e M4A", all(t["hot"] == want for t in r["tracks"]), [t["hot"] for t in r["tracks"]])
check("Serato: griglia da MP3, FLAC e M4A", [t["tempo"] for t in r["tracks"]] == [[[0.25, 120], [32.25, 120]], [[0.25, 120], [32.25, 120]], [[0.25, 128]]], [t["tempo"] for t in r["tracks"]])
check("Serato: casse", r["lists"] == [{"name": "Notte / Tardi", "paths": [five, three]}], r["lists"])
other = os.path.join(work, "altro.xml")
open(other, "w").write("<html/>")
fails("XML di un altro programma", lambda: djlib.read(other), "non viene da Rekordbox")
open(other, "w").write("<DJ_PLAYLISTS><COLLECTION><TRACK")
fails("XML a meta", lambda: djlib.read(other), "non si legge")
fails("file che non c'entra", lambda: djlib.read(one), "Scegli")
deep = [r"D:\Musica\House\a.mp3", r"D:\Musica\Techno\x\b.mp3", r"E:\a\1.mp3", r"E:\b\c\2.mp3", r"E:\sciolto.mp3"]
check("cartelle: la piu bassa in comune, mai un disco", [(p.lower(), n) for p, n in djlib.homes(deep)] == [(r"d:\musica", 2), ("e:\\a", 1), ("e:\\b\\c", 1)], djlib.homes(deep))

# -- dentro l'app ------------------------------------------------------------------
data = os.path.join(work, "dati")
app = App(data, os.path.join(work, "altrove"), False)
app.set_up({"new_root": home, "better_root": os.path.join(work, "Migliori"), "out_root": os.path.join(work, "Scalette"), "trash_root": os.path.join(work, "Cestino")})
app.scan({})
wait(app)
by = lambda: {t["title"]: t for t in app.tracks(full=True)}
start = by()
app.edit({"id": start["Vento 2"]["id"], "changes": {"camelot": "3A"}})
stamps = {p: (os.path.getmtime(p), os.path.getsize(p)) for p in (one, two, three, four, five, rekord, trak)}
app.dj.read({"path": rekord})
wait(app)
s = app.dj.state()
check("riepilogo: in libreria, da aggiungere, non trovati", not s["error"] and (s["found"]["here"], s["found"]["missing"], [x["count"] for x in s["found"]["folders"]]) == (3, 1, [1]), s)
check("finche non confermi non cambia niente", by() == {**start, "Vento 2": by()["Vento 2"]} and not app.lib.sets())
app.dj.go({"folders": [x["path"] for x in s["found"]["folders"]]})
wait(app)
now = by()
v = now["Vento 1"]
check("BPM, tonalita e cue del DJ", (v["bpm"], v["camelot"], v["fixed_bpm"], v["fixed_key"], len(v["hot"])) == (120, "8A", True, True, 3), v)
check("l'uno e quello del DJ, l'istante e della nostra analisi", near((v["bar"] - start["Vento 1"]["first_beat"] + beat / 2) % beat, beat / 2), (v["bar"], start["Vento 1"]["first_beat"]))
check("la battuta comincia dove dice lui", abs((v["bar"] - 2.276 + 1) % 2 - 1) < 0.04, v["bar"])
check("la correzione fatta in Lorpbox resta", now["Vento 2"]["camelot"] == "3A" and now["Vento 2"]["tempo"], now["Vento 2"].get("camelot"))
check("file spostato: riconosciuto da titolo e durata", now["Vento 3"].get("from") == "rekordbox", now["Vento 3"])
check("il genere del DJ vale solo fuori dalla cartella dei brani", v["genre"] == "House" and now["Marea"]["genre"] == "Deep House" and not now["Marea"]["genre_mine"], (v["genre"], now["Marea"]["genre"]))
check("cartella aggiunta: i dati aspettavano l'analisi", now["Marea"]["camelot"] == "5A" and not now["Marea"]["is_new"])
state = app.state({})
names = {x["name"]: x for x in state["sets"]}
check("playlist: nell'elenco c'e solo quante sono", names["Sabato"]["body"] == {"list": "rekordbox", "count": 2} and names["Locali / Apertura"]["body"]["count"] == 2, names)
ids = app.list_ids({"id": names["Sabato"]["id"]})["ids"]
check("playlist: nell'ordine del DJ", ids == [now["Vento 2"]["id"], v["id"]])
rows = app.plan({"params": {"minutes": 1, "play_min": 20, "play_max": 20, "list": names["Sabato"]["id"]}})["rows"]
check("scaletta solo dai brani di una playlist", rows and {x["id"] for x in rows} <= set(ids), rows)

xml = ET.fromstring(exporter.rekordbox_xml("Prova", [({"start": 2.25, "end": 40.0, "fade": 4}, now["Vento 1"], one), ({"start": 2.25, "end": 40.0}, now["Vento 2"], two)]))
first, second = xml.iter("TRACK").__next__(), xml.findall("COLLECTION/TRACK")[1]
seen = [(m.get("Name"), m.get("Type"), float(m.get("Start")), m.get("End"), m.get("Num"), m.get("Red")) for m in first.iter("POSITION_MARK")]
check("esportazione: i cue del DJ tornano al loro posto, i nostri nei posti liberi", seen == [("Parti & vai", "0", 8.276, None, "0", "40"), ("", "0", 16.276, None, "-1", None), ("Giro", "4", 24.276, "28.276", "3", "255"),
                                                                                            ("Entrata", "0", 2.25, None, "1", None), ("Uscita", "0", 36.0, None, "2", None)], seen)
check("esportazione: tempo variabile intero", [x.get("Bpm") for x in second.iter("TEMPO")] == ["120.00", "126.00"])

app.lib.supersede(v["id"], now["Vento 3"]["id"], 0.5)
check("brano migliorato: griglia e cue si spostano", near(by()["Vento 3"]["hot"][0][0], 8.776) and app.list_ids({"id": names["Sabato"]["id"]})["ids"][1] == now["Vento 3"]["id"], by()["Vento 3"].get("hot"))
app.lib.restore(v["id"])
app.lib.toggle("dropped", [now["Vento 3"]["id"]], False)

app.dj.read({"path": trak})
wait(app)
app.dj.go({"folders": []})
wait(app)
v = by()["Vento 1"]
check("un altro programma sullo stesso brano: vale l'ultimo", v["from"] == "traktor" and [c[3] for c in v["hot"]] == ["Via", ""], v.get("hot"))
app.dj.remove({"program": "traktor"})
check("tolti i dati: torna l'analisi di Lorpbox", "from" not in by()["Vento 1"] and by()["Vento 1"]["bpm"] == start["Vento 1"]["bpm"] and not any(x["body"].get("list") == "traktor" for x in app.lib.sets()))
app.dj.remove({"program": "rekordbox"})
app.dropped = lambda n: [serato]
check("cartella di Serato trascinata: si importa, non si apre", app.drop({"count": 1}).get("dj") and not app.lib.guests)
app.dj.read({})
wait(app)
app.dj.go({"folders": [x["path"] for x in app.dj.state()["found"]["folders"]]})
wait(app)
v = by()["Lampo"]
check("Serato: griglia e cue nell'app", v["bpm"] == 128 and v["hot"] == want and v["from"] == "serato", v)
check("originali e librerie intatti", all((os.path.getmtime(p), os.path.getsize(p)) == was for p, was in stamps.items()))
app.lib.db.close()
print("\nTutto bene." if not bad else "\nDA RIVEDERE: " + ", ".join(bad))
sys.exit(bool(bad))
