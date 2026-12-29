"""Cestino: le canzoni tolte dalla libreria aspettano qui. Si ripristinano, si eliminano a mano o escono da sole dopo 30 giorni."""
import os
import secrets
import shutil
import threading
import time

import discover
from library import fingerprint, within

DAYS = 30
DAY = 86400


def _move(src, dst):
    """Sposta un file. Tra dischi diversi l'originale sparisce solo dopo una copia identica."""
    for wait in (0.2, 0.4, 0.8, 1.2, 0):                       # il lettore dell'app puo tenerlo aperto ancora un attimo
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if not wait:
                raise ValueError(f"“{os.path.basename(src)}” è aperto in un altro programma: chiudilo e riprova.") from None
            time.sleep(wait)
        except OSError:
            break                                              # dischi diversi
    part = dst + ".parziale"
    try:
        shutil.copy2(src, part)
        if os.path.getsize(part) != os.path.getsize(src) or fingerprint(part) != fingerprint(src):
            raise ValueError("Spostamento non riuscito: il brano è rimasto nella cartella di origine.")
        os.replace(part, dst)
    finally:
        if os.path.exists(part):
            os.remove(part)
    try:
        os.remove(src)
    except OSError:
        os.remove(dst)
        raise ValueError(f"“{os.path.basename(src)}” è aperto in un altro programma: chiudilo e riprova.") from None


class Trash:
    def __init__(self, lib, folder):
        self.lib, self.folder, self.lock = lib, folder, threading.RLock()

    def _file(self, f):
        """Percorso nel cestino: solo il nome salvato, nella cartella che era il cestino quando ci e finito."""
        folder = f.get("in") or self.folder
        path = os.path.join(folder, os.path.basename(f["file"]))
        if not within(path, folder):
            raise ValueError("Percorso non valido.")
        return path

    def folders(self):
        """Il cestino di adesso e quelli di prima che contengono ancora qualcosa."""
        return list({os.path.normcase(p): p for p in (self.folder, *(f.get("in") or self.folder for r in self.lib.get("trash", []) for f in r["files"]))}.values())

    def change(self, folder):
        """Cambia la cartella del cestino: quello che c'e gia dentro resta dov'e e si ripristina da li."""
        with self.lock:
            self.lib.put("trash", [{**r, "files": [{**f, "in": f.get("in") or self.folder} for f in r["files"]]} for r in self.lib.get("trash", [])])
            self.folder = folder

    def path(self, key):
        """Per riascoltare prima di decidere."""
        r = next((r for r in self.lib.get("trash", []) if r["key"] == key), None)
        return self._file(r["files"][0]) if r else None

    def items(self):
        now, out = time.time(), []
        for r in self.lib.get("trash", []):
            left = DAYS - (now - r["ts"]) / DAY
            out.append({**{k: r[k] for k in ("key", "title", "artist", "genre", "ts")}, "size": sum(f["size"] for f in r["files"]),
                        "count": len(r["files"]), "days": max(0, int(left + 0.999)), "where": os.path.dirname(r["files"][0]["from"])})
        return out

    def _copies(self, tid, path, root, roots):
        """Lo stesso identico file puo stare in piu cartelle: senza toglierli tutti la canzone tornerebbe subito in elenco."""
        found, size, seen, mine = [(path, root)], os.path.getsize(path), {os.path.normcase(path)}, self.folders()
        for r in roots:
            for base, dirs, names in os.walk(r):
                dirs[:] = [d for d in dirs if not any(within(os.path.join(base, d), x) for x in mine)]
                for n in names:
                    p = os.path.join(base, n)
                    try:
                        if os.path.normcase(p) not in seen and os.path.getsize(p) == size and fingerprint(p) == tid:
                            seen.add(os.path.normcase(p))
                            found.append((p, r))
                    except OSError:
                        continue
        return found

    def put(self, track, roots):
        """Mette nel cestino la canzone (con la versione vecchia, se ne aveva una sostituita)."""
        before, ids = {r["new"]: old for old, r in self.lib.get("better", {}).items()}, [track["id"]]
        while before.get(ids[-1]) and before[ids[-1]] not in ids:      # migliorata piu volte: tutte le versioni vecchie
            ids.append(before[ids[-1]])
        with self.lock:
            os.makedirs(self.folder, exist_ok=True)
            wanted = []
            for tid in ids:
                with self.lib.lock:
                    row = self.lib.db.execute("SELECT path,root FROM tracks WHERE id=?", (tid,)).fetchone()
                if row and os.path.isfile(row[0]):
                    wanted += [(tid, p, r) for p, r in self._copies(tid, row[0], row[1], roots)]
            if not wanted:
                raise ValueError("File non trovato: aggiorna la libreria.")
            done = []
            try:
                for tid, path, root in wanted:
                    base, ext = os.path.splitext(os.path.basename(path))
                    dst = discover.free_path(self.folder, discover.safe_name(base), ext)
                    size = os.path.getsize(path)
                    _move(path, dst)
                    done.append({"id": tid, "file": os.path.basename(dst), "in": self.folder, "from": path, "root": root, "size": size})
            except (OSError, ValueError):
                for f in reversed(done):                       # o tutti o nessuno
                    _move(self._file(f), f["from"])
                raise
            entry = {"key": secrets.token_urlsafe(9), "ts": time.time(), "title": track["title"], "artist": track["artist"],
                     "genre": track["genre"], "files": done}
            self.lib.put("trash", [entry, *self.lib.get("trash", [])])
            self.lib.present(ids, False)
        return entry

    def _take(self, key):
        rows = self.lib.get("trash", [])
        hit = next((r for r in rows if r["key"] == key), None)
        if not hit:
            raise ValueError("Il brano non è più nel cestino.")
        return hit, [r for r in rows if r["key"] != key]

    def restore(self, key, roots, new_root):
        """Rimette i file dov'erano; se la cartella di allora non c'e piu, nella stessa sottocartella della libreria di adesso."""
        with self.lock:
            r, left = self._take(key)
            back = []
            for f in r["files"]:
                src = self._file(f)
                if not os.path.isfile(src):
                    continue
                root = next(x for x in [f["root"], *roots, new_root] if x == new_root or os.path.isdir(x))
                target = os.path.join(root, os.path.relpath(f["from"], f["root"]))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.exists(target):
                    base, ext = os.path.splitext(target)
                    target = discover.free_path(os.path.dirname(target), os.path.basename(base), ext)
                _move(src, target)
                back.append((f["id"], target, root))
            if not back:
                self.lib.put("trash", left)
                raise ValueError("File non trovato nella cartella del cestino.")
            self.lib.put("trash", left)
            for tid, path, root in reversed(back):             # delle copie identiche resta segnata la prima
                self.lib.place(tid, path, root)
        return r

    def erase(self, key):
        """Eliminazione definitiva."""
        with self.lock:
            r, left = self._take(key)
            for f in r["files"]:
                path = self._file(f)
                if os.path.isfile(path):
                    os.remove(path)
            self.lib.put("trash", left)
        return r

    def expire(self):
        """Toglie per sempre quello che e nel cestino da piu di 30 giorni."""
        now, gone = time.time(), []
        with self.lock:
            rows = self.lib.get("trash", [])
            for r in rows:
                if r["ts"] <= 1_700_000_000 < now:             # messo con l'orologio del PC sbagliato: si riparte da oggi, non si elimina
                    r["ts"] = now
                    self.lib.put("trash", rows)
            for r in rows:
                if now - r["ts"] >= DAYS * DAY:
                    try:
                        self.erase(r["key"])
                        gone.append(r["title"])
                    except OSError:
                        continue                               # file occupato: ci riprova la prossima volta
        return gone
