"use strict";
// ---------- basi con dj-claude ----------
const G = { styles: [], ready: null, song: null, made: [], layer: null };
const songName = (t) => `${t.artist ? t.artist + " – " : ""}${t.title}`;
async function openBases() {
  if (G.ready === null) {
    const r = await (G.wait ||= api("bases").catch((e) => { G.wait = null; throw e; })); if (G.ready !== null) return; G.ready = r.ready; G.styles = r.styles; $("g-none").hidden = r.ready; $("g-form").hidden = !r.ready;
    const families = [...new Set(r.styles.map((s) => s.family))];
    $("g-style").replaceChildren(...families.map((f) => el("optgroup", { label: f === "dj-claude" ? say("Stili originali di dj-claude") : genreName(f) }, ...r.styles.filter((s) => s.family === f).map((s) => el("option", { value: s.id }, genreName(s.name)))))); fromStyle();
  }
  $("g-songs").replaceChildren(...[...S.tracks.values()].filter((t) => !t.is_fx && !t.is_base && !t.error && t.bpm).map((t) => el("option", { value: songName(t) })));
  drawBases();
}
function fromStyle() { const s = G.styles.find((x) => x.id === $("g-style").value); if (s && !G.song) $("g-bpm").value = s.bpm; }
/** BPM e tonalita del brano; lo stile piu vicino al suo genere, che resta cambiabile. */
function fromSong(t) {
  G.song = t?.id || null; if (!t) { fromStyle(); drawBases(); return; }
  $("g-song").value = songName(t); $("g-bpm").value = +t.bpm.toFixed(2); $("g-key").value = t.camelot || "";
  const words = plain(t.genre).split(/[^a-z0-9]+/).filter((w) => w.length > 3), own = G.styles.filter((s) => s.family !== "dj-claude");
  const best = own.map((s) => [words.filter((w) => plain(s.name).includes(w)).length * 100 - Math.abs(s.bpm - t.bpm), s]).sort((a, b) => b[0] - a[0])[0]; if (best) $("g-style").value = best[1].id;
  drawBases();
}
async function baseFor(id) { tab("base"); await openBases(); fromSong(T(id)); }
const makeBase = guard(async () => {
  const parts = [...document.querySelectorAll("#g-parts input:checked")].map((x) => x.value);
  const b = await busy($("g-go"), () => api("base", { style: $("g-style").value, code: $("g-code").value, bpm: parseFloat(String($("g-bpm").value).replace(",", ".")), camelot: $("g-key").value.trim(), bars: +$("g-bars").value, shape: $("g-shape").value, parts }));
  G.made.unshift({ ...b, song: G.song }); G.made.length = Math.min(G.made.length, 12); drawBases(); hearBase(G.made[0]);
});
const baseUrl = (b) => `/audio/base-${b.key}?k=${TOKEN}`;
function hearBase(b) { dropLayer(); sample(baseUrl(b)); }
function dropLayer() { if (G.layer) { try { G.layer.stop(); } catch { /* gia ferma */ } G.layer.disconnect(); G.layer = null; } }
/** La base gira in tondo sopra il brano, agganciata alla sua prima battuta. */
const overSong = guard(async (b) => {
  const t = T(b.song); if (!t) return; audio(); free.pause(); dropLayer();
  const sound = await P.ctx.decodeAudioData(await (await fetch(baseUrl(b))).arrayBuffer());
  const bar = 240 / b.bpm, first = t.bar ?? t.first_beat ?? 0; await start(t.id, first + Math.max(0, Math.floor((t.duration * .3) / bar)) * bar, "single", -1, null, true);
  const d = deck(); for (let i = 0; i < 40 && d.a.currentTime <= first; i++) await new Promise((r) => setTimeout(r, 25)); await new Promise((r) => setTimeout(r, 150));
  const src = P.ctx.createBufferSource(), vol = P.ctx.createGain(); vol.gain.value = .55; src.buffer = sound; src.loop = true; src.loopEnd = b.seconds; src.connect(vol).connect(P.an);
  const when = P.ctx.currentTime + .06, at = (((d.a.currentTime + .06 - first) % b.seconds) + b.seconds) % b.seconds; dropLayer(); if (d.id !== t.id || d.a.paused) return; src.start(when, at); G.layer = src; d.a.addEventListener("ended", dropLayer, { once: true });
});
const saveBase = guard(async (b, button) => { const { id } = await busy(button, () => api("base-save", { key: b.key })); b.saved = id; await load(); drawBases(); toast(say("Salvato in libreria, genere “Basi dj-claude”")); });
function drawBases() {
  $("g-list").replaceChildren(...(G.made.length ? G.made.map((b) => el("div", { class: "entry" }, framed(blankCover(), ico("play", say("Ascolta loop"), () => hearBase(b))),
    el("div", { class: "name" }, el("b", {}, b.title), el("span", {}, `${clock(b.seconds)}, MP3 320`)),
    T(b.song) && el("button", { type: "button", title: say("Riproduce il loop in sincronia con “{title}”", { title: T(b.song).title }), onclick: (e) => busy(e.currentTarget, () => overSong(b)) }, say("Ascolta con il brano")),
    b.saved && T(b.saved) ? el("button", { type: "button", onclick: guard(async () => { await change(() => S.rows.push({ id: b.saved })); toast(say("Aggiunto alla scaletta")); }) }, say("Aggiungi alla scaletta")) : el("button", { type: "button", class: "main", onclick: (e) => saveBase(b, e.currentTarget) }, say("Salva in libreria"))))
    : [nothing(say("Nessun loop"), say("Seleziona un brano per creare un loop con gli stessi BPM e la stessa tonalità, da usare come intro, outro o in sovrapposizione."))]));
}
