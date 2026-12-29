"""Scoperta: brani per genere, artisti simili (dati aperti) e musica con licenza libera scaricabile."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

import folders
import lang
from genres import GENRES
from library import EXTS, TRACK_NO, fingerprint, plain, read_meta, song_key, split_artists

AGENT = "SetBuilderPersonal/1.0"     # generico: non contiene dati personali
SIMILAR = "session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30"
SHOPS = {
    "bandcamp": "https://bandcamp.com/search?item_type=t&q=",
    "beatport": "https://www.beatport.com/search?q=",
    "traxsource": "https://www.traxsource.com/search?term=",
    "qobuz": "https://www.qobuz.com/it-it/search/tracks/",
    "apple": "https://music.apple.com/it/search?term=",
    "booth": "https://booth.pm/en/search/",
}
IA_ID = re.compile(r"[A-Za-z0-9._-]{1,120}")
_mb_lock, _mb_last, _lb_lock, _lb_last = threading.Lock(), [0.0], threading.Lock(), [0.0]
_releases = {"ts": 0, "rows": []}


def fetch(url, timeout=20, body=None):
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                 {"User-Agent": AGENT, "Accept": "application/json", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(60_000_000).decode("utf-8", "replace"))


def listenbrainz(path, timeout=20, **params):
    """ListenBrainz chiede al massimo una richiesta al secondo, e dice da solo quanto aspettare quando sono troppe."""
    for attempt in range(4):
        with _lb_lock:
            time.sleep(max(0, 1 - (time.time() - _lb_last[0])))
            _lb_last[0] = time.time()
            try:
                return fetch(f"https://api.listenbrainz.org/1/{path}?" + urllib.parse.urlencode(params), timeout)
            except urllib.error.HTTPError as e:
                if e.code != 429:
                    raise
                if attempt == 3:
                    raise ValueError("ListenBrainz non è al momento disponibile: riprova tra un minuto.") from None
                try:
                    pause = float(e.headers.get("X-RateLimit-Reset-In") or 5)
                except ValueError:
                    pause = 5
                time.sleep(min(12, pause + 0.3))


def musicbrainz(path, **params):
    """MusicBrainz chiede al massimo una richiesta al secondo."""
    url = f"https://musicbrainz.org/ws/2/{path}?" + urllib.parse.urlencode({**params, "fmt": "json"})
    for attempt in range(5):
        with _mb_lock:
            time.sleep(max(0, 1.2 - (time.time() - _mb_last[0])))
            try:
                return fetch(url)
            except urllib.error.HTTPError as e:
                if e.code not in (429, 503):
                    raise
                if attempt == 4:
                    raise ValueError("MusicBrainz non è al momento disponibile: riprova tra un minuto.") from None
                time.sleep(1 + attempt)          # chi insiste subito viene respinto ancora
            finally:
                _mb_last[0] = time.time()


def artist_tags(songs):
    """Etichette degli artisti di molti brani in due richieste: ListenBrainz riconosce i brani, poi dice chi li fa e che genere e.

    `songs`: [(artista, titolo)], al massimo una cinquantina. Torna {artista: [etichette]}, solo per chi ha riconosciuto.
    """
    rows = fetch("https://labs.api.listenbrainz.org/acr-lookup/json", 30, [{"artist_credit_name": a, "recording_name": t} for a, t in songs])
    ids, tags, out = list(dict.fromkeys(i for r in rows for i in r.get("artist_mbids") or [])), {}, {}
    for s in range(0, len(ids), 40):
        for a in listenbrainz("metadata/artist/", 40, artist_mbids=",".join(ids[s:s + 40]), inc="tag"):
            found = sorted((a.get("tag") or {}).get("artist") or [], key=lambda x: -x.get("count", 0))
            tags[a["artist_mbid"]] = [x["tag"] for x in found if x.get("count", 0) > 0][:8]
            out[plain(a["name"])] = tags[a["artist_mbid"]]
    for r in rows:                                        # la firma intera: "Uno & Due" non e "Uno" piu un altro
        out.setdefault(plain(r["artist_credit_arg"]), next((tags[i] for i in r.get("artist_mbids") or [] if tags.get(i)), []))
    return out


def artist_tags_by_name(names):
    """Come `artist_tags`, ma dal solo nome e da MusicBrainz: dieci artisti per richiesta. Chi non esiste torna senza etichette."""
    clean = {n: re.sub(r'["\\]', " ", n).strip() for n in names}
    rows = musicbrainz("artist", query=" OR ".join(f'artist:"{c}"' for c in clean.values()), limit=100).get("artists", [])
    out = {} if len(rows) == 100 and len(names) > 1 else {plain(n): [] for n in names}
    for a in reversed(rows):                              # a pari nome vince il primo, quello che somiglia di piu
        if plain(a.get("name")) in {plain(n) for n in names}:
            tags = sorted(a.get("tags", []), key=lambda t: -t.get("count", 0))
            out[plain(a["name"])] = [t["name"] for t in tags if t.get("count", 0) > 0][:8]
    return out


_deezer_lock, _deezer_times = threading.Lock(), []


def deezer(path, **q):
    """Catalogo pubblico di Deezer, senza chiave: copertine e mezzo minuto dei brani. Accetta 50 richieste ogni 5 secondi."""
    for _ in range(3):
        with _deezer_lock:
            _deezer_times[:] = [t for t in _deezer_times if t > time.time() - 5]
            if len(_deezer_times) >= 40:
                time.sleep(max(0, _deezer_times[0] + 5 - time.time()))
            _deezer_times.append(time.time())
        r = fetch(f"https://api.deezer.com/{path}?" + urllib.parse.urlencode(q), 10)
        if (r.get("error") or {}).get("code") != 4:
            return r
        time.sleep(1.5)
    raise OSError("Deezer è occupato")                       # non vuol dire che il brano non c'e


def _cover_art(release, image):
    """Copertina dal Cover Art Archive (dati aperti)."""
    return f"https://coverartarchive.org/release/{release}/{image}-250.jpg" if release and image else ""


def shop_url(shop, query):
    return SHOPS[shop] + urllib.parse.quote(query.strip()[:200])


def artist_id(lib, name):
    cache = lib.get("mbid", {})
    k = plain(name)
    if k not in cache:
        clean = re.sub(r'["\\]', " ", name)
        found = musicbrainz("artist", query=f'artist:"{clean}"', limit=3).get("artists", [])
        cache = lib.get("mbid", {})
        cache[k] = next((a["id"] for a in found if plain(a["name"]) == k), None)
        lib.put("mbid", cache)
    return cache[k]


def similar_artists(lib, taste, tracks, limit=24):
    """Artisti simili a quelli che ami e che non hai ancora in libreria."""
    have = {plain(a) for t in tracks for a in t["artists"]}
    votes, missing = {}, []
    for name, weight in taste.top_artists(8):
        mbid = artist_id(lib, name)
        if not mbid:
            missing.append(name)
            continue
        cache = lib.get("similar", {})
        hit = cache.get(mbid)
        if not hit or time.time() - hit["ts"] > 30 * 86400:
            q = urllib.parse.urlencode({"artist_mbids": mbid, "algorithm": SIMILAR})
            rows = fetch("https://labs.api.listenbrainz.org/similar-artists/json?" + q)
            hit = {"ts": time.time(), "rows": [[r["name"], r["artist_mbid"], r["score"], r.get("comment", "")]
                                               for r in rows[:40]]}
            cache = lib.get("similar", {})
            cache[mbid] = hit
            lib.put("similar", cache)
        top = max((r[2] for r in hit["rows"]), default=1)
        for other, oid, score, comment in hit["rows"]:
            v = votes.setdefault(plain(other), {"name": other, "mbid": oid, "comment": comment, "score": 0, "like": []})
            v["score"] += weight * score / top
            v["like"].append(name)
    hidden = set(lib.get("hidden_artists", []))
    out = [v for k, v in votes.items() if k and k not in have and k not in hidden]
    out.sort(key=lambda v: -v["score"])
    # In cima i preferiti dichiarati di cui non c'e ancora nessun brano.
    for name in reversed((lib.get("settings", {}) or {}).get("seeds", [])):
        if plain(name) not in have and plain(name) not in hidden:
            out = [v for v in out if plain(v["name"]) != plain(name)]
            out.insert(0, {"name": name, "mbid": artist_id(lib, name), "comment": "", "score": 99, "like": []})
    return {"artists": out[:limit], "missing": missing}


def artist_tracks(mbid, limit=12):
    if not re.fullmatch(r"[0-9a-f-]{36}", mbid or ""):
        raise ValueError("artista non valido")
    data = musicbrainz("recording", query=f"arid:{mbid} AND status:official", limit=60)
    seen, out = set(), []
    rows = sorted(data.get("recordings", []), key=lambda r: r.get("first-release-date") or "", reverse=True)
    for r in rows:
        k = plain(re.sub(r"[(\[].*", "", r["title"]))
        if k in seen:
            continue
        seen.add(k)
        out.append({"title": r["title"], "date": r.get("first-release-date", ""),
                    "artist": " & ".join(c["name"] for c in r.get("artist-credit", []) if isinstance(c, dict))})
    return out[:limit]


def same_person(lib, name, mbid, tracks):
    """Esistono omonimi: vale solo chi ha pubblicato almeno un brano che hai gia in libreria."""
    known = lib.get("mbid_ok", {})
    if mbid not in known:
        titles = [re.sub(r'["\\]', " ", re.sub(r"[(\[].*", "", t["title"])).strip() for t in tracks
                  if plain(name) in [plain(a) for a in split_artists(t["artist"])]]
        titles = [t for t in dict.fromkeys(titles) if plain(t)][:8]
        ok = True
        if titles:
            words = " OR ".join(f'recording:"{t}"' for t in titles)
            ok = musicbrainz("recording", query=f"arid:{mbid} AND ({words})", limit=1).get("count", 0) > 0
        known = lib.get("mbid_ok", {})
        known[mbid] = ok
        lib.put("mbid_ok", known)
    return known[mbid]


def news(lib, taste, tracks, months=18, artists=16, budget=3.0):
    """Uscite recenti degli artisti che ami e che non hai ancora in libreria.

    Risponde entro pochi secondi con quello che ha: l'interfaccia richiama finche `left` e zero.
    """
    stop, left = time.time() + budget, 0
    have = {t["same_as"] for t in tracks}
    owned = {(plain(a), song_title(t["title"])) for t in tracks for a in t["artists"]}
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - months * 30.4 * 86400))
    hidden, out, seen = set(lib.get("hidden_artists", [])), [], set()
    seeds = (lib.get("settings", {}) or {}).get("seeds", [])
    names = list(dict.fromkeys(seeds + [n for n, _ in taste.top_artists(artists * 2)]))
    done = 0
    ids = lib.get("mbid", {})

    def finish(left, busy=False):
        out.sort(key=lambda r: r["date"], reverse=True)
        # Un artista che pubblica tantissimo non deve coprire tutti gli altri.
        count, rows = {}, []
        for r in out:
            count[r["because"]] = count.get(r["because"], 0) + 1
            if count[r["because"]] <= 12:
                rows.append(r)
        return {"rows": rows[:120], "left": left, "total": max(done, artists if busy else done), "busy": busy}
    for name in names:
        if done >= artists:
            break
        if plain(name) in hidden:
            continue
        mine = ids.get(plain(name), "")
        ready = mine is None or mine in lib.get("news", {}) or lib.get("mbid_ok", {}).get(mine) is False
        if time.time() > stop and not ready:
            left, done = left + 1, done + 1
            continue
        try:
            mbid = artist_id(lib, name)
            if not mbid or not (name in seeds or same_person(lib, name, mbid, tracks)):
                continue
        except (OSError, ValueError):
            return finish(left + artists - done, True)
        done += 1
        cache = lib.get("news", {})
        hit = cache.get(mbid)
        if not hit or time.time() - hit["ts"] > 3 * 86400:
            try:
                data = musicbrainz("recording", query=f"arid:{mbid} AND firstreleasedate:[{since} TO 2100]", limit=60)
            except (OSError, ValueError):
                return finish(left + 1 + artists - done, True)
            hit = {"ts": time.time(), "rows": [
                [r["title"], r.get("first-release-date", ""),
                 " & ".join(c["name"] for c in r.get("artist-credit", []) if isinstance(c, dict))]
                for r in data.get("recordings", [])]}
            cache = lib.get("news", {})
            cache[mbid] = hit
            lib.put("news", cache)
        for title, date, credit in hit["rows"]:
            k = (plain(name), song_title(title))
            key = song_key(credit, title)
            if date < since or key in have or key in seen or k in owned or k in seen or not k[1]:
                continue
            seen.update((key, k))
            out.append({"title": title, "artist": credit or name, "date": date, "because": name})
    return finish(left)


# -- brani per genere -------------------------------------------------------
def cached(lib, key, hours, make):
    """Risposte dei servizi tenute sul disco, poche e a scadenza."""
    box = lib.get("explore", {})
    hit = box.get(key)
    if hit and time.time() - hit["ts"] < hours * 3600:
        return hit["rows"]
    rows = make()
    box = {k: v for k, v in lib.get("explore", {}).items() if time.time() - v["ts"] < 7 * 86400}
    box[key] = {"ts": time.time(), "rows": rows}
    lib.put("explore", box)
    return rows


def chart(genre):
    """I piu venduti su Apple in quel genere, con anteprima e prezzo."""
    gid, country = GENRES[genre]["apple"]
    feed = fetch(f"https://itunes.apple.com/{country}/rss/topsongs/limit=100/genre={gid}/json")["feed"].get("entry") or []
    out = []
    for e in feed if isinstance(feed, list) else [feed]:
        links = e.get("link") or []
        links = [x["attributes"] for x in (links if isinstance(links, list) else [links])]
        out.append({"title": e["im:name"]["label"], "artist": e["im:artist"]["label"],
                    "date": e.get("im:releaseDate", {}).get("label", "")[:10],
                    "price": e.get("im:price", {}).get("label", ""),
                    "cover": (e.get("im:image") or [{}])[-1].get("label", ""),
                    "preview": next((x["href"] for x in links if x.get("rel") == "enclosure"), ""),
                    "url": next((x["href"] for x in links if x.get("rel") == "alternate"), "").replace(
                        f"apple.com/{country}/", "apple.com/it/")})
    return out


def fresh(genre):
    """Uscite degli ultimi 90 giorni con quell'etichetta su ListenBrainz (dati aperti)."""
    if time.time() - _releases["ts"] > 12 * 3600:
        rows = listenbrainz("explore/fresh-releases/", 60, days=90, past="true", future="false", sort="release_date")
        _releases.update(ts=time.time(), rows=[r for r in rows["payload"]["releases"] if r.get("release_tags")])
    rows = _releases["rows"]
    tags, out, seen = {plain(t) for t in GENRES[genre]["tags"]}, [], set()
    for r in rows:
        mine = [plain(t) for t in r.get("release_tags") or []]
        kind = r.get("release_group_primary_type") or ""
        hits = len(tags & set(mine))
        key = song_key(r["artist_credit_name"], r["release_name"])
        if not hits or kind not in ("Single", "EP", "Album") or key in seen or plain(r["artist_credit_name"]) == "various artists":
            continue
        seen.add(key)
        out.append({"title": r["release_name"], "artist": r["artist_credit_name"], "date": r.get("release_date") or "",
                    "kind": {"Single": "singolo", "EP": "EP", "Album": "album"}[kind], "cover": _cover_art(r.get("caa_release_mbid"), r.get("caa_id")),
                    "plays": r.get("listen_count") or 0, "focus": hits / len(mine)})
    # Prima i dischi proprio di quel genere, poi i piu ascoltati e i piu recenti; i singoli prima degli album.
    out.sort(key=lambda r: (r["kind"] == "album", -round(r["focus"] * 2), -min(r["plays"], 50), r["date"]))
    return out[:150]


def tagged(genre, known=True):
    """Brani con quell'etichetta: i piu ascoltati, oppure quelli meno noti."""
    lo, hi = (75, 100) if known else (25, 75)
    ids = {}
    for tag in GENRES[genre]["tags"][:3]:
        for r in listenbrainz("lb-radio/tags", tag=tag, pop_begin=lo, pop_end=hi, count=60):
            ids[r["recording_mbid"]] = max(ids.get(r["recording_mbid"], 0), r.get("tag_count") or 0)
    best = sorted(ids, key=lambda i: -ids[i])[:100]
    out = []
    for s in range(0, len(best), 50):
        found = listenbrainz("metadata/recording/", recording_mbids=",".join(best[s:s + 50]), inc="artist release")
        for d in found.values():
            disc = d.get("release") or {}
            out.append({"title": d["recording"]["name"], "artist": d["artist"]["name"], "cover": _cover_art(disc.get("caa_release_mbid"), disc.get("caa_id")),
                        "date": str((d.get("release") or {}).get("year") or ""),
                        "seconds": round((d["recording"].get("length") or 0) / 1000)})
    return out


def explore(lib, taste, tracks, genre, kind):
    """Brani da scoprire in un genere, senza quelli che hai gia; davanti gli artisti che ami."""
    if genre not in GENRES:
        raise ValueError("Genere non riconosciuto.")
    if kind == "chart" and not GENRES[genre]["apple"]:
        kind = "known"
    make = {"chart": lambda: chart(genre), "fresh": lambda: fresh(genre), "known": lambda: tagged(genre),
            "hidden": lambda: tagged(genre, False)}
    if kind not in make:
        raise ValueError("Elenco non riconosciuto.")
    rows = cached(lib, f"{genre}|{kind}|copertine", 24, make[kind])
    have, nope = {t["same_as"] for t in tracks}, set(lib.get("hidden_artists", []))
    owned = {(plain(a), song_title(t["title"])) for t in tracks for a in t["artists"]}
    love = {plain(n): w for n, w in taste.top_artists(60)}
    out, seen, per = [], set(), {}
    for r in rows:
        who = [plain(a) for a in split_artists(r["artist"])]
        key = song_key(r["artist"], r["title"])
        if key in have or key in seen or any((a, song_title(r["title"])) in owned for a in who) or nope & set(who):
            continue
        lead = who[0] if who else ""
        per[lead] = per.get(lead, 0) + 1
        if per[lead] > 4:
            continue
        seen.add(key)
        fan = max((love.get(a, 0) for a in who), default=0)
        out.append({**r, **({"kind": lang.say(r["kind"])} if r.get("kind") else {}), "loved": fan > 0, "_": -fan})
    out.sort(key=lambda r: r.pop("_"))
    return {"rows": out[:80], "kind": kind, "bpm": GENRES[genre]["bpm"]}


def song_title(title):
    return plain(re.sub(r"[(\[].*", "", title or ""))


def listens(user):
    """Quanti ascolti ha l'utente su ListenBrainz e i suoi artisti: basta il nome, senza password."""
    if not re.fullmatch(r"[\w .-]{1,64}", user or ""):
        raise ValueError("Inserisci il nome utente di ListenBrainz.")
    who = urllib.parse.quote(user)
    try:
        count = listenbrainz(f"user/{who}/listen-count")["payload"]["count"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        raise ValueError(f"Utente “{user}” non trovato su ListenBrainz: verifica il nome.") from None
    out = {}
    for rng, weight in (("all_time", 1.0), ("month", 1.4)) if count else ():
        try:
            rows = listenbrainz(f"stats/user/{who}/artists", count=60, range=rng)["payload"]["artists"]
        except (urllib.error.HTTPError, json.JSONDecodeError, KeyError):
            continue                         # 204 senza testo: classifica non ancora calcolata
        top = max((r["listen_count"] for r in rows), default=1)
        for r in rows:
            out[r["artist_name"]] = round(out.get(r["artist_name"], 0) + weight * (r["listen_count"] / top) ** 0.5, 3)
    return count, out


# -- Internet Archive: etichette con licenza Creative Commons ---------------
# "hardcore" da solo porta quasi tutto punk: per ogni genere il catalogo dice le parole giuste.
NOT_CLUB = "punk OR metal OR grindcore OR deathcore OR metalcore OR screamo OR crust OR rock"


def free_terms(genre):
    """'Techno' -> le sue parole; una cartella come 'House & Disco' mette insieme i generi che nomina."""
    g = plain(genre)
    exact = next((v["free"] for k, v in GENRES.items() if plain(k) == g), None)
    if exact:
        return list(exact)
    words = g.split()
    found = [w for k, v in GENRES.items() if plain(k) and set(plain(k).split()) <= set(words) for w in v["free"]]
    found += [w for v in GENRES.values() for w in v["free"] if w in words]
    return list(dict.fromkeys(found))[:6] or [w.strip() for w in re.findall(r"[\w -]{2,30}", genre)[:6] if w.strip()]


def free_music(genre, page=1):
    terms = free_terms(genre)
    words = " OR ".join(f'"{w}"' for w in dict.fromkeys(terms))
    if not words:
        raise ValueError("Inserisci un genere.")
    q = (f"mediatype:audio AND licenseurl:*creativecommons* AND collection:netlabels AND "
         f"format:(\"VBR MP3\" OR \"320Kbps MP3\" OR \"256Kbps MP3\" OR \"192Kbps MP3\" OR \"128Kbps MP3\") AND "
         f"(subject:({words}) OR title:({words})) AND NOT subject:({NOT_CLUB})")
    params = [("q", q), ("rows", 24), ("page", max(1, int(page))), ("output", "json"), ("sort[]", "downloads desc")]
    params += [("fl[]", f) for f in ("identifier", "title", "creator", "licenseurl", "date", "downloads")]
    data = fetch("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(params))["response"]

    def text(v):
        return ", ".join(v) if isinstance(v, list) else (v or "")
    return {"total": data["numFound"], "items": [
        {"id": d["identifier"], "title": text(d.get("title")), "artist": text(d.get("creator")),
         "license": license_name(text(d.get("licenseurl"))), "year": text(d.get("date"))[:4]} for d in data["docs"]]}


def license_name(url):
    m = re.search(r"licenses/([a-z-]+)", url or "")
    return "CC " + m[1].upper() if m else ("Pubblico dominio" if "publicdomain" in (url or "") else "CC")


def free_tracks(item):
    if not IA_ID.fullmatch(item or ""):
        raise ValueError("album non valido")
    data = fetch("https://archive.org/metadata/" + item)
    files = data.get("files", [])
    best = {}
    for f in files:
        name = f.get("name", "")
        if not name.lower().endswith(".mp3"):
            continue
        # Dell'MP3 originale e delle copie ridotte si tiene il piu grande.
        base = re.sub(r"(_64kb|_vbr|_128kb)?\.mp3$", "", name, flags=re.I)
        if base not in best or int(f.get("size", 0) or 0) > int(best[base].get("size", 0) or 0):
            best[base] = f
    creator = data.get("metadata", {}).get("creator", "")
    creator = ", ".join(creator) if isinstance(creator, list) else creator
    out = []
    for f in best.values():
        try:
            seconds = sum(float(x) * 60 ** n for n, x in enumerate(reversed(str(f.get("length", "0")).split(":"))))
        except ValueError:
            seconds = 0
        title = TRACK_NO.sub("", f.get("title") or os.path.splitext(os.path.basename(f["name"]))[0])
        out.append({"file": f["name"], "title": title or f["name"],
                    "artist": f.get("artist") or f.get("creator") or creator, "size": int(f.get("size", 0) or 0),
                    "seconds": round(seconds),
                    "url": f"https://archive.org/download/{item}/{urllib.parse.quote(f['name'])}"})
    return out


def safe_name(text, limit=110):
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text or "").strip(" .")
    if text.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL", *(p + str(n) for p in ("COM", "LPT") for n in range(1, 10))}:
        text = "_" + text
    return text[:limit].rstrip(" .") or lang.say("senza nome")


def free_path(folder, name, ext):
    path, n = os.path.join(folder, name + ext), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{name} ({n}){ext}"), n + 1
    return path


def download_free(lib, item, file, artist, title, root, genre):
    match = next((t for t in free_tracks(item) if t["file"] == file), None)
    if not match:
        raise ValueError("brano non trovato nell'archivio")
    target, name = folders.spot(lib, root, genre, artist or match["artist"], title or match["title"])
    os.makedirs(target, exist_ok=True)
    path = free_path(target, name, ".mp3")
    req = urllib.request.Request(match["url"], headers={"User-Agent": AGENT})
    part = path + ".parziale"
    try:
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f, 262144)
        if match["size"] and os.path.getsize(part) != match["size"]:
            raise OSError("download incompleto, riprova")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return path


# -- file scaricati a mano --------------------------------------------------
def downloads_folder():
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return os.path.expandvars(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
        except OSError:
            pass
    return os.path.join(os.path.expanduser("~"), "Downloads")


def fits(want, name):
    """Il file scaricato e proprio il brano che cercavi? Contano le parole del titolo e un artista."""
    words = set(plain(name).split())
    title = song_title(want["title"]).split() or plain(want["title"]).split()
    who = [plain(a).split() for a in split_artists(want["artist"])]
    return bool(title) and all(w in words for w in title) and (
        not who or any(w and all(x in words for x in w) for w in who) or len(title) >= 3)


def guess_genre(name, tracks):
    """Se hai gia brani dello stesso artista, il genere e quasi sempre quello."""
    text, votes = f" {plain(os.path.splitext(name)[0])} ", {}
    for t in tracks:
        if t["is_fx"]:
            continue
        for a in t["artists"]:
            if len(plain(a)) > 2 and f" {plain(a)} " in text:
                votes[t["genre"]] = votes.get(t["genre"], 0) + 1
    return max(votes, key=votes.get) if votes else ""


_names = {}


def file_names(path, st):
    """Nome del file e tag, letti una volta sola."""
    key = (path, st.st_mtime, st.st_size)
    if key not in _names:
        if len(_names) > 5000:
            _names.clear()
        meta = read_meta(path, os.path.dirname(path))
        base = os.path.splitext(os.path.basename(path))[0].replace("_", " ")
        _names[key] = [base, f"{meta['artist']} {meta['title']}".strip()]
    return _names[key]


# SoulseekQt tiene i file a meta in "downloading" e li sposta in "complete" quando sono finiti.
UNFINISHED = {"downloading", "incomplete"}


def audio_files(folders, deep=()):
    """File audio gia completi. In `folders` si guarda solo il primo livello, in `deep` anche dentro."""
    out, seen = [], set()
    for folder in (*folders, *deep):
        if not os.path.isdir(folder):
            continue
        for base, dirs, names in os.walk(folder):
            dirs[:] = [d for d in dirs if folder in deep and d.lower() not in UNFINISHED]
            for name in names:
                path = os.path.join(base, name)
                if os.path.splitext(name)[1].lower() not in EXTS or os.path.normcase(path) in seen:
                    continue
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                if st.st_size < 50_000 or time.time() - st.st_mtime < 2:
                    continue                         # vuoto o ancora in arrivo
                seen.add(os.path.normcase(path))
                out.append((path, st))
                if len(out) >= 4000:
                    return out
    return out


def _same_file(path, ids):
    """Stesso peso non basta: due brani lunghi uguali pesano uguale."""
    try:
        return fingerprint(path) in ids
    except OSError:
        return False


def list_downloads(files, tracks, wanted=()):
    sizes, ids = {t["size"] for t in tracks}, {t["id"] for t in tracks}
    out = []
    for path, st in files:
        texts = file_names(path, st)
        hit = next((w for w in wanted if any(fits(w, x) for x in texts)), None)
        out.append({"path": path, "name": os.path.basename(path), "size": st.st_size, "ts": st.st_mtime,
                    "have": st.st_size in sizes and _same_file(path, ids), "names": texts, "wanted": hit["title"] if hit else "",
                    "genre": guess_genre(texts[0], tracks) or guess_genre(texts[1], tracks)})
    out.sort(key=lambda f: (f["have"], not f["wanted"], -f["ts"]))
    return out


def import_files(lib, items, root):
    """Copia: gli originali restano dove sono. `items`: [{path, genre, artist, title}]; torna [{path, to}]."""
    done = []
    for item in items:
        src = item["path"]
        base, ext = os.path.splitext(os.path.basename(src))
        if ext.lower() not in EXTS or not os.path.isfile(src):
            continue
        artist, title = item.get("artist"), item.get("title")
        if not title:
            meta = read_meta(src, os.path.dirname(src))
            artist, title = meta["artist"], meta["title"]
        dest, name = folders.spot(lib, root, item.get("genre"), artist, title)
        os.makedirs(dest, exist_ok=True)
        path = free_path(dest, name, ext.lower())
        part = path + ".parziale"
        try:
            shutil.copy2(src, part)
            os.replace(part, path)
        finally:
            if os.path.exists(part):
                os.remove(part)
        done.append({"path": src, "to": path})
    return done


_broken = set()                          # ZIP che non si aprono


def unpack(folder):
    """I negozi consegnano spesso uno ZIP: nella cartella dell'app si estraggono solo i file audio."""
    if not os.path.isdir(folder):
        return 0
    count = 0
    for e in list(os.scandir(folder)):
        if not e.is_file() or not e.name.lower().endswith(".zip") or time.time() - e.stat().st_mtime < 2:
            continue
        final, mark, made = os.path.join(folder, safe_name(os.path.splitext(e.name)[0])), (e.path, e.stat().st_mtime, e.stat().st_size), []
        if os.path.isdir(final) or mark in _broken:
            continue
        dest = final + ".parziale"                           # prende il nome vero solo alla fine: se l'app si chiude prima, si rifa
        try:
            with zipfile.ZipFile(e.path) as z:
                parts = [i for i in z.infolist() if not i.is_dir() and i.file_size < 2_000_000_000
                         and os.path.splitext(i.filename)[1].lower() in EXTS][:300]
                if not parts or sum(i.file_size for i in parts) > shutil.disk_usage(folder).free - 1_000_000_000:
                    continue
                shutil.rmtree(dest, ignore_errors=True)
                os.makedirs(dest)
                for i in parts:
                    # Del percorso scritto nello ZIP si usa solo il nome del file.
                    base, ext = os.path.splitext(os.path.basename(i.filename.replace("\\", "/")))
                    path = free_path(dest, safe_name(base), ext.lower())
                    made += [path + ".parziale", path]
                    with z.open(i) as src, open(path + ".parziale", "wb") as out:
                        shutil.copyfileobj(src, out, 262144)
                    os.replace(path + ".parziale", path)
                    count += 1
            os.rename(dest, final)
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError, NotImplementedError):
            # Rovinato o arrivato a meta: via i pezzi estratti, e ci si riprova solo se il file cambia.
            _broken.add(mark)
            count -= sum(os.path.isfile(p) for p in made[1::2])
            for p in made:
                if os.path.isfile(p):
                    os.remove(p)
            if os.path.isdir(dest) and not os.listdir(dest):
                os.rmdir(dest)
    return count


# -- Soulseek: si apre il programma e si guardano i file finiti, nient'altro -----
def soulseek_exe(home, chosen=""):
    """Il percorso scelto a mano, poi accanto all'app, poi nei programmi installati."""
    places, up = [chosen] if chosen else [], home
    for _ in range(3):
        places.append(os.path.join(up, "SoulseekQt", "SoulseekQt.exe"))
        up = os.path.dirname(up)
    places += [os.path.join(os.environ.get(k, ""), "SoulseekQt", "SoulseekQt.exe") for k in ("ProgramFiles", "ProgramFiles(x86)")]
    return next((p for p in places if os.path.isabs(p) and os.path.isfile(p)), None)


def bring_front(exe_name):
    """Porta davanti il programma se e gia aperto: 'davanti', 'nascosto' (accanto all'orologio) oppure None."""
    import ctypes
    from ctypes import wintypes
    user, kernel, state = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), {"seen": None}
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    for f in (user.IsWindowVisible, user.GetWindowTextLengthW, user.IsIconic, user.SetForegroundWindow):
        f.argtypes = [wintypes.HWND]
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = kernel.OpenProcess(0x1000, False, pid.value)      # solo il nome del programma
        if not handle:
            return True
        name, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))
        kernel.CloseHandle(handle)
        if ok and os.path.basename(name.value).lower() == exe_name.lower():
            state["seen"] = "nascosto"
            if user.IsWindowVisible(hwnd) and user.GetWindowTextLengthW(hwnd):
                if user.IsIconic(hwnd):
                    user.ShowWindow(hwnd, 9)
                user.SetForegroundWindow(hwnd)
                state["seen"] = "davanti"
                return False
        return True
    user.EnumWindows(each, 0)
    return state["seen"]


def open_soulseek(exe):
    """Avvia il programma cosi com'e: nessuna ricerca, nessun titolo e nessun dato passati."""
    seen = bring_front(os.path.basename(exe))
    if not seen:
        temp = os.path.expandvars(r"%LOCALAPPDATA%\Temp")
        subprocess.Popen([exe], cwd=os.path.dirname(exe), env={**os.environ, "TMP": temp, "TEMP": temp}, close_fds=True)
    return seen or "avviato"


# -- qBittorrent: solo album con licenza libera dell'Internet Archive ---------
def qbittorrent_exe():
    places = [r"C:\Program Files\qBittorrent", r"C:\Program Files (x86)\qBittorrent"]
    if os.name == "nt":
        import winreg
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\qBittorrent", 0, winreg.KEY_READ | view) as k:
                    places.insert(0, winreg.QueryValueEx(k, "InstallLocation")[0])
            except OSError:
                pass
    return next((p for p in (os.path.join(d, "qbittorrent.exe") for d in places) if os.path.isfile(p)), None)


def free_item(item):
    """Dati dell'album, solo se la licenza permette davvero di scaricarlo."""
    if not IA_ID.fullmatch(item or ""):
        raise ValueError("album non valido")
    data = fetch("https://archive.org/metadata/" + item)
    url = data.get("metadata", {}).get("licenseurl") or ""
    if "creativecommons.org" not in (url if isinstance(url, str) else " ".join(url)):
        raise ValueError("Questo album non ha una licenza libera.")
    return data


def send_torrent(item, folder, exe=None, extra=()):
    """Passa a qBittorrent il torrent ufficiale dell'album; torna i file attesi, per capire quando sono completi."""
    exe = exe or qbittorrent_exe()
    if not exe:
        raise ValueError("qBittorrent non è installato su questo PC.")
    data = free_item(item)
    name = item + "_archive.torrent"
    if not any(f.get("name") == name for f in data.get("files", [])):
        raise ValueError("Nessun torrent per questo album: usa il download diretto.")
    os.makedirs(folder, exist_ok=True)
    req = urllib.request.Request(f"https://archive.org/download/{item}/{name}", headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        blob = r.read(20_000_000)
    if not blob.startswith(b"d"):
        raise ValueError("Il torrent ricevuto non è valido.")
    path = os.path.join(folder, safe_name(name))
    with open(path, "wb") as f:
        f.write(blob)
    subprocess.Popen([exe, *extra, f"--save-path={folder}", "--skip-dialog=true", "--category=Lorpbox", path],
                     close_fds=True)
    files = {f["name"]: f["md5"] for f in data["files"]
             if f.get("md5") and os.path.splitext(f["name"])[1].lower() in EXTS}
    # L'archivio tiene lo stesso brano in piu formati: si propongono gli MP3, gli altri solo se mancano.
    return {n: m for n, m in files.items() if n.lower().endswith(".mp3")} or files


_hashes = {}


def torrent_done(folder, sent):
    """File dei torrent arrivati per intero: qBittorrent riserva subito lo spazio, quindi si controlla il contenuto."""
    good = set()
    for item, files in sent.items():
        for name, md5 in files.items():
            path = os.path.join(folder, item, *name.split("/"))
            try:
                st = os.stat(path)
            except OSError:
                continue
            key = (path, st.st_mtime, st.st_size)
            if key not in _hashes:
                with open(path, "rb") as f:
                    _hashes[key] = hashlib.file_digest(f, "md5").hexdigest()
            if _hashes[key] == md5:
                good.add(os.path.normcase(path))
    return good
