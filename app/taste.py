"""Gusti: impara da voti, ascolti nell'app e scalette esportate.

Usa solo dati prodotti dentro l'app o ListenBrainz (dati aperti), mai quelli di Spotify o SoundCloud.
"""
import math
import time

from library import plain

WEIGHTS = {"exported": 0.8, "removed": -0.6, "added": 0.5, "listened": 0.6, "skipped": -0.3}
HALF_LIFE_DAYS = 120
SEED = 1.6


class Taste:
    def __init__(self, tracks, events, seeds=(), listens=None, now=None):
        now = now or time.time()
        by_id = {t["id"]: t for t in tracks}
        self.artist, self.genre, self.direct, self.names, self.scores = {}, {}, {}, {}, {}
        self.signals = 0
        for name in seeds:
            self._artist(name, SEED)
        for name, weight in (listens or {}).items():
            self._artist(name, weight)
        counts = {}
        for t in tracks:
            for a in t["artists"]:
                counts[a] = counts.get(a, 0) + 1
            if t.get("vote"):
                self._learn(t, 2.0 if t["vote"] > 0 else -3.0)
        for name, n in counts.items():
            self._artist(name, 0.25 * math.log1p(n))
        for ts, tid, kind in events:
            t = by_id.get(tid)
            if t and kind in WEIGHTS:
                self._learn(t, WEIGHTS[kind] * 0.5 ** ((now - ts) / 86400 / HALF_LIFE_DAYS))

    def _artist(self, name, w):
        k = plain(name)
        if k:
            self.artist[k] = self.artist.get(k, 0) + w
            self.names.setdefault(k, name)

    def _learn(self, t, w):
        self.signals += 1
        self.direct[t["id"]] = self.direct.get(t["id"], 0) + w
        for a in t["artists"]:
            self._artist(a, 0.5 * w)
        self.genre[t["genre"]] = self.genre.get(t["genre"], 0) + 0.15 * w

    def score(self, t):
        """Da -1 (non ti piace) a +1 (ti piace)."""
        if t["id"] not in self.scores:
            a = max((self.artist.get(plain(n), 0) for n in t["artists"]), default=0)
            self.scores[t["id"]] = math.tanh(0.5 * self.direct.get(t["id"], 0) + 0.35 * a
                                             + 0.3 * math.tanh(self.genre.get(t["genre"], 0)))
        return self.scores[t["id"]]

    def top_artists(self, n=10):
        ranked = sorted(self.artist.items(), key=lambda kv: -kv[1])
        return [(self.names[k], round(v, 2)) for k, v in ranked if v > 0][:n]

    def top_genres(self, n=6):
        ranked = sorted(self.genre.items(), key=lambda kv: -kv[1])
        return [(g, round(v, 2)) for g, v in ranked if v > 0][:n]
