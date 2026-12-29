"use strict";
// ---------- importazione da Rekordbox, Traktor e Serato ----------
const J = { timer: 0, was: false }, LISTS = new Map();      // LISTS: brani delle playlist gia aperte
/** Si apre da un file trascinato o dal pulsante delle Impostazioni: prima si legge, poi si conferma. */
async function openDj(path) {
  if (!$("dj").open) $("dj").showModal();
  if (path !== undefined) await api("dj-read", path ? { path } : {});
  await pollDj();
}
async function pollDj() {
  clearTimeout(J.timer); if (!$("dj").open) return;
  const r = await api("dj-state"); drawDj(r);
  if (r.running) { J.was = true; J.timer = setTimeout(guard(pollDj), 400); return; }
  if (J.was && r.saved) { LISTS.clear(); toast(say("Importazione completata")); await load(); watch(); } J.was = false;
}
function drawDj(r) {
  const f = r.found; $("dj-bar").hidden = !r.running; $("dj-bar").value = r.total ? r.done / r.total : 0; if (r.running && !r.total) $("dj-bar").removeAttribute("value");
  $("dj-file").disabled = $("dj-folder").disabled = r.running; $("dj-file").hidden = $("dj-folder").hidden = !S.desktop; $("dj-go").hidden = !f || !(f.here || f.folders.length);
  $("dj-info").replaceChildren(...(r.running ? [el("p", {}, r.total ? say("Lettura: {n} di {total}", { n: r.done, total: r.total }) : say("Lettura in corso…"))] : r.error ? [el("p", { class: "q-bassa" }, r.error)] : !f ? [] : [
    el("p", {}, el("b", {}, `${f.name}: `), [many(f.tracks, "1 brano", "{n} brani"), many(f.lists, "1 playlist", "{n} playlist"), many(f.cues, "1 punto cue", "{n} punti cue")].join(", ")),
    f.here > 0 && el("p", {}, many(f.here, "1 brano è già in libreria: prende BPM, griglia, tonalità e punti cue di {name}. Le correzioni fatte in Lorpbox restano.", "{n} brani sono già in libreria: prendono BPM, griglia, tonalità e punti cue di {name}. Le correzioni fatte in Lorpbox restano.", { name: f.name })),
    f.folders.length > 0 && el("p", {}, say("Cartelle da aggiungere alla libreria (sola lettura):")), ...f.folders.map((x) => el("label", { class: "check" }, el("input", { type: "checkbox", checked: true, value: x.path }), ` ${x.path} (${many(x.count, "1 brano", "{n} brani")})`)),
    f.missing > 0 && el("p", { class: "muted" }, many(f.missing, "1 brano non si trova su questo computer.", "{n} brani non si trovano su questo computer."))]).filter(Boolean));
  $("dj-before").replaceChildren(...(r.running ? [] : r.before.map((b) => el("div", { class: "bar" }, el("span", { class: "grow" }, many(b.count, "Dati importati da {name}: 1 brano", "Dati importati da {name}: {n} brani", { name: b.name })),
    el("button", { type: "button", onclick: guard(async () => { drawDj(await api("dj-remove", { program: b.program })); LISTS.clear(); await load(); }) }, say("Rimuovi"))))));
}
$("dj-go").addEventListener("click", guard(async () => { await api("dj-go", { folders: [...$("dj-info").querySelectorAll("input:checked")].map((x) => x.value) }); J.was = true; await pollDj(); }));
$("dj-file").addEventListener("click", guard(async () => { const { path } = await api("dj-pick"); if (path) await openDj(path); }));
$("dj-folder").addEventListener("click", guard(async () => { const { path } = await api("pick"); if (path) await openDj(path); }));
$("o-dj").addEventListener("click", guard(() => openDj()));

// ---------- playlist importate ----------
const lists = () => S.sets.filter((s) => s.body.list).sort((a, b) => COMPARE.compare(a.name, b.name));
/** Le playlist stanno tra i filtri della Libreria e fra le origini di una scaletta nuova. */
function drawLists() {
  const all = lists(), options = () => all.map((s) => el("option", { value: s.id }, `${s.name} (${s.body.count})`)), show = $("lib-show").value, from = $("from-list").value;
  $("lib-lists").hidden = $("from-row").hidden = !all.length; $("lib-lists").label = say("Playlist importate"); $("lib-lists").replaceChildren(...options().map((o) => { o.value = "list:" + o.value; return o; }));
  $("from-list").replaceChildren(el("option", { value: "" }, say("Tutta la libreria")), ...options());
  $("lib-show").value = show; if (!$("lib-show").value) $("lib-show").value = "songs"; if (listNow() && !LISTS.has(listNow())) guard(showList)();
  $("from-list").value = from; if (!$("from-list").value) $("from-list").value = "";
}
const listNow = () => $("lib-show").value.startsWith("list:") ? +$("lib-show").value.slice(5) : 0;
/** Prima di mostrarla si chiedono i suoi brani; poi restano. */
async function showList() {
  const id = listNow(); if (id && !LISTS.has(id)) LISTS.set(id, new Set((await api("list", { id })).ids)); S.shown = 150; drawLib();
}
$("list-open").addEventListener("click", guard(async () => {
  const s = S.sets.find((x) => x.id === listNow()); if (!s) return; const ids = [...LISTS.get(s.id)].filter((id) => T(id) && !T(id).error);
  if (S.rows.length && !await ask(say("Aprire “{name}” come scaletta?", { name: s.name }), say("Prende il posto della scaletta aperta. Con Annulla si torna indietro."), say("Apri"))) return;
  remember(); warn([]); S.opened = { was: S.history.at(-1), setId: S.setId, name: $("set-name").value }; S.setId = null; $("set-name").value = s.name; S.rows = ids.map((id) => ({ id })); drawSets(); tab("set"); await refresh();
}));
