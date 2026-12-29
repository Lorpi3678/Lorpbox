"""Costruzione della scaletta: tempo, tonalita (Camelot), energia e gusti."""
import functools
import math
import random
import re
import time

import numpy as np

BEAM = 36
PER_TEMPO = 5     # quante alternative tenere per ogni fascia di BPM
BRANCH = 10
DEFAULTS = {
    "minutes": 60, "play_min": 120, "play_max": 180, "full_tracks": False, "transition": 16,
    "genres": [], "bpm_min": 0, "bpm_max": 10000, "curve": [0.0, 0.25, 0.5, 0.75, 1.0],
    "key_mode": "auto", "start_key": "", "max_pitch": 6, "half_double": False, "new_pct": None,
    "min_quality": "bassa", "locked": [], "excluded": [], "seed": 0, "auto": False, "only": None,
}
QUALITY = {"bassa": 0, "media": 1, "buona": 2, "alta": 3}
KEY_WEIGHT = {"auto": 1.0, "soft": 0.45, "off": 0.0}


def parse_key(k):
    m = re.fullmatch(r"\s*(1[0-2]|[1-9])\s*([ABab])\s*", k or "")
    return (int(m[1]), m[2].upper()) if m else None


@functools.lru_cache(4096)
def key_step(a, b):
    """Distanza armonica 0-1 e descrizione in parole."""
    a, b = parse_key(a), parse_key(b)
    if not a or not b:
        return 0.5, "tonalità non nota"
    d = (b[0] - a[0]) % 12
    if a[1] == b[1]:
        return {0: (0.0, "stessa tonalità"), 1: (0.1, "tonalità vicina"), 11: (0.1, "tonalità vicina"),
                2: (0.35, "salto di energia"), 7: (0.6, "un semitono sopra: consigliato un cambio netto")}.get(d, (1.0, "tonalità lontane"))
    return {0: (0.12, "maggiore/minore compatibili"), 1: (0.45, "tonalità quasi vicina"),
            11: (0.45, "tonalità quasi vicina")}.get(d, (1.0, "tonalità lontane"))


def tempo_gap(a, b):
    return abs(b / a - 1) * 100 if a and b else 100.0


def tempo_cost(gap, max_pitch):
    if gap <= 1:
        return 0.0
    if gap <= max_pitch:
        return 0.5 * gap / max_pitch
    return min(4.0, 0.9 + (gap - max_pitch) / 6)


def curve_at(points, x):
    if not points:
        return x
    if len(points) == 1:
        return points[0]
    p = min(max(x, 0), 1) * (len(points) - 1)
    i = min(int(p), len(points) - 2)
    return points[i] + (points[i + 1] - points[i]) * (p - i)


def beat_of(t):
    return 60 / t["bpm"] if t.get("bpm") else 0.5


def segment(t, seconds):
    """La parte da suonare: comincia e finisce a frase (16 battiti), dove il brano rende di piu.

    Se possibile parte una o due frasi prima di un drop, cosi il drop arriva a passaggio finito.
    """
    lo, hi = t.get("sound_start", 0.0), t.get("sound_end") or t["duration"]
    hi = min(hi, t["duration"])
    if not t.get("bpm"):                                     # effetti e parlato: niente battute da rispettare
        return round(lo, 3), round(min(hi, lo + seconds) if seconds else hi, 3)
    beat = beat_of(t)
    bar, phrase = 4 * beat, 16 * beat
    anchor = t.get("phrase", t.get("first_beat", 0.0))
    if not seconds or seconds >= hi - lo - 5:
        start = anchor % bar
        start += math.ceil((lo - start) / bar - 0.1) * bar
        start += bar if start < 0 else 0                     # mai tagliato a zero: sarebbe fuori battuta
        # Finisce su una battuta: solo cosi il passaggio comincia a tempo.
        return round(start, 3), round(min(t["duration"], start + max(1, int((hi - start) / bar + 0.02)) * bar), 3)
    want = max(1, round(seconds / phrase)) * phrase
    e = t.get("sec_energy") or []
    first = anchor + math.ceil((lo - anchor) / phrase - 0.1) * phrase
    starts = [first + k * phrase for k in range(int(max(0, hi - first) / phrase) + 1)]
    starts = [x for x in starts if x >= 0 and x + want <= min(hi + 0.5, t["duration"])]
    if not starts:
        # Brano corto: si accontenta della battuta.
        start = anchor % bar + math.ceil((lo - anchor % bar) / bar - 0.1) * bar
        start += bar if start < 0 else 0
        length = int((hi - start) / bar) * bar
        return round(start, 3), round(min(hi, start + max(bar, min(length, want))), 3)
    drops = [c[0] for c in t.get("cues") or [] if c[1] == "drop"]
    hot = [c[0] for c in t.get("hot") or []]

    def value(x):
        part = e[int(x):int(x + want)] or [0 if e else 50]      # oltre i minuti letti non si sceglie alla cieca
        v = sum(part) / len(part) / 100
        if any(0.9 * phrase <= d - x <= 2.1 * phrase for d in drops):
            v += 0.08
        if any(abs(h - x) <= beat for h in hot):             # un punto cue messo dal DJ proprio li: e da li che lo fa partire
            v += 0.1
        return v
    start = max(starts, key=lambda x: (round(value(x), 3), -x))
    return round(start, 3), round(start + want, 3)


def fade_length(t, play, transition):
    """Durata del passaggio in secondi, sempre un numero intero di battute."""
    if transition <= 0:
        return 0.0
    bar = 4 * beat_of(t)
    n = max(1, round(transition / bar))
    if n >= 3:
        n = max(4, round(n / 4) * 4)          # frasi intere: 4, 8, 12 battute
    while n > 1 and n * bar > play / 2:
        n -= 4 if n > 4 else 1
    return round(min(n * bar, play / 2), 3)


def edge_energy(t, start, end, transition):
    e = t.get("sec_energy") or [50]
    k = max(2, int(transition))
    head = e[int(start):int(start) + k] or [50]
    tail = e[max(0, int(end) - k):int(end)] or [50]
    return sum(head) / len(head), sum(tail) / len(tail)


class Crowd:
    """I candidati in colonna: con migliaia di brani il costo si calcola per tutti in un colpo solo. I conti sono quelli di `Planner.step_cost`,
    nello stesso ordine: chi cambia l'uno cambia l'altro (test_planner.py controlla che diano lo stesso numero)."""

    def __init__(self, plan, ids):
        self.plan, self.ids, self.at = plan, ids, {i: n for n, i in enumerate(ids)}
        songs = [plan.all[i] for i in ids]
        self.eff = np.array([plan.eff[i] for i in ids], float)
        self.lift = (np.array([t.get("energy", 5) for t in songs], float) - 4) / 5
        self.score = 0.45 * np.array([plan.score[i] for i in ids], float)
        self.jitter = np.array([plan.jitter[i] for i in ids], float)
        self.conf = np.array([t.get("key_conf", 1) for t in songs], float)
        self.new = np.array([bool(t["is_new"]) for t in songs], bool)
        self.genre = np.array([t["genre"] for t in songs], object)
        self.keys = list({t.get("camelot") for t in songs})
        where = {k: n for n, k in enumerate(self.keys)}
        self.key = np.array([where[t.get("camelot")] for t in songs], int)
        self.by_artist = {}
        for n, t in enumerate(songs):
            for a in {a.lower() for a in t["artists"]}:
                self.by_artist.setdefault(a, []).append(n)
        self.heads, self.tails, self.known = np.full(len(ids), np.nan), np.full(len(ids), np.nan), {}

    def join(self, i, back=False):
        """Tempo e tonalita del passaggio da `i` a ognuno (o da ognuno a `i`); la forma d'onda si aggiunge dopo."""
        if (i, back) not in self.known:
            p, t, here = self.plan.p, self.plan.all[i], self.plan.eff[i] or 0
            a, b = (self.eff, here) if back else (here, self.eff)
            with np.errstate(divide="ignore", invalid="ignore"):
                gap = np.where((self.eff != 0) & (here != 0), np.abs(np.divide(b, a) - 1) * 100, 100.0)
                cost = np.where(gap <= 1, 0.0, np.where(gap <= p["max_pitch"], 0.5 * gap / np.float64(p["max_pitch"]), np.minimum(4.0, 0.9 + (gap - p["max_pitch"]) / 6)))
            step = np.array([key_step(*((k, t.get("camelot")) if back else (t.get("camelot"), k)))[0] for k in self.keys])[self.key]
            trust = np.minimum(t.get("key_conf", 1), self.conf)
            self.known[i, back] = cost + KEY_WEIGHT[p["key_mode"]] * step * (0.6 + 0.4 * np.minimum(1, trust * 2))
        return self.known[i, back]

    def after(self, i):
        """Quanto cambia il BPM venendo da `i`, chi ha un artista in comune e chi e di un altro genere."""
        if i not in self.known:
            t, here, near = self.plan.all[i], self.plan.eff[i], np.zeros(len(self.ids))
            for a in {a.lower() for a in t["artists"]}:
                near[self.by_artist.get(a, [])] = 0.3
            move = np.where(self.eff != 0, (self.eff / here - 1) * 100, 0.0) if here else np.zeros(len(self.ids))
            self.known[i] = move, near, np.where(self.genre != t["genre"], 0.12, 0.0)
        return self.known[i]

    def cost(self, prev, elapsed, total, tail, who=slice(None), whole=False):
        """Senza `whole` manca la forma d'onda, che puo solo aggiungere: e il minimo che un brano puo costare."""
        plan = self.plan
        bpm, level = plan.target(elapsed / total)
        span = max(plan.hi - plan.lo, 6)
        cost = 1.9 * np.minimum(np.abs(self.eff[who] - bpm) / span, 1.5)
        cost += 0.25 * np.abs(self.lift[who] - level)
        cost -= self.score[who]
        cost += self.jitter[who]
        if prev is None:
            if plan.p["start_key"]:
                cost += np.array([key_step(plan.p["start_key"], k)[0] for k in self.keys])[self.key[who]]
            return cost
        join = self.join(prev)[who]
        cost += join + 0.35 * (np.abs(tail - self.heads[who]) / 100) if whole else join
        x = elapsed / total
        slope = (plan.target(x + 0.06)[0] - plan.target(x - 0.06)[0]) / span
        move, near, other = (v[who] for v in self.after(prev))
        if abs(slope) > 0.02:
            cost += np.where((move * slope < 0) & (np.abs(move) > 1.5), 2.0 + np.abs(move) / 4, 0.0)
        cost += near
        cost += other
        return cost

    def best(self, count, prev, elapsed, total, tail, skip=(), extra=None, then=None):
        """I `count` meno cari come (costo, id), saltando le posizioni `skip`. `extra`: costo in piu di ognuno; `then`: il brano che viene dopo.
        Il tratto da suonare si cerca solo per chi puo ancora entrare fra i primi: e il conto piu lungo."""
        def price(who=slice(None), whole=False):
            cost = self.cost(prev, elapsed, total, tail, who, whole)
            if extra is not None:
                cost += extra[who]
            if then:
                join = self.join(then, True)[who]
                cost += join + 0.35 * (np.abs(self.tails[who] - self.plan.seg(then)[2]) / 100) if whole else join
            return cost

        def exact(who):
            for n in who[np.isnan(self.heads[who])]:
                self.heads[n], self.tails[n] = self.plan.seg(self.ids[n])[2:]
            return price(who, True)
        low = price()
        low[skip if len(skip) else []] = np.inf
        there = len(low) - len(skip)
        if there < 1:
            return []
        limit = np.inf
        if there > count:
            some = min(there, 4 * count)
            limit = np.partition(exact(np.argpartition(low, some - 1)[:some]), count - 1)[count - 1]
        who = np.flatnonzero((low <= limit) & (low < np.inf))
        return sorted(zip(exact(who).tolist(), (self.ids[n] for n in who)))[:count]


class Planner:
    def __init__(self, tracks, params, taste):
        self.p = {**DEFAULTS, **{k: v for k, v in params.items() if v is not None}}
        self.taste = taste
        self.warnings = []
        self.all = {t["id"]: t for t in tracks if not t.get("error")}
        self.rng = random.Random(self.p["seed"])
        self.score = {i: taste.score(t) for i, t in self.all.items()}
        self.eff = {i: self._effective(t) for i, t in self.all.items()}
        self.pool = self._pool()
        self._range()
        self.seg_cache = {}

    @functools.cached_property
    def jitter(self):
        return {i: self.rng.random() * (0.35 if self.p["seed"] else 0) for i in self.all}

    # -- selezione ----------------------------------------------------------
    def _effective(self, t):
        b = t.get("bpm") or 0
        lo, hi = self.p["bpm_min"], self.p["bpm_max"]
        if self.p["half_double"] and b and not lo <= b <= hi:
            for alt in (b * 2, b / 2):
                if lo <= alt <= hi:
                    return alt
        return b

    def _pool(self):
        p, out = self.p, []
        locked = {l["id"] for l in p["locked"]}
        for i, t in self.all.items():
            if i in locked:
                continue
            if t["is_fx"] or t.get("is_base") and t["genre"] not in p["genres"] or i in p["excluded"] or (t.get("vote") or 0) < 0:
                continue
            if p["genres"] and t["genre"] not in p["genres"] or p["only"] is not None and i not in p["only"]:
                continue
            if not p["bpm_min"] - 0.5 <= self.eff[i] <= p["bpm_max"] + 0.5 or not self.eff[i]:
                continue
            if QUALITY.get(t.get("quality"), 0) < QUALITY.get(p["min_quality"], 0):
                continue
            if p["new_pct"] == 0 and t["is_new"]:
                continue
            out.append(i)
        # Tra copie dello stesso brano resta quella che suona meglio.
        best = {}
        for i in out:
            t = self.all[i]
            k = t["same_as"]
            rank = (t.get("cutoff", 0) // 500, t["ext"] == "mp3", t.get("bitrate", 0))
            if k not in best or rank > best[k][0]:
                best[k] = (rank, i)
        return [i for _, i in best.values()]

    def _range(self):
        values = sorted(self.eff[i] for i in self.pool)
        if not values:
            self.lo = self.hi = 0
            return
        if self.p["auto"]:
            a, b = values[len(values) // 10], values[-1 - len(values) // 10]
        else:
            a, b = values[0], values[-1]
        self.lo = max(self.p["bpm_min"], a)
        self.hi = max(self.lo, min(self.p["bpm_max"], b))

    def target(self, x):
        y = min(max(curve_at(self.p["curve"], x), 0), 1)
        return self.lo + y * (self.hi - self.lo), y

    def seg(self, i, position=0):
        if self.p["full_tracks"]:
            want = 0
        else:
            lo, hi = sorted((self.p["play_min"], self.p["play_max"]))
            # Piu energia, passaggi piu rapidi: i brani calmi respirano di piu.
            want = hi - (hi - lo) * min(max((self.all[i].get("energy", 5) - 4) / 5, 0), 1)
        key = (i, round(want))
        if key not in self.seg_cache:
            s, e = segment(self.all[i], want)
            self.seg_cache[key] = (s, e, *edge_energy(self.all[i], s, e, self.p["transition"]))
        return self.seg_cache[key]

    # -- costo di un passaggio ---------------------------------------------
    def transition(self, a, b, tail=None, head=None):
        ta, tb = self.all[a], self.all[b]
        gap = tempo_gap(self.eff[a], self.eff[b])
        kd, why = key_step(ta.get("camelot"), tb.get("camelot"))
        trust = min(ta.get("key_conf", 1), tb.get("key_conf", 1))
        wave = abs((tail if tail is not None else 50) - (head if head is not None else 50)) / 100
        cost = tempo_cost(gap, self.p["max_pitch"])
        cost += KEY_WEIGHT[self.p["key_mode"]] * kd * (0.6 + 0.4 * min(1, trust * 2))
        cost += 0.35 * wave
        return cost, gap, kd, why, wave

    def fade(self, i, play):
        return fade_length(self.all[i], play, self.p["transition"])

    def step_cost(self, prev, i, elapsed, total, tail):
        bpm, level = self.target(elapsed / total)
        t = self.all[i]
        span = max(self.hi - self.lo, 6)
        cost = 1.9 * min(abs(self.eff[i] - bpm) / span, 1.5)
        cost += 0.25 * abs((t.get("energy", 5) - 4) / 5 - level)
        cost -= 0.45 * self.score[i]
        cost += self.jitter[i]
        if prev is None:
            if self.p["start_key"]:
                cost += key_step(self.p["start_key"], t.get("camelot"))[0]
            return cost
        head = self.seg(i)[2]
        cost += self.transition(prev, i, tail, head)[0]
        # Andare contro l'andamento scelto costa molto: cosi i brani rari (i piu veloci,
        # se si sale) vengono tenuti per quando servono invece di finire a meta set.
        x = elapsed / total
        slope = (self.target(x + 0.06)[0] - self.target(x - 0.06)[0]) / span
        move = (self.eff[i] / self.eff[prev] - 1) * 100 if self.eff[i] and self.eff[prev] else 0
        if abs(slope) > 0.02 and move * slope < 0 and abs(move) > 1.5:
            cost += 2.0 + abs(move) / 4
        p = self.all[prev]
        if set(a.lower() for a in p["artists"]) & set(a.lower() for a in t["artists"]):
            cost += 0.3
        if p["genre"] != t["genre"]:
            cost += 0.12
        return cost

    def build(self):
        total = max(60.0, float(self.p["minutes"]) * 60)
        locked = {int(l["pos"]): l["id"] for l in self.p["locked"] if l["id"] in self.all}
        if not self.pool and not locked:
            self.warnings.append("Nessun brano corrisponde ai filtri: amplia BPM, generi o qualità.")
            return []
        locked_ids = set(locked.values())
        same = {self.all[i]["same_as"] for i in locked_ids}
        pool = [i for i in self.pool if i not in locked_ids and self.all[i]["same_as"] not in same]
        new_pct = self.p["new_pct"]
        news = sum(self.all[i]["is_new"] for i in pool)
        crowd = Crowd(self, pool)
        beams, finished = [((), frozenset(), 0.0, 0.0, 0)], []
        while beams:
            grown = []
            for seq, used, elapsed, cost, fresh in beams:
                pos = len(seq)
                left = [k for k in locked if locked[k] not in used]
                if elapsed >= total and not left:
                    finished.append((cost / pos, seq))
                    continue
                prev = seq[-1] if seq else None
                tail = self.seg(prev)[3] if prev else None
                gone = [crowd.at[i] for i in used if i in crowd.at]
                fixed = locked[pos] if pos in left else locked[min(left)] if left and len(gone) == len(pool) else None
                if fixed is None and len(gone) == len(pool):
                    finished.append((cost / max(pos, 1) + 5 * (1 - elapsed / total), seq))
                    continue
                missing = new_pct / 100 * (pos + 1) - fresh if new_pct else 0
                of_new, of_old = (0 if missing > 0.4 else 3.0, 3.0 * min(1.0, missing) if missing > 0.4 and fresh < news else 0) if new_pct else (0, 0)
                if fixed:
                    scored = [(self.step_cost(prev, fixed, elapsed, total, tail) + (of_new if self.all[fixed]["is_new"] else of_old), fixed)]
                else:
                    scored = crowd.best(BRANCH, prev, elapsed, total, tail, gone, np.where(crowd.new, of_new, of_old) if new_pct else None)
                for c, i in scored:
                    s, e = self.seg(i)[:2]
                    grown.append((seq + (i,), used | {i}, elapsed + max(5, e - s - self.fade(i, e - s)),
                                  cost + c, fresh + self.all[i]["is_new"]))
            grown.sort(key=lambda b: b[3] / len(b[0]))
            beams, seen, per_tempo = [], set(), {}
            for b in grown:
                k = (b[1], b[0][-1])
                band = round(self.eff[b[0][-1]] / 5)
                # Senza questo limite vince sempre chi non cambia mai BPM.
                if k not in seen and per_tempo.get(band, 0) < PER_TEMPO:
                    seen.add(k)
                    per_tempo[band] = per_tempo.get(band, 0) + 1
                    beams.append(b)
                if len(beams) >= BEAM:
                    break
        seq = min(finished)[1] if finished else ()
        result = self.describe([{"id": i} for i in seq])
        reached = result[-1]["at"] + result[-1]["play"] if result else 0
        if reached < total * 0.95:
            self.warnings.append(f"Brani sufficienti per {round(reached / 60)} minuti su "
                                 f"{round(total / 60)}. Amplia i filtri o aumenta la durata per brano.")
        if new_pct and result:
            got = sum(self.all[r["id"]]["is_new"] for r in result)
            if not news:
                self.warnings.append("Nessun brano nuovo corrisponde ai filtri: aggiungine dalla scheda Scopri.")
            elif got < round(new_pct / 100 * len(result)) - 1:
                self.warnings.append(f"Brani nuovi richiesti: {new_pct}%. Utilizzati {got} "
                                     f"su {len(result)}: quelli compatibili con i filtri sono {news}.")
        return result

    def describe(self, seq):
        """Orari, tratto suonato e giudizio dei passaggi per un ordine qualsiasi."""
        out, at, begun, prev = [], 0.0, 0.0, None
        for item in seq:
            i = item["id"]
            if i not in self.all:
                continue
            s, e, head, tail = self.seg(i)
            if item.get("start") is not None and item.get("end") is not None:
                dur = self.all[i]["duration"]
                s = min(max(0.0, float(item["start"])), max(0.0, dur - 1))
                e = min(dur, max(s + 1, float(item["end"])))
                head, tail = edge_energy(self.all[i], s, e, self.p["transition"])
            if prev:                                         # chi entra e piu corto del passaggio: si accorcia il passaggio
                prev["fade"] = min(prev["fade"], self.fade(prev["id"], e - s))
                at = begun + max(1.0, prev["play"] - prev["fade"])
            begun = at
            row = {"id": i, "start": s, "end": e, "play": round(e - s, 2), "at": round(at, 1),
                   "bpm": round(self.eff[i], 2), "custom": item.get("start") is not None,
                   "locked": bool(item.get("locked")), "format": item.get("format")}
            if prev:
                _, gap, kd, why, wave = self.transition(prev["id"], i, prev["_tail"], head)
                bad_tempo = gap > self.p["max_pitch"]
                bad_key = kd >= 0.45 and self.p["key_mode"] != "off"
                level = "difficile" if bad_tempo else "attenzione" if bad_key or wave > 0.45 or gap > 4 else "facile"
                sign = "+" if row["bpm"] >= prev["bpm"] else "−"
                row["trans"] = {"level": level, "gap": round(gap, 1), "why": why,
                                "tempo": "stesso BPM" if gap < 0.3 else f"{sign}{gap:.1f}% BPM".replace(".", ","),
                                "wave": "forma d'onda simile" if wave < 0.2 else "forma d'onda diversa" if wave > 0.45 else "forma d'onda affine"}
            row["_tail"] = tail
            out.append(row)
            row["fade"] = self.fade(i, row["play"])
            at += max(1.0, row["play"] - row["fade"])
            prev = row
        for n, row in enumerate(out):
            row.pop("_tail")
            total = max(at, 1)
            row["target"] = round(self.target(row["at"] / total)[0], 1) if self.pool else None
        return out

    # -- ordinare brani scelti a mano ---------------------------------------
    def arrange(self, seq):
        """Mette nell'ordine migliore proprio questi brani, tutti; quelli bloccati non si spostano."""
        seq = [s for s in seq if s["id"] in self.all]
        n = len(seq)
        if n < 3:
            return self.describe(seq)
        ids = [s["id"] for s in seq]
        values = sorted(self.eff[i] for i in ids if self.eff[i]) or [120]
        self.lo, self.hi = values[0], values[-1]
        self.pool = self.pool or ids
        length = []
        for s in seq:
            a, b = self.seg(s["id"])[:2] if s.get("start") is None else (s["start"], s["end"])
            length.append(max(5, b - a - self.fade(s["id"], b - a)))
        total = sum(length)
        free = [k for k in range(n) if not seq[k].get("locked")]
        fixed = {k: k for k in range(n) if seq[k].get("locked")}
        cache = {}

        def step(prev, k, at):
            key = (prev, k, int(12 * at / total))
            if key not in cache:
                tail = self.seg(ids[prev])[3] if prev is not None else None
                cache[key] = self.step_cost(None if prev is None else ids[prev], ids[k], at, total, tail)
            return cache[key]

        def cost(order):
            at, c, prev = 0.0, 0.0, None
            for k in order:
                c += step(prev, k, at)
                at += length[k]
                prev = k
            return c
        beams = [((), 0.0, 0.0)]
        for pos in range(n):
            grown = []
            for order, at, c in beams:
                for k in [fixed[pos]] if pos in fixed else [k for k in free if k not in order]:
                    grown.append((order + (k,), at + length[k], c + step(order[-1] if order else None, k, at)))
            grown.sort(key=lambda g: g[2])
            kept, seen = [], set()
            for g in grown:
                mark = (frozenset(g[0]), g[0][-1])
                if mark not in seen:
                    seen.add(mark)
                    kept.append(g)
                if len(kept) >= 60:
                    break
            beams = kept
        order = list(beams[0][0])
        # Rifinitura: prova a spostare un brano o a girare un tratto finche migliora.
        now, stop, better = cost(order), time.monotonic() + 1.5, True
        spots = [p for p in range(n) if p not in fixed]
        while better and time.monotonic() < stop:
            better = False
            for a in spots:
                for b in spots:
                    if a == b or time.monotonic() > stop:
                        continue
                    line = [order[p] for p in spots]
                    ia, ib = spots.index(a), spots.index(b)
                    moves = [line[:ia] + line[ia + 1:]]
                    moves[0].insert(ib, line[ia])
                    if ia < ib:
                        moves.append(line[:ia] + line[ia:ib + 1][::-1] + line[ib + 1:])
                    for m in moves:
                        trial = order[:]
                        for p, k in zip(spots, m):
                            trial[p] = k
                        c = cost(trial)
                        if c < now - 1e-6:
                            order, now, better = trial, c, True
        return self.describe([seq[k] for k in order])

    # -- cosa ci sta bene con questo brano ----------------------------------
    def matches(self, i, count=40):
        """Brani che si mixano bene con `i`, dal piu adatto, con il motivo."""
        a = self.all[i]
        base = a.get("bpm") or 0
        out = []
        for j, b in self.all.items():
            if j == i or b["is_fx"] or not b.get("bpm") or not base or b["same_as"] == a["same_as"]:
                continue
            if (b.get("vote") or 0) < 0:
                continue
            ratio, gap = min(((r, (b["bpm"] * r / base - 1) * 100) for r in (1, 2, 0.5)),
                             key=lambda x: abs(x[1]) + (2.5 if x[0] != 1 else 0))
            if abs(gap) > 9:
                continue
            kd, why = key_step(a.get("camelot"), b.get("camelot"))
            speed = 1 - max(0, abs(gap) - 0.5) / 9 - (0.12 if ratio != 1 else 0)
            energy = 1 - min(1, abs(a.get("energy", 5) - b.get("energy", 5)) / 4)
            ra, rb = a.get("raw") or {}, b.get("raw") or {}
            sound = 1 - min(1, abs(ra.get("drive", 0) - rb.get("drive", 0)) / 0.6 * 0.6
                            + abs(ra.get("bright", 0) - rb.get("bright", 0)) / 0.15 * 0.4)
            total = 0.36 * speed + 0.34 * (1 - kd) + 0.12 * energy + 0.10 * sound + 0.08 * (self.score[j] + 1) / 2
            level = "difficile" if abs(gap) > 6 else "attenzione" if kd >= 0.45 or abs(gap) > 4 else "facile"
            tempo = "stesso BPM" if abs(gap) < 0.3 else f"{'+' if gap > 0 else '−'}{abs(gap):.1f}% BPM".replace(".", ",")
            if ratio != 1:
                tempo += ", a tempo doppio" if ratio == 0.5 else ", a metà tempo"
            out.append({"id": j, "score": round(100 * total), "level": level, "gap": round(gap, 1), "why": why,
                        "tempo": tempo, "wave": "suono simile" if sound > 0.75 else "suono diverso" if sound < 0.45 else ""})
        out.sort(key=lambda r: (-r["score"], abs(r["gap"]), -self.all[r["id"]].get("cutoff", 0)))
        seen, best = set(), []
        for r in out:                          # di piu copie dello stesso brano ne basta una
            if self.all[r["id"]]["same_as"] not in seen:
                seen.add(self.all[r["id"]]["same_as"])
                best.append(r)
        return best[:count]

    def alternatives(self, seq, index, count=8):
        good = [s for s in seq if s["id"] in self.all]       # un brano illeggibile non conta
        after = index + 1 - sum(s["id"] not in self.all for s in seq[:index + 1])
        index = index - sum(s["id"] not in self.all for s in seq[:index])
        used = {self.all[s["id"]]["same_as"] for s in good}
        prev = good[index - 1]["id"] if index > 0 else None
        nxt = good[after]["id"] if after < len(good) else None
        rows = self.describe(good)
        total = max(rows[-1]["at"] + rows[-1]["play"], 1) if rows else 1
        now = rows[index]["at"] if index < len(rows) else total
        tail = self.seg(prev)[3] if prev else None
        crowd = Crowd(self, [i for i in self.pool if self.all[i]["same_as"] not in used])
        return [i for _, i in crowd.best(count, prev, now, total, tail, then=nxt)]


def public(params):
    return {k: v for k, v in params.items() if k in DEFAULTS}


def is_finite(params):
    return all(not isinstance(v, float) or math.isfinite(v) for v in params.values())
