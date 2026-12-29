"use strict";
// Player a due deck: ascolto, passaggi a tempo, onda ravvicinata, griglia dei battiti, metronomo.

const P = { ctx: null, decks: [], cur: 0, mode: null, index: -1, pair: null, fade: null, heard: 0, last: 0, stopAt: 0, click: false, taps: [], details: new Map() };
const free = new Audio();
const queue = () => P.pair || S.rows;
const deck = () => P.decks[P.cur];
const active = () => P.decks.length ? T(deck().id) : null;
const beatLen = (t) => 60 / (t.bpm || 120);

function audio() {
  if (P.ctx) { P.ctx.resume(); return; }
  P.ctx = new AudioContext({ latencyHint: "playback" });
  P.master = P.ctx.createGain(); P.an = P.ctx.createAnalyser(); P.an.fftSize = 2048; P.an.smoothingTimeConstant = .78;
  // Due brani insieme superano facilmente il massimo: un limitatore evita che gracchi.
  const limit = P.ctx.createDynamicsCompressor(); limit.threshold.value = -3; limit.knee.value = 2; limit.ratio.value = 20; limit.attack.value = .002; limit.release.value = .12;
  P.master.gain.value = +$("p-vol").value; P.an.connect(limit).connect(P.master).connect(P.ctx.destination);
  P.decks = [0, 1].map(() => {
    const a = new Audio(); a.preload = "auto";
    const shelf = P.ctx.createBiquadFilter(), gain = P.ctx.createGain(), trim = P.ctx.createGain();
    shelf.type = "lowshelf"; shelf.frequency.value = 180;
    P.ctx.createMediaElementSource(a).connect(trim).connect(shelf).connect(gain).connect(P.an);
    a.addEventListener("error", () => { if (a.src && P.decks[P.cur].a === a) toast(say("Impossibile riprodurre il file."), true); });
    return { a, shelf, gain, trim, id: null, rate: 1 };
  });
}
const trimOf = (t) => S.settings.level && t ? Math.pow(10, (t.gain || 0) / 20) * .8 : .8;

/** `exact`: la copia dove ci si sposta al millesimo, per i passaggi. Restituisce false se nel frattempo il deck serve ad altro. */
const source = (id, exact) => `/audio/${exact ? "esatto-" : ""}${id}?k=${TOKEN}`;
async function cue(d, id, at, rate = 1, exact = false) {
  const mine = d.ticket = (d.ticket || 0) + 1, src = source(id, exact);
  if (d.id !== id || d.src !== src || !d.a.src || d.a.error || d.old) { d.id = id; d.old = false; d.a.src = d.src = src; }
  d.rate = rate; d.trim.gain.value = trimOf(T(id));
  if (d.a.readyState < 1) await new Promise((ok, no) => {
    d.a.addEventListener("loadedmetadata", ok, { once: true });
    d.a.addEventListener("error", () => no(new Error(say("File non riproducibile"))), { once: true });
  });
  if (mine !== d.ticket) return false;
  // Con la nota bloccata il browser sposta il ritmo di 20-60 ms: fino al 3% (mezzo semitono) la nota segue la velocità, come su un giradischi.
  d.a.preservesPitch = Math.abs(rate - 1) > .03;
  d.a.currentTime = Math.max(0, at); d.a.playbackRate = rate; return true;
}
const sounding = () => P.decks.some((d) => !d.a.paused);
/** Il brano dopo si prepara prima, cosi il passaggio parte puntuale. */
const prepare = (r) => { if (r) fetch(source(r.id, true), { headers: { Range: "bytes=0-1" } }).catch(() => {}); };
/** Zitti tutti e due i deck, anche a meta di un passaggio o mentre un brano si sta caricando. */
function hush() {
  P.fade = P.glide = P.paused = null; P.decks.forEach((d) => { d.ticket = (d.ticket || 0) + 1; d.a.pause(); });
  if (P.decks.length) level(deck(), 1);
}
function level(d, gain, bass = 0) {
  const t = P.ctx.currentTime;
  for (const [p, v] of [[d.gain.gain, gain], [d.shelf.gain, bass]]) { p.cancelScheduledValues(t); p.setValueAtTime(v, t); }
}
function learn(skip) {
  if (!P.ctx || !deck().id || P.pair || !["single", "mix"].includes(P.mode)) { P.heard = 0; return; }
  const r = S.rows[P.index], len = P.mode === "mix" && r ? r.play : T(deck().id)?.duration || 1;
  if (P.heard > Math.min(60, .6 * len)) api("event", { id: deck().id, kind: "listened" }).catch(() => {});
  else if (skip && P.heard > 2 && P.heard < 15) api("event", { id: deck().id, kind: "skipped" }).catch(() => {});
  P.heard = 0;
}
const start = guard(async (id, at, mode, index = -1, pair = null, exact = mode !== "single") => {
  audio(); free.pause(); V.a.pause(); dropLayer(); learn(false); hush(); P.asked = 0;
  Object.assign(P, { mode, index, pair, stopAt: 0, taps: [], orphan: false, done: false }); if (exact) prepare(queue()[index + 1]);
  const d = deck(); try { if (!await cue(d, id, at, 1, exact)) return; await d.a.play(); } catch (e) { now(); if (e.name === "AbortError") return; throw e; } now(); poll();
});
const playSingle = (id, at) => {
  // Secondo clic sullo stesso brano: si ferma (e riprende da li), anche se suona in scaletta o in una prova.
  if (at === undefined && P.ctx && deck().id === id && !deck().a.error && (P.mode === "single" || sounding() || P.paused)) return toggle();
  return start(id, at ?? T(id).sound_start ?? 0, "single");
};
const playRow = (i, at) => start(S.rows[i].id, at ?? S.rows[i].start, "mix", i);
const lead = (r) => Math.max(r.start, r.end - r.fade - 8 * beatLen(T(r.id)));
const playTransition = (i) => { const r = S.rows[i]; return start(r.id, lead(r), "transition", i); };
const pairOn = () => P.mode === "transition" && P.pair && sounding() ? `${P.pair[0].id} ${P.pair[1].id}` : "";
const playPair = guard(async (a, b) => {
  if (pairOn() === `${a} ${b}`) return toggle();
  const mine = P.asked = performance.now(), { rows } = await api("pair", { a, b, params: params() }); if (mine !== P.asked) return;
  await start(rows[0].id, lead(rows[0]), "transition", 0, rows);
});
/** La prova di un passaggio finisce quando si cambia scheda o brano di partenza. */
const leavePair = () => { P.asked = 0; if (pairOn()) toggle(); else if (P.pair) P.decks.forEach((d) => d.ticket++); };

/** Di quanto accelerare chi entra. Vale anche tra un brano e uno a metà o doppio tempo. */
function match(bpmOut, bpmIn) {
  const raw = bpmOut / bpmIn, twice = raw > 1.5 ? "in" : raw < .7 ? "out" : "";
  const ratio = twice === "in" ? raw / 2 : twice === "out" ? raw * 2 : raw;
  return { ratio, sync: ratio > .88 && ratio < 1.14, out: twice === "out" ? 2 : 1, in: twice === "in" ? 2 : 1 };
}
/** Punto che si sente davvero: a velocità cambiata currentTime avanza a scatti e resta indietro fino a 20 ms. */
function placeOf(d) {
  const t = performance.now() / 1000, seen = d.a.currentTime, guess = d.at ? d.at[0] + (t - d.at[1]) * d.a.playbackRate - .0003 : seen;
  d.at = [Math.abs(guess - seen) < .06 ? Math.max(guess, seen) : seen, t]; return d.at[0];
}
/** Posizione nella battuta, in battiti da 0 a 4. */
const inBar = (d, k = 1) => { const t = T(d.id), b = (placeOf(d) - (t.bar ?? t.first_beat ?? 0)) / beatLen(t) * k; return ((b % 4) + 4) % 4; };
const wrap = (x, n) => x - n * Math.round(x / n);

async function crossfade() {
  const list = queue(), r = list[P.index], n = list[P.index + 1], a = deck(), b = P.decks[1 - P.cur], len = r.fade / a.rate;
  const m = match(T(r.id).bpm * a.rate, T(n.id).bpm), mine = P.fade = { a, b, len, t0: 0, m };
  level(b, 0, -26);
  try { if (!await cue(b, n.id, n.start, m.sync ? m.ratio : 1, true)) return; } catch {
    if (P.fade !== mine) return; P.fade = null; toast(say("{title}: impossibile riprodurre il file, si passa al brano successivo.", { title: T(n.id).title }), true);
    if (!P.pair && S.rows[P.index + 2]) playRow(P.index + 2); else P.mode = "single"; return;
  }
  if (P.fade !== mine) return;
  if (!P.paused) await b.a.play(); if (P.fade !== mine) { b.a.pause(); return; }
  if (P.paused && !P.paused.includes(b)) { b.a.pause(); P.paused.push(b); }      // fermato proprio mentre entrava: riparte con l'altro
  const t = P.ctx.currentTime, half = t + len / 2;
  // Volumi incrociati e scambio dei bassi a metà: due casse insieme impastano.
  b.gain.gain.setValueAtTime(0, t); b.gain.gain.linearRampToValueAtTime(1, half);
  a.gain.gain.setValueAtTime(1, half); a.gain.gain.linearRampToValueAtTime(0, t + len);
  b.shelf.gain.setValueAtTime(-26, half - .2); b.shelf.gain.linearRampToValueAtTime(0, half + .2);
  a.shelf.gain.setValueAtTime(0, half - .2); a.shelf.gain.linearRampToValueAtTime(-26, half + .2);
  mine.t0 = t;
}
function endFade() {
  const { a, b } = P.fade, mode = P.mode; a.a.pause(); learn(false);
  P.fade = null; P.cur = 1 - P.cur; P.index++; level(b, 1);
  P.glide = b.rate !== 1 ? { from: b.rate, t: P.ctx.currentTime } : null;
  if (mode === "transition") P.stopAt = b.a.currentTime + 16 * beatLen(T(b.id)); else prepare(queue()[P.index + 1]);
  now();
}
function tick() {
  if (!P.ctx || !deck().id) return;
  const d = deck(), a = d.a;
  if (a.paused && !P.fade) {                 // file finito: si va avanti anche se il punto di uscita e proprio alla fine, o se la sua riga non c'e piu
    if (a.ended && P.mode === "mix" && !P.pair && !P.done && (P.orphan || S.rows[P.index]?.id === d.id)) { if (S.rows[P.index + 1]) playRow(P.index + 1); else { P.done = true; learn(false); now(); } }
    return;
  }
  const before = P.last, step = a.currentTime - before, clockNow = performance.now(), played = step >= 0 && step <= (clockNow - (P.lastAt || 0)) / 1000 * a.playbackRate + .5; P.lastAt = clockNow; if (step > 0 && step < 2) P.heard += step; P.last = a.currentTime;
  metronome();
  if (P.fade) {
    const f = P.fade; if (!f.t0 || P.paused) return;
    if (f.m.sync) {
      const age = P.ctx.currentTime - f.t0, tb = T(f.b.id), diff = inBar(f.a, f.m.out) - inBar(f.b, f.m.in);
      if (!f.jumped && age > .2) {            // primo aggancio: anche la battuta, non solo il battito
        const sec = wrap(diff, 4) / f.m.in * beatLen(tb); f.jumped = true;
        if (Math.abs(sec) > .012) f.b.a.currentTime = Math.max(0, f.b.a.currentTime + sec);
      } else if (age > .7) {
        const sec = wrap(diff, 1) / f.m.in * beatLen(tb); f.error = sec;
        f.b.a.playbackRate = Math.abs(sec) < .002 ? f.m.ratio : f.m.ratio * (1 + Math.max(-.02, Math.min(.02, sec)));
      }
    }
    if (P.ctx.currentTime - f.t0 >= f.len || a.ended) endFade();
    return;
  }
  if (P.glide) { const k = Math.min(1, (P.ctx.currentTime - P.glide.t) / 10); d.rate = P.glide.from + (1 - P.glide.from) * k; a.playbackRate = d.rate; if (k === 1) P.glide = null; }
  if (P.stopAt && a.currentTime >= P.stopAt) { a.pause(); P.stopAt = 0; now(); return; }
  const r = queue()[P.index]; if (!r || r.id !== d.id || P.mode === "single" || P.stopAt) return;
  // Solo se ci si arriva suonando: chi si sposta oltre l'uscita vuole ascoltare quel punto.
  const reach = (x) => played && a.currentTime >= x && before < x;
  if (queue()[P.index + 1]) { if (reach(r.end - Math.max(.05, r.fade))) r.fade > .5 ? guard(crossfade)() : jumpTo(P.index + 1); }
  else if (reach(r.end)) { P.done = P.mode === "mix"; learn(false); a.pause(); now(); }
}
const jumpTo = (i) => P.pair ? start(P.pair[i].id, P.pair[i].start, "transition", i, P.pair) : playRow(i);
setInterval(tick, 60);

// ---------- metronomo ----------
function metronome() {
  if (!P.click || deck().a.paused) return;
  const t = active(), a = deck().a, beat = beatLen(t), first = t.bar ?? t.first_beat ?? 0;
  const k = Math.ceil((a.currentTime - first) / beat), wait = (first + k * beat - a.currentTime) / a.playbackRate;
  if (wait > .13 || k === P.clicked) return; P.clicked = k;
  const o = P.ctx.createOscillator(), g = P.ctx.createGain(), at = P.ctx.currentTime + wait;
  o.frequency.value = ((k % 4) + 4) % 4 === 0 ? 1900 : 1250; g.gain.setValueAtTime(.5, at); g.gain.exponentialRampToValueAtTime(.001, at + .05);
  o.connect(g).connect(P.master); o.start(at); o.stop(at + .06);
}

// ---------- scheda in basso ----------
/** Niente in ascolto (la canzone e finita nel cestino): il lettore torna vuoto. */
function blank() {
  $("p-title").textContent = say("Nessun brano"); $("p-sub").textContent = say("Premi play su un brano per ascoltarlo"); $("p-time").textContent = $("p-dur").textContent = "0:00";
  $("p-cover").removeAttribute("src"); $("p-cover").hidden = true; P.wave = null; drawWave($("p-wave"), null);
  $("p-in").disabled = $("p-out").disabled = $("p-grid").disabled = $("p-match").disabled = true; if ($("grid").open) $("grid").close(); mark();
}
async function now() {
  const t = active(); if (!t) return blank();
  const mix = P.mode !== "single" && P.index >= 0;
  $("p-title").textContent = t.title;
  $("p-sub").textContent = [P.mode === "transition" ? say("Anteprima del passaggio") : mix ? say("Brano {n} di {m}", { n: P.index + 1, m: S.rows.length }) : t.artist, num(t.bpm) + " BPM", t.camelot].filter(Boolean).join(", ");
  $("p-dur").textContent = clock(t.duration);
  $("p-in").disabled = $("p-out").disabled = !(mix && !P.pair && S.rows[P.index]?.id === t.id);
  $("p-grid").disabled = $("p-match").disabled = false;
  $("p-cover").onerror = () => ($("p-cover").hidden = true); $("p-cover").onload = () => ($("p-cover").hidden = false);
  $("p-cover").src = `/cover/${t.id}?k=${TOKEN}`;
  mark(); if ($("grid").open) drawGrid();
  const w = await wave(t.id); if (active()?.id === t.id) P.wave = w;
}
function mark() {
  // Se la scaletta e stata riordinata mentre suona, si ritrova il brano in ascolto.
  if (P.ctx && P.mode === "mix" && !P.pair && !P.fade && S.rows[P.index]?.id !== deck()?.id) {
    const near = S.rows.map((r, k) => k).filter((k) => S.rows[k].id === deck()?.id).sort((a, b) => Math.abs(a - P.index) - Math.abs(b - P.index))[0];
    if (near !== undefined) { P.index = near; P.orphan = false; } else if (!P.orphan) { P.index--; P.orphan = true; }      // tolto mentre suona: dopo viene la riga che ha preso il suo posto
  }
  $("p-in").disabled = $("p-out").disabled = !(P.ctx && P.mode !== "single" && !P.pair && deck()?.id && S.rows[P.index]?.id === deck().id);
  const i = P.ctx && P.mode !== "single" && !P.pair ? P.index : -1;
  [...$("rows").children].forEach((n, k) => n.classList.toggle("playing", k === i && S.rows[k]?.id === deck()?.id));
  const on = P.decks.length && !deck().a.paused ? deck().id : ""; for (const n of document.querySelectorAll(".art[data-id]")) n.classList.toggle("on", n.dataset.id === String(on));
  const pair = pairOn(); for (const n of document.querySelectorAll("[data-pair]")) { const hot = n.dataset.pair === pair; if (hot !== (n.dataset.mark === "stop")) { n.dataset.mark = hot ? "stop" : "head"; n.textContent = hot ? say("Ferma") : say("Ascolta passaggio"); } }
}
function detail(id) {
  if (!P.details.has(id)) {
    if (P.details.size > 8) P.details.delete(P.details.keys().next().value);
    const box = { data: null }; P.details.set(id, box);
    fetch(`/detail/${id}?k=${TOKEN}`).then(async (r) => { if (r.status === 200) box.data = new Uint8Array(await r.arrayBuffer()); }).catch(() => {});
  }
  return P.details.get(id).data;
}
function drawLane(g, y, h, w, id, pos, rate, dim) {
  const t = T(id), d = detail(id), scale = 92, mid = w * .38, at = (x) => pos + (x - mid) / scale * rate;
  if (d) for (const [band, size] of [[0, 1], [1, .7], [2, .4]]) {
    g.fillStyle = BAND[band]; g.globalAlpha = dim ? .5 : .6;
    for (let x = 0; x < w; x += 2) {
      if (!dim && x >= mid) g.globalAlpha = 1;
      const i = Math.floor(at(x) * 100) * 3; if (i < 0 || i + 2 >= d.length) continue;
      const v = d[i + band] / 255 * h * size; g.fillRect(x, y + (h - v) / 2, 1.6, v);
    }
  }
  if (!t.bpm) return;
  const beat = beatLen(t), first = t.bar ?? t.first_beat ?? 0, phrase = t.phrase ?? first;
  for (let k = Math.ceil((at(0) - first) / beat); first + k * beat < at(w); k++) {
    const time = first + k * beat; if (time < 0) continue;
    const x = mid + (time - pos) / rate * scale, bar = ((k % 4) + 4) % 4 === 0, start16 = Math.abs(wrap((time - phrase) / beat, 16)) < .1;
    g.globalAlpha = bar ? .9 : .28; g.fillStyle = BAND[start16 ? 3 : 2]; g.fillRect(x, y + (bar ? 0 : h * .3), bar ? 1.5 : 1, bar ? h : h * .4);
  }
  g.globalAlpha = 1; g.font = "600 12px Bahnschrift, sans-serif";
  for (const [time, kind] of t.cues || []) if (kind === "drop") { const x = mid + (time - pos) / rate * scale; if (x > -30 && x < w) { g.fillStyle = BAND[2]; g.fillRect(x - 1, y, 3, h); g.fillRect(x, y, 40, 15); g.fillStyle = BAND[4]; g.fillText("DROP", x + 5, y + 12); } }
  for (const [time, , n, name, color] of t.hot || []) { const x = mid + (time - pos) / rate * scale, text = [n < 0 ? "" : "ABCDEFGH"[n], name].filter(Boolean).join(" ") || "CUE", long = g.measureText(text).width + 10; if (x > -long && x < w) { g.fillStyle = color || BAND[3]; g.fillRect(x - 1, y, 2, h); g.fillRect(x, y + h - 15, long, 15); g.fillStyle = color && parseInt(color.slice(1, 3), 16) * .3 + parseInt(color.slice(3, 5), 16) * .59 + parseInt(color.slice(5), 16) * .11 < 110 ? "#fff" : "#000"; g.fillText(text, x + 5, y + h - 3); } }
}
function drawZoom() {
  const c = $("p-zoom"), w = c.clientWidth, h = c.clientHeight, dpr = devicePixelRatio || 1; if (!w || !h) return;
  if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
  const a = deck(), pos = a.a.currentTime, r = queue()[P.index], n = P.mode !== "single" && r?.id === a.id && !P.stopAt ? queue()[P.index + 1] : null, lane = (h - 4) / 2; let p, rate;
  if (n) {
    if (P.fade?.t0) { p = P.fade.b.a.currentTime; rate = P.fade.b.a.playbackRate; }
    else { const m = match(T(r.id).bpm, T(n.id).bpm); rate = m.sync ? m.ratio : 1; p = n.start - (r.end - r.fade - pos) / a.a.playbackRate * rate; }
  }
  const both = n && p + w * .62 / 92 * rate > 0;             // il prossimo prende la sua corsia solo quando entra nella vista
  drawLane(g, 0, both ? lane : h, w, a.id, pos, a.a.playbackRate);
  if (both) {
    drawLane(g, lane + 4, lane, w, n.id, p, rate, !P.fade?.t0);
  }
  g.globalAlpha = 1; g.fillStyle = BAND[2]; g.fillRect(w * .38 - 1, 0, 2, h);
}
let shownPlaying = null, drawn = "";
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => recolor());
/** Colori cambiati, da Windows o dalle impostazioni: anche onde e grafico si ridisegnano. */
function recolor() { BAND = colors(); tones.clear(); drawn = ""; document.querySelectorAll("canvas.fox").forEach((c) => drawFox(c)); drawEq(); paint(); }
/** Fermo non ridisegna niente: guarda quattro volte al secondo se qualcosa e cambiato. */
function frame() {
  const t = active(), playing = !!P.ctx && P.decks.some((d) => !d.a.paused);
  playing ? requestAnimationFrame(frame) : setTimeout(() => requestAnimationFrame(frame), 250);
  if (playing !== shownPlaying) { shownPlaying = playing; $("p-play").replaceChildren(icon(playing ? "pause" : "play")); mark(); $("p-play").setAttribute("aria-label", playing ? say("Pausa") : say("Riproduci")); }
  $("p-zoom").hidden = !t || !S.zoom; $("player").classList.toggle("idle", !t);
  dance(playing && t ? deck().a.currentTime : null, t); if (!t) return;
  const pos = deck().a.currentTime, r = P.mode !== "single" ? queue()[P.index] : null, mineRow = r?.id === t.id;
  const sign = playing ? "" : [t.id, pos, !!P.wave, !!detail(t.id), $("p-wave").clientWidth, r?.start, r?.end, t.bpm, t.bar, t.first_beat, P.index].join(); if (sign && sign === drawn) return; drawn = sign;
  if (S.zoom) drawZoom();
  $("p-time").textContent = clock(pos);
  drawWave($("p-wave"), P.wave, { duration: t.duration, pos, start: mineRow ? r.start : 0, end: mineRow ? r.end : t.duration, cues: t.cues, hot: t.hot });
  P.an.getByteFrequencyData(P.bins ||= new Uint8Array(P.an.frequencyBinCount)); drawEq(P.bins); headAt();
}
/** Lo spettro come una fila di led: bassi, medi e acuti con i colori delle onde. */
function drawEq(bins) {
  const c = $("p-eq"), n = 30, rows = 8, step = 4, g = pen(c, n * step, rows * step);
  for (let i = 0; i < n; i++) {
    let m = 0; if (bins) { const f = (x) => Math.round(35 * Math.pow(460, x / n) / (P.ctx.sampleRate / 2) * bins.length); for (let j = f(i); j <= Math.max(f(i), f(i + 1) - 1); j++) m = Math.max(m, bins[j] || 0); }
    const lit = Math.round(m / 255 * rows); for (let k = 0; k < rows; k++) { g.fillStyle = BAND[k >= lit ? 5 : i < 9 ? 6 : i < 20 ? 1 : 2]; g.fillRect(i * step, (rows - 1 - k) * step + 1, step - 1.5, step - 1.5); }
  }
}
drawEq();
function toggle() {
  if (!P.ctx || !deck().id) { if (S.rows.length) playRow(0); return; }
  if (P.done && P.mode === "mix" && S.rows[P.index]?.id === deck().id && !sounding()) { playRow(P.index); return; }
  free.pause(); V.a.pause(); audio(); const on = P.decks.filter((d) => !d.a.paused);
  if (on.length) { P.paused = on; on.forEach((d) => d.a.pause()); P.ctx.suspend(); }
  else { P.ctx.resume(); (P.paused?.length ? P.paused : [deck()]).forEach((d) => d.a.play().catch((e) => e.name !== "AbortError" && toast(say("File non riproducibile"), true))); P.paused = null; }
  mark();
}
function jump(d) {
  if (!P.ctx || !deck().id) return; learn(d > 0);
  if (P.mode === "single" || P.pair || !S.rows[P.index + d]) { deck().a.currentTime = d < 0 ? 0 : Math.max(0, deck().a.duration - .1); return; }
  playRow(P.index + d);
}
function seek(sec) { if (P.ctx && deck().id && !P.fade) dropLayer(), P.done = false, deck().a.currentTime = Math.max(0, deck().a.currentTime + sec); }
function setEdge(which) {
  const r = S.rows[P.index], t = active(); if (!r || !t || r.id !== t.id || P.pair) return;
  // Si aggancia alla battuta piu vicina, cosi il passaggio resta a tempo.
  const bar = 4 * beatLen(t), first = t.bar ?? 0, pos = deck().a.currentTime, at = Math.max(0, Math.min(t.duration, first + Math.round((pos - first) / bar) * bar));
  if (which === "start" ? at > r.end - 5 : at < r.start + 5) { toast(say("Tra il punto di entrata e quello di uscita servono almeno 5 secondi."), true); return; }
  return change(() => { r[which] = +at.toFixed(3); r.custom = true; }).then(() => toast(which === "start" ? say("Punto di entrata impostato") : say("Punto di uscita impostato")));
}

// ---------- correzione di BPM, griglia e tonalità ----------
async function fix(id, body) {
  const { track } = await api("edit", { id, changes: {}, ...body }); Object.assign(T(id), track, { hay: undefined });
  const typing = document.activeElement; if (!$("tab-lib").hidden && !($("lib").contains(typing) && typing.matches("input") && typing.was !== undefined && typing.value !== typing.was)) drawLib(); if ($("grid").open) drawGrid();
  if (S.rows.some((r) => r.id === id)) await refresh(); if (active()?.id === id) now(); return track;
}
function tapped() {
  const list = P.taps; if (list.length < 4) return 0;
  const n = list.length, mx = (n - 1) / 2, my = list.reduce((a, b) => a + b, 0) / n;
  let up = 0, down = 0; list.forEach((y, x) => { up += (x - mx) * (y - my); down += (x - mx) ** 2; });
  return 60 / (up / down);
}
function tap() {
  const t = active(); if (!t) return; const playing = !deck().a.paused, at = playing ? deck().a.currentTime : performance.now() / 1000;
  if (P.taps.length && (at - P.taps.at(-1) > 2.5 || at < P.taps.at(-1))) P.taps = [];
  P.taps.push(at); if (P.taps.length > 32) P.taps.shift(); drawGrid();
}
function drawGrid() {
  const t = active(); if (!t) return; const bpm = tapped(), id = t.id, beat = beatLen(t);
  const pick = (v, label) => el("button", { type: "button", onclick: guard((e) => busy(e.currentTarget, () => fix(id, { changes: { bpm: v } }))) }, label || num(v));
  const keep = (kids) => $("grid-body").replaceChildren(...kids);
  keep([
    el("p", { class: "muted" }, t.title),
    el("div", { class: "row" }, el("span", {}, "BPM"), el("span", { class: "unit" }, el("input", { type: "number", min: 0, max: 10000, step: .01, value: t.bpm, "aria-label": "BPM", onchange: guard((e) => +e.target.value > 0 && fix(id, { changes: { bpm: +e.target.value } })) }), pick(t.bpm / 2, "½"), pick(t.bpm * 2, "×2"))),
    t.bpm_alts?.length ? el("div", { class: "row" }, el("span", {}, say("Alternative")), el("span", { class: "unit" }, ...t.bpm_alts.map((v) => pick(v)))) : "",
    t.bpm_parts?.length ? el("p", { class: "hint" }, say("BPM variabile: {list}", { list: t.bpm_parts.map(([s, v]) => say("{bpm} da {time}", { bpm: num(v), time: clock(s) })).join(", ") })) : "",
    el("div", { class: "row" }, el("button", { type: "button", id: "tap", title: say("Tasto T"), onclick: tap }, say("Tap tempo")), el("span", { class: "muted" }, P.taps.length ? P.taps.length < 4 ? say("{n} tap…", { n: P.taps.length }) : `${num(bpm)} BPM` : say("a tempo con la musica")),
      bpm ? el("button", { type: "button", class: "main", onclick: guard((e) => busy(e.currentTarget, async () => { P.taps = []; await fix(id, { changes: { bpm }, tap: true }); toast(say("BPM aggiornato")); })) }, say("Usa")) : ""),
    el("label", { class: "check" }, el("input", { type: "checkbox", checked: P.click, onchange: (e) => { P.click = e.target.checked; P.clicked = null; } }), say("Metronomo")),
    el("div", { class: "row" }, el("span", {}, say("Sposta beatgrid")), el("span", { class: "unit" }, ...[[-.01, "−10 ms"], [.01, "+10 ms"]].map(([s, l]) => el("button", { type: "button", onclick: guard(() => fix(id, { changes: { shift: s } })) }, l)))),
    el("div", { class: "row" }, el("span", {}, say("Primo battito")), el("span", { class: "unit" }, ...[[-beat, say("◀ battito")], [beat, say("battito ▶")]].map(([s, l]) => el("button", { type: "button", onclick: guard(() => fix(id, { changes: { shift: s, only_bar: true } })) }, l)))),
    el("div", { class: "row" }, el("span", {}, say("Tonalità")), el("span", { class: "unit" }, el("select", { "aria-label": say("Tonalità"), onchange: guard((e) => fix(id, { changes: { camelot: e.target.value } })) }, ...KEYS.map((k) => el("option", { value: k, selected: k === t.camelot }, k))), ...(t.key_alts || []).filter((k) => k !== t.camelot).slice(0, 2).map((k) => el("button", { type: "button", title: say("Tonalità alternativa"), onclick: guard(() => fix(id, { changes: { camelot: k } })) }, k)))),
    t.fixed_bpm || t.fixed_key ? el("button", { type: "button", class: "link", onclick: guard(() => fix(id, { reset: true })) }, say("Ripristina valori analizzati")) : "",
  ].filter(Boolean));
}
