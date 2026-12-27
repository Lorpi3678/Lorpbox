"use strict";
// ---------- larghezze ----------
/** Le larghezze che scegli tu: colonne della Libreria e schede. Stanno nelle impostazioni, perche l'indirizzo dell'app cambia a ogni avvio. */
const LOOK = $("lib"), VIEW = LOOK.parentElement, COLS = [...LOOK.tHead.rows[0].cells].slice(1, -1), MAIN = document.querySelector("main");
const SMALL = { title: 120, genre: 96, bpm: 62, camelot: 62, energy: 60, cutoff: 114, duration: 58, size: 58, taste: 72 };
const FIRST = { title: 380, genre: 130, bpm: 72, camelot: 70, energy: 66, cutoff: 122, duration: 62, size: 66, taste: 78 }, REST = 158;      // REST: copertina e comandi
const SIDES = { set: 236, lib: 160, mix: 200, find: 180, base: 220, lang: 160, opt: 160 }, PAGES = { get: 620, find: 560, opt: 420 }, FULL = 9999;
let widths = {}, saving = 0;
const keepWidths = () => { clearTimeout(saving); saving = setTimeout(guard(async () => { S.settings = (await api("settings", { widths })).settings; }), 400); };

/** Un bordo che si trascina, anche con le frecce; doppio clic e torna automatico. */
function grip(label, get, set, reset) {
  const hint = say("{label}: trascina per ridimensionare, doppio clic per ripristinare", { label });
  const g = el("span", { class: "edge", role: "separator", tabIndex: 0, title: hint, "aria-label": hint, "aria-orientation": "vertical" });
  g.addEventListener("pointerdown", (e) => {
    if (e.button) return; e.preventDefault(); g.setPointerCapture(e.pointerId); g.classList.add("on"); const x = e.clientX, from = get(); let moved = false;
    const move = (ev) => { if (moved || Math.abs(ev.clientX - x) > 2) { moved = true; set(from + ev.clientX - x); } };
    const end = () => { g.removeEventListener("pointermove", move); g.removeEventListener("pointerup", end); g.removeEventListener("pointercancel", end); g.classList.remove("on"); if (moved) keepWidths(); };
    g.addEventListener("pointermove", move); g.addEventListener("pointerup", end); g.addEventListener("pointercancel", end);
  });
  g.addEventListener("click", (e) => e.stopPropagation());
  g.addEventListener("dblclick", (e) => { e.stopPropagation(); reset(); keepWidths(); });
  g.addEventListener("keydown", (e) => { const d = { ArrowLeft: -16, ArrowRight: 16 }[e.key]; if (d) { e.preventDefault(); set(get() + d); keepWidths(); } });
  return g;
}
const clampTo = (v, least, most = Infinity) => Math.round(Math.max(least, Math.min(most, v)));

const inView = () => COLS.filter((th) => getComputedStyle(th).display !== "none").map((th) => th.dataset.sort);      // quando lo spazio manca alcune colonne spariscono: vedi @container in style.css
/** Le colonne riempiono sempre lo spazio che c'e: quella che trascini resta come la vuoi, le altre si stringono o si allargano insieme. */
function fit(cols, keep) {
  const names = inView(), room = VIEW.clientWidth - parseFloat(getComputedStyle(VIEW).paddingLeft) * 2 - REST, rest = names.filter((k) => k !== keep), sum = (o) => rest.reduce((s, k) => s + o[k], 0), least = sum(SMALL);
  const out = { ...cols }; if (keep) out[keep] = Math.max(SMALL[keep], Math.min(cols[keep], room - least)); const goal = Math.max(least, room - (keep ? out[keep] : 0)), have = sum(cols);
  if (have > goal) {                       // prima si stringono le altre fino alla loro misura comoda, poi anche il titolo
    const cozy = Object.fromEntries(rest.map((n) => [n, n === "title" ? cols[n] : Math.min(cols[n], FIRST[n])])), [big, tight] = sum(cozy) <= goal ? [cols, cozy] : [cozy, SMALL], k = (goal - sum(tight)) / (sum(big) - sum(tight) || 1);
    for (const n of rest) out[n] = tight[n] + (big[n] - tight[n]) * k;
  }
  else if (keep === "title" || !rest.includes("title")) for (const n of rest) out[n] = cols[n] * goal / have; else out.title += goal - have;
  return out;
}
function drawWidths(keep) {
  if (VIEW.clientWidth) { const cols = fit(widths.cols || FIRST, keep); if (keep) widths.cols = cols; COLS.forEach((th) => (th.style.width = cols[th.dataset.sort] + "px")); LOOK.style.minWidth = inView().reduce((s, k) => s + SMALL[k], REST) + "px"; }
  for (const k of [...Object.keys(SIDES), ...Object.keys(PAGES)]) for (const [name, store] of [["--w-", SIDES], ["--p-", PAGES]]) if (k in store) { const v = widths[name === "--p-" ? "page_" + k : k]; v ? MAIN.style.setProperty(name + k, v + "px") : MAIN.style.removeProperty(name + k); }
}
new ResizeObserver(() => drawWidths()).observe(VIEW);
function loadWidths(saved) {
  const good = (v) => Number.isFinite(v) && v > 0; widths = {};
  for (const k of [...Object.keys(SIDES), ...Object.keys(PAGES).map((p) => "page_" + p)]) if (good(saved?.[k])) widths[k] = saved[k];
  if (saved?.cols && COLS.every((th) => good(saved.cols[th.dataset.sort]))) widths.cols = { ...saved.cols };
  drawWidths();
}
COLS.forEach((th) => { const k = th.dataset.sort, name = th.textContent.trim(); th.append(grip(say("Larghezza di {name}", { name }), () => th.getBoundingClientRect().width,
  (v) => { widths.cols = { ...fit(widths.cols || FIRST), [k]: clampTo(v, SMALL[k], 1200) }; drawWidths(k); },
  () => { delete widths.cols; drawWidths(); })); });
for (const k in SIDES) { const box = $("tab-" + k), side = box.firstElementChild; box.append(grip(say("Larghezza del riquadro"), () => side.getBoundingClientRect().width,
  (v) => { widths[k] = clampTo(v, SIDES[k], box.clientWidth * .6); drawWidths(); }, () => { delete widths[k]; drawWidths(); })); }
for (const k in PAGES) { const view = $("tab-" + k).querySelector(".sheet"), pad = parseFloat(getComputedStyle(view).paddingLeft), most = () => view.clientWidth - 2 * pad, g = grip(say("Larghezza della scheda"), () => Math.min(g.offsetLeft - pad, most()),
  (v) => { widths["page_" + k] = v >= most() - 6 ? FULL : clampTo(v, PAGES[k]); drawWidths(); }, () => { delete widths["page_" + k]; drawWidths(); }); g.classList.add("page"); view.parentElement.append(g); }
