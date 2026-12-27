"""Prova il collegamento a ListenBrainz con risposte finte: account vuoto, nome sbagliato, ascolti veri.

Uso: python test/test_listens.py <cartella di lavoro>
"""
import io
import json
import os
import sys
import time
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import discover
import lang
from server import App

lang.system = lambda: "it"      # i testi attesi sono italiani, qualunque lingua abbia Windows

work = os.path.join(os.path.abspath(sys.argv[1]), "ascolti")
os.makedirs(work, exist_ok=True)
USERS = {"Vuoto_": (0, None), "Nuovo_": (3, None),
         "Pieno": (50, [{"artist_name": "Norvel", "listen_count": 40}, {"artist_name": "Lumio", "listen_count": 10}])}


times = []


def fake(url, timeout=20):
    times.append(time.time())
    user = url.split("/user/")[1].split("/")[0]
    if user not in USERS:
        raise urllib.error.HTTPError(url, 404, "NOT FOUND", {}, io.BytesIO())
    count, artists = USERS[user]
    if "listen-count" in url:
        return {"payload": {"count": count}}
    if artists is None:
        return json.loads("")                       # come il 204 vero: nessun testo
    return {"payload": {"artists": artists}}


discover.fetch = fake
app = App(os.path.join(work, "dati"), work)
assert app.listens({"on": True, "user": " Vuoto_ "}) == {"count": 0, "listened": 0}
assert app.settings["listens_user"] == "Vuoto_" and app.settings["listens_on"]
assert app.listens({"on": True, "user": "Nuovo_"}) == {"count": 0, "listened": 3}
assert app.listens({"on": True, "user": "Pieno"}) == {"count": 2, "listened": 50}
for bad in ("Sbagliato", "", "no/barre"):
    try:
        app.listens({"on": True, "user": bad})
        raise SystemExit(f"accettato: {bad!r}")
    except ValueError as e:
        print(repr(bad), "->", e)
assert app.settings["listens_user"] == "Pieno"      # un nome sbagliato non cancella quello buono
assert min(b - a for a, b in zip(times, times[1:])) > 0.99, times      # al massimo una richiesta al secondo
# La lingua segue Windows finche non la scegli: non va salvata da sola insieme alle altre impostazioni.
first = os.path.join(work, f"lingua-{time.time_ns()}")
for windows, expected in (("en", "en"), ("it", "it")):
    lang.system = lambda: windows
    app = App(os.path.join(first, "dati"), first)
    app.save_settings({"paid": False})
    assert app.settings["lang"] == expected and "lang" not in app.lib.get("settings"), app.settings["lang"]
app.set_settings({"lang": "en"})
assert App(os.path.join(first, "dati"), first).settings["lang"] == "en"      # la scelta salvata vince su Windows
print("ascolti: tutto bene")
