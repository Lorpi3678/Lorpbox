"use strict";
// ---------- cartelle: scelta, primo avvio, riordino ----------
const PLACES = ["new_root", "better_root", "out_root", "trash_root"];
const lines = (n) => n.value.split("\n").map((x) => x.trim()).filter(Boolean);
/** Sfoglia: la finestra di Windows. Le aree di testo tengono un percorso per riga, i campi uno solo. */
const setPath = (n, path) => { n.value = n.tagName === "TEXTAREA" ? [...new Set([...lines(n), path])].join("\n") : path; n.dispatchEvent(new Event("change")); };
document.querySelectorAll("[data-browse]").forEach((b) => b.addEventListener("click", guard(async () => {
  const { path } = await api("pick"); if (path) setPath($(b.dataset.browse), path); else if (!S.desktop) toast(say("Sfoglia funziona solo nella finestra di Lorpbox: scrivi il percorso o usa Cerca."), true);
})));
/** Cerca: le sottocartelle gia presenti nella libreria, da filtrare e scegliere. */
document.querySelectorAll("[data-seek]").forEach((b) => b.addEventListener("click", guard(async () => {
  const box = $(b.dataset.seek), roots = $("setup").open ? lines($("u-roots")) : S.settings.roots, near = box.tagName === "INPUT" && box.value.trim() ? [box.value.trim(), box.value.trim().replace(/[\\/][^\\/]+[\\/]?$/, "")].filter((p) => !/^[a-z]:$/i.test(p)) : [];
  const { folders } = await busy(b, () => api("subfolders", { paths: [...roots, ...near] })), find = $("k-find");
  const draw = () => { const words = plain(find.value).split(/\s+/).filter(Boolean), hits = folders.filter((f) => words.every((w) => plain(f).includes(w)));
    $("k-list").replaceChildren(...(hits.length ? hits.slice(0, 200).map((f) => el("button", { type: "button", class: "quiet path", title: f, onclick: () => { setPath(box, f); $("seek").close(); } }, f)) : [el("p", { class: "muted" }, folders.length ? say("Nessuna cartella con questo nome.") : say("Nessuna sottocartella: indica prima la libreria musicale."))])); };
  find.value = ""; find.oninput = draw; draw(); $("seek").showModal(); find.focus();
})));
$("k-find").addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });

// ---------- primo avvio ----------
const KEEP_SETUP = "lorpbox-setup";
function openSetup(places) {
  let mine = {}; try { mine = JSON.parse(sessionStorage.getItem(KEEP_SETUP)) || {}; } catch { /* niente di salvato */ }
  $("u-lang").value = LANG; $("u-roots").value = mine.roots || "";
  for (const k of [...PLACES, "unsorted", "data"]) { const n = $("u-" + k); n.value = mine[k] || places[k]; n.proposed = places[k]; }
  $("setup").querySelectorAll("[data-browse]").forEach((b) => (b.hidden = !S.desktop)); $("setup").showModal();
}
$("setup").addEventListener("cancel", (e) => e.preventDefault());          // senza cartelle non si puo cominciare
$("setup").addEventListener("keydown", (e) => { if (e.key === "Escape" || e.key === "Enter" && e.target.tagName === "INPUT") e.preventDefault(); });
$("u-lang").addEventListener("change", guard(async (e) => {
  const mine = { roots: $("u-roots").value }; for (const k of [...PLACES, "unsorted", "data"]) if ($("u-" + k).value !== $("u-" + k).proposed) mine[k] = $("u-" + k).value;      // quello che hai scritto tu resta
  sessionStorage.setItem(KEEP_SETUP, JSON.stringify(mine)); await api("settings", { lang: e.target.value }); location.reload();
}));
$("u-go").addEventListener("click", guard((e) => busy(e.currentTarget, async () => {
  const body = { roots: lines($("u-roots")), layout: $("u-layout").value }; for (const k of [...PLACES, "unsorted", "data"]) body[k] = $("u-" + k).value.trim();
  const r = await api("set-up", body); sessionStorage.removeItem(KEEP_SETUP);
  if (r.restart) { $("u-note").textContent = r.auto ? say("Fatto: Lorpbox si riapre tra un momento.") : say("Fatto: chiudi e riapri Lorpbox."); await new Promise(() => {}); }
  $("setup").close(); await load(); if (body.roots.length) { await api("scan"); watch(); } else { tab("opt"); toast(say("Per iniziare, aggiungi la cartella della tua musica.")); }
})));

// ---------- cartelle trascinate nella finestra ----------
/** Si leggono dove sono e valgono finche Lorpbox e aperto. Da Esplora file arriva solo "Files"; le copertine della pagina portano anche un indirizzo. */
const fromWindows = (e) => e.dataTransfer?.types.length === 1 && e.dataTransfer.types[0] === "Files", dropOver = (on) => ($("drop-here").hidden = !on);
addEventListener("dragenter", (e) => { if (fromWindows(e)) e.preventDefault(); });
/** Finche la cartella e sopra la finestra "dragover" arriva di continuo: quando smette (uscita, Esc) il riquadro sparisce. */
addEventListener("dragover", (e) => { if (fromWindows(e)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; dropOver(true); clearTimeout(dropOver.timer); dropOver.timer = setTimeout(dropOver, 600, false); } });
addEventListener("drop", guard(async (e) => {
  if (!fromWindows(e)) return; e.preventDefault(); clearTimeout(dropOver.timer); dropOver(false);
  if (!S.desktop || !window.chrome?.webview) { toast(say("Trascinare una cartella funziona solo nella finestra di Lorpbox."), true); return; }
  const list = e.dataTransfer.files, count = list.length; if (!count) return;
  chrome.webview.postMessageWithAdditionalObjects("FilesDropped", list);      // i percorsi li riceve il programma: la pagina vede solo i nomi
  const r = await api("drop", { count }); if (r.dj) await openDj(""); else await openGuests(r);
}));
async function openGuests({ opened, known }) {
  if (known.length) toast(say("Già in libreria: {name}", { name: known.join(", ") }));
  if (!opened.length) return;
  $("lib-show").value = "guest"; $("q").value = S.libGenre = ""; S.shown = 150; tab("lib"); await load(); watch();
  while (S.guests.some((g) => !g.read)) { await new Promise((r) => setTimeout(r, 3000)); if (S.guests.some((g) => !g.read)) await load(); }      // i brani compaiono man mano
  for (const g of S.guests.filter((x) => !x.count)) { await closeGuest(g.path); toast(say("Nessuna canzone nuova in “{name}”: quelle che contiene sono già in libreria.", { name: g.name })); }
}
const closeGuest = guard(async (path) => {
  const gone = new Set((await api("drop-close", { path })).ids), used = S.rows.some((r) => gone.has(r.id));
  for (const id of new Set(P.decks.map((d) => d.id))) if (gone.has(id)) letGo(id);
  if (used) S.rows = S.rows.filter((r) => !gone.has(r.id));
  await load(); if (used) saveDraft();
});
function drawGuests() {
  const none = !S.guests.length, box = $("guests"); box.hidden = $("show-guest").hidden = none; if (none && $("lib-show").value === "guest") $("lib-show").value = "songs";
  box.replaceChildren(el("span", {}, say("Aperte fino alla chiusura:")), ...S.guests.map((g) => el("span", { class: "guest", title: g.path }, el("b", {}, g.name), el("span", { class: "muted" }, g.count || g.read ? many(g.count, "1 brano", "{n} brani") : say("lettura…")), ico("x", say("Chiudi {name}", { name: g.name }), () => closeGuest(g.path)))));
}

// ---------- generi riconosciuti ma senza cartella ----------
const makeFolder = (genre) => guard((e) => busy(e.currentTarget, async () => { await api("genre-ok", { genre }); await load(); if (typeof poll === "function") poll(); toast(say("Cartella pronta: “{genre}”", { genre: genreName(genre) })); }));
function drawSuggested() {
  $("o-suggest").hidden = !S.suggested.length;
  $("o-suggested").replaceChildren(...S.suggested.map((x) => el("button", { type: "button", onclick: makeFolder(x.genre) }, `${say("Crea “{genre}”", { genre: genreName(x.genre) })} (${x.count})`)));
}

// ---------- riordino ----------
const R = { plan: null, choices: {} }, last = (p) => p.split(/[\\/]/).pop();
async function planAgain(first) {
  const body = first ? {} : { dest: $("r-dest").value.trim(), sources: lines($("r-from")), better: $("r-better").checked, choices: R.choices };
  $("r-go").disabled = true; $("r-info").textContent = say("Preparazione dell'anteprima…");
  try { R.plan = await api("reorder", body); } catch (x) { R.plan = null; $("r-info").textContent = x.message; $("r-list").replaceChildren(); throw x; }
  const p = R.plan; $("r-dest").value = p.dest; $("r-from").value = p.sources.join("\n"); drawPlan();
}
function groupRow(g) {
  const names = { keep: say("Tieni “{name}”", { name: g.kind === "ok" ? genreName(g.hint) : g.name }), to: say("Sposta in un altro genere"), unsorted: say("Metti in “{name}”", { name: S.settings.unsorted }), guess: say("Riconosci da titolo e artista"), leave: say("Lascia dov'è") };
  const all = [...new Set([...S.catalogue.flatMap((f) => f.genres.map((x) => x.name)), ...[...S.tracks.values()].map((t) => t.genre), g.hint].filter(Boolean))].sort((a, b) => genreName(a).localeCompare(genreName(b)));
  const target = el("select", { hidden: g.do !== "to", "aria-label": say("Genere di arrivo per “{name}”", { name: g.name }), onchange: (e) => { R.choices[g.key] = { do: "to", genre: e.target.value }; guard(planAgain)(); } }, ...all.map((x) => el("option", { value: x, selected: x === (g.genre || g.hint) }, genreName(x))));
  const what = el("select", { "aria-label": say("Cosa fare con “{name}”", { name: g.name }), onchange: (e) => { R.choices[g.key] = { do: e.target.value, genre: target.value }; guard(planAgain)(); } }, ...Object.entries(names).filter(([k]) => k !== "keep" || g.kind !== "vague").map(([k, v]) => el("option", { value: k, selected: k === g.do }, v)));
  return el("div", { class: "entry" }, el("div", { class: "name" }, el("b", {}, g.name || say("Senza cartella")), el("span", {}, [many(g.count, "1 brano", "{n} brani"), g.kind === "decide" && (g.hint ? say("forse “{genre}”", { genre: genreName(g.hint) }) : say("genere sconosciuto"))].filter(Boolean).join(", "))), what, target);
}
function drawPlan() {
  const p = R.plan, ask = p.groups.filter((g) => g.kind !== "ok"), fine = p.groups.filter((g) => g.kind === "ok"), short = (x) => el("span", { title: x }, x);
  $("r-info").textContent = [many(p.move, "1 brano da spostare", "{n} brani da spostare"), p.same && many(p.same, "1 già a posto", "{n} già a posto"), p.double && many(p.double, "1 doppione identico, resta dov'è", "{n} doppioni identici, restano dove sono"), p.left && many(p.left, "1 lasciato dov'è", "{n} lasciati dove sono")].filter(Boolean).join(", ");
  $("r-warn").hidden = !p.outside; $("r-warn").textContent = p.outside ? many(p.outside, "1 brano resta fuori dalla cartella scelta e non si vedrà in libreria.", "{n} brani restano fuori dalla cartella scelta e non si vedranno in libreria.") : "";
  $("r-ask").hidden = !ask.length; $("r-groups").replaceChildren(...ask.map(groupRow)); $("r-more").hidden = !fine.length; $("r-fine").replaceChildren(...fine.map(groupRow));
  const rows = p.rows.filter((r) => r.act !== "same"), acts = { double: say("Doppione: resta dov'è"), leave: say("Resta dov'è") };
  $("r-list").replaceChildren(...rows.slice(0, 500).map((r) => el("div", { class: "move" }, short(r.from), el("span", { class: r.act === "move" ? "" : "muted", title: r.to }, r.act === "move" ? "→ " + r.to : acts[r.act]))), rows.length > 500 ? el("p", { class: "muted" }, say("Altri {n} nell'anteprima completa.", { n: rows.length - 500 })) : "");
  $("r-go").disabled = !p.move; $("r-go").textContent = many(p.move, "Sposta 1 brano", "Sposta {n} brani"); $("r-save").disabled = !p.rows.length;
}
async function followMove() {
  $("r-work").hidden = false; $("r-form").hidden = true;
  try {
    for (;;) { const s = await api("reorder-state"); if (!s.running) { const r = s.result || { moved: 0, problems: [] };
      $("r-done").replaceChildren(el("p", {}, r.undone ? many(r.moved, "1 brano rimesso dov'era.", "{n} brani rimessi dov'erano.") : many(r.moved, "1 brano spostato.", "{n} brani spostati.")), ...r.problems.map((x) => el("p", { class: "q-bassa" }, x))); break; }
      $("r-bar").value = s.total ? s.done / s.total : 0; $("r-now").textContent = s.current ? say("{n} di {total}: {name}", { n: s.done + 1, total: s.total, name: s.current }) : ""; await new Promise((r) => setTimeout(r, 300)); }
  } finally { $("r-work").hidden = true; }
  $("r-go").hidden = $("r-save").hidden = true; S.saved = true; await load(); watch();
}
async function openReorder() {
  R.choices = {}; $("r-form").hidden = $("r-go").hidden = $("r-save").hidden = false; $("r-work").hidden = true; $("r-done").replaceChildren(); $("r-better").checked = false; $("reorder").showModal(); await planAgain(true);
}
$("o-reorder").addEventListener("click", guard(openReorder)); $("r-again").addEventListener("click", guard((e) => busy(e.currentTarget, () => planAgain()))); $("r-better").addEventListener("change", guard(() => planAgain()));
for (const id of ["r-dest", "r-from"]) $(id).addEventListener("change", guard(() => planAgain()));
$("r-save").addEventListener("click", guard(async () => { const { path } = await api("reorder-save", { key: R.plan.key }); toast(say("Anteprima salvata: {path}", { path })); }));
$("r-go").addEventListener("click", guard(async () => {
  if (!await ask(say("Spostare i brani?"), many(R.plan.move, "1 brano va in {dest}. Si può annullare dalle Impostazioni.", "{n} brani vanno in {dest}. Si può annullare dalle Impostazioni.", { dest: R.plan.dest }), say("Sposta"))) return;
  quiet(); await api("reorder-go", { key: R.plan.key }); await followMove();
}));
$("o-undo").addEventListener("click", guard(async () => {
  if (!await ask(say("Annullare l'ultimo riordino?"), say("Ogni brano torna nella cartella in cui era."), say("Annulla riordino"))) return;
  quiet(); $("reorder").showModal(); $("r-done").replaceChildren(); await api("reorder-undo"); await followMove();
}));
