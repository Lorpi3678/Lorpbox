"use strict";
// ---------- regole ----------
const NUMS = ["minutes", "bpm_min", "bpm_max", "play_min", "play_max", "transition", "max_pitch"];
function params() {
  const p = { auto: $("controls").classList.contains("auto"), curve: S.curve, genres: [...S.genres], full_tracks: $("full_tracks").checked,
    half_double: $("half_double").checked, new_pct: $("new_any").checked ? null : +$("new_pct").value, key_mode: $("key_mode").value,
    start_key: $("start_key").value, min_quality: $("min_quality").value, excluded: S.excluded, seed: S.seed, list: +$("from-list").value || null };
  for (const k of NUMS) p[k] = Math.min(+$(k).max, Math.max(+$(k).min, +($(k).value || $(k).defaultValue) || 0));
  if (p.bpm_min > p.bpm_max) [p.bpm_min, p.bpm_max] = [p.bpm_max, p.bpm_min];
  if (p.auto) Object.assign(p, { bpm_min: 0, bpm_max: 10000, key_mode: "auto", curve: [0, .3, .2, .6, .5, .85, 1], max_pitch: 6, start_key: "", min_quality: "bassa", half_double: false });
  return p;
}
function restore(p) {
  if (!p) return;
  for (const k of NUMS) if (p[k] !== undefined) $(k).value = p[k];
  for (const k of ["full_tracks", "half_double"]) $(k).checked = !!p[k];
  for (const k of ["key_mode", "start_key", "min_quality"]) if (p[k] !== undefined) $(k).value = p[k];
  $("new_any").checked = p.new_pct === null || p.new_pct === undefined; if (!$("new_any").checked) $("new_pct").value = p.new_pct;
  $("from-list").value = p.list || ""; if (!$("from-list").value) $("from-list").value = "";
  S.genres = new Set(p.genres || []); if (p.ui_curve) S.curve = [...p.ui_curve]; if (p.preset) $("curve-preset").value = p.preset;
  document.querySelector(`input[name=mode][value=${p.auto ? "auto" : "manual"}]`).checked = true;
  syncControls();
}
function syncControls() {
  $("controls").classList.toggle("auto", document.querySelector("input[name=mode]:checked").value === "auto");
  $("play-row").hidden = $("full_tracks").checked; $("new-row").hidden = $("new_any").checked; $("new_out").textContent = $("new_pct").value + "%";
  $("excluded").hidden = !S.excluded.length;
  $("excluded").replaceChildren(many(S.excluded.length, "1 brano rimosso non verrà più suggerito.", "{n} brani rimossi non verranno più suggeriti."), " ", el("button", { type: "button", class: "link", onclick: () => { S.excluded = []; syncControls(); } }, say("Ripristina")));
  drawCurve();
}
const PRESETS = { up: [0, .17, .33, .5, .67, .83, 1], flat: [.5, .5, .5, .5, .5, .5, .5], arc: [0, .35, .7, 1, .85, .55, .25], wave: [.1, .6, .3, .8, .45, 1, .6], down: [1, .83, .67, .5, .33, .17, 0] };
function drawCurve() {
  const X = (i) => 14 + i * 272 / (S.curve.length - 1), Y = (v) => 84 - v * 72, ns = "http://www.w3.org/2000/svg";
  const path = document.createElementNS(ns, "path"); path.setAttribute("d", S.curve.map((v, i) => `${i ? "L" : "M"}${X(i)} ${Y(v)}`).join(""));
  $("curve").replaceChildren(path, ...S.curve.map((v, i) => { const c = document.createElementNS(ns, "circle"); c.setAttribute("cx", X(i)); c.setAttribute("cy", Y(v)); c.setAttribute("r", 5); return c; }));
  $("curve-range").textContent = S.range[1] ? `${num(S.range[0])} – ${num(S.range[1])} BPM` : "";
}
function curveDrag(e) {
  const r = $("curve").getBoundingClientRect(), i = Math.round(((e.clientX - r.left) / r.width * 300 - 14) / (272 / (S.curve.length - 1)));
  S.curve[Math.min(S.curve.length - 1, Math.max(0, i))] = Math.min(1, Math.max(0, (84 - (e.clientY - r.top) / r.height * 96) / 72));
  $("curve-preset").value = "custom"; drawCurve();
}
function drawGenres() {
  const count = new Map(); for (const t of S.tracks.values()) if (!t.is_fx && !t.error) count.set(t.genre, (count.get(t.genre) || 0) + 1);
  for (const g of S.genres) if (!count.has(g)) S.genres.delete(g);
  const names = [...count.keys()].sort((a, b) => genreName(a).localeCompare(genreName(b)));
  $("genres").replaceChildren(...names.map((g) => el("button", { type: "button", "aria-pressed": String(S.genres.has(g)), onclick: (e) => { S.genres.has(g) ? S.genres.delete(g) : S.genres.add(g); e.currentTarget.setAttribute("aria-pressed", S.genres.has(g)); saveDraft(); } }, genreName(g), el("small", {}, count.get(g)))));
  if (!count.has(S.libGenre)) S.libGenre = "";
  const pick = (g, label, n) => el("button", { type: "button", "aria-pressed": String(S.libGenre === g), onclick: () => { S.libGenre = S.libGenre === g ? "" : g; S.shown = 150; drawGenres(); drawLib(); } }, label, el("small", {}, n));
  $("lib-genre").replaceChildren(pick("", say("Tutti"), [...count.values()].reduce((s, n) => s + n, 0)), ...names.map((g) => pick(g, genreName(g), count.get(g))));
  $("free-list").replaceChildren(...[...new Set([...names, ...S.catalogue.flatMap((f) => f.genres.map((g) => g.name))])].map((g) => el("option", { value: genreName(g) })));
}

// ---------- scaletta ----------
const seq = () => S.rows.map((r) => ({ id: r.id, start: r.custom ? r.start : null, end: r.custom ? r.end : null, locked: r.locked, format: r.format }));
function remember() { S.history.push(JSON.stringify(seq())); if (S.history.length > 60) S.history.shift(); }
async function build() {
  const mine = ++turn, locked = S.rows.map((r, pos) => ({ pos, id: r.id, r })).filter((l) => l.r.locked);
  const res = await api("plan", { params: { ...params(), locked: locked.map(({ pos, id }) => ({ pos, id })) } });
  if (mine !== turn) return; if (res.rows.some((r) => !T(r.id))) await load();      // arrivato in libreria proprio adesso
  turn++; remember();
  const keep = new Map(locked.map((l) => [l.id, l.r]));
  S.range = res.range; warn(res.warnings);
  const next = res.rows.map((r) => { const k = keep.get(r.id); return k ? { id: r.id, locked: true, format: k.format, custom: k.custom, start: k.start, end: k.end } : r; });
  if (keep.size) { S.rows = next; await refresh(); } else { S.rows = res.rows; paint(); saveDraft(); }
  drawCurve();
}
let turn = 0;
/** Se nel frattempo la scaletta e cambiata ancora, la risposta vecchia si butta. */
async function refresh() {
  const mine = ++turn;
  if (S.rows.length) { const r = await api("describe", { params: params(), seq: seq() }); if (mine !== turn) return; if (r.rows.some((x) => !T(x.id))) { await load(); return; } S.rows = r.rows; }
  paint(); saveDraft();
}
const change = guard(async (fn) => { remember(); fn(); await refresh(); });
const order = guard(async () => { if (S.rows.length < 3) { toast(say("Aggiungi almeno tre brani alla scaletta.")); return; } const mine = ++turn, r = await api("arrange", { params: params(), seq: seq() }); if (mine !== turn) return; turn++; remember(); S.rows = r.rows; S.range = r.range; paint(); drawCurve(); saveDraft(); toast(say("Scaletta ordinata")); });
/** Partenze pronte, ricavate dai brani che ci sono davvero. */
function drawQuick() {
  const songs = [...S.tracks.values()].filter((t) => !t.is_fx && !t.error && t.bpm), count = new Map(); if (!songs.length) { $("quick").replaceChildren(); return; }
  for (const t of songs) { const b = Math.round(t.bpm / 5) * 5; count.set(b, (count.get(b) || 0) + 1); }
  const main = [...count].sort((a, b) => b[1] - a[1])[0][0], sorted = songs.map((t) => t.bpm).sort((a, b) => a - b), top = Math.round(sorted[Math.floor(sorted.length * .92)] / 5) * 5;
  const go = (label, info, set) => el("button", { type: "button", onclick: guard((e) => busy(e.currentTarget, async () => { restore({ minutes: 60, play_min: 90, play_max: 150, transition: 16, max_pitch: 6, key_mode: "auto", start_key: "", min_quality: "bassa", genres: [], bpm_min: 0, bpm_max: 10000, preset: "up", ui_curve: [...PRESETS.up], new_pct: null, ...set }); drawGenres(); S.seed = 0; await build(); })) }, el("b", {}, label), el("small", {}, info));
  $("quick").replaceChildren(go(say("Automatica"), say("1 ora, compatibilità armonica"), { auto: true }), go(say("Da {a} a {b} BPM", { a: main, b: Math.min(main + 20, 10000) }), say("1 ora, andamento in salita"), { bpm_min: main, bpm_max: main + 20 }), go(say("{bpm} BPM costanti", { bpm: main }), say("45 minuti, andamento costante"), { minutes: 45, bpm_min: main - 3, bpm_max: main + 3, preset: "flat", ui_curve: [...PRESETS.flat] }), top > main + 10 ? go(say("Fino a {bpm} BPM", { bpm: top }), say("90 minuti, andamento in salita"), { minutes: 90, bpm_max: top }) : "");
}
let draftTimer;
/** In Auto i valori scelti a mano restano scritti: si ritrovano tornando a "Scelgo io". */
const typed = () => ({ ...Object.fromEntries(NUMS.map((k) => [k, +$(k).value || 0])), ...Object.fromEntries(["key_mode", "start_key", "min_quality"].map((k) => [k, $(k).value])), half_double: $("half_double").checked });
const draft = () => ({ rows: seq(), name: $("set-name").value, setId: S.setId, params: { ...params(), ...typed(), ui_curve: S.curve, preset: $("curve-preset").value } });
function saveDraft() { clearTimeout(draftTimer); draftTimer = setTimeout(() => api("draft", draft()).catch(() => {}), 500); }
function warn(list) { $("warnings").replaceChildren(...(list || []).map((w) => el("div", {}, w))); }
function formats(value, first, onchange) {
  const s = el("select", { onchange: (e) => onchange(e.target.value), title: say("Formato di esportazione"), "aria-label": say("Formato di esportazione") }, first && el("option", { value: "" }, first),
    ...[["auto", first ? "Auto" : say("Automatico: MP3 invariati, altri formati in MP3 320")], ["mp3", "MP3" + (first ? "" : " 320 kbps")], ["wav", "WAV"], ["aiff", "AIFF"], ["flac", "FLAC"], ["m4a", "M4A" + (first ? "" : " (AAC 256)")], ["originale", say("Originale")]].map(([v, t]) => el("option", { value: v }, t)));
  s.value = value || (first ? "" : "auto"); return s;
}
async function vote(id, v) {
  const next = T(id).vote === v ? 0 : v; await api("edit", { id, changes: { vote: next } }); return (T(id).vote = next);
}
function voteButtons(id, after) {
  const t = T(id); const mk = (v, name, label) => ico(name, label, guard(async () => { await vote(id, v); after(); }), t.vote === v);
  return [mk(1, "heart", say("Mi piace")), mk(-1, "ban", say("Non suggerire più"))];
}
function paint() {
  const rows = S.rows, last = rows[rows.length - 1];
  $("empty").hidden = rows.length > 0; $("rows").hidden = $("matrix").hidden = !rows.length;
  $("undo").disabled = !S.history.length; for (const b of ["set-save", "set-play", "set-export", "set-order", "again"]) $(b).disabled = !rows.length; if (!rows.length) drawQuick();
  const hard = rows.filter((r) => r.trans && r.trans.level !== "facile").length;
  $("set-info").textContent = rows.length ? `${many(rows.length, "1 brano", "{n} brani")}, ${clock(last.at + last.play)}${hard ? `, ${say("{n} da verificare", { n: hard })}` : ""}` : ""; $("set-info").title = hard ? many(hard, "1 passaggio di difficoltà media o alta, indicato tra un brano e l'altro", "{n} passaggi di difficoltà media o alta, indicati tra un brano e l'altro") : "";
  const top = $("rows").scrollTop;
  $("rows").replaceChildren(...rows.map(rowView)); $("rows").scrollTop = top;
  for (const c of $("rows").querySelectorAll("canvas")) seen.observe(c);
  drawChart(); mark(); if (!$("live").hidden) drawLive();
}
const seen = new IntersectionObserver((list) => list.forEach(async (e) => {
  if (!e.isIntersecting) return; seen.unobserve(e.target);
  const r = S.rows[+e.target.dataset.i], t = r && T(r.id); if (t) drawWave(e.target, await wave(t.id), { duration: t.duration, start: r.start, end: r.end, step: 2 });
}), { rootMargin: "300px" });
function rowView(r, i) {
  const t = T(r.id), at = () => S.rows.indexOf(r);         // tra un clic e l'altro la riga puo essersi spostata
  const grip = el("button", { type: "button", class: "grip ico", "aria-label": say("Sposta {title}: trascina oppure usa le frecce", { title: t.title }), title: say("Trascina per spostare"), onpointerdown: (e) => dragStart(e, i),
    onkeydown: (e) => { const d = { ArrowUp: -1, ArrowDown: 1 }[e.key], k = at(); if (d && k >= 0 && S.rows[k + d]) { e.preventDefault(); change(() => S.rows.splice(k + d, 0, S.rows.splice(k, 1)[0])).then(() => $("rows").children[k + d]?.querySelector(".grip").focus()); } } }, icon("grip"));
  const line = el("div", { class: "line" }, keyTile(t.camelot, r.bpm), grip, art(r.id, () => P.ctx && P.mode === "mix" && P.index === i && !P.pair && deck().id === r.id ? toggle() : playRow(i)),
    el("div", { class: "name" }, el("b", { title: t.title }, t.title), el("span", {}, `${t.artist || say("Artista sconosciuto")}, ${genreName(t.genre)}, ${clock(r.play)}`)),
    el("canvas", { class: "mini", "data-i": i, title: say("In evidenza la parte riprodotta"), onclick: (e) => { const b = e.currentTarget.getBoundingClientRect(); playRow(i, (e.clientX - b.left) / b.width * t.duration); } }),
    el("span", { class: "at", title: say("Punto del set in cui entra il brano") }, clock(r.at)),
    el("div", { class: "tools" }, ...voteButtons(r.id, paint), ico("lock", r.locked ? say("Sblocca posizione") : say("Blocca posizione"), () => change(() => { r.locked = !r.locked; }), !!r.locked),
      ico("swap", say("Sostituisci"), guard(() => at() >= 0 && swap(at()))), ico("mix", say("Brani compatibili"), () => openMatch(r.id)), formats(r.format, say("Formato"), (v) => change(() => { r.format = v || null; })),
      ico("x", say("Rimuovi"), guard(async () => { await change(() => { const k = at(); if (k < 0) return; S.excluded.push(r.id); S.rows.splice(k, 1); }); syncControls(); api("event", { id: r.id, kind: "removed" }); }))));
  const item = el("li", { class: "item", "data-i": i });
  if (r.trans) item.append(el("div", { class: "trans " + r.trans.level, style: `--from:${keyColor(T(S.rows[i - 1].id).camelot)};--to:${keyColor(t.camelot)}` }, el("b", {}, { facile: say("Passaggio facile"), attenzione: say("Passaggio medio"), difficile: say("Passaggio difficile") }[r.trans.level]), `${r.trans.tempo}, ${r.trans.why}, ${r.trans.wave}`, el("button", { type: "button", onclick: () => playTransition(i - 1) }, say("Ascolta passaggio"))));
  item.append(line); return item;
}
/** La scaletta come una matrice di led: ogni colonna e un pezzo di tempo, alta quanto i BPM e del colore della tonalita. Il punto chiaro e l'andamento che hai chiesto. */
const DOT = 6, MX = { cols: 0, hover: -1, head: -1, seen: false };
function drawChart() {
  const c = $("chart"), rows = S.rows, w = c.clientWidth, h = c.clientHeight; if (!rows.length || !w) return;
  const left = 34, lines = Math.floor((h - 18) / DOT), cols = Math.floor((w - left) / DOT), last = rows[rows.length - 1], total = last.at + last.play, v = rows.flatMap((r) => [r.bpm, r.target || r.bpm]), lo = Math.min(...v), hi = Math.max(...v);
  let i = 0; const at = Array.from({ length: cols }, (_, k) => { const s = (k + .5) / cols * total; while (rows[i + 1] && rows[i + 1].at <= s) i++; return i; });
  Object.assign(MX, { cols, lines, left, total, lo, hi, at, up: (b) => hi - lo < 1 ? Math.round(lines / 2) : 3 + Math.round((b - lo) / (hi - lo) * (lines - 3)) });
  if (MX.seen || matchMedia("(prefers-reduced-motion: reduce)").matches) return dots(cols);
  MX.seen = true; const t0 = performance.now(), run = (now) => { const k = Math.min(1, (now - t0) / 700); dots(Math.round(cols * (1 - (1 - k) ** 3))); if (k < 1) requestAnimationFrame(run); }; requestAnimationFrame(run);       // si accende una volta sola, da sinistra
}
function dots(until = MX.cols) {
  const c = $("chart"), rows = S.rows, w = c.clientWidth, h = c.clientHeight; if (!rows.length || !w || MX.at.at(-1) >= rows.length) return;
  const g = pen(c), { left, lines, total } = MX, X = (k) => left + (k + .5) * DOT, Y = (n) => (lines - n + .5) * DOT, one = MX.hover >= 0 ? MX.hover : MX.head >= 0 ? MX.at[MX.head] : -1;
  for (let k = 0; k < MX.cols; k++) {
    const r = rows[MX.at[k]], up = k < until ? MX.up(r.bpm) : 0, aim = k < until && r.target ? MX.up(r.target) : 0, color = tone(T(r.id)?.camelot), dim = one < 0 || one === MX.at[k] ? 1 : .55;
    for (let n = 1; n <= lines; n++) {
      if (k === MX.head || n === aim) { g.globalAlpha = 1; g.fillStyle = BAND[2]; spot(g, X(k), Y(n), k === MX.head ? 1.5 : 1.9); }
      else if (n <= up) { g.globalAlpha = dim * (.35 + .65 * n / up); g.fillStyle = color; spot(g, X(k), Y(n), 1.9); }
      else { g.globalAlpha = 1; g.fillStyle = BAND[5]; spot(g, X(k), Y(n), 1); }
    }
  }
  g.globalAlpha = 1; g.fillStyle = BAND[6]; g.font = "12px Bahnschrift, sans-serif"; g.textAlign = "left"; g.textBaseline = "top"; g.fillText(Math.round(MX.hi), 0, 0);
  if (MX.hi - MX.lo >= 1) { g.textBaseline = "bottom"; g.fillText(Math.round(MX.lo), 0, lines * DOT); }
  const wide = w - left, step = [5, 10, 15, 30, 60, 120, 240].find((m) => m * 60 / total * wide > 74) || 480; g.textBaseline = "alphabetic";
  for (let m = 0; m * 60 < total; m += step) { const x = left + m * 60 / total * wide; if (x < w - 40) g.fillText(m ? `${m} min` : say("inizio"), x, h - 1); }
}
/** Il segno di dove sta suonando il mix: si ridisegna solo quando passa alla colonna dopo. */
function headAt() {
  const r = P.mode === "mix" && !P.pair ? S.rows[P.index] : null, on = r && r.id === deck()?.id, k = on && MX.total ? Math.min(MX.cols - 1, Math.max(0, Math.floor((r.at + Math.min(r.play, Math.max(0, deck().a.currentTime - r.start))) / MX.total * MX.cols))) : -1;
  if (k !== MX.head) { MX.head = k; if (!$("tab-set").hidden) dots(); }
}
function chartHover(e) {
  const tip = $("chart-tip"), k = e ? Math.floor((e.offsetX - MX.left) / DOT) : -1, i = k >= 0 && k < MX.cols ? MX.at[k] : -1, r = S.rows[i], t = r && T(r.id); if (i !== MX.hover) { MX.hover = r ? i : -1; dots(); }
  tip.hidden = !t; if (t) { tip.textContent = `${t.title}, ${num(r.bpm)} BPM, ${t.camelot || "?"}`; tip.style.left = Math.min(Math.max(0, e.offsetX - tip.offsetWidth / 2), $("chart").clientWidth - tip.offsetWidth) + "px"; }
}
$("chart").addEventListener("pointermove", chartHover); $("chart").addEventListener("pointerleave", () => chartHover());
$("chart").addEventListener("click", () => { const n = $("rows").children[MX.hover]; if (!n) return; n.scrollIntoView({ block: "center", behavior: "smooth" }); n.classList.add("found-row"); setTimeout(() => n.classList.remove("found-row"), 1200); });
async function swap(i) {
  const { ids } = await api("alternatives", { params: params(), seq: seq(), index: i }); if (ids.some((id) => !T(id))) await load();
  $("swap-list").replaceChildren(...(ids.length ? ids.map((id) => { const t = T(id); return el("div", { class: "entry" }, art(id, () => playSingle(id)), el("div", { class: "name" }, el("b", {}, t.title), el("span", {}, `${t.artist}, ${genreName(t.genre)}`)), el("span", { class: "bpm" }, num(t.bpm)), keyBadge(t.camelot),
    el("button", { type: "button", onclick: () => { $("swap").close(); change(() => { S.rows[i] = { id, locked: S.rows[i].locked }; }); } }, say("Scegli"))); }) : [el("p", {}, say("Nessun altro brano corrisponde ai criteri."))]));
  $("swap").showModal();
}
function dragStart(e, from) {
  if (e.button) return; e.preventDefault();
  const list = $("rows"), items = [...list.children], me = items[from], grip = e.currentTarget, y0 = e.clientY, s0 = list.scrollTop, box = items.map((n) => ({ mid: n.offsetTop + n.offsetHeight / 2, h: n.offsetHeight }));
  let to = from, y = y0, raf, moved = false; grip.setPointerCapture(e.pointerId); me.classList.add("drag");
  const step = () => {
    if (!grip.isConnected) { done({ type: "" }); return; }           // l'elenco e stato ridisegnato sotto il dito
    if (!moved) { raf = requestAnimationFrame(step); return; }
    const b = list.getBoundingClientRect(); if (y < b.top + 50) list.scrollTop -= 9; else if (y > b.bottom - 50) list.scrollTop += 9;
    const dy = y - y0 + list.scrollTop - s0, mid = box[from].mid + dy; me.style.transform = `translateY(${dy}px)`;
    to = from; box.forEach((x, i) => { if (i > from && mid > x.mid) to = Math.max(to, i); if (i < from && mid < x.mid) to = Math.min(to, i); });
    items.forEach((n, i) => { if (i !== from) n.style.transform = i > from && i <= to ? `translateY(${-box[from].h}px)` : i < from && i >= to ? `translateY(${box[from].h}px)` : ""; });
    raf = requestAnimationFrame(step);
  };
  const move = (ev) => { y = ev.clientY; moved ||= Math.abs(y - y0) > 4; };
  const done = (ev) => { cancelAnimationFrame(raf); grip.removeEventListener("pointermove", move); grip.removeEventListener("pointerup", done); grip.removeEventListener("pointercancel", done); me.classList.remove("drag"); items.forEach((n) => (n.style.transform = ""));
    if (ev.type === "pointerup" && to !== from) change(() => S.rows.splice(to, 0, S.rows.splice(from, 1)[0])); };
  grip.addEventListener("pointermove", move); grip.addEventListener("pointerup", done); grip.addEventListener("pointercancel", done); step();
}
function drawSets() {
  $("sets").replaceChildren(el("option", { value: "" }, S.sets.some((s) => !s.body.list) ? say("Scalette salvate") : say("Nessuna salvata")), ...S.sets.filter((s) => !s.body.list).map((s) => el("option", { value: s.id }, s.name))); $("sets").value = S.setId || ""; $("set-del").hidden = !S.setId; drawLists();
}

// ---------- libreria ----------
const COMPARE = new Intl.Collator(LANG, { numeric: true });
const squash = (s) => plain(s).replace(/[^\p{L}\p{N}]+/gu, "");
/** Se la ricerca e il nome di un genere ("hard-techno", "schranz") valgono solo i brani di quel genere, non chi ha quella parola nel titolo. */
function byGenre(text) {
  const typed = squash(text); if (!typed) return null;
  const want = S.aliases[typed] || [...new Set([...S.tracks.values()].map((t) => t.genre))].find((g) => squash(g) === typed || squash(genreName(g)) === typed); if (!want) return null;
  const real = (g) => S.aliases[squash(g)] || g, fits = (g) => g === want || real(g) === want || (!S.aliases[squash(g)] && g.split(/\s*[&/,]\s*/).some((p) => real(p) === want));
  const list = new Set([...S.tracks.values()].map((t) => t.genre).filter(fits)); return list.size ? list : null;
}
/** Dove si cerca: scritto una volta sola, finche il brano non cambia. */
const hay = (t) => t.hay ??= plain(`${t.title} ${t.artist} ${t.genre} ${genreName(t.genre)} ${t.camelot} ${Math.round(t.bpm || 0)}`);
function libList() {
  const only = byGenre($("q").value);
  const words = plain($("q").value).split(/\s+/).filter(Boolean), g = S.libGenre, show = $("lib-show").value;
  const mine = LISTS.get(listNow()), list = [...S.tracks.values()].filter((t) => (!g || t.genre === g) && (mine ? mine.has(t.id) || mine.has(t.instead_of) : show === "fx" ? t.is_fx : show === "songs" ? !t.is_fx : show === "new" ? t.is_new : show === "low" ? improvable(t) : show === "ready" ? B.found.some((r) => r.id === t.id) : show === "better" ? !!t.instead_of : show === "doubt" ? !t.is_fx && t.bpm_conf < .6 && !t.fixed_bpm : show === "check" ? t.genre === "To Check" : show === "keys" ? !t.is_fx && t.key_conf < .15 && !t.fixed_key : show === "copies" ? t.copies > 1 : show === "guest" ? t.guest : t.vote > 0)
    && (only ? only.has(t.genre) : words.every((w) => hay(t).includes(w))));
  if (show === "copies") return list.sort((a, b) => COMPARE.compare(a.same_as, b.same_as) || b.cutoff - a.cutoff);
  const [k, d] = S.sort; return list.sort((a, b) => d * (typeof a[k] === "number" || typeof b[k] === "number" ? (a[k] ?? -1) - (b[k] ?? -1) : k === "genre" ? COMPARE.compare(genreName(a[k] || ""), genreName(b[k] || "")) : COMPARE.compare(a[k] || "", b[k] || "")) || COMPARE.compare(a.artist, b.artist));
}
function drawLib() {
  const list = libList(), inSet = new Set(S.rows.map((r) => r.id)); drawLow(); $("list-open").hidden = !listNow();
  $("lib-info").textContent = `${many(list.length, "1 brano", "{n} brani")}, ${mb(list.reduce((s, t) => s + t.size, 0))}`; $("more").hidden = list.length <= S.shown;
  document.querySelectorAll("#lib th[data-sort]").forEach((th) => th.dataset.sort === S.sort[0] ? th.setAttribute("aria-sort", S.sort[1] > 0 ? "ascending" : "descending") : th.removeAttribute("aria-sort"));
  $("lib").tBodies[0].replaceChildren(...list.slice(0, S.shown).map((t) => {
    if (t.error) return el("tr", {}, el("td"), el("td", { colSpan: 9 }, el("div", { class: "name" }, el("b", {}, t.title), el("span", { class: "q-bassa" }, say("Non leggibile: {why}", { why: t.error })))), el("td", {}, el("div", { class: "tools" }, !t.guest && bin(t))));
    const edit = guard((c) => fix(t.id, { changes: c }));
    const bpm = el("input", { class: "cell", value: num(t.bpm), "aria-label": say("BPM di {title}", { title: t.title }), onchange: (e) => { const v = parseFloat(e.target.value.replace(",", ".")); v > 0 ? edit({ bpm: v }) : drawLib(); } });
    const doubt = t.bpm_conf < .6 && !t.fixed_bpm;
    return el("tr", {}, el("td", {}, art(t.id, () => playSingle(t.id))), el("td", {}, el("div", { class: "name" }, el("b", { title: t.title }, t.title), el("span", {}, t.is_new && el("i", { class: "new" }, say("nuovo")), t.artist || say("Artista sconosciuto")))), el("td", {}, el("input", { class: "cell genre-in", list: "all-genres", value: genreName(t.genre), title: say("Cambia genere"), "aria-label": say("Genere di {title}", { title: t.title }), onchange: (e) => edit({ genre: genreValue(e.target.value.trim()) || null }).then(drawGenres) }),
        t.genre === "To Check" && t.genre_alts?.length > 0 && el("div", { class: "alts" }, el("span", { class: "doubt", title: say("Generi più probabili: {list}", { list: t.genre_alts.map(genreName).join(", ") }) }, `${genreName(t.genre_alts[0])}?`), t.genre_alts.map((g) => el("button", { class: "half", title: say("Imposta il genere {genre}", { genre: genreName(g) }), onclick: () => edit({ genre: g }).then(drawGenres) }, genreName(g))))),
      el("td", {}, bpm, (doubt || t.bpm_parts?.length > 0) && el("div", { class: "alts" }, el("span", { class: "doubt", title: [doubt && say("BPM incerto: verifica e correggi"), t.bpm_parts?.length && say("BPM variabile: {list}", { list: t.bpm_parts.map(([s, v]) => say("{bpm} da {time}", { bpm: num(v), time: clock(s) })).join(", ") })].filter(Boolean).join(". ") }, doubt ? say("incerto") : say("cambia")), doubt && (t.bpm_alts?.length ? t.bpm_alts : [t.bpm / 2, t.bpm * 2]).slice(0, 2).map((v) => el("button", { class: "half", title: say("Usa {bpm} BPM", { bpm: num(v) }), onclick: () => edit({ bpm: v }) }, String(Math.round(v)))))),
      el("td", {}, el("input", { class: "cell key key-in " + (keyParts(t.camelot)?.[2].toLowerCase() || "none"), style: `--h:${hue(+(keyParts(t.camelot)?.[1] || 0))}`, value: t.camelot || "", placeholder: "–", "aria-label": say("Tonalità di {title}", { title: t.title }), title: say("Modifica, es. 5A"), onchange: (e) => edit({ camelot: e.target.value.trim().toUpperCase() }).then(drawLib) }), t.key_conf < .15 && !t.fixed_key && el("span", { class: "doubt", title: say("Tonalità incerta. Alternativa: {keys}", { keys: (t.key_alts || []).join(", ") }) }, say("incerta"))),
      el("td", { title: say("{n} su 10", { n: num(t.energy) }) }, el("span", { class: "meter" }, el("i", { style: `width:${Math.round(t.energy) * 10}%` }))),
      qualityCell(t),
      el("td", { class: "muted" }, clock(t.duration)), el("td", { class: "muted size" }, kg(t.size)), el("td", {}, el("div", { class: "tools" }, ...voteButtons(t.id, drawLib))),
      el("td", {}, el("div", { class: "tools" }, ico("mix", say("Brani compatibili"), () => openMatch(t.id)), ico("plus", inSet.has(t.id) ? say("Già in scaletta: aggiungi di nuovo") : say("Aggiungi alla scaletta"), guard(async () => { await change(() => S.rows.push({ id: t.id })); api("event", { id: t.id, kind: "added" }); toast(say("Aggiunto: {title}", { title: t.title })); })), !t.guest && bin(t))));
  }));
}
const bin = (t) => ico("trash", say("Sposta nel cestino"), (e) => toTrash(t.id, e.currentTarget));

// ---------- abbina ----------
const M = { id: null, rows: [], ticket: 0 };
function openMatch(id) { if (id !== M.id) { leavePair(); M.rows = []; } M.id = id; tab("mix"); return loadMatch(); }
function drawPick() {
  const words = plain($("m-q").value).split(/\s+/).filter(Boolean);
  const only = byGenre($("m-q").value), list = [...S.tracks.values()].filter((t) => !t.is_fx && !t.error && (only ? only.has(t.genre) : words.every((w) => hay(t).includes(w)))).sort((a, b) => COMPARE.compare(a.artist, b.artist) || COMPARE.compare(a.title, b.title));
  $("m-list").replaceChildren(...list.slice(0, 200).map((t) => el("button", { type: "button", class: "pickrow", "aria-pressed": String(t.id === M.id), onclick: guard(() => openMatch(t.id)) }, cover(t.id), el("span", { class: "name" }, el("b", {}, t.title), el("span", {}, t.artist || say("Artista sconosciuto"))), el("span", { class: "bpm" }, num(t.bpm)), keyBadge(t.camelot))));
}
const loadMatch = guard(async () => {
  if (!M.id || !T(M.id)) { M.rows = []; drawMatch(); return; } const mine = ++M.ticket, { rows } = await api("match", { id: M.id }); if (mine !== M.ticket) return; M.rows = rows; drawPick(); drawMatch();
});
function matchRow(r, from, small) {
  const t = T(r.id); if (!t) return "";
  return el("div", { class: "entry match " + r.level }, el("span", { class: "score", title: say("Punteggio di compatibilità, da 0 a 100") }, r.score), art(r.id, () => playSingle(r.id)),
    el("div", { class: "name" }, el("b", { title: t.title }, t.title), el("span", {}, small ? `${r.tempo}, ${r.why}` : `${t.artist || say("Artista sconosciuto")}, ${genreName(t.genre)}`), !small && el("span", { class: "why" }, [r.tempo, r.why, r.wave].filter(Boolean).join(", "))),
    el("span", { class: "bpm" }, num(t.bpm)), keyBadge(t.camelot), !small && el("button", { type: "button", "data-mark": "head", "data-pair": `${from} ${r.id}`, onclick: (e) => busy(e.currentTarget, () => playPair(from, r.id)) }, say("Ascolta passaggio")),
    el("button", { type: "button", "data-mark": "plus", title: say("Inserisce il brano dopo quello di partenza"), onclick: guard(() => putAfter(from, r.id)) }, small ? say("Inserisci dopo") : say("Aggiungi")));
}
async function putAfter(from, id) {
  const both = !S.rows.some((r) => r.id === from);
  await change(() => { let k = S.rows.findIndex((r) => r.id === from); if (k < 0) { S.rows.push({ id: from }); k = S.rows.length - 1; } S.rows.splice(k + 1, 0, { id }); });
  api("event", { id, kind: "added" }); toast(both ? say("Aggiunti alla scaletta: {a} e {b}", { a: T(from).title, b: T(id).title }) : say("{title}: inserito dopo {from}", { title: T(id).title, from: T(from).title }));
}
function drawMatch() {
  const t = T(M.id); $("m-genre").closest(".bar").hidden = !t; $("m-rows").classList.toggle("bare", !t);
  if (!t) { $("m-head").replaceChildren(el("h2", {}, say("Brani compatibili"))); $("m-rows").replaceChildren(nothing(say("Nessun brano selezionato"), say("Seleziona un brano a sinistra per vedere quelli compatibili per BPM, tonalità, energia e suono, e ascoltare il passaggio."))); return; }
  $("m-head").replaceChildren(art(t.id, () => playSingle(t.id)), el("div", { class: "name" }, el("b", {}, t.title), el("span", {}, `${t.artist || say("Artista sconosciuto")}, ${genreName(t.genre)}`)), el("span", { class: "bpm" }, num(t.bpm)), keyBadge(t.camelot), el("button", { type: "button", "data-mark": "base", title: say("Batteria, basso e melodia negli stessi BPM e tonalità"), onclick: guard(() => baseFor(t.id)) }, say("Crea loop")));
  const list = M.rows.filter((r) => T(r.id) && (!$("m-easy").checked || r.level === "facile") && (!$("m-new").checked || T(r.id).is_new) && (!$("m-genre").checked || T(r.id).genre === t.genre));
  $("m-info").textContent = many(list.length, "1 brano compatibile", "{n} brani compatibili");
  $("m-rows").replaceChildren(...(list.length ? list.map((r) => matchRow(r, t.id)) : [el("p", { class: "muted" }, say("Nessun brano compatibile con questi filtri. Modifica i filtri o cerca altri brani nella scheda Scopri."))])); mark();
}

// ---------- live ----------
const LIVE = { i: 0, alt: 0 };
const live = guard(async (on) => {
  if (on && !S.rows.length) { toast(say("Nessuna scaletta aperta: creane o aprine una.")); return; }
  if (on && P.ctx && P.mode === "mix") LIVE.i = Math.max(0, P.index);
  document.body.classList.toggle("is-live", on); $("live").hidden = !on; if (on) drawLive(); else paint(); await api("live", { on });
});
function liveCard(box, r, label, next) {
  if (!r) { box.replaceChildren(keyTile("", 0), el("div", { class: "ltext" }, el("span", { class: "muted" }, label), el("b", {}, say("Fine della scaletta")))); box.firstChild.replaceChildren(); return; }
  const t = T(r.id);
  box.replaceChildren(keyTile(t.camelot, r.bpm), el("div", { class: "ltext" }, el("span", { class: "muted" }, label), el("b", {}, t.title), el("span", { class: "muted" }, t.artist), el("span", {}, say("da {a} a {b}", { a: clock(r.start), b: clock(r.end) })),
    next && r.trans ? el("span", { class: "trans " + r.trans.level }, el("b", {}, r.trans.tempo), `, ${r.trans.why}`) : ""));
}
function drawLive() {
  LIVE.i = Math.min(LIVE.i, Math.max(0, S.rows.length - 1)); const r = S.rows[LIVE.i], n = S.rows[LIVE.i + 1]; if (!r) return;
  $("l-count").textContent = say("{n} di {total}", { n: LIVE.i + 1, total: S.rows.length }); liveCard($("l-now"), r, say("In riproduzione")); liveCard($("l-next"), n, say("Prossimo"), true); $("l-go").disabled = !n; $("l-prev").disabled = !LIVE.i;
  $("l-list").replaceChildren(...S.rows.map((x, k) => el("li", { class: k < LIVE.i ? "done" : k === LIVE.i ? "here" : "" }, el("button", { type: "button", onclick: () => { LIVE.i = k; drawLive(); } }, el("span", { class: "name" }, el("b", {}, T(x.id).title), el("span", {}, T(x.id).artist)), el("span", { class: "bpm" }, num(x.bpm)), keyBadge(T(x.id).camelot)))));
  const mine = ++LIVE.alt; api("match", { id: r.id }).then(({ rows }) => { if (mine !== LIVE.alt) return; const used = new Set(S.rows.map((x) => x.id)); $("l-alt").replaceChildren(...rows.filter((x) => !used.has(x.id) && T(x.id)).slice(0, 5).map((x) => matchRow(x, r.id, true))); }).catch(() => {});
}

// ---------- scopri ----------
async function want(title, artist, remove) { S.wanted = (await api("want", { title, artist, remove })).wanted; drawWanted(); }
const wantButton = (title, artist) => el("button", { type: "button", "data-mark": "mark", title: say("Aggiungi alla wishlist"), onclick: guard(async (e) => { const b = e.currentTarget; await want(title, artist); b.textContent = say("In wishlist"); b.disabled = true; }) }, say("Wishlist"));
function drawWanted() {
  $("want-all").hidden = S.wanted.length < 2; $("want-badge").hidden = !S.wanted.length; $("want-badge").textContent = S.wanted.length;
  $("wanted").replaceChildren(...(S.wanted.length ? S.wanted.map((w) => el("div", { class: "entry" }, songBits(w), el("div", { class: "name" }, el("b", {}, w.title), el("span", {}, w.artist)), shops(w, ["beatport", "bandcamp", "apple"]), ico("x", say("Rimuovi"), guard(() => want(w.title, w.artist, true))))) : [nothing(say("Wishlist vuota"), say("Aggiungi brani dagli altri elenchi di Scopri o dai campi qui sopra, poi scaricali tutti insieme."))]));
}
$("news").append(nothing(say("Nuove uscite"), say("Premi “Cerca uscite” per vedere le uscite recenti degli artisti in libreria."))); $("artists").append(nothing(say("Artisti consigliati"), say("Premi “Trova artisti” per ottenere suggerimenti basati sugli artisti più ascoltati."))); $("free").append(nothing(say("Musica Creative Commons"), say("Inserisci un genere e premi “Cerca” per trovare album completi, gratuiti e con licenza aperta."))); $("c-list").append(nothing(say("Nessun file selezionato"), say("Premi “Scegli file…” per selezionare uno o più file.")));
async function findNews() {
  for (;;) {
    const { rows, left, total, busy: full } = await api("news"); drawNews(rows, left);
    if (full) { toast(say("Risultati parziali: MusicBrainz non è disponibile. Riprova tra un minuto."), true); break; }
    if (!left) break; $("news-go").textContent = say("Artista {n} di {total}…", { n: total - left, total });
  }
}
function drawNews(rows, left) {
  $("news").replaceChildren(...(rows.length ? rows.map((r) => el("div", { class: "entry" }, songBits(r), el("span", { class: "at" }, r.date.slice(0, 7).split("-").reverse().join("/")), el("div", { class: "name" }, el("b", {}, r.title), el("span", {}, r.artist)), shops({ title: r.title, artist: r.artist }), wantButton(r.title, r.artist))) : [el("p", { class: "muted" }, left ? "" : say("Nessuna nuova uscita trovata."))]));
}
async function findArtists() {
  const { artists } = await api("similar");
  $("artists").replaceChildren(...(artists.length ? artists.map((a) => { const songs = el("div"); return el("div", { class: "card" }, el("b", {}, a.name), el("span", { class: "muted" }, a.like.length ? say("Simile a {names}", { names: a.like.slice(0, 3).join(", ") }) : say("Artista preferito, nessun brano in libreria")),
    el("div", { class: "shops" }, a.mbid && el("button", { type: "button", onclick: guard(async (e) => { const b = e.currentTarget; await busy(b, async () => { const { tracks } = await api("artist-tracks", { mbid: a.mbid }); songs.className = "list"; songs.replaceChildren(...(tracks.length ? tracks.map((x) => el("div", {}, el("div", { class: "row" }, songBits({ title: x.title, artist: a.name }), el("span", {}, x.title, " ", el("small", { class: "muted" }, x.date.slice(0, 4)))), shops({ title: x.title, artist: a.name }), wantButton(x.title, a.name))) : [say("Nessun brano trovato.")])); }); }) }, say("Brani recenti")), el("button", { type: "button", onclick: guard(async (e) => { const c = e.currentTarget.closest(".card"); await api("hide-artist", { name: a.name }); c.remove(); }) }, say("Non mi interessa"))), songs); }) : [el("p", {}, say("Nessun suggerimento disponibile. Valuta alcuni brani o aggiungi artisti preferiti nelle Impostazioni."))]));
}
let freePage = 1, freeGenre = "", albums = 0;
async function searchFree(page) {
  const typed = $("free-q").value.trim(); if (!typed) return; const genre = page > 1 ? freeGenre : genreValue([...$("free-list").options].map((o) => o.value).find((g) => plain(g) === plain(typed)) || typed); const r = await api("free-search", { genre, page }); freePage = page; freeGenre = genre;
  $("free-info").textContent = many(r.total, "1 album trovato", "{n} album trovati"); const nodes = r.items.map((it) => { const inner = el("div", { class: "list inner", hidden: true });
    const open = guard(async (e) => { const b = e.currentTarget; if (inner.childElementCount) { inner.hidden = !inner.hidden; return; } await busy(b, async () => { const { tracks } = await api("free-tracks", { id: it.id }); inner.hidden = false;
      inner.replaceChildren(...(tracks.length ? tracks.map((t) => el("div", { class: "entry" }, ico("play", say("Ascolta l'anteprima"), () => sample(t.url)), el("div", { class: "name" }, el("b", {}, t.title), el("span", {}, `${t.artist || it.artist}, ${clock(t.seconds)}, ${mb(t.size)}`)),
        el("button", { type: "button", onclick: guard(async (ev) => { const x = ev.currentTarget; x.textContent = say("Download in corso…"); try { await busy(x, () => api("free-download", { id: it.id, file: t.file, artist: t.artist || it.artist, title: t.title, genre })); x.textContent = say("Scaricato"); x.disabled = true; watch(); } catch (err) { x.textContent = say("Scarica"); throw err; } }) }, say("Scarica")))) : [say("Nessun MP3 in questo album.")])); }); });
    return el("div", {}, el("div", { class: "entry" }, picture(`https://archive.org/services/img/${it.id}`), el("div", { class: "name" }, el("b", {}, it.title), el("span", {}, [it.artist, it.year, it.license].filter(Boolean).join(", "))), el("button", { type: "button", onclick: open }, say("Brani")), el("button", { type: "button", onclick: guard((e) => wholeAlbum(e.currentTarget, it, genre)) }, say("Tutto l'album"))), inner); });
  page > 1 ? $("free").append(...nodes) : $("free").replaceChildren(...(nodes.length ? nodes : [el("p", { class: "muted" }, say("Nessun album trovato. Prova un genere più ampio, per esempio hardcore o techno."))])); $("free-more").hidden = page * 24 >= r.total;
}
/** Un brano alla volta, cosi si vede a che punto e e si puo fermare; quelli gia presi non si riscaricano. */
async function wholeAlbum(b, it, genre) {
  if (b.stop) { b.stop(); return; }
  const via = $("free-via").value, text = say("Tutto l'album");
  if (via !== "app") { await busy(b, () => api("free-album", { id: it.id, via, genre })); if (via === "qbittorrent") toast(say("Inviato a qBittorrent. Al termine i brani arrivano in libreria. Se il download non si completa, seleziona Lorpbox.")); return; }
  const { tracks } = await busy(b, () => api("free-tracks", { id: it.id })); it.got ||= new Set();
  const todo = tracks.filter((t) => !it.got.has(t.file)); let on = true, bad = 0; albums++; b.stop = () => { on = false; b.textContent = say("Interruzione in corso…"); };
  for (const t of todo) {
    if (!on) break; b.textContent = say("Interrompi ({n} di {total})", { n: it.got.size + bad + 1, total: tracks.length });
    try { await api("free-download", { id: it.id, file: t.file, artist: t.artist || it.artist, title: t.title, genre }); it.got.add(t.file); watch(); } catch { bad++; }
  }
  albums--; b.stop = null; const all = tracks.length > 0 && it.got.size === tracks.length; b.disabled = all; b.textContent = all ? say("Scaricato") : text;
  toast(!tracks.length ? say("Nessun MP3 in questo album.") : say("{n} brani su {total} scaricati", { n: it.got.size, total: tracks.length }) + (bad ? say(". Riprova più tardi per gli altri.") : ""), !!bad);
}
const rowItem = (i) => ({ path: i.value, genre: genreValue(i.closest(".entry").querySelector(".genre").value.trim()) });
/** Copia i file scelti tra i brani nuovi: gli originali restano nelle cartelle monitorate. */
const takeIn = (button, items) => busy(button, async () => {
  const r = await api("import", { items }); S.wanted = r.wanted; drawWanted(); toast(many(r.count, "1 brano importato", "{n} brani importati")); await watch(); await loadDownloads();
});
const heard = new Map(); let measuring = 0;
const heardKey = (f) => [f.path, f.ts, f.size].join("|");
function showQuality(f, row) {
  const m = heard.get(heardKey(f)), at = row.querySelector(".dl-q"); if (!m) { at.textContent = say("analisi…"); return; }
  const broken = m.error || m.short; at.className = "dl-q " + (broken ? "q-bassa" : "q-" + m.quality);
  at.textContent = m.short ? say("incompleto") : m.error ? say("non leggibile") : `${say(m.quality)}, ${num(m.cutoff / 1000)} kHz${m.inflated ? say(" (ricodificato)") : ""}`;
  at.title = m.error || (m.short ? say("Il file contiene meno audio di quanto dichiarato") : say("{n} kbps dichiarati, {time}", { n: m.bitrate, time: clock(m.seconds) }));
  if (broken) for (const x of row.querySelectorAll("input[type=checkbox], .take")) { x.checked = false; x.disabled = true; }
}
/** Una alla volta e solo mentre guardi l'elenco, per non pesare mentre suoni. */
async function measureAll(rows) {
  const turn = ++measuring;
  for (const [f, row] of rows) {
    if (turn !== measuring || !row.isConnected || !row.offsetParent) return;
    if (!heard.has(heardKey(f))) { showQuality(f, row); try { heard.set(heardKey(f), await api("measure", { path: f.path })); } catch { row.querySelector(".dl-q").textContent = ""; continue; } }
    if (row.isConnected) showQuality(f, row);
  }
}
async function loadDownloads() {
  const r = await api("downloads"), fresh = r.files.filter((f) => !f.have), old = r.files.length - fresh.length, days = (f) => (Date.now() / 1000 - f.ts) / 86400;
  const news = fresh.filter((f) => f.wanted || days(f) < 3).length; $("dl-import").hidden = !fresh.length; $("dl-badge").hidden = !news; $("dl-badge").textContent = news;
  if (fresh.some((f) => f.better_for)) findBetter(); else if (B.found.length) { B.found = []; drawFound(); }
  $("dl-info").textContent = old ? say("{n} già in libreria", { n: old }) : "";
  const rows = fresh.map((f) => [f, el("div", { class: "entry" }, el("label", { class: "check name" }, el("input", { type: "checkbox", value: f.path, checked: !!f.wanted && !f.better_for }), f.name, el("small", {}, ` ${mb(f.size)}`), f.wanted ? el("span", { class: "good" }, say(" in wishlist")) : ""), el("span", { class: "dl-q muted" }), f.better_for && T(f.better_for.id) ? el("button", { type: "button", title: say("Confronta con il brano in libreria"), onclick: () => openBetter(f.better_for.id) }, say("Confronta con “{title}”", { title: f.better_for.title.slice(0, 28) })) : "", el("input", { list: "free-list", class: "genre", value: genreName(f.genre), placeholder: genreName("To Sort"), "aria-label": say("Genere di {title}", { title: f.name }) }), el("button", { type: "button", class: "take", title: say("Copia il file in libreria; l'originale viene conservato"), onclick: (e) => guard(() => takeIn(e.target, [rowItem(e.target.closest(".entry").querySelector("input[type=checkbox]"))]))() }, say("Importa")))]);
  const mine = new Map([...$("dl").querySelectorAll(".entry")].map((n) => [n.querySelector("input[type=checkbox]"), n.querySelector(".genre")]).filter(([c]) => c).map(([c, g]) => [c.value, [c, g]]));
  for (const [f, row] of rows) if (mine.has(f.path)) {         // cio che hai spuntato o scritto a mano resta
    const [c, g] = mine.get(f.path); if (c.checked !== c.was || c.touched) { const box = row.querySelector("input[type=checkbox]"); box.checked = c.checked; box.touched = true; } if (g.touched || g.value !== g.was) { const box = row.querySelector(".genre"); box.value = g.value; box.touched = true; }
  }
  $("dl").replaceChildren(...(rows.length ? rows.map((r) => r[1]) : [nothing(say("Nessun nuovo file"), say("I brani aggiunti alle cartelle monitorate compaiono qui automaticamente."))]));
  for (const [f, row] of rows) if (heard.has(heardKey(f))) showQuality(f, row); measureAll(rows);
}

// ---------- stato e avvio ----------
const MINE = [["La mia scaletta", ENGLISH["La mia scaletta"]][LANG === "it" ? 1 : 0]];      // il nome che c'e finche non ne scegli uno: cambia con la lingua
/** Con migliaia di brani il server manda solo quelli cambiati da `S.stamp`; se nel frattempo ha risposto a qualcun altro, si riparte da tutti. */
async function state() {
  let s = await api("state", { have: S.stamp }); if (!s.whole && s.stamp !== S.stamp + 1) s = await api("state");
  if (s.whole) S.tracks = new Map(); for (const id of s.gone || []) S.tracks.delete(id); for (const t of s.tracks) S.tracks.set(t.id, t);
  S.stamp = s.stamp; return s;
}
async function load(first) {
  const s = await state(); S.settings = s.settings; S.guests = s.guests; drawGuests(); S.suggested = s.suggested; S.undo = s.undo; if (first) loadWidths(s.settings.widths); S.sets = s.sets; S.desktop = s.desktop; S.taste = s.taste; S.listens = s.listens; S.wanted = s.wanted; S.offers = s.offers; S.catalogue = s.genres; S.aliases = s.aliases; drawTrashCount(s.trash); if (s.expired.length) toast(many(s.expired.length, "Eliminato dal cestino dopo 30 giorni: {title}", "{n} brani eliminati dal cestino dopo 30 giorni", { title: s.expired[0] })); drawWanted(); drawExplore();
  $("dl-path").textContent = `${say("Cartelle monitorate: {list}.", { list: s.watched.join(", ") })} ${s.settings.auto_sort ? say("I file completati vengono importati automaticamente, tranne quelli nella cartella Download di Windows, da selezionare a mano.") : say("Seleziona i file da importare.")}`; $("o-dl").textContent = say("I download vanno direttamente in {path}, nella cartella del genere. Le copie migliori ma di durata o suono leggermente diversi restano accanto al brano, da confrontare all'ascolto.", { path: s.settings.new_root });
  $("free-via").value = s.settings.free_via; $("free-via").options[1].disabled = !s.qbittorrent; if (!s.qbittorrent) $("free-via").options[1].textContent = say("qBittorrent (non installato)");
  $("all-genres").replaceChildren(...[...new Set([...[...S.tracks.values()].map((t) => t.genre), ...s.genres.flatMap((f) => f.genres.map((g) => g.name))])].map(genreName).sort().map((g) => el("option", { value: g })));
  if (first) { S.excluded = (s.draft?.params?.excluded || []).filter(T); restore(s.draft?.params); if (s.draft?.name) $("set-name").value = MINE.includes(s.draft.name) && !s.draft.setId ? say("La mia scaletta") : s.draft.name; S.setId = s.draft?.setId || null; S.rows = (s.draft?.rows || []).map((r) => ({ ...r, custom: r.start !== null && r.start !== undefined })); }
  follow(); S.rows = S.rows.filter((r) => S.tracks.has(r.id)); drawGenres(); drawSets(); $("tab-lib").hidden ? drawLow() : drawLib(); if (!$("tab-mix").hidden) { drawPick(); drawMatch(); } drawOptions(); await refresh(); if (s.scan.running) watch(); return s;
}
let watching = false;
async function watch() {
  if (watching) return; watching = true; let had = 0;
  try { for (;;) { const { scan } = await api("progress"); $("scan").hidden = !scan.running; $("rescan").disabled = scan.running;
    if (scan.running) { had = 1; $("scan-text").textContent = scan.total ? say("Analisi: {n} di {total}", { n: scan.done, total: scan.total }) : say("Lettura delle cartelle"); $("scan-bar").value = scan.total ? scan.done / scan.total : 0; } else { if (had || scan.done) await load(); if (scan.errors) toast(many(scan.errors, "1 file non leggibile, elencato in Libreria.", "{n} file non leggibili, elencati in Libreria."), true); break; }
    await new Promise((r) => setTimeout(r, 700)); } } catch (e) { toast(e.message, true); } finally { watching = false; }
}
const FIELDS = ["o-roots", "o-new", "o-better", "o-trash", "o-unsorted", "o-layout", "o-watch", "o-slsk", "o-discogs", "o-acoustid", "o-lastfm", "o-sort", "o-auto", "o-update", "o-paid", "o-out", "o-names", "o-seeds", "o-lb", "o-format"], fieldOf = (n) => n.type === "checkbox" ? "checked" : "value";
/** Cio che hai scritto e non ancora salvato resta anche se nel frattempo finisce un'analisi. */
function drawOptions() {
  const typedIn = S.saved ? [] : FIELDS.map((k) => $(k)).filter((n) => n.was !== undefined && n[fieldOf(n)] !== n.was).map((n) => [n.id, n[fieldOf(n)]]); S.saved = false;
  fillOptions(); for (const k of FIELDS) $(k).was = $(k)[fieldOf($(k))]; for (const [k, v] of typedIn) $(k)[fieldOf($(k))] = v;
}
function fillOptions() {
  const o = S.settings; $("o-theme").value = o.theme; $("o-roots").value = o.roots.join("\n"); $("o-new").value = o.new_root; $("o-better").value = o.better_root; $("o-trash").value = o.trash_root; $("o-unsorted").value = o.unsorted; $("o-layout").value = o.layout; $("o-undo").hidden = !S.undo; drawSuggested(); $("o-watch").value = o.watch.join("\n"); $("o-slsk").value = o.soulseek; $("o-discogs").value = o.discogs; $("o-acoustid").value = o.acoustid; $("o-lastfm").value = o.lastfm; $("o-sort").checked = o.auto_sort; $("o-auto").checked = o.auto_better; $("o-update").checked = o.auto_update; $("o-paid").checked = o.paid; $("o-out").value = o.out_root; $("o-names").value = o.names; $("o-seeds").value = o.seeds.join(", "); $("o-lb").value = o.listens_user; $("o-level").checked = o.level;
  const f = formats(o.format, "", () => {}); f.id = "o-format"; $("o-format").replaceWith(f); $("lb-off").hidden = !o.listens_on; $("lb-on").textContent = o.listens_on ? say("Aggiorna") : say("Attiva"); $("lb-info").textContent = !o.listens_on ? "" : S.listens ? many(S.listens, "Attivo: 1 artista", "Attivo: {n} artisti") : say("Collegato, nessun ascolto su ListenBrainz"); document.querySelectorAll(".pick, #c-pick, [data-browse]").forEach((b) => (b.hidden = !S.desktop));
  $("taste").replaceChildren(el("p", { class: "hint" }, say("Preferenze calcolate su {n} dati: valutazioni, ascolti nell'app e scalette esportate.", { n: S.taste.signals })), el("p", {}, el("b", {}, say("Artisti: ")), S.taste.artists.map((a) => a[0]).join(", ") || say("ancora nessuno")), S.taste.genres.length ? el("p", {}, el("b", {}, say("Generi: ")), S.taste.genres.map((g) => genreName(g[0])).join(", ")) : "");
}
async function openExport() {
  const f = formats(S.settings.format, "", guard(async (v) => { S.settings = (await api("settings", { format: v })).settings; drawOptions(); size(); })); f.id = "e-format"; $("e-format").replaceWith(f); $("e-names").value = S.settings.names; for (const k of ["mix", "rekordbox"]) { $("e-" + k).checked = S.settings[k]; $("e-" + k).onchange = guard(async (e) => { S.settings = (await api("settings", { [k]: e.target.checked })).settings; size(); }); } $("e-where").textContent = say("Cartella: {path}", { path: S.settings.out_root }); $("e-done").hidden = $("e-progress").hidden = $("e-open").hidden = true; $("e-go").hidden = false;
  const size = guard(async () => { const r = await api("estimate", { rows: S.rows }); $("e-size").textContent = say("Spazio richiesto: circa {size}, disponibili {free}", { size: mb(r.size), free: mb(r.free) }); }); await size(); $("export").showModal();
}
async function doExport() {
  S.settings = (await api("settings", { names: $("e-names").value })).settings; await api("export", { rows: S.rows, name: $("set-name").value }); $("e-progress").hidden = false; $("e-go").hidden = true;
  for (;;) { const { export: x } = await api("progress"); if (x.running) { $("e-progress").firstElementChild.value = x.total ? x.done / x.total : 0; $("e-progress").lastElementChild.textContent = x.current ? say("{n} di {total}: {name}", { n: x.done + 1, total: x.total, name: x.current }) : ""; await new Promise((r) => setTimeout(r, 350)); continue; }
    $("e-progress").hidden = true; $("e-done").hidden = false; if (x.error) { $("e-done").textContent = x.error; $("e-go").hidden = false; return; }
    $("e-done").replaceChildren(el("p", {}, many(x.result.count, "1 brano esportato, {size}.", "{n} brani esportati, {size}.", { size: mb(x.result.size) })), el("p", { class: "muted" }, x.result.folder), ...x.result.problems.map((p) => el("p", { class: "q-bassa" }, p))); $("e-open").hidden = false; $("e-open").onclick = guard(() => api("open", { path: x.result.folder })); return; }
}
function tab(name) { if (name !== "mix") leavePair(); document.querySelectorAll("nav button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === name)); document.querySelectorAll(".tab").forEach((t) => (t.hidden = t.id !== "tab-" + name)); if (name === "lib") drawLib(); if (name === "set") paint(); if (name === "base") guard(openBases)(); if (name === "lang") drawLang(); if (name === "get") { part(Q.view); loadDownloads().catch(() => {}); if (Q.view === "queue") $("get-text").focus(); } if (name === "find" && !E.done) loadExplore(); if (name === "mix") { if (!M.id && active()) { M.id = active().id; loadMatch(); } drawPick(); drawMatch(); } }

$("start_key").append(...KEYS.map((k) => el("option", { value: k }, k)));
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => tab(b.dataset.tab)));
$("controls").addEventListener("submit", guard(async (e) => { e.preventDefault(); S.seed = 0; await busy(e.submitter || $("again"), build); }));
$("controls").addEventListener("change", () => { syncControls(); saveDraft(); }); $("new_pct").addEventListener("input", syncControls);
$("again").addEventListener("click", guard(async () => { S.seed = 1 + Math.floor(Math.random() * 1e6); await busy($("again"), build); }));
$("curve-preset").addEventListener("change", (e) => { if (PRESETS[e.target.value]) { S.curve = [...PRESETS[e.target.value]]; drawCurve(); } });
$("curve").addEventListener("pointerdown", (e) => { $("curve").setPointerCapture(e.pointerId); curveDrag(e); }); $("curve").addEventListener("pointermove", (e) => { if (e.buttons) curveDrag(e); }); $("curve").addEventListener("pointerup", saveDraft);
$("genres-all").addEventListener("click", () => { S.genres.clear(); drawGenres(); saveDraft(); });
$("undo").addEventListener("click", guard(async () => { if (!S.history.length) return; const was = S.history.pop(); if (S.opened?.was === was) { S.setId = S.opened.setId; $("set-name").value = S.opened.name; S.opened = null; drawSets(); } warn([]); S.rows = JSON.parse(was).map((r) => ({ ...r, custom: r.start !== null })); const inSet = new Set(S.rows.map((r) => r.id)); S.excluded = S.excluded.filter((i) => !inSet.has(i)); syncControls(); await refresh(); }));
$("set-save").addEventListener("click", guard(async () => { const name = $("set-name").value.trim() || say("La mia scaletta"), same = S.sets.find((s) => s.name === name && !s.body.list); if (same && same.id !== S.setId && !confirm(say("Esiste già una scaletta “{name}”. Sostituirla?", { name }))) return; const r = await api("set-save", { name, id: same?.id, body: { rows: seq(), params: { ...params(), ui_curve: S.curve, preset: $("curve-preset").value } } }); S.sets = r.sets; S.setId = r.id; drawSets(); saveDraft(); toast(S.rows.some((r) => T(r.id)?.guest) ? say("Scaletta salvata. I brani delle cartelle trascinate ci sono solo finché Lorpbox è aperto.") : same ? say("Scaletta aggiornata") : say("Scaletta salvata")); }));
$("sets").addEventListener("change", guard(async (e) => { const s = S.sets.find((x) => x.id === +e.target.value); if (!s) return; remember(); warn([]); S.opened = { was: S.history.at(-1), setId: S.setId, name: $("set-name").value }; S.setId = s.id; $("set-name").value = s.name; restore(s.body.params); drawGenres(); S.rows = s.body.rows.filter((r) => S.tracks.has(r.id)).map((r) => ({ ...r, custom: r.start !== null })); drawSets(); await refresh(); if (S.rows.length < s.body.rows.length) toast(say("Alcuni brani non sono più in libreria."), true); }));
$("set-del").addEventListener("click", guard(async () => { const s = S.sets.find((x) => x.id === S.setId); if (!s || !confirm(say("Eliminare la scaletta salvata “{name}”? I brani restano in libreria.", { name: s.name }))) return; S.sets = (await api("set-delete", { id: s.id })).sets; S.setId = null; drawSets(); }));
$("set-name").addEventListener("change", saveDraft); $("set-play").addEventListener("click", () => playRow(0)); $("set-export").addEventListener("click", guard(openExport)); $("e-go").addEventListener("click", guard(doExport));
$("q").addEventListener("input", drawLib); $("lib-show").addEventListener("change", guard(showList)); $("more").addEventListener("click", () => { S.shown += 200; drawLib(); });
document.querySelectorAll("#lib th[data-sort]").forEach((th) => th.addEventListener("click", () => { S.sort = [th.dataset.sort, S.sort[0] === th.dataset.sort ? -S.sort[1] : 1]; drawLib(); }));
$("rescan").addEventListener("click", guard(async () => { await api("scan"); watch(); }));
$("similar").addEventListener("click", guard((e) => { const b = e.currentTarget; b.textContent = say("Ricerca…"); return busy(b, findArtists).finally(() => (b.textContent = say("Trova artisti"))); }));
$("free-form").addEventListener("submit", guard((e) => { e.preventDefault(); return busy(e.submitter || $("free-more"), () => searchFree(1)); })); $("free-more").addEventListener("click", guard((e) => busy(e.currentTarget, () => searchFree(freePage + 1))));
$("dl-load").addEventListener("click", guard(loadDownloads)); $("dl-import").addEventListener("click", guard(async (e) => { const items = [...$("dl").querySelectorAll("input:checked")].map(rowItem); if (!items.length) { toast(say("Seleziona almeno un file.")); return; } await takeIn(e.currentTarget, items); }));
$("dl-slsk").addEventListener("click", guard((e) => busy(e.currentTarget, async () => { const { state } = await api("soulseek"); if (state === "nascosto") toast(say("Soulseek è già aperto: l'icona è nell'area di notifica.")); else if (state === "avviato") toast(say("Avvio di Soulseek…")); })));
$("want-form").addEventListener("submit", guard(async (e) => { e.preventDefault(); await want($("want-title").value, $("want-artist").value); $("want-title").value = $("want-artist").value = ""; }));
$("news-go").addEventListener("click", guard((e) => { const b = e.currentTarget; b.textContent = say("Ricerca…"); return busy(b, findNews).finally(() => (b.textContent = say("Cerca uscite"))); }));
$("m-q").addEventListener("input", drawPick); for (const k of ["m-easy", "m-new", "m-genre"]) $(k).addEventListener("change", drawMatch);
$("live-on").addEventListener("click", () => live(true)); $("live-off").addEventListener("click", () => live(false)); $("l-go").addEventListener("click", () => { LIVE.i++; drawLive(); }); $("l-prev").addEventListener("click", () => { LIVE.i--; drawLive(); });
$("set-order").addEventListener("click", (e) => busy(e.currentTarget, order)); $("p-match").addEventListener("click", () => active() && openMatch(active().id)); $("p-grid").addEventListener("click", () => { if ($("grid").open) $("grid").close(); else { drawGrid(); $("grid").show(); } });
$("o-level").addEventListener("change", guard(async (e) => { S.settings = (await api("settings", { level: e.target.checked })).settings; P.decks.forEach((d) => d.id && (d.trim.gain.value = trimOf(T(d.id)))); }));
addEventListener("focus", () => { if (!$("dl").contains(document.activeElement)) loadDownloads().catch(() => {}); });
document.querySelectorAll("#find-nav button").forEach((b) => b.addEventListener("click", () => sub(b.dataset.sub))); $("x-want").addEventListener("click", guard((e) => busy(e.currentTarget, wantTop)));
$("o-theme").addEventListener("change", guard(async (e) => { S.settings = (await api("settings", { theme: e.target.value })).settings; document.documentElement.style.colorScheme = { light: "light", dark: "dark" }[S.settings.theme] || "light dark"; recolor(); }));
$("free-via").addEventListener("change", guard(async (e) => { S.settings = (await api("settings", { free_via: e.target.value })).settings; }));
$("g-form").addEventListener("submit", (e) => { e.preventDefault(); makeBase(); }); $("g-style").addEventListener("change", fromStyle);
$("g-song").addEventListener("change", (e) => fromSong([...S.tracks.values()].find((t) => songName(t) === e.target.value) || null));
$("low-all").addEventListener("click", searchAll); $("want-all").addEventListener("click", guard((e) => busy(e.currentTarget, () => getSongs(S.wanted.map((w) => ({ title: w.title, artist: w.artist })))))); $("better").addEventListener("close", () => { V.a.pause(); free.pause(); clearInterval(B.timer); drawLib(); });
$("b-next").addEventListener("click", nextBetter);
$("b-pick").addEventListener("click", guard(async () => { const { path } = await api("pick-file"); if (path) { B.files = path; B.seen = ""; await loadFiles(B.id); } }));
$("o-save").addEventListener("click", guard(async () => { const user = $("o-lb").value.trim(), before = S.settings.roots.join("|") + S.settings.new_root; S.settings = (await api("settings", { roots: $("o-roots").value.split("\n").map((x) => x.trim()).filter(Boolean), new_root: $("o-new").value.trim(), better_root: $("o-better").value.trim(), trash_root: $("o-trash").value.trim(), unsorted: $("o-unsorted").value.trim(), layout: $("o-layout").value, watch: $("o-watch").value.split("\n").map((x) => x.trim()).filter(Boolean), soulseek: $("o-slsk").value.trim(), discogs: $("o-discogs").value.trim(), acoustid: $("o-acoustid").value.trim(), lastfm: $("o-lastfm").value.trim(), auto_sort: $("o-sort").checked, auto_better: $("o-auto").checked, auto_update: $("o-update").checked, paid: $("o-paid").checked, out_root: $("o-out").value.trim(), format: $("o-format").value, names: $("o-names").value, seeds: $("o-seeds").value.split(",").map((x) => x.trim()).filter(Boolean) })).settings; S.saved = true; toast(say("Impostazioni salvate")); if (before !== S.settings.roots.join("|") + S.settings.new_root) { await api("scan"); watch(); } else await load(); if (user && user !== S.settings.listens_user) { $("o-lb").value = user; await api("listens", { on: true, user }); await load(); } }));
document.querySelectorAll(".pick").forEach((b) => b.addEventListener("click", guard(async () => { const { path } = await api("pick"); if (path) $(b.dataset.pick).value = [...$(b.dataset.pick).value.split("\n").filter(Boolean), path].join("\n"); })));
$("lb-on").addEventListener("click", guard((e) => busy(e.currentTarget, async () => { await api("listens", { on: true, user: $("o-lb").value }); toast(say("Nome utente salvato")); await load(); }))); $("lb-off").addEventListener("click", guard(async () => { await api("listens", { on: false }); await load(); }));
$("p-play").addEventListener("click", toggle); $("p-prev").addEventListener("click", () => jump(-1)); $("p-next").addEventListener("click", () => jump(1)); $("p-in").addEventListener("click", () => setEdge("start")); $("p-out").addEventListener("click", () => setEdge("end")); $("p-in").disabled = $("p-out").disabled = true;
$("p-vol").addEventListener("input", (e) => { if (P.ctx) P.master.gain.value = +e.target.value; free.volume = V.a.volume = +e.target.value; });
$("p-wave").addEventListener("click", (e) => { const t = active(); if (t && P.ctx && !P.fade) { dropLayer(); P.done = false; const b = e.currentTarget.getBoundingClientRect(); deck().a.currentTime = (e.clientX - b.left) / b.width * t.duration; } });
document.addEventListener("keydown", (e) => { if (e.defaultPrevented || !$("live").hidden && !(e.code === "Space" && sounding())) return; if (e.target.closest("input:not([type=range]):not([type=checkbox]):not([type=radio]), textarea, select, dialog:not(#grid)")) return; if (e.code === "Space" && !e.target.closest("button, summary, input[type=checkbox], input[type=radio]")) { e.preventDefault(); toggle(); } if (e.ctrlKey && e.key === "z") { e.preventDefault(); $("undo").click(); } if (e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.key === "t" || e.key === "T") { if (active()) { if (!$("grid").open) { $("grid").show(); document.activeElement?.blur(); } tap(); } } else if (e.key === "n" || e.key === "N") jump(1); else if (e.key === "ArrowLeft" && !e.target.closest("input, .grip")) seek(-4 * beatLen(active() || {}) ); else if (e.key === "ArrowRight" && !e.target.closest("input, .grip")) seek(4 * beatLen(active() || {})); });
let resizeTimer; addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { if (!$("tab-set").hidden) paint(); }, 200); });
/** Indice delle impostazioni: porta alla sezione e dice in quale sei. */
const OPT = [...document.querySelectorAll("#opt-nav button")], atSection = (id) => { OPT.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.go === id))); $("opt-title").textContent = $(id).querySelector("h2").textContent; };
OPT.forEach((b) => b.addEventListener("click", () => { $("opt-body").scrollTo({ top: $(b.dataset.go).offsetTop - 8 }); atSection(b.dataset.go); OPT.hold = Date.now(); }));
$("opt-body").addEventListener("scroll", () => { if (Date.now() - (OPT.hold || 0) < 200) return; const top = $("opt-body").scrollTop + 60; atSection((OPT.map((b) => $(b.dataset.go)).findLast((n) => n.offsetTop <= top) || $(OPT[0].dataset.go)).id); }); atSection(OPT[0].dataset.go);
syncControls(); requestAnimationFrame(frame);
guard(async () => { const s = await load(true); backFromLang(); if (!s.ready) { openSetup(s.places); return; } poll(); loadDownloads().catch(() => {}); if (s.settings.roots.length || S.tracks.size) { await api("scan"); watch(); } else { tab("opt"); toast(say("Per iniziare, aggiungi la cartella della tua musica.")); } })();
