"""Prova l'aggiornamento dell'app con un GitHub finto: versioni, download, impronta, file rovinati, avvio dell'installatore ed esito.

Uso: python test/test_update.py <cartella di lavoro>      non tocca la rete e non installa niente
"""
import hashlib
import io
import os
import shutil
import sqlite3
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
work = os.path.join(os.path.abspath(sys.argv[1]), "aggiorna")
shutil.rmtree(work, ignore_errors=True)
os.makedirs(work)
import discover
import lang
import update
from server import App

lang.system = lambda: "it"
bad = []


def check(name, ok, info=""):
    print("ok " if ok else "NO ", name, "" if ok else info)
    if not ok:
        bad.append(name)


def fails(fn, text):
    try:
        fn()
    except ValueError as e:
        return text in str(e)
    return False


body = os.urandom(700_000)
web = {"tag": "v1.1", "body": body, "digest": hashlib.sha256(body).hexdigest(), "down": False, "gets": 0}


def fetch(url, timeout=20, body=None):
    if web["down"]:
        raise OSError("senza rete")
    v = web["tag"].removeprefix("v")
    return {"tag_name": web["tag"], "html_url": "https://github.com/x/y/releases/tag/" + web["tag"],
            "assets": [{"id": 7, "name": "altro.txt", "size": 1, "digest": None},
                       {"id": 8, "name": f"Lorpbox-Setup-{v}.exe", "size": len(body or web["body"]), "digest": web["digest"] and "sha256:" + web["digest"]}]}


def urlopen(req, timeout=0):
    web["gets"] += 1
    check("scarica dall'indirizzo del progetto", req.full_url == update.RELEASES + "/assets/8", req.full_url)
    return io.BytesIO(web.get("sent", web["body"]))


discover.fetch, update.urllib.request.urlopen = fetch, urlopen
started = []
update.subprocess = type("P", (), {"Popen": staticmethod(lambda args, **k: started.append((args, k)))})
check("numeri di versione", update.number("v1.10") > update.number("1.9") and update.number("1.0") == update.number("1.0.0") and update.number("v2") > update.number("1.9.9")
      and update.number("1.1-beta") is None and update.number("") is None)

data = os.path.join(work, "dati")
app = App(data, work)
check("dal codice non si aggiorna niente", not app.updater.on and fails(app.updater.check, "solo nel programma installato"))
u = update.Updater(app, "1.0", True)
there = os.path.join(u.folder, "Lorpbox-Setup-1.1.exe")


def settled():
    for _ in range(100):
        if u.phase in ("", "ready") and not u.lock.locked():
            return
        time.sleep(0.05)


web["tag"] = "v1.0"
check("stessa versione: niente da fare", u.check()["phase"] == "" and not web["gets"])
web["tag"] = "v0.9"
check("versione piu vecchia: niente da fare", u.check()["phase"] == "" and not web["gets"])
web["tag"], web["digest"] = "v1.1", None
check("senza impronta non si scarica", fails(u.check, "verificabile") and not web["gets"])
web["digest"], web["sent"] = hashlib.sha256(body).hexdigest(), body[:-1] + bytes([body[-1] ^ 1])
try:
    u.look()
    check("file rovinato rifiutato", False)
except ValueError as e:
    check("file rovinato rifiutato", "danneggiato" in str(e) and u.phase == "" and not os.listdir(u.folder), (str(e), os.listdir(u.folder)))
web["sent"] = body + b"x" * 900_000
try:
    u.look()
    check("file troppo lungo rifiutato", False)
except ValueError:
    check("file troppo lungo rifiutato", u.phase == "" and not os.listdir(u.folder))
del web["sent"]
u.check()
settled()
check("scaricato e pronto", u.phase == "ready" and os.path.isfile(there) and u.state()["version"] == "1.1" and u.state()["page"], u.state())
n = web["gets"]
u.look()
check("non si scarica due volte", web["gets"] == n and u.phase == "ready")

web["down"] = True
u = update.Updater(app, "1.0", True)
try:
    u.look()
except OSError:
    pass
check("riaperto senza rete: resta pronto", u.phase == "ready")
u2 = update.Updater(app, "1.0", True)
os.rename(there, there + "x")
check("senza rete lo dice", fails(u2.check, "GitHub non risponde"))
open(there, "wb").write(body)
web["down"] = False
u.look()

closed = []
check("senza finestra non si installa", fails(lambda: u.install(0), "WebView2"))
u.quit = lambda: closed.append(1)
check("non durante un download", fails(lambda: u.install(1), "in corso") and not started)
with open(there, "r+b") as f:
    f.write(b"zz")
check("file cambiato dopo il download: non parte", fails(lambda: u.install(0), "danneggiato") and not started)
u.look()
u.install(0)
time.sleep(0.8)
args, how = started[0]
trial = os.path.join(u.folder, "prova", app.lib.name)
check("installatore avviato e programma chiuso", args[0] == there and "/aggiorna" in args and f"/attendi={os.getpid()}" in args and f"/cartella={work}" in args and closed == [1], args)
for path in (trial, os.path.join(data, "library-previous.db")):
    copy = sqlite3.connect(path)
    check("copia della libreria", copy.execute("PRAGMA quick_check").fetchone()[0] == "ok")
    copy.close()
u.look()
check("mentre si installa non si controlla", u.phase == "install")

result = os.path.join(u.folder, update.RESULT)
open(result, "w").write("motivo di prova")
u = update.Updater(app, "1.0", True)
check("non riuscito: si dice una volta sola", u.tell()["news"] == {"error": "motivo di prova"} and u.tell()["news"] is None)
u.look()
check("e si puo riprovare", u.phase == "ready")
open(result, "w").write("ok")
u = update.Updater(app, "1.1", True)
check("riuscito", u.tell()["news"] == {"done": "1.1"})
u.look()
check("l'installatore usato si cancella", not os.listdir(u.folder), os.listdir(u.folder))
web["tag"] = "v1.1"
u = update.Updater(app, "1.1", True)
check("la 1.1 non propone se stessa", u.check()["phase"] == "")
u = update.Updater(app, "1.1", True, True)
u.look()
check("la 1.1 (beta) passa alla 1.1 pubblicata", u.phase == "ready" and u.state()["version"] == "1.1")
u = update.Updater(app, "1.2", True, True)
u.look()
check("la 1.2 (beta) non torna alla 1.1", u.phase == "" and u.info is None)
app.settings["auto_update"] = False
looked = []
u.look = lambda: looked.append(1)
u.start(0.05)
time.sleep(0.3)
check("spento non cerca", not looked)
app.settings["auto_update"] = True
u.start(0.05)
time.sleep(0.3)
check("acceso cerca da solo", looked == [1])
app.lib.stop.set()
print("\nErrori: " + ", ".join(bad) if bad else "\nTutto bene.")
sys.exit(1 if bad else 0)
