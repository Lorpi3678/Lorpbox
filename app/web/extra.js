"use strict";
// ---------- avviso con un pulsante ----------
function toastDo(text, label, fn) {
  toast(text); const t = $("toast"); t.append(" ", el("button", { type: "button", class: "link", onclick: () => { t.className = ""; fn(); } }, label));
  t.classList.add("act"); clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = ""), 8000);
}
// ---------- cestino ----------
const kg = (b) => b >= 1e9 ? mb(b) : num(b / 1e6) + " MB";
const quiet = () => { free.pause(); free.removeAttribute("src"); free.load(); sampleSrc = null; };
/** Il lettore lascia andare il file: Windows non sposta quello che è in uso. */
function letGo(id) {
  quiet(); dropLayer(); V.a.pause(); if (V.a.src.includes(id)) { V.a.removeAttribute("src"); V.a.load(); }
  if (!P.decks.some((d) => d.id === id)) return;
  if (!P.fade && deck().id !== id) { for (const d of P.decks) if (d.id === id) { d.id = null; d.a.removeAttribute("src"); d.a.load(); } return; }      // e solo caricato: la musica continua
  Object.assign(P, { fade: null, glide: null, pair: null, index: -1, paused: null });
  for (const d of P.decks) { d.a.pause(); if (d.id === id) { d.id = null; d.a.removeAttribute("src"); d.a.load(); } }
  now();
}
const toTrash = guard(async (id, button) => {
  const t = T(id), used = S.rows.some((r) => r.id === id); letGo(id);
  const r = await busy(button, () => api("trash-put", { id }));
  if (used) { remember(); S.rows = S.rows.filter((x) => x.id !== id); saveDraft(); }
  await load(); loadDownloads().catch(() => {});
  toastDo(`${say("Nel cestino: {title}", { title: t.title })}${r.count > 1 ? ` (${say("{n} file", { n: r.count })})` : ""}${used ? say(", rimosso anche dalla scaletta") : ""}`, say("Annulla"), guard(() => fromTrash(r.key)));
});
async function fromTrash(key) {
  quiet(); const { title } = await api("trash-restore", { key }); await load(); if ($("trash").open) await drawTrash(); toast(say("Di nuovo in libreria: {title}", { title }));
}
const drawTrashCount = (n) => { $("trash-open").textContent = n || ""; $("trash-open").title = n ? many(n, "Cestino: 1 brano", "Cestino: {n} brani") : say("Cestino"); };
/** L'eliminazione vera chiede sempre conferma, sul posto. */
function sure(box, question, keys) {
  const before = [...box.childNodes];
  box.replaceChildren(el("span", { class: "q-bassa" }, question), el("button", { type: "button", class: "danger", onclick: guard(async (e) => { quiet(); await busy(e.currentTarget, () => api("trash-erase", { keys })); await load(); await drawTrash(); toast(many(keys.length, "Brano eliminato definitivamente", "{n} brani eliminati definitivamente")); }) }, say("Sì, elimina")),
    el("button", { type: "button", onclick: () => box.replaceChildren(...before) }, say("No, annulla")));
}
async function drawTrash() {
  const { rows, days } = await api("trash"), total = rows.reduce((s, r) => s + r.size, 0); drawTrashCount(rows.length);
  $("t-info").textContent = rows.length ? `${many(rows.length, "1 brano", "{n} brani")}, ${kg(total)}. ${say("Ogni brano viene eliminato automaticamente dopo {days} giorni.", { days })}` : say("Cestino vuoto. I brani spostati qui si possono ripristinare per {days} giorni.", { days });
  $("t-list").replaceChildren(...rows.map((r) => {
    const box = el("div", { class: "tools" }); box.append(el("button", { type: "button", onclick: guard((e) => busy(e.currentTarget, () => fromTrash(r.key))) }, say("Ripristina")), el("button", { type: "button", onclick: () => sure(box, say("L'operazione non si può annullare."), [r.key]) }, say("Elimina")));
    return el("div", { class: "entry" }, framed(blankCover(), ico("play", say("Ascolta"), () => sample(`/audio/trash-${r.key}?k=${TOKEN}`))),
      el("div", { class: "name" }, el("b", { title: r.where }, r.title), el("span", {}, `${r.artist || say("Artista sconosciuto")}, ${genreName(r.genre)}, ${kg(r.size)}${r.count > 1 ? `, ${say("{n} file", { n: r.count })}` : ""}`)),
      el("span", { class: r.days <= 5 ? "warn" : "muted" }, r.days <= 1 ? say("ultimo giorno") : say("ancora {n} giorni", { n: r.days })), box);
  }));
  const all = $("t-all"); all.replaceChildren(...(rows.length ? [el("button", { type: "button", onclick: () => sure(all, many(rows.length, "Eliminare il brano ({size})? L'operazione non si può annullare.", "Eliminare tutti i {n} brani ({size})? L'operazione non si può annullare.", { size: kg(total) }), rows.map((r) => r.key)) }, say("Svuota il cestino"))] : []));
}
// ---------- convertitore ----------
const C = { rows: [] };
const pickMedia = guard(async (e) => {
  const { rows } = await busy(e.currentTarget, () => api("media-pick")); if (!rows.length) return; C.rows.unshift(...rows.map(convRow)); $("c-list").replaceChildren(...C.rows.map((r) => r.row)); $("c-all").hidden = C.rows.filter((r) => r.go && !r.done).length < 2;
  for (const r of C.rows) if (r.go && !r.heard) { r.heard = true; r.at.textContent = say("analisi…"); const m = await api("media-measure", { key: r.key }).catch((x) => ({ error: x.message })); showMedia(r, m); }
});
function showMedia(r, m) {
  r.at.className = "dl-q " + (m.error || m.short ? "q-bassa" : "q-" + m.quality);
  r.at.textContent = m.error ? m.error : m.short ? say("file incompleto") : `${say(m.quality)}, ${num(m.cutoff / 1000)} kHz, ${clock(m.seconds)}`; if (m.error) { r.button.disabled = true; r.done = true; }
}
function convRow(f) {
  if (f.error) return { row: el("div", { class: "entry" }, el("div", { class: "name" }, el("b", {}, f.name), el("span", { class: "q-bassa" }, f.error))) };
  const field = (value, label, extra = {}) => el("input", { value, placeholder: label, "aria-label": say("{field} di {name}", { field: label, name: f.name }), ...extra });
  const artist = field(f.artist, say("Artista")), title = field(f.title, say("Titolo"), { class: "grow" }), genre = field(genreName(f.genre), genreName("To Sort"), { class: "genre", list: "all-genres" });
  const kind = el("select", { "aria-label": say("Formato") }, ...[["mp3", "MP3 320"], ["m4a", "M4A 256"], ["flac", "FLAC"], ["wav", "WAV"], ["aiff", "AIFF"]].map(([v, t]) => el("option", { value: v }, t))), at = el("span", { class: "dl-q muted" });
  const r = { key: f.key, at, done: false };
  r.button = el("button", { type: "button", class: "main", onclick: () => guard(r.go)() }, say("Converti"));
  r.go = async () => {
    const { id } = await busy(r.button, () => api("media-convert", { key: f.key, artist: artist.value, title: title.value, genre: genreValue(genre.value), format: kind.value })); r.done = true; await load();
    r.button.replaceWith(el("button", { type: "button", onclick: () => playSingle(id) }, say("Ascolta in libreria"))); toast(say("Aggiunto alla libreria: {title}", { title: T(id)?.title || title.value })); $("c-all").hidden = C.rows.filter((x) => x.go && !x.done).length < 2;
  };
  r.row = el("div", { class: "entry conv" }, framed(blankCover(), ico("play", say("Ascolta originale"), () => sample(`/audio/conv-${f.key}?k=${TOKEN}`))), el("div", { class: "name" }, el("div", { class: "row" }, artist, title, genre, kind), el("span", { class: "muted" }, `${f.name}, ${kg(f.size)}`)), at, r.button);
  return r;
}
$("trash-open").addEventListener("click", guard(async () => { await drawTrash(); $("trash").showModal(); })); $("trash").addEventListener("close", quiet);
$("c-pick").addEventListener("click", pickMedia);
$("c-all").addEventListener("click", guard((e) => busy(e.currentTarget, async () => { let bad; for (const r of [...C.rows]) if (r.go && !r.done) try { await r.go(); } catch (x) { bad ||= x; } if (bad) throw bad; })));
// ---------- aggiornamento dell'app ----------
/** Avviso nella barra quando la versione nuova e pronta, e una riga nelle impostazioni. Si installa solo da qui. */
function drawUpdate(u) {
  $("up").hidden = u.phase !== "ready"; $("up-text").textContent = say("Versione {v} pronta", { v: u.version }); $("up-news").hidden = !u.page;
  if (u.phase === "download") $("o-check-info").textContent = say("Download della versione {v}: {n}%", { v: u.version, n: u.percent });
  else if (u.phase === "ready") $("o-check-info").textContent = say("Versione {v} pronta: premi “Riavvia e aggiorna”, in basso a sinistra.", { v: u.version });
  else if ($("o-check-info").going) $("o-check-info").textContent = say("Download non riuscito: riprova.");
  $("o-check-info").going = u.phase === "download";
  if (u.news?.done) toast(say("Lorpbox aggiornato alla versione {v}", { v: u.news.done }));
  if (u.news?.error) { const text = say("Aggiornamento non riuscito: {why}", { why: u.news.error }); toast(text, true); if (u.phase !== "ready") $("o-check-info").textContent = text; }
}
$("o-check").addEventListener("click", guard((e) => busy(e.currentTarget, async () => {
  $("o-check-info").textContent = say("Ricerca…"); let u; try { u = await api("update-check"); } catch (x) { $("o-check-info").textContent = ""; throw x; }
  drawUpdate(u); if (!u.phase) $("o-check-info").textContent = say("Hai già l'ultima versione.");
})));
$("up-news").addEventListener("click", guard(() => api("update-page")));
$("up-go").addEventListener("click", guard(async (e) => {
  if (sounding() || !free.paused || !V.a.paused) { toast(say("Musica in riproduzione: fermala prima di aggiornare."), true); return; }
  const b = e.currentTarget; b.disabled = true; try { await api("update-go"); toast(say("Lorpbox si chiude, si aggiorna e si riapre da solo.")); } catch (x) { b.disabled = false; throw x; }
}));
