"use strict";
// ---------- icone ----------
/** Disegnate per Lorpbox su una griglia di 20. Ogni icona e fatta di pezzi: [tipo, forma, mossa].
    Tipi: line (tratto), thin (tratto leggero), soft (velo), both (velo e tratto), full (pieno), gem (pieno colorato), eyes (gli occhi della volpe).
    Mossa: come si muove il pezzo quando si passa sul comando, "nome x3 y-2 r15 s1.2 d80 o10/3": spostamento, gradi, grandezza, ritardo in millesimi, perno.
    Il tratto cade sul bordo dei pixel, cosi a grandezza naturale resta nitido. Ogni tanto la volpe si nasconde dentro. */
const ring = (x, y, r) => `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`, box = (x, y, w, h, r) => `M${x + r} ${y}h${w - 2 * r}a${r} ${r} 0 0 1 ${r} ${r}v${h - 2 * r}a${r} ${r} 0 0 1 ${-r} ${r}h${2 * r - w}a${r} ${r} 0 0 1 ${-r} ${-r}v${2 * r - h}a${r} ${r} 0 0 1 ${r} ${-r}z`;
const TRAY = "M3.75 12.75v1.5a2.5 2.5 0 0 0 2.5 2.5h7.5a2.5 2.5 0 0 0 2.5-2.5v-1.5", HEART = "M10 16.25C6.1 13.7 3 11 3 7.65A3.65 3.65 0 0 1 6.65 4C8.1 4 9.3 4.7 10 5.9 10.7 4.7 11.9 4 13.35 4A3.65 3.65 0 0 1 17 7.65c0 3.35-3.1 6.05-7 8.6z";
const TRI = "M12.25 9.6v6.3l5-3.15z", LENS = "M10 5.96a4.75 4.75 0 0 1 0 8.08 4.75 4.75 0 0 1 0-8.08z", GLOBE = "M10 2.75c2.1 2 3.25 4.5 3.25 7.25s-1.15 5.25-3.25 7.25c-2.1-2-3.25-4.5-3.25-7.25S7.9 4.75 10 2.75z";
const TILT = "M12.7 6.05a1 1 0 0 1 .72-1.22l1.35-.35a1 1 0 0 1 1.21.72l2.3 8.9a1 1 0 0 1-.72 1.21l-1.35.35a1 1 0 0 1-1.21-.71z", BIN = "M5.25 5.75l.6 9.1a2 2 0 0 0 2 1.9h4.3a2 2 0 0 0 2-1.9l.6-9.1", TAG = "M4.25 3.25h4.9a1.5 1.5 0 0 1 1.06.44l6.1 6.1a1.5 1.5 0 0 1 0 2.12l-4.4 4.4a1.5 1.5 0 0 1-2.12 0l-6.1-6.1a1.5 1.5 0 0 1-.44-1.06v-4.9a1 1 0 0 1 1-1z";
const ICON = {
  // schede
  set: [["line", "M3.25 5.25h13.5", "draw"], ["line", "M3.25 10h5.5", "draw d80"], ["line", "M3.25 14.75h5.5", "draw d160"], ["both", TRI, "push x1.75"]],
  lib: [["line", box(2.75, 3.75, 3.5, 12.5, 1)], ["gem", ring(4.5, 13.25, .8)], ["both", box(7.25, 3.75, 3.5, 12.5, 1), "hold y-1.75"], ["gem", ring(9, 13.25, .8), "hold y-1.75"], ["line", TILT, "hold x-1 r14.500 o15/16"], ["gem", ring(16.35, 12.85, .8), "hold x-1 r14.500 o15/16"]],
  mix: [["soft", LENS, "beat s1.15 o10/10"], ["line", ring(7.5, 10, 4.75), "hold x1.25"], ["line", ring(12.5, 10, 4.75), "hold x-1.25"], ["gem", ring(10, 10, 1.25), "beat s1.5 o10/10"]],
  get: [["both", TRAY], ["line", "M10 3.25v8.5M6.5 8.25 10 11.75l3.5-3.5", "fly y5"]],
  find: [["line", ring(10, 10, 7.25)], ["both", "M6.4 13.6l2.35-4.85 2.5 2.5z", "seek o10/10"], ["gem", "M13.95 6.05l-2.55 5.45-2.900-2.900z", "seek o10/10"]],
  base: [["line", "M13.5 3.25l2.75 2.75-2.75 2.75M16.25 6H6.75a3.5 3.5 0 0 0-3.5 3.5v.75", "push x1.75"], ["line", "M6.5 11.25 3.75 14l2.75 2.75M3.75 14h9.5a3.5 3.5 0 0 0 3.5-3.5v-.75", "push x-1.75"], ["gem", box(7, 9, 1.5, 2, .75), "eq o7.750/10"], ["gem", box(9.25, 8, 1.5, 4, .75), "eq d120 o10/10"], ["gem", box(11.5, 9, 1.5, 2, .75), "eq d240 o12.250/10"]],
  opt: [["thin", "M4.75 3.25v13.5M10 3.25v13.5M15.25 3.25v13.5"], ["full", box(2.75, 9.25, 4, 3.5, 1.1), "hold y-4.500"], ["gem", box(8, 5, 4, 3.5, 1.1), "hold y6.500 d50"], ["full", box(13.25, 11.5, 4, 3.5, 1.1), "hold y-3 d100"]],
  lang: [["line", ring(10, 10, 7.25) + "M2.75 10h14.5"], ["both", GLOBE, "flip o10/10"]],
  live: [["line", "M7.2 7.2a4 4 0 0 0 0 5.6M12.8 7.2a4 4 0 0 1 0 5.6", "pulse"], ["line", "M4.9 4.9a7.25 7.25 0 0 0 0 10.2M15.1 4.9a7.25 7.25 0 0 1 0 10.2", "pulse d160"], ["full", ring(10, 10, 1.75), "beat s1.35 o10/10"]],
  // ascolto
  play: [["full", "M6.5 4.7v10.6c0 .8.86 1.27 1.53.85l8.3-5.3a1 1 0 0 0 0-1.7l-8.3-5.3c-.67-.42-1.53.05-1.53.85z", "push x1.75"]],
  pause: [["full", box(5.25, 4, 3.5, 12, 1.1), "hold x-.75"], ["full", box(11.25, 4, 3.5, 12, 1.1), "hold x.75"]],
  bars: [["beam", "M4.750 7v6", "eq o5/10"], ["beam", "M8.250 4.500v11", "eq d180 o8/10"], ["beam", "M11.750 6v8", "eq d60 o12/10"], ["beam", "M15.250 8v4", "eq d300 o15/10"]],
  prev: [["line", "M4.75 5v10"], ["full", "M15.5 5.3v9.4c0 .7-.76 1.1-1.34.73L7 10.75a.9.9 0 0 1 0-1.5l7.16-4.68c.58-.38 1.34.03 1.34.73z", "push x-1.500"]],
  next: [["line", "M15.25 5v10"], ["full", "M4.5 5.3v9.4c0 .7.76 1.1 1.34.73L13 10.75a.9.9 0 0 0 0-1.5L5.84 4.57c-.58-.38-1.34.03-1.34.73z", "push x1.500"]],
  head: [["both", "M5.1 5.9 4.500 1.900 8.350 3.650", "swing r-14 o6/5"], ["both", "M14.900 5.900 15.500 1.900 11.650 3.650", "swing r14 o14/5 d60"], ["line", "M3.25 12V10a6.75 6.75 0 0 1 13.5 0v2"], ["both", box(3.25, 11.25, 3.25, 5, 1.25), "beat s1.18 o4.900/13.750"], ["both", box(13.5, 11.25, 3.25, 5, 1.25), "beat s1.18 o15.100/13.750"]],
  vol: [["both", "M3.25 8v4h2.4L10 15.25V4.75L5.65 8z"], ["line one", "M12.9 7.5a3.6 3.6 0 0 1 0 5", "pulse"], ["line two", "M15 5.3a6.7 6.7 0 0 1 0 9.4", "pulse d140"], ["line mute", "M13.250 8l4 4M17.250 8l-4 4"]],
  stop: [["both", box(4.75, 4.75, 10.5, 10.5, 2), "beat s.82 o10/10"]],
  tempo: [["soft", "M5.65 12.75h8.7l.9 4H4.75z"], ["line", "M7.75 3.25h4.5l3 13.5H4.75zM5.75 12.75h8.5"], ["line arm", "M10 12.75l5-7.5", "tick o10/12.750"], ["gem arm", ring(13.25, 7.875, 1.5), "tick o10/12.750"]],
  from: [["line", "M3.75 3.75v12.5"], ["line", "M7.5 10h9M13 6.5l3.5 3.5-3.5 3.5", "push x-1.750"]],
  to: [["line", "M16.25 3.75v12.5"], ["line", "M3.5 10h9M9 6.5l3.5 3.5L9 13.5", "push x1.750"]],
  // comandi
  x: [["line", "M5.5 5.5l9 9M14.5 5.5l-9 9", "swing r16 o10/10"]], plus: [["line", "M10 4.25v11.5M4.25 10h11.5", "hold r90 s1.12 o10/10"]], check: [["line", "M4.5 10.5l3.75 3.75 7.25-7.75", "draw"]],
  trash: [["both", BIN], ["line", "M8.5 9v4.5M11.5 9v4.5", "away"], ["eyes", "M8.250 11v1.250M11.750 11v1.250", "peek y2 o10/11.600"], ["line", "M3.75 5.75h12.5M7.75 5.5V4.25a1 1 0 0 1 1-1h2.5a1 1 0 0 1 1 1V5.5", "hold y-1.250 r-13 o4/6"]],
  lock: [["line shackle", "M6.75 8.75V6.5a3.25 3.25 0 0 1 6.5 0v2.25"], ["both", box(4.25, 8.75, 11.5, 8, 2)], ["full", ring(10, 12.75, 1.25), "beat s1.4 o10/12.750"]],
  swap: [["line", "M6.5 3.5 3.75 6.25 6.5 9M3.75 6.25h11.5", "push x-1.750"], ["line", "M13.5 11l2.75 2.75-2.75 2.75M16.25 13.75H4.75", "push x1.750"]],
  heart: [["both", HEART, "beat s1.18 o10/10.500"]], ban: [["line", ring(10, 10, 6.75)], ["line", "M5.25 5.25l9.5 9.5", "swing r40 o10/10"]],
  undo: [["line", "M7 3.75 3.75 7 7 10.25M3.75 7h7.75a4.6 4.6 0 0 1 0 9.25H7.25", "push x-1.750"]],
  save: [["line", "M4.75 3.25h8.2L16.75 7v8.25a1.5 1.5 0 0 1-1.5 1.5H4.75a1.5 1.5 0 0 1-1.5-1.5V4.75a1.5 1.5 0 0 1 1.5-1.5z"], ["both", "M6.25 16.5v-5h7.5v5"], ["line", "M6.75 3.5v3.75h5V3.5", "push y1.500"], ["thin", "M8.250 14h3.500", "draw d120"]],
  order: [["line", "M3.25 5.25h9", "hold y9.500"], ["line", "M3.25 10h6"], ["line", "M3.25 14.75h3.5", "hold y-9.500"], ["line", "M14.25 7.75v8.5M11.5 13.5l2.75 2.75L17 13.5", "push y1.250"]],
  send: [["both", TRAY], ["line", "M10 11.75v-8.5M6.5 6.75 10 3.25l3.5 3.5", "fly y-5"]],
  redo: [["line", "M16.25 10a6.25 6.25 0 1 1-1.85-4.4l1.85 1.65M16.25 3.5v3.75H12.5", "spin o10/10"]],
  dice: [["both", box(3.25, 3.25, 13.5, 13.5, 3), "roll o10/10"], ["full", ring(7, 7, 1.2) + ring(13, 7, 1.2) + ring(7, 13, 1.2) + ring(13, 13, 1.2), "roll o10/10"], ["gem", ring(10, 10, 1.2), "roll o10/10"]],
  look: [["both", ring(8.75, 8.75, 5.25), "roam"], ["eyes", "M7 8.350v1M10.500 8.350v1", "peek y1.500 o8.750/8.900"], ["line", "M12.75 12.75l3.75 3.75", "roam"]],
  folder: [["line", "M10.750 5.800V2.500l1.900 1.600h1.200l1.900-1.600V5.800", "peek y3"], ["line", "M2.75 8.250V6a2 2 0 0 1 2-2h2.7l2 2.25h5.8a2 2 0 0 1 2 2"], ["both", "M2.750 8.250h14.500V14a2 2 0 0 1-2 2H4.750a2 2 0 0 1-2-2z", "hold s.94 o10/16"]],
  better: [["line", "M5.5 9.5 10 5l4.5 4.5", "fly y-3 d70"], ["line", "M5.5 15 10 10.5l4.5 4.5", "fly y-3"]],
  edit: [["soft", "M10.5 6.5l3 3L7 16l-3.75.75L4 13z", "scribble"], ["line", "M12.25 4.75l3 3L7 16l-3.75.75L4 13zM10.5 6.5l3 3", "scribble"], ["thin", "M11.500 16.750h5.250", "draw"]],
  copy: [["line", "M13.25 4.75a1.5 1.5 0 0 0-1.5-1.5h-7a1.5 1.5 0 0 0-1.5 1.5v7a1.5 1.5 0 0 0 1.5 1.5", "hold x-.750 y-.750"], ["both", box(6.75, 6.75, 9.5, 9.5, 2), "hold x.750 y.750"]],
  mark: [["both", "M6.25 3.25h7.5a1 1 0 0 1 1 1v12.5L10 13.4l-4.75 3.35V4.25a1 1 0 0 1 1-1z", "push y1.750"], ["gem", "M10 5.900l.880 1.780 1.970.290-1.430 1.390.340 1.960L10 10.400l-1.760.920.340-1.960-1.430-1.390 1.970-.290z", "spin o10/8.750"]],
  tag: [["both", TAG, "swing r14 o7/7"], ["gem", ring(7, 7, 1.3)]],
  bell: [["line", "M8.5 16.75h3", "swing r-22 o10/3 d60"], ["soft", "M5.25 13.75V8.5a4.75 4.75 0 0 1 9.5 0v5.25z", "swing r15 o10/3"], ["line", "M5.25 13.75V8.5a4.75 4.75 0 0 1 9.5 0v5.25M3.75 13.75h12.5", "swing r15 o10/3"]],
  person: [["both", "M4 16.750a6 6 0 0 1 12 0"], ["line", "M7.200 6.700V2.750l1.900 1.400h1.800l1.900-1.400V6.700a2.800 2.800 0 0 1-5.600 0z", "hop"], ["full", ring(8.85, 6.75, .65) + ring(11.15, 6.75, .65), "hop"]],
  note: [["line", "M7.75 14.25V5.1l8-1.85v9.25M7.75 8.35l8-1.85", "swing r7 o10/16"], ["both", ring(5.75, 14.25, 2), "swing r7 o10/16"], ["both", ring(13.75, 12.5, 2), "swing r7 o10/16"]],
  shade: [["line", ring(10, 10, 6.75)], ["full", "M10 3.25a6.75 6.75 0 0 1 0 13.5z", "hold r180 o10/10"]],
  turn: [["line", "M4 6.75h12M13.25 4 16 6.75 13.25 9.5", "push x1.500"], ["line", "M16 13.25H4M6.75 10.5 4 13.25 6.75 16", "push x-1.500"]],
  grip: [["full", [5.5, 10, 14.5].map((y) => ring(7.5, y, 1.15)).join(""), "hold x-.750"], ["full", [5.5, 10, 14.5].map((y) => ring(12.5, y, 1.15)).join(""), "hold x.750"]],
};
const UNIT = { x: "px", y: "px", r: "deg", s: "", d: "ms" };
function icon(name) {
  const make = (tag, attrs) => { const n = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in attrs) n.setAttribute(k, attrs[k]); return n; };
  const s = make("svg", { viewBox: "0 0 20 20", "aria-hidden": "true", class: "icon", "data-name": name });
  for (const [kind, d, move = ""] of ICON[name]) for (const k of kind === "both" ? ["soft", "line"] : [kind]) {
    const [act, ...how] = move.split(" "), p = make("path", { class: k + (act && " m-" + act), d, ...(act === "draw" && { pathLength: 1 }) });
    for (const h of how) if (h[0] === "o") p.style.transformOrigin = h.slice(1).split("/").map((v) => v + "px").join(" "); else p.style.setProperty("--m" + h[0], h.slice(1) + UNIT[h[0]]);
    s.append(p);
  }
  return s;
}
for (const n of document.querySelectorAll("[data-icon]")) n.prepend(icon(n.dataset.icon));
/** I pulsanti con una scritta portano il nome dell'icona in data-mark: quando la scritta o il nome cambiano, l'icona torna al suo posto prima che si veda. */
function mount(n) { const name = n.dataset.mark, had = n.querySelector(":scope > .icon"); if (had?.dataset.name === name) return; had ? had.replaceWith(icon(name)) : n.prepend(icon(name)); }
new MutationObserver((list) => { for (const { target, addedNodes } of list) { if (target.dataset.mark) mount(target); for (const n of addedNodes) if (n.nodeType === 1) { if (n.dataset.mark) mount(n); n.querySelectorAll("[data-mark]").forEach(mount); } } }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-mark"] });
document.querySelectorAll("[data-mark]").forEach(mount);
{ const v = document.getElementById("p-vol"), show = () => { v.parentElement.dataset.level = +v.value === 0 ? 0 : v.value < .5 ? 1 : 2; }; v.addEventListener("input", show); show(); }
