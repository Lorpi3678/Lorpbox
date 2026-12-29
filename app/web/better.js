"use strict";
// ---------- negozi ----------
const SHOP = { beatport: "Beatport", bandcamp: "Bandcamp", traxsource: "Traxsource", qobuz: "Qobuz", apple: "Apple Music", booth: "Booth" };
/** Il brano si scarica da qui; i negozi compaiono solo se li accendi nelle impostazioni, e si aprono nel browser. */
const stores = (q, list) => S.settings.paid ? list.filter((s) => SHOP[s]).map((s) => el("button", { type: "button", onclick: guard(() => api("link", { shop: s, query: q })) }, SHOP[s])) : [];
const shops = (song, list = ["bandcamp", "beatport"]) => el("div", { class: "shops" }, getButton(song), ...stores(`${song.artist} ${song.title}`.trim(), list));
/** I negozi giusti per il genere di una cartella tua: "House & Disco" va su Traxsource, "J-Core" su Booth. */
function shopsFor(genre) {
  const words = new Set(plain(genre).split(/[^a-z0-9]+/).filter((w) => w.length > 2));
  const near = S.catalogue.map((f) => [Math.max(...[f.family, ...f.genres.map((g) => g.name)].map((n) => plain(n) === plain(genre) ? 99 : plain(n).split(/[^a-z0-9]+/).filter((w) => words.has(w)).length)), f]).sort((a, b) => b[0] - a[0])[0];
  return [...new Set([...(near && near[0] ? near[1].shops : ["beatport", "bandcamp"]), "qobuz"])];
}
const euro = (v) => decimal(v.toFixed(2)) + " €";

// ---------- migliora la qualità ----------
const improvable = (t) => !t.is_fx && !t.is_base && !t.guest && !t.error && ["media", "bassa"].includes(t.quality);
const B = { id: null, timer: 0, seen: "", found: [], all: false, files: "" };
const hz = (t) => `${num(t.cutoff / 1000)} kHz`;
function offerText(t) {
  const o = S.settings.paid && S.offers[t.id]; if (!o) return "";
  return o.same ? (o.price ? euro(o.price) : say("trovato")) : o.other ? say("altre versioni") : say("non in catalogo");
}
/** Cella "Qualità" della libreria. */
function qualityCell(t) {
  const found = B.found.some((r) => r.id === t.id);
  return el("td", { class: "q-" + t.quality, title: say("{n} kbps dichiarati, frequenze fino a {hz}", { n: t.bitrate, hz: hz(t) }) }, say(t.quality),
    t.inflated && el("span", { class: "doubt", title: say("Dichiarato {what}, ricodificato da una qualità inferiore", { what: t.bitrate > 320 ? "lossless" : t.bitrate + " kbps" }) }, say(" ricodificato")),
    (improvable(t) || t.instead_of) && el("div", { class: "improve" }, improvable(t) && el("button", { type: "button", class: found ? "main" : t.nofree ? "tried" : "", title: found ? say("Copia di qualità superiore disponibile") : t.nofree ? say("Nessuna copia migliore trovata: apri per cercare di nuovo") : say("Cerca una copia migliore"), onclick: () => openBetter(t.id) }, found ? say("Sostituisci") : t.nofree ? say("Già cercato") : say("Migliora qualità")), improvable(t) && !found && offerText(t) && el("small", {}, offerText(t)),
      t.instead_of && el("small", { class: "good", title: say("Originale: {name}", { name: t.was }) }, say("migliorato")), t.instead_of && el("button", { type: "button", class: "link", "data-mark": "undo", title: say("Ripristina il file originale ({name})", { name: t.was }), onclick: guard(() => goBack(t)) }, say("ripristina originale"))));
}
/** Un brano e stato migliorato da solo: scaletta, annulla, lettore e finestre aperte passano al file nuovo. */
function follow() {
  const next = new Map([...S.tracks.values()].filter((t) => t.instead_of).map((t) => [t.instead_of, t])), now = (id) => !T(id) && next.get(id);
  const rows = (list) => list.map((r) => { const t = now(r.id); if (!t) return r; const go = (v) => typeof v === "number" ? Math.max(0, v + (t.shift || 0)) : v; return { ...r, id: t.id, start: go(r.start), end: go(r.end) }; });
  if (!next.size) return; S.rows = rows(S.rows); S.history = S.history.map((h) => JSON.stringify(rows(JSON.parse(h)))); S.excluded = S.excluded.map((id) => now(id)?.id || id);
  for (const d of P.decks) { const t = now(d.id); if (!t) continue; const at = d.a.currentTime + (t.shift || 0); d.id = t.id; d.old = true; if (d.a.paused) cue(d, t.id, at).catch(() => {}); }
  if (now(M.id)) M.id = now(M.id).id; if (now(B.id)) { B.id = now(B.id).id; if ($("better").open) openBetter(B.id); } for (const b of G.made) if (now(b.song)) b.song = now(b.song).id; if (now(G.song)) G.song = now(G.song).id;
}
/** Dopo uno scambio di file: bozza e scalette arrivano gia aggiornate dal server. */
async function swapped(work) {
  clearTimeout(draftTimer); if (S.rows.length) await api("draft", draft());
  try { await work(); } finally { S.history = []; await load(true); }
  let emptied = false; for (const d of P.decks) if (d.id && !T(d.id)) { emptied = true; d.a.pause(); d.a.removeAttribute("src"); d.id = null; P.mode = null; P.index = -1; P.pair = P.fade = null; }
  if (emptied) now();
  if (M.id && !T(M.id)) { M.id = null; M.rows = []; }
}
async function goBack(t) { await swapped(() => api("restore", { id: t.id })); toast(say("{title}: originale ripristinato", { title: t.title })); }

function openBetter(id) {
  const t = T(id); B.id = id; B.seen = ""; B.files = "";
  const line = say("{format} {n} kbps, frequenze fino a {hz}", { format: t.ext.toUpperCase(), n: t.bitrate, hz: hz(t) });
  $("b-head").replaceChildren(el("b", {}, (t.artist ? t.artist + " – " : "") + t.title), el("span", { class: "muted" }, say("{time}, {line}. Riferimento per una buona qualità: 19 kHz.", { time: clock(t.duration), line })));
  $("b-paid").hidden = !S.settings.paid; $("b-next").hidden = !toImprove().some((x) => x.id !== id); drawSearch();
  $("b-offers").replaceChildren(el("p", { class: "muted" }, say("Ricerca della stessa versione…"))); $("b-files").replaceChildren();
  $("b-shops").replaceChildren(el("div", { class: "shops" }, ...stores(`${t.artist} ${t.title}`.trim(), shopsFor(t.genre))));
  $("b-pick").hidden = !S.desktop; if (!$("better").open) $("better").showModal();
  if (S.settings.paid) loadOffers(id); loadFiles(id); clearInterval(B.timer); B.timer = setInterval(() => ($("better").open ? loadFiles(B.id) : clearInterval(B.timer)), 5000);
}
const loadOffers = guard(async (id) => {
  let r; try { r = await api("offers", { id }); } catch (e) { if (B.id === id) $("b-offers").replaceChildren(el("p", { class: "muted" }, e.message)); return; }
  S.offers[id] = r.short; if (B.id !== id) return; const t = T(id);
  $("b-offers").replaceChildren(...(r.rows.length ? r.rows.map((o) => el("div", { class: "entry" }, framed(o.cover ? el("img", { src: o.cover, alt: "", class: "cover" }) : blankCover(), ico("play", say("Ascolta l'anteprima"), () => sample(o.preview))),
    el("div", { class: "name" }, el("b", { title: o.title }, o.title), el("span", {}, `${o.artist}, ${clock(o.seconds)}`), el("span", { class: o.same ? "good" : "" }, o.same ? say("Stessa versione") : say("Versione diversa (originale: {time})", { time: clock(t.duration) }))),
    el("button", { type: "button", class: o.same ? "main" : "", onclick: guard(() => api("link", { url: o.url })) }, o.price ? say("Compra {price}", { price: euro(o.price) }) : say("Apri")))) : [el("p", { class: "muted" }, say("Non presente nel catalogo Apple, caso frequente per bootleg e flip."))]));
});
function verdict(r, t) {
  if (r.error) return ["", say("File non leggibile")]; const gap = r.seconds - t.duration;
  if (r.version === "diversa") return ["warn", say("Possibile versione diversa: verifica prima di sostituire")];
  if (!r.better) return ["warn", say("Qualità non superiore all'originale") + (r.inflated ? say(": file ricodificato da una qualità inferiore") : "")];
  if (r.version === "uguale" && r.why) return ["warn", say("Frequenze più estese, ma {why}", { why: r.why })];
  return r.version === "uguale" ? ["good", say("Stesso brano, stesso suono, qualità superiore")] : ["good", say(gap > 0 ? "Stesso brano, qualità superiore, dura {time} in più" : "Stesso brano, qualità superiore, dura {time} in meno", { time: clock(Math.abs(gap)) })];
}
async function loadFiles(id) {
  let r; try { r = await api("upgrades", { id, path: B.files }); } catch { return; } if (B.id !== id) return;
  const now = JSON.stringify(r); if (now === B.seen) return; B.seen = now; const t = T(id);
  $("b-files").replaceChildren(...(r.rows.length ? r.rows.map((f) => { const [mark, text] = verdict(f, t); return el("div", { class: "entry" }, el("div", { class: "name" }, el("b", { title: f.path }, f.name), f.error ? "" : el("span", {}, `${say("{format} {n} kbps, frequenze fino a {hz}", { format: f.ext.toUpperCase(), n: f.bitrate, hz: hz(f) })}, ${say(f.quality)}, ${mb(f.size)}`), el("span", { class: mark }, text)),
    f.error ? "" : el("div", { class: "shops" }, el("button", { type: "button", onclick: () => versus(t.id, f, false) }, say("Ascolta originale")), el("button", { type: "button", onclick: () => versus(t.id, f, true) }, say("Ascolta nuova"))),
    f.error ? "" : el("button", { type: "button", class: f.better && f.version !== "diversa" ? "main" : "", onclick: guard((e) => busy(e.currentTarget, () => replaceWith(t, f))) }, say("Sostituisci"))); })
    : [el("p", { class: "muted" }, say("Nessuna versione disponibile. Le copie trovate, o aggiunte alle cartelle monitorate, compaiono qui con il confronto."))]));
}
/** Vecchia e nuova nello stesso punto del brano: si passa dall'una all'altra senza perdere il segno. */
const V = { a: new Audio(), id: "", at: 0, off: 0 };
function versus(id, f, fresh) {
  hush(); free.pause(); const key = fresh ? "new-" + f.key : id, off = f.version === "diversa" ? 0 : f.offset;
  if (V.pair !== f.key) { V.pair = f.key; V.at = T(id).duration * .4; } else if (V.a.src) V.at = V.a.currentTime - V.off;
  if (V.id === key && !V.a.paused) { V.a.pause(); return; }
  V.id = key; V.off = fresh ? off : 0; V.a.src = `/audio/${key}?k=${TOKEN}`; V.a.volume = +$("p-vol").value; V.a.currentTime = Math.max(0, V.at + V.off); V.a.play().catch((e) => e.name !== "AbortError" && toast(say("Impossibile riprodurre il file nell'app."), true));
}
async function replaceWith(t, f) {
  if (f.version === "diversa" && !confirm(say("Possibile versione diversa dall'originale. Sostituire comunque?"))) return;
  V.a.pause(); await swapped(() => api("replace", { id: t.id, path: f.path })); $("better").close(); B.found = B.found.filter((r) => r.id !== t.id); drawFound(); toast(say("{title}: qualità migliorata", { title: t.title }));
}
/** Controlla in silenzio se tra i download c'è già qualcosa di meglio. */
async function findBetter() {
  if (B.busy) return; B.busy = true;
  try { for (let i = 0; i < 40; i++) { const { rows, left } = await api("upgrades"); B.found = rows.filter((r, k) => rows.findIndex((x) => x.id === r.id) === k); if (!left) break; } } catch { /* riprova al prossimo giro */ } finally { B.busy = false; }
  drawFound(); if (!$("tab-lib").hidden && !$("lib").contains(document.activeElement)) drawLib();
}
function drawFound() {
  const n = B.found.length; $("lib-badge").hidden = !n; $("lib-badge").textContent = n; $("found").hidden = !n; if (!n) return;
  $("found").replaceChildren(el("span", {}, many(n, "Copia migliore disponibile per “{title}”.", "Copie migliori disponibili per {n} brani.", { title: T(B.found[0].id)?.title })), el("span", { class: "grow" }),
    el("button", { type: "button", onclick: () => { $("q").value = ""; S.libGenre = ""; $("lib-show").value = "ready"; drawGenres(); drawLib(); } }, say("Mostra")),
    el("button", { type: "button", class: "main", onclick: guard((e) => busy(e.currentTarget, async () => { let done = 0; await swapped(async () => { for (const r of [...B.found]) { await api("replace", { id: r.id, path: r.path }); B.found = B.found.filter((x) => x !== r); done++; } }).finally(drawFound); toast(many(done, "1 brano sostituito", "{n} brani sostituiti")); })) }, n === 1 ? say("Sostituisci") : say("Sostituisci tutti")));
}
/** Migliora da solo tutti quelli che vedi: vanno in coda, e chi non ha niente di meglio resta com'e. */
const searchAll = guard(async (e) => {
  const b = e.currentTarget;                                   // dopo un'attesa currentTarget non c'e piu
  const ids = libList().filter((t) => improvable(t) && !t.nofree).map((t) => t.id); if (!ids.length) { toast(say("Ricerca già eseguita per tutti i brani.")); return; }
  if (!S.settings.auto_better) S.settings = (await api("settings", { auto_better: true })).settings;
  const { added } = await busy(b, () => api("grab-better", { ids })); poll(); toastDo(added ? many(added, "Ricerca di copie migliori avviata per 1 brano", "Ricerca di copie migliori avviata per {n} brani") : say("Già in coda"), say("Mostra"), () => { tab("get"); part("queue"); });
});
function drawLow() {
  const left = ["low", "songs", "new"].includes($("lib-show").value) ? libList().filter((t) => improvable(t) && !t.nofree).length : 0;
  $("low-all").hidden = !left; $("low-all").textContent = say("Migliora qualità ({n})", { n: left }); $("low-all").title = say("Cerca una copia migliore di ogni brano e lo sostituisce solo se il suono è identico. Gli originali vengono conservati.");
}

/** Quelli ancora da cercare: chi e gia stato cercato senza successo non torna. */
const toImprove = () => libList().filter((t) => improvable(t) && (!t.nofree || t.id === B.id));
/** Passa al prossimo brano da migliorare, nell'ordine in cui li vedi in libreria. */
function nextBetter() {
  const list = toImprove(), next = list[(list.findIndex((t) => t.id === B.id) + 1) % list.length]; V.a.pause();
  if (!next || next.id === B.id) { toast(say("Nessun altro brano da cercare.")); return; } openBetter(next.id);
}

/** A che punto e la ricerca di una copia migliore per il brano aperto. */
function drawSearch() {
  const t = T(B.id); if (!t) return; const i = Q.rows.find((r) => r.better === B.id || r.new === B.id), working = i && WORKING.includes(i.state), sign = JSON.stringify([B.id, i && [i.state, i.progress, i.note], t.nofree]);
  if (B.sign === sign && $("b-search").childElementCount) return; B.sign = sign; if (i?.state === "fatto" && B.done !== i.key) { B.done = i.key; B.seen = ""; loadFiles(B.id); }
  const go = guard(async (e) => { await busy(e.currentTarget, () => api("grab-better", { ids: [t.id] })); await poll(); });
  $("b-search").replaceChildren(...(working ? [stateOf(i), el("button", { type: "button", onclick: () => act(i.key, "stop") }, say("Interrompi"))]
    : [el("button", { type: "button", class: "main", onclick: go }, i || t.nofree ? say("Cerca di nuovo") : say("Cerca una copia migliore")), el("span", { class: "muted" }, i?.note || (t.nofree ? say("Ricerca già eseguita: nessuna copia migliore.") : S.settings.auto_better ? say("Cerca su YouTube, YouTube Music e SoundCloud e confronta forma d'onda e spettro. Se il suono è identico e la qualità superiore, sostituisce il brano.") : say("Cerca su YouTube, YouTube Music e SoundCloud una copia di qualità superiore, da confermare.")))]));
}

// ---------- anteprime ----------
let sampleSrc = "";
function sample(src) {
  if (!src) { toast(say("Anteprima non disponibile.")); return; }
  hush(); V.a.pause(); dropLayer();
  if (sampleSrc === src && !free.paused) { free.pause(); return; }
  if (sampleSrc !== src) { sampleSrc = src; free.src = src; } free.volume = +$("p-vol").value; free.play().catch((e) => e.name !== "AbortError" && toast(say("Anteprima non disponibile."), true));
}
