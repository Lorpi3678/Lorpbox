"""Riordino: mostra dove andrebbe ogni brano, e sposta i file solo dopo la conferma. Si puo annullare.

Serve a riunire piu cartelle di brani nuovi in una sola, con la struttura scelta nelle Impostazioni. Le cartelle musicali
dell'utente (`roots`) non si toccano mai. Ogni spostamento si scrive nel diario prima di farlo: se l'app si chiude a meta si torna indietro lo stesso.
"""
import csv
import json
import os
import secrets
import threading

import discover
import folders
import genres
import lang
import sorter
import trash
from library import EXTS, fingerprint, plain, read_meta, within

DO = ("keep", "to", "unsorted", "guess", "leave")
same = lambda a, b: os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class Reorder:
    def __init__(self, app):
        self.app, self.lib, self.ready, self.state = app, app.lib, None, {"running": False}
        self.diary = os.path.join(app.data_dir, "reorder.jsonl")

    def can_undo(self):
        return os.path.isfile(self.diary) and not self.state["running"]

    # -- anteprima --------------------------------------------------------------
    def near(self):
        """Altre cartelle di brani nuovi vicino a quella in uso, per nome: di solito rimaste da uno spostamento."""
        s, out = self.app.settings, []
        ups = [self.app.home, os.path.dirname(s["new_root"])]
        for up in {os.path.normcase(p): p for u in ups for p in (u, os.path.dirname(u))}.values():
            try:
                out += [e.path for e in os.scandir(up) if e.is_dir() and folders.default_name("new_root", e.name)]
            except OSError:
                continue
        return [p for p in out if not same(p, s["new_root"]) and self._wrong(p) is None and next(self._songs(p), None)]

    def _wrong(self, path):
        """Perche questa cartella non si puo riordinare, o None."""
        s = self.app.settings
        if not os.path.isabs(path) or not os.path.isdir(path):
            return f"Cartella non trovata: {path}"
        apart = [*s["roots"], *(s[k] for k in folders.KEYS if k != "new_root"), self.app.data_dir]
        if any(within(path, r) or within(r, path) for r in apart):
            return f"Questa cartella non si può riordinare: {path}"
        return None

    @staticmethod
    def _songs(root):
        for base, dirs, names in os.walk(root):
            dirs.sort(key=str.lower)
            for n in sorted(names, key=str.lower):
                if os.path.splitext(n)[1].lower() in EXTS:
                    yield os.path.join(base, n)

    def _kind(self, name):
        """(che cosa e, genere proposto): "ok" si tiene, "vague" resta da ordinare, "decide" lo sceglie l'utente."""
        genre = genres.canon(name, self.lib.unsorted())
        if genres.vague(genre):
            return "vague", genres.UNSORTED
        if genres.is_loop(genre) or genres.listed(genre):
            return "ok", genre if genres.is_loop(genre) else genres.resolve(genre)
        mine = {genres.key(os.path.basename(d)): os.path.basename(d) for r in self.app.settings["roots"] for d in folders.subfolders(r, deep=1)}
        mine.update({genres.key(g): g for g in self.lib.get("genres_ok", [])})
        if genres.key(genre) in mine:
            return "ok", mine[genres.key(genre)]
        better = genres.resolve(genre)
        return "decide", better if genres.listed(better) else ""

    def _folder(self, dest, genre):
        """Come `folders.genre_folder`, ma le cartelle con il nome italiano di una volta prendono quello nuovo."""
        name = folders.genre_folder(self.lib, dest, genre)
        now = genres.canon(name)
        return now if genres.listed(now) else name

    def plan(self, body):
        """Solo lettura: elenco da -> a, gruppi su cui decidere, doppioni. `choices`: {gruppo: {do, genre}}."""
        if self.state["running"]:
            raise ValueError("Riordino in corso: attendi la fine.")
        s = self.app.settings
        dest = os.path.abspath((body.get("dest") or s["new_root"]).strip()) if os.path.isabs((body.get("dest") or s["new_root"]).strip()) else ""
        if not dest:
            raise ValueError("Inserisci il percorso completo della cartella.")
        self.app._check_folders({**s, "new_root": dest})
        if any(within(dest, r) for r in s["roots"]) and not same(dest, s["new_root"]):
            raise ValueError("La cartella dei brani nuovi deve stare fuori dalla libreria, che resta in sola lettura.")
        near = self.near()
        given = body.get("sources") if body.get("sources") is not None else near
        sources = {os.path.normcase(os.path.abspath(p)): os.path.abspath(p) for p in (dest, s["new_root"], *(x.strip() for x in given if x.strip()))}
        jobs = []
        for p in sources.values():
            if not os.path.isdir(p) and (same(p, dest) or same(p, s["new_root"])):
                continue                                     # non esiste ancora: si crea solo spostando
            wrong = self._wrong(p) if not same(p, s["new_root"]) else None
            if wrong:
                raise ValueError(wrong)
            if any(p != o and within(p, o) for o in sources.values()):
                raise ValueError("Le cartelle da riunire non devono stare una dentro l'altra.")
            jobs.append((p, dest))
        if body.get("better") and os.path.isdir(s["better_root"]):
            jobs.append((s["better_root"], s["better_root"]))
        choices, groups, rows, left = body.get("choices") or {}, {}, [], 0
        with self.lib.lock:
            db = {r[0]: r[1:] for r in self.lib.db.execute("SELECT id,path,user FROM tracks")}
        heard = self.lib.shelf.rows() if self.lib.shelf else {}
        tracks, taken, seen, artists = self.app.tracks(), set(), {}, {}
        for src, to in jobs:
            files = []
            for path in self._songs(src):
                try:
                    files.append((path, os.path.getsize(path), fingerprint(path)))
                except OSError:
                    continue
            for path, size, tid in files:
                rel = os.path.relpath(path, src).split(os.sep)
                name = rel[0] if len(rel) > 1 else ""
                key = genres.key(name)
                g = groups.get(key)
                if not g:
                    kind, hint = self._kind(name) if name else ("vague", genres.UNSORTED)
                    pick = choices.get(key) or {}
                    do = pick.get("do") if pick.get("do") in DO else {"ok": "keep", "vague": "unsorted", "decide": "leave"}[kind]
                    g = groups[key] = {"key": key, "name": name, "count": 0, "kind": kind, "do": do, "hint": hint, "genre": pick.get("genre") or hint}
                    if do == "to":
                        g["genre"] = genres.canon(genres.resolve(g["genre"]), self.lib.unsorted())
                        if not g["genre"]:
                            raise ValueError(f"Scegli il genere per “{name}”.")
                g["count"] += 1
                row = {"id": tid, "from": path, "size": size, "root": src, "into": to, "group": key}
                if g["do"] == "leave":
                    left += 1
                    rows.append({**row, "to": "", "act": "leave"})
                    continue
                if tid in seen:
                    rows.append({**row, "to": "", "act": "double", "of": seen[tid]})
                    continue
                seen[tid] = path
                user = json.loads(db[tid][1] or "{}") if tid in db else {}
                meta = read_meta(path, src)
                artist, title = user.get("artist") or meta["artist"], user.get("title") or meta["title"]
                genre, why = {"keep": g["hint"] if g["kind"] == "ok" else name, "to": g["genre"], "unsorted": genres.UNSORTED}.get(g["do"], ""), ""
                auto = heard.get(tid) or {}
                if g["do"] in ("keep", "guess") and auto.get("primary_genre") and not auto["manual_override"] and not user.get("genre"):
                    now = self.lib.shelf.named(auto["primary_genre"])
                    genre, why = (genre, why) if genres.key(now) == genres.key(genre) else (now, "dal suono e dai database aperti")
                elif g["do"] == "guess":
                    genre, why, want = sorter.choose(self.lib, to, tracks, artist, title, meta["tag_genre"], online=False)
                    why = f"proposta: {want}" if want else why
                where, file = folders.spot(self.lib, to, genre, artist, title, self._folder(to, genre))
                top, sub = os.path.split(where)
                if len(os.path.relpath(where, to).split(os.sep)) == 2:      # "KAYZO" e "Kayzo" insieme, anche se la cartella non c'e ancora
                    where = os.path.join(top, artists.setdefault((os.path.normcase(top), plain(sub) or sub), sub))
                ext = os.path.splitext(path)[1].lower()
                target, n = os.path.join(where, file + ext), 2
                while not same(target, path) and (os.path.normcase(target) in taken or os.path.exists(target)):
                    target, n = os.path.join(where, f"{file} ({n}){ext}"), n + 1
                taken.add(os.path.normcase(target))
                rows.append({**row, "to": target, "act": "same" if same(target, path) and os.path.basename(target) == os.path.basename(path) else "move", "genre": genre, "why": why, "mine": g["do"] == "to" and bool(auto) and not auto["manual_override"],
                             "reset": bool(user.get("genre")) and genres.key(user["genre"]) != genres.key(genre)})
        act = lambda x: sum(r["act"] == x for r in rows)
        self.ready = {"key": secrets.token_urlsafe(9), "dest": dest, "rows": rows, "made": sorted({r["genre"] for r in rows if r["act"] == "move" and not genres.vague(r["genre"])})}
        order = {"decide": 0, "vague": 1, "ok": 2}
        return {"key": self.ready["key"], "dest": dest, "near": near, "sources": [p for p in sources.values() if not same(p, dest)],
                "groups": sorted(groups.values(), key=lambda g: (order[g["kind"]], plain(g["name"]))), "move": act("move"), "same": act("same"), "double": act("double"), "left": left,
                "outside": sum(r["act"] in ("leave", "double") and not same(r["root"], r["into"]) for r in rows),
                "rows": [{k: r.get(k, "") for k in ("from", "to", "act", "why", "group")} for r in rows]}

    def _take(self, key):
        if not self.ready or self.ready["key"] != key:
            raise ValueError("L'anteprima è cambiata: aggiornala e controlla di nuovo.")
        return self.ready

    def save(self, body):
        """L'anteprima in un foglio CSV, nella cartella dei dati."""
        p, path = self._take(body["key"]), os.path.join(self.app.data_dir, "reorder-preview.csv")
        acts = {"move": "spostare", "same": "già a posto", "double": "doppione, resta dov'è", "leave": "lasciato dov'è"}
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([lang.say(x) for x in ("azione", "da", "a")])
            w.writerows([lang.say(acts[r["act"]]), r["from"], r["to"]] for r in p["rows"])
        if self.app.pick_folder and hasattr(os, "startfile"):
            os.startfile(path)
        return {"path": path}

    # -- spostamento --------------------------------------------------------------
    def _begin(self, total):
        app = self.app
        if not app.real:
            raise ValueError("Dati di prova: le cartelle vere non si toccano.")
        app._calm()
        if app.grabber.active():
            raise ValueError("Download in corso: attendi la fine o interrompilo.")
        if self.state["running"] or not app.tidy_lock.acquire(timeout=20):
            raise ValueError("Riordino in corso: attendi la fine.")
        self.state = {"running": True, "done": 0, "total": total, "current": ""}

    def _work(self, fn):
        def run():
            try:
                res = fn()
            except Exception as e:
                res = {"moved": self.state.get("done", 0), "problems": [str(e)]}
            self.app.tidy_lock.release()
            self.state = {"running": False, "result": res}
            self.app.scan(None)
        threading.Thread(target=run, daemon=True).start()
        return {}

    def _place(self, tid, path, root, old):
        """Il brano resta lo stesso (voti, griglia, scalette): cambia solo dove sta. Un'altra copia ancora in uso non si tocca."""
        now = self.lib.path_of(tid)
        if now and (same(now, old) or not os.path.isfile(now)):
            self.lib.moved(tid, path, root)
            self.lib.present([tid], True)

    def go(self, body):
        p = self._take(body["key"])
        rows = [r for r in p["rows"] if r["act"] == "move"]
        if not rows:
            raise ValueError("Non c'è niente da spostare.")
        self._begin(len(rows))
        self.ready = None

        def work():
            app, problems, moved = self.app, [], 0
            before = app.settings["new_root"]
            os.makedirs(p["dest"], exist_ok=True)
            if os.path.isfile(self.diary):                   # si annulla solo l'ultimo riordino
                os.replace(self.diary, self.diary + ".old")
            with open(self.diary, "w", encoding="utf-8") as log:
                log.write(json.dumps({"before": before, "after": p["dest"]}) + "\n")
                log.flush()
                if not same(before, p["dest"]):
                    app.set_settings({"new_root": p["dest"]})
                self.lib.toggle("genres_ok", p["made"], True)    # confermati con l'anteprima
                for r in rows:
                    self.state["current"] = os.path.basename(r["from"])
                    try:
                        if os.path.getsize(r["from"]) != r["size"] or fingerprint(r["from"]) != r["id"]:
                            raise ValueError("il file è cambiato dopo l'anteprima")
                        folder, name = os.path.split(r["to"])
                        os.makedirs(folder, exist_ok=True)
                        to = r["to"]
                        if os.path.exists(to) and not same(to, r["from"]):
                            to = discover.free_path(folder, *os.path.splitext(name))
                        was = self.lib.user_data(r["id"]).get("genre")
                        log.write(json.dumps({"id": r["id"], "from": r["from"], "to": to, "root": r["root"], "into": r["into"], "genre": was if r["reset"] else None, "mine": r["mine"]}) + "\n")
                        log.flush()
                        trash._move(r["from"], to)
                        if r["reset"]:
                            self.lib.edit(r["id"], {"genre": None})
                        if r["mine"]:
                            self.lib.shelf.manual(r["id"], r["genre"])      # deciso dall'utente nell'anteprima
                        self._place(r["id"], to, r["into"], r["from"])
                        folders.prune(os.path.dirname(r["from"]), r["root"])
                        moved += 1
                    except (OSError, ValueError) as e:
                        problems.append(f"{os.path.basename(r['from'])}: {getattr(e, 'strerror', None) or e}")
                    self.state["done"] += 1
            return {"moved": moved, "problems": problems}
        return self._work(work)

    def undo(self, _):
        """Rimette ogni file dov'era. Quelli che nel frattempo hai spostato o tolto restano come sono."""
        if not self.can_undo():
            raise ValueError("Non c'è un riordino da annullare.")
        with open(self.diary, encoding="utf-8") as f:
            lines = []
            for x in f:
                try:
                    lines.append(json.loads(x))
                except ValueError:
                    break                                    # l'ultima riga scritta a meta: quello spostamento non era partito
        head, rows = lines[0], lines[1:]
        self._begin(len(rows))

        def work():
            problems, moved = [], 0
            for r in reversed(rows):
                self.state["current"] = os.path.basename(r["to"])
                try:
                    if os.path.isfile(r["to"]) and (not os.path.exists(r["from"]) or same(r["from"], r["to"])):
                        os.makedirs(os.path.dirname(r["from"]), exist_ok=True)
                        trash._move(r["to"], r["from"])
                        if r.get("mine") and self.lib.shelf:
                            self.lib.shelf.manual(r["id"], None)
                        if r["genre"]:
                            self.lib.edit(r["id"], {"genre": r["genre"]})
                        self._place(r["id"], r["from"], r["root"], r["to"])
                        folders.prune(os.path.dirname(r["to"]), r["into"])
                        moved += 1
                    elif not os.path.isfile(r["from"]):
                        problems.append(f"{os.path.basename(r['to'])}: file non trovato")
                except (OSError, ValueError) as e:
                    problems.append(f"{os.path.basename(r['to'])}: {getattr(e, 'strerror', None) or e}")
                self.state["done"] += 1
            if not same(head["before"], self.app.settings["new_root"]) and same(head["after"], self.app.settings["new_root"]):
                self.app.set_settings({"new_root": head["before"]})
            os.replace(self.diary, self.diary + ".old")
            return {"moved": moved, "problems": problems, "undone": True}
        return self._work(work)
