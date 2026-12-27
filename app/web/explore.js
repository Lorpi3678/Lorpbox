"use strict";
// ---------- scopri per genere ----------
const E = { family: 0, genre: "House", kind: "chart", ticket: 0, rows: [] };
const KINDS = [["gratis", say("Download gratuiti")], ["chart", say("Più venduti")], ["fresh", say("Nuove uscite")], ["known", say("Più ascoltati")], ["hidden", say("Poco noti")]];
const genreInfo = () => S.catalogue[E.family].genres.find((g) => g.name === E.genre);
function drawExplore() {
  if (!S.catalogue.length) return; const fam = S.catalogue[E.family], g = genreInfo();
  $("x-title").textContent = genreName(E.genre);
  $("x-family").replaceChildren(...S.catalogue.flatMap((f, i) => [el("button", { type: "button", class: "family", "aria-expanded": String(i === E.family), onclick: () => { E.family = i; E.genre = f.genres[0].name; loadExplore(); } }, genreName(f.family), el("small", {}, f.genres.length)),
    i === E.family && el("div", { class: "branch" }, ...fam.genres.map((x) => el("button", { type: "button", "aria-pressed": String(x.name === E.genre), title: say("Intervallo tipico: {a}–{b} BPM", { a: x.bpm[0], b: x.bpm[1] }), onclick: () => { E.genre = x.name; loadExplore(); } }, genreName(x.name), el("small", {}, `${x.bpm[0]}–${x.bpm[1]}`))))].filter(Boolean)));
  $("x-kind").replaceChildren(...KINDS.filter(([k]) => k !== "chart" || g.chart).map(([k, label]) => el("button", { type: "button", "aria-pressed": String(k === E.kind), onclick: () => { if (k === "gratis") { sub("free"); $("free-q").value = genreName(E.genre); guard(searchFree)(1); return; } E.kind = k; loadExplore(); } }, label)));
}
async function loadExplore() {
  if (E.kind === "chart" && !genreInfo().chart) E.kind = "known";
  drawExplore(); const mine = ++E.ticket; $("x-info").textContent = say("Ricerca…"); $("x-rows").classList.add("wait");
  try {
    const r = await api("explore", { genre: E.genre, kind: E.kind }); if (mine !== E.ticket) return; E.rows = r.rows; E.done = true;
    $("x-info").textContent = r.rows.length ? say("{n} non in libreria, {a}–{b} BPM", { n: r.rows.length, a: r.bpm[0], b: r.bpm[1] }) : say("Nessun brano nuovo. Prova un altro elenco."); $("x-want").hidden = !r.rows.length; $("x-rows").replaceChildren(...r.rows.map(exploreRow));
  } catch (e) { if (mine === E.ticket) { $("x-info").textContent = e.message; $("x-rows").replaceChildren(); $("x-want").hidden = true; } } finally { if (mine === E.ticket) $("x-rows").classList.remove("wait"); }
}
/** Le copertine che mancano si chiedono solo per le righe che stai guardando: prima ai cataloghi, poi a YouTube e SoundCloud. */
const looks = { songs: new Map(), timer: 0, busy: 0 };
const look = new IntersectionObserver((list) => {
  for (const e of list) if (e.isIntersecting) { look.unobserve(e.target); looks.songs.set(e.target, false); }
  clearTimeout(looks.timer); looks.timer = setTimeout(dress, 150);
}, { rootMargin: "150px" });
async function dress() {
  for (const n of looks.songs.keys()) if (!n.isConnected) looks.songs.delete(n);
  if (looks.busy > 1 || !looks.songs.size) return; const quick = [...looks.songs].filter(([, deep]) => !deep), deep = !quick.length, nodes = (deep ? [...looks.songs] : quick).slice(0, deep ? 3 : 10).map(([n]) => n);
  for (const n of nodes) looks.songs.delete(n); looks.busy++;
  try {
    const { covers } = await api("dress", { deep, songs: nodes.map(({ song }) => ({ title: song.title, artist: song.artist, seconds: song.seconds, kind: song.kind })) });
    nodes.forEach((n, i) => { if (covers[i]) n.replaceWith(picture(covers[i])); else if (!deep) looks.songs.set(n, true); });
  } catch { /* senza copertina la riga funziona lo stesso */ } finally { looks.busy--; dress(); }
}
const picture = (src, onerror) => el("img", { src, alt: "", class: "cover", loading: "lazy", onerror: onerror || ((e) => e.target.replaceWith(el("span", { class: "cover" }))) });
/** Copertina e ascolto di un brano che non hai. */
let hearTurn = 0;                       // conta gli ascolti chiesti: suona solo l'ultimo
function songBits(song) {
  const empty = el("span", { class: "cover" }); empty.song = song; const ask = () => look.observe(empty); if (!song.cover) ask();
  const hear = guard(async (e) => {
    const turn = ++hearTurn, b = e.currentTarget, old = song.heard && Date.now() - song.heard > 6e5 && !free.src.startsWith(song.preview);      // gli indirizzi delle anteprime scadono
    if (!song.preview || old) { b.classList.add("wait"); try { await busy(b, async () => { const { found } = await api("preview", { title: song.title, artist: song.artist, seconds: song.seconds, kind: song.kind }); song.preview = found && (found.preview || `/audio/${found.audio}?k=${TOKEN}`); song.heard = Date.now(); if (found?.cover && empty.isConnected) empty.replaceWith(picture(found.cover)); }); } finally { b.classList.remove("wait"); } }
    if (turn === hearTurn) sample(song.preview);
  });
  return framed(song.cover ? picture(song.cover, (e) => { e.target.replaceWith(empty); ask(); }) : empty, ico("play", say("Ascolta anteprima"), hear));
}
function exploreRow(r) {
  const when = r.date.length > 4 ? r.date.slice(0, 7).split("-").reverse().join("/") : r.date;
  return el("div", { class: "entry" }, songBits(r),
    el("div", { class: "name" }, el("b", { title: r.title }, r.title), el("span", {}, r.artist, r.loved ? el("i", { class: "good" }, say(", artista in libreria")) : "")),
    el("span", { class: "at" }, [{ singolo: say("singolo"), album: say("album") }[r.kind] || r.kind, when, S.settings.paid && r.price].filter(Boolean).join(", ")), shops({ title: r.title, artist: r.artist, seconds: r.seconds || 0, hint: E.genre }, S.catalogue[E.family].shops), wantButton(r.title, r.artist));
}
async function wantTop() {
  const top = E.rows.slice(0, 10); for (const r of [...top].reverse()) S.wanted = (await api("want", { title: r.title, artist: r.artist })).wanted;
  drawWanted(); toast(say("{n} brani aggiunti alla wishlist", { n: top.length }));
}

// ---------- sezioni di Scopri ----------
function sub(name) {
  document.querySelectorAll("#find-nav button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.sub === name)));
  document.querySelectorAll("#tab-find [data-part]").forEach((b) => (b.hidden = b.dataset.part !== name));
  if (name === "genre" && !E.done) loadExplore();
}
