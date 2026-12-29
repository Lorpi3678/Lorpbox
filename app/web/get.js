"use strict";
// ---------- scaricatore ----------
const Q = { rows: [], busy: false, stamp: null, stale: 0, loaded: 0, timer: 0, found: [], view: "queue" };
const WORKING = ["attesa", "cerco", "scarico", "preparo"], SITE = { youtube: "YouTube", soundcloud: "SoundCloud", spotify: "Spotify" };
const only = (text) => text.trim().split(/\s+/).every((w) => /^(https?:\/\/)?([\w-]+\.)*(youtube\.com|youtu\.be|soundcloud\.com|spotify\.com|spotify\.link|spotify\.app\.link)\/\S+$/i.test(w));
/** Mette in coda brani precisi: un titolo da un elenco dell'app, o una copia scelta tra i risultati. */
async function getSongs(songs, genre = "") {
  const r = await api("grab", { songs, genre }); poll();
  toastDo(!r.added ? say("Già in coda") : many(r.added, "In coda: {title}", "{n} brani in coda", { title: songs[0].title }), say("Mostra"), () => { tab("get"); part("queue"); }); return r.added;
}
const getButton = (song) => el("button", { type: "button", "data-mark": "get", title: say("Scarica da YouTube o SoundCloud nella cartella del genere"), onclick: guard(async (e) => { const b = e.currentTarget; await busy(b, () => getSongs([song])); b.textContent = say("In coda"); b.disabled = true; }) }, say("Scarica"));
/** Ascolta anteprima di una copia prima di sceglierla. */
const taste = guard(async (r, b) => { const turn = ++hearTurn; r.sample ||= (await busy(b, () => api("grab-taste", { url: r.url }))).audio; if (turn === hearTurn) sample(`/audio/${r.sample}?k=${TOKEN}`); });
const copyRow = (r, pick) => el("div", { class: "entry" }, framed(pic(r.cover), ico("play", say("Ascolta anteprima"), (e) => taste(r, e.currentTarget))),
  el("div", { class: "name" }, el("b", { title: r.raw }, r.title), el("span", {}, [r.artist, r.channel !== r.artist && say("caricato da {name}", { name: r.channel })].filter(Boolean).join(", "))),
  el("span", { class: "at" }, `${SITE[r.source]}, ${clock(r.seconds)}`), pick);
const pic = (src) => src ? el("img", { src, alt: "", class: "cover", loading: "lazy", onerror: (e) => e.target.replaceWith(pic("")) }) : el("span", { class: "cover" });

const getNow = guard(async (event) => {
  event?.preventDefault(); if ($("get-go").disabled) return; const text = $("get-text").value, genre = genreValue($("get-genre").value.trim()); $("get-go").textContent = only(text) ? say("Lettura del link…") : say("Ricerca…");
  try {
    const r = await busy($("get-go"), () => api("grab", { text, genre })); part("queue");
    if (r.results) { Q.found = r.results; drawFoundSongs(); if (!r.results.length) toast(say("Nessun risultato: prova con meno parole.")); return; }
    $("get-text").value = (r.failed || []).join("\n"); $("get-text").rows = Math.max(1, Math.min(4, (r.failed || []).length)); Q.found = []; drawFoundSongs(); poll(); toast([!r.added ? say("Già in coda") : r.added === 1 ? say("In coda") : say("{n} brani in coda", { n: r.added }), r.note.replace(/\.$/, ""), r.failed?.length && `${many(r.failed.length, "1 link non aperto, rimasto nel campo", "{n} link non aperti, rimasti nel campo")}: ${r.why}`].filter(Boolean).join(". "), !!r.failed?.length);
  } finally { $("get-go").textContent = say("Scarica"); }
});
function drawFoundSongs() {
  $("get-found").hidden = !Q.found.length;
  $("get-results").replaceChildren(...Q.found.map((r) => copyRow(r, el("button", { type: "button", class: "main", onclick: guard(async (e) => { const b = e.currentTarget; await busy(b, () => getSongs([r], genreValue($("get-genre").value.trim()))); b.textContent = say("In coda"); b.disabled = true; }) }, say("Scarica")))));
}

// ---------- coda ----------
const act = guard(async (key, what, url) => { await api("grab-do", { key, do: what, url }); await poll(); });
const copies = new Map();                // altre copie di un brano, chieste solo quando si apre la riga
const openRows = new Map();              // righe aperte: "copie" oppure "nome"
function stateOf(i) {
  const t = i.id && T(i.id);
  if (i.state === "scarico") return el("div", { class: "going" }, el("progress", { max: 1, value: i.progress }), el("span", {}, `${Math.round(i.progress * 100)}%`));
  if (WORKING.includes(i.state)) return el("span", { class: "muted" }, { attesa: say("In coda"), cerco: say("Ricerca del brano"), preparo: say("Conversione in MP3") }[i.state]);
  if (i.state === "fatto") return i.better ? el("span", { class: "good" }, !i.new ? say("Trovata") : T(i.new)?.instead_of ? say("Migliorato") : say("Originale ripristinato")) : i.id && !t ? el("span", { class: "muted" }, say("Non più in libreria")) : el("span", { class: "q-" + (t?.quality || i.quality), title: say("Frequenza massima misurata nel file") }, say("qualità {q}, {khz} kHz", { q: say(t?.quality || i.quality), khz: num((t?.cutoff || i.cutoff) / 1000) }));
  return el("span", { class: i.state === "errore" ? "q-bassa" : "muted" }, { errore: i.better ? say("Confronto rimandato") : say("Non scaricato"), scegli: say("Versione da scegliere"), doppio: say("Già in libreria"), niente: say("Nessuna copia migliore"), fermato: say("Interrotto") }[i.state]);
}
/** Un brano di playlist di cui non si sa ancora il titolo: nei dati e "Brano 3". */
const titleOf = (i) => { const n = i.list && i.url && /^Brano (\d+)$/.exec(i.title); return n ? say("Brano {n}", { n: n[1] }) : i.title; };
function queueRow(i) {
  const t = i.id && T(i.id), button = (text, fn, main) => el("button", { type: "button", class: main ? "main" : "", onclick: fn }, text), open = openRows.get(i.key);
  const show = (what) => guard(async (e) => { if (open === what) openRows.delete(i.key); else { if (what === "copie" && !copies.get(i.key)?.length) copies.set(i.key, (await busy(e.currentTarget, () => api("grab-others", { key: i.key }))).rows); openRows.set(i.key, what); } drawQueue(true); });
  const box = el("div", { class: "tools" });
  if (WORKING.includes(i.state)) box.append(button(say("Interrompi"), () => act(i.key, "stop")));
  if (i.state === "fatto" && t) box.append(button(open === "copie" ? say("Chiudi") : say("Altre versioni"), show("copie")), button(say("Rinomina"), show("nome")), ico("plus", say("Aggiungi alla scaletta"), guard(async () => { await change(() => S.rows.push({ id: t.id })); toast(say("Aggiunto: {title}", { title: t.title })); })));
  if (i.suggest && t && t.genre === "To Sort") box.prepend(button(say("Crea “{genre}”", { genre: genreName(i.suggest) }), makeFolder(i.suggest), true));
  if (i.better && i.state === "fatto" && !i.new && T(i.better)) box.append(button(say("Confronta"), () => openBetter(i.better), true));
  if (i.new && T(i.new)?.instead_of) box.append(button(say("Ripristina originale"), guard((e) => busy(e.currentTarget, async () => { await goBack(T(i.new)); drawQueue(true); }))));
  if (i.state === "doppio") box.append(button(say("Scarica comunque"), () => act(i.key, "anyway")));
  if (["errore", "fermato"].includes(i.state)) box.append(i.stale ? button(say("Aggiorna il downloader"), engine) : "", button(say("Riprova"), () => act(i.key, "again")));
  if (["errore", "scegli"].includes(i.state) && !i.better && i.title) box.append(button(open === "copie" ? say("Chiudi") : say("Scegli la versione"), show("copie"), true));
  if (!WORKING.includes(i.state)) box.append(ico("x", say("Rimuovi dall'elenco (il brano resta in libreria)"), () => act(i.key, "drop")));
  const mine = t || T(i.new || i.have || i.better), where = [i.artist, i.list && say("da “{list}”", { list: i.list }), !i.list && SITE[i.source]].filter(Boolean).join(", ");
  const row = el("div", { class: "job " + i.state }, el("div", { class: "entry" }, framed(i.cover ? pic(i.cover) : mine ? cover(mine.id) : pic(""), mine && ico("play", say("Ascolta"), () => playSingle(mine.id))),
    el("div", { class: "name" }, el("b", { title: titleOf(i) }, t?.title || titleOf(i) || i.url), el("span", {}, t ? t.artist || where : where), i.note && i.state !== "doppio" ? el("span", { class: "why" }, i.note) : ""),
    t ? el("label", { class: "into" }, el("span", {}, i.why === say("scelto da te") || t.genre !== i.genre ? say("Cartella") : say("Cartella, {why}", { why: i.why })), el("input", { class: "genre", list: "all-genres", value: genreName(t.genre), "aria-label": say("Genere di {title}", { title: t.title }), onchange: guard(async (e) => { const n = e.target; try { await fix(t.id, { changes: { genre: genreValue(n.value.trim()) || null } }); } catch (x) { n.value = genreName(t.genre); throw x; } drawGenres(); toast(say("Spostato in “{genre}”", { genre: genreName(T(t.id).genre) })); }) })) : "",
    el("div", { class: "jobstate" }, stateOf(i)), box));
  if (open === "nome" && t) {
    const artist = el("input", { value: t.artist, placeholder: say("Artista"), "aria-label": say("Artista") }), title = el("input", { value: t.title, placeholder: say("Titolo"), "aria-label": say("Titolo"), class: "grow" });
    row.append(el("form", { class: "bar inner", onsubmit: guard(async (e) => { e.preventDefault(); letGo(t.id); await api("rename", { id: t.id, artist: artist.value, title: title.value }); openRows.delete(i.key); await load(); drawQueue(true); toast(say("Nome aggiornato")); }) }, artist, title, el("button", { class: "main" }, say("Salva"))));
  }
  if (open === "copie") row.append(el("div", { class: "list inner" }, ...(copies.get(i.key)?.length ? copies.get(i.key).map((r) => copyRow(r, button(t ? say("Usa questa") : say("Scarica questa"), guard(async () => { if (t) letGo(t.id); openRows.delete(i.key); await act(i.key, "pick", r.url); if (t) Q.stale = 1; }), true))) : [el("p", { class: "muted" }, say("Nessun'altra versione trovata."))])));
  return row;
}
const nodes = new Map();
/** Si ridisegnano solo le righe cambiate: la coda puo essere lunga e si aggiorna spesso. */
function drawQueue(force) {
  const busyNow = Q.rows.filter((i) => WORKING.includes(i.state)).length, back = Q.rows.filter((i) => ["fermato", "errore"].includes(i.state)).length;
  $("get-badge").hidden = !busyNow; $("get-badge").textContent = busyNow; if ($("tab-get").hidden) return;
  $("get-again").hidden = !back; $("get-again").textContent = say("Riprova interrotti ({n})", { n: back });
  $("get-info").textContent = busyNow ? Q.batch > 1 ? say("Completati {n} di {total}", { n: Math.max(0, Q.batch - busyNow), total: Q.batch }) : say("1 in corso") : Q.rows.length ? many(Q.rows.length, "1 brano", "{n} brani") : ""; $("get-stop").hidden = !busyNow; const over = Q.rows.some((i) => ["fatto", "doppio", "niente"].includes(i.state));
  $("get-clear").hidden = !over && !back; $("get-clear").textContent = over ? say("Rimuovi completati") : say("Rimuovi interrotti ({n})", { n: back }); $("get-clear").dataset.do = over ? "clear" : "clear-stopped";
  const list = $("get-rows"), keep = new Set(Q.rows.map((i) => i.key)); if (!Q.rows.length) { if (!list.querySelector(".empty")) list.replaceChildren(nothing(say("Nessun download"), say("Incolla il link di un brano o di una playlist: ogni brano viene archiviato nella cartella del genere."))); } else list.querySelector(".empty")?.remove();
  for (const [k, n] of nodes) if (!keep.has(k)) { n.row.remove(); nodes.delete(k); }
  Q.rows.forEach((i, at) => {
    const t = i.id && T(i.id), sign = JSON.stringify([i, openRows.get(i.key), t && [t.title, t.artist, t.genre, t.quality], !!T(i.have), !!T(i.better), T(i.new)?.instead_of]); let n = nodes.get(i.key);
    if (!n || (n.sign !== sign && (force || !n.row.contains(document.activeElement) || !document.activeElement.matches("input"))) || (force && openRows.has(i.key))) { const row = queueRow(i); if (n) n.row.replaceWith(row); n = { row, sign }; nodes.set(i.key, n); }
    if (list.children[at] !== n.row) list.insertBefore(n.row, list.children[at] || null);
  });
}
/** Non si ricarica la libreria sotto le dita di chi sta scrivendo o trascinando. */
const editing = () => !$("tab-opt").hidden || !!document.querySelector(".item.drag") || (document.activeElement?.matches("input:not([type=range]):not([type=checkbox]):not([type=radio]), textarea, select") && !["get-text", "get-genre"].includes(document.activeElement.id));
async function poll() {
  if (Q.busy) { Q.again = true; return; } Q.busy = true; clearTimeout(Q.timer); let active = 0;
  try {
    const r = await api("grab-list", { on: P.decks.filter((d) => d.id && !d.a.paused).map((d) => d.id) }); active = r.active; Q.rows = r.rows; Q.batch = r.batch;
    if (Q.stamp !== null && r.stamp !== Q.stamp) Q.stale = 1; Q.stamp = r.stamp;
    drawTagger(r.tagger); if (Q.heard !== undefined && r.tagger.stamp !== Q.heard) Q.stale = 1; Q.heard = r.tagger.stamp;
    if (r.filed.length) { Q.stale = 1; toast(many(r.filed.length, "Archiviato: {title}, in “{genre}”", "{n} brani archiviati per genere", { title: r.filed[0].title, genre: genreName(r.filed[0].genre) })); }
    drawUpdate(r.update);
    if (r.bettered.length) { Q.stale = 1; toast(many(r.bettered.length, "Qualità migliorata: {title}", "{n} brani con qualità migliorata", { title: r.bettered[0] })); }
    if (Q.stale && !editing() && (!active || Date.now() - Q.loaded > 9000)) { Q.stale = 0; Q.loaded = Date.now(); await load(); loadDownloads().catch(() => {}); }
    drawQueue(); if ($("better").open) drawSearch();
  } catch { /* ci riprova al prossimo giro */ } finally { Q.busy = false; }
  Q.timer = setTimeout(poll, Q.again ? 50 : active ? 700 : Q.stale ? 2000 : 6000); Q.again = false;
}
function drawTagger(g) {
  if (!Q.asked && !g.left) return; Q.asked = Q.asked || g.left > 0;
  $("o-genres-info").textContent = [g.left ? many(g.left, "Classificazione: 1 brano rimasto", "Classificazione: {n} brani rimasti") : say("Generi aggiornati"), g.note].filter(Boolean).join(". ");
}
$("o-genres").addEventListener("click", guard(async (e) => { const r = await busy(e.currentTarget, () => api("genres-again")); Q.asked = r.count > 0; $("o-genres-info").textContent = r.count ? many(r.count, "1 brano in coda", "{n} brani in coda") : say("Nessun brano da riclassificare."); poll(); }));
const engine = guard(async (e) => {
  const b = e.currentTarget, r = await busy(b, () => api("grab-update")), text = r.new ? say("Downloader aggiornato alla versione {v}", { v: r.version }) : say("È già l'ultima versione ({v})", { v: r.version }); $("o-engine-info").textContent = text; toast(text);
});
// ---------- sezioni di Scarica ----------
function part(name) {
  Q.view = name; document.querySelectorAll("#get-nav button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.get === name)));
  document.querySelectorAll("#tab-get [data-gets]").forEach((b) => (b.hidden = b.dataset.gets !== name)); if (name === "queue") drawQueue(); if (name === "dl") loadDownloads().catch(() => {});
}
document.querySelectorAll("#get-nav button").forEach((b) => b.addEventListener("click", () => part(b.dataset.get)));
$("get-form").addEventListener("submit", getNow); $("get-close").addEventListener("click", () => { Q.found = []; drawFoundSongs(); quiet(); });
$("get-text").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) getNow(e); });
$("get-text").addEventListener("input", (e) => (e.target.rows = Math.min(6, e.target.value.split("\n").length)));
$("get-text").addEventListener("paste", (e) => { const text = e.clipboardData.getData("text"); if (!$("get-text").value.trim() && only(text)) setTimeout(getNow); });
/** Un link incollato in qualunque punto dell'app parte da solo. */
document.addEventListener("paste", (e) => { const text = e.clipboardData?.getData("text") || ""; if (e.target.closest?.("input, textarea, dialog") || !text.trim() || !only(text)) return; tab("get"); $("get-text").value = text.trim(); getNow(); });
$("get-stop").addEventListener("click", () => act(null, "all-stop")); $("get-again").addEventListener("click", () => act(null, "all-again")); $("get-clear").addEventListener("click", (e) => act(null, e.currentTarget.dataset.do)); $("o-engine").addEventListener("click", engine);
