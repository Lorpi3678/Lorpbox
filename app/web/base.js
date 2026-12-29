"use strict";
const TOKEN = document.querySelector("meta[name=token]").content;
const $ = (id) => document.getElementById(id);
const S = { tracks: new Map(), settings: {}, rows: [], history: [], excluded: [], genres: new Set(), sets: [], setId: null,
  curve: [0, .17, .33, .5, .67, .83, 1], range: [0, 0], sort: ["genre", 1], shown: 150, libGenre: "", seed: 0, waves: new Map(), zoom: true, wanted: [], offers: {}, catalogue: [] };
const KEYS = Array.from({ length: 24 }, (_, i) => (i >> 1) + 1 + "AB"[i % 2]);

// ---------- utilità ----------
async function api(name, body = {}) {
  let r;
  try {
    r = await fetch("/api/" + name, { method: "POST", headers: { "X-Token": TOKEN }, body: JSON.stringify(body) });
  } catch { throw new Error(say("L'app non risponde: chiudila e riaprila.")); }
  const data = await r.json().catch(() => ({ error: say("Risposta non valida") }));
  if (data.new_genre) {                                    // finche non confermi, sul disco e nei dati non cambia niente
    const yes = await ask(say("Creare la cartella “{genre}”?", { genre: data.new_genre }), say("Questo genere non ha ancora una cartella. Se annulli non cambia niente."), say("Crea cartella"));
    if (yes) return api(name, { ...body, genre_ok: [...(body.genre_ok || []), data.new_genre] });
    throw new Error(say("Cartella non creata: non è cambiato niente."));
  }
  if (!r.ok) throw new Error(data.error || say("Errore"));
  return data;
}
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "class") n.className = v;
    else if (k in n && k !== "list" && k !== "style") n[k] = v;
    else n.setAttribute(k, v);
  }
  n.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
  if (tag === "input") n.was = n.type === "checkbox" ? n.checked : n.value;      // per capire se poi l'hai cambiato tu
  return n;
}
/** Con la tastiera: se il comando attivo viene ridisegnato, il fuoco passa a quello che ha preso il suo posto. */
let held = null, byKeys = false;
function hold() {
  const n = document.activeElement; if (!n || n === document.body) return;
  const path = []; let box = n; while (box.parentElement && !(box.id && box !== n)) { path.unshift([...box.parentElement.children].indexOf(box)); box = box.parentElement; }
  held = { n, box, path, id: n.id };
}
addEventListener("keydown", () => { byKeys = true; hold(); }, true); addEventListener("pointerdown", () => { byKeys = false; held = null; }, true);
addEventListener("focusin", () => byKeys && hold());
addEventListener("focusout", (e) => queueMicrotask(() => { if (held?.n === e.target && e.target.isConnected && document.activeElement === document.body) held = null; }));
new MutationObserver(() => {
  if (!held || held.n.isConnected) return;
  const { n, box, path, id } = held; if (document.activeElement !== document.body || !box.isConnected) { held = null; return; }
  let to = id ? $(id) : box; if (!id) for (const i of path) to = to?.children[Math.min(i, to.children.length - 1)];
  if (to?.tagName !== n.tagName || to === box) to = to?.closest?.("button, input, select") || null;
  if (to && !to.disabled) {
    to.focus({ preventScroll: true });
    if (document.activeElement !== to) { to.closest(".line, tr")?.querySelector("button")?.focus({ preventScroll: true }); to.focus({ preventScroll: true }); }      // i comandi di riga compaiono solo con il fuoco nella riga
    hold();
  }      // se per ora non c'e, si riprova al prossimo ridisegno
}).observe(document.body, { childList: true, subtree: true });
let toastTimer;
function toast(text, bad = false) {
  const t = $("toast"); t.textContent = text; t.className = "on" + (bad ? " err" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = ""), bad ? 6000 : 3000);
}
/** Una domanda prima di fare qualcosa: torna true solo se confermi. */
const ask = (title, text, yes) => new Promise((done) => {
  const box = $("ask"); $("ask-title").textContent = title; $("ask-text").textContent = text; $("ask-yes").textContent = yes;
  box.returnValue = ""; box.onclose = () => done(box.returnValue === "yes"); box.showModal(); $("ask-no").focus();
});
const guard = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };
async function busy(btn, fn) { btn.disabled = true; try { return await fn(); } finally { btn.disabled = false; } }
const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
const mb = (b) => b >= 1e9 ? decimal((b / 1e9).toFixed(1)) + " GB" : (b && Math.max(1, Math.round(b / 1e6))) + " MB";
const num = (v) => decimal(+(+v).toFixed(1));
const plain = (s) => (s || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/ø/gi, "o").toLowerCase();
const ico = (name, label, onclick, pressed) => { const b = el("button", { type: "button", class: "ico", title: label, "aria-label": label, onclick }, icon(name)); if (pressed !== undefined) b.setAttribute("aria-pressed", pressed); return b; };
/** Il colore di una tonalita: i dodici colori che i DJ conoscono, vicini se stanno bene insieme. */
const hue = (n) => (205 - 30 * n + 360) % 360;
const keyParts = (k) => /^(\d+)([AB])$/.exec(k || "");
const keyColor = (k) => { const m = keyParts(k); const h = m && hue(+m[1]); return !m ? "var(--raised)" : m[2] === "A" ? `light-dark(oklch(.7 .13 ${h}), oklch(.78 .12 ${h}))` : `light-dark(oklch(.8 .095 ${h}), oklch(.88 .08 ${h}))`; };
function keyBadge(k) {
  const m = keyParts(k);
  if (!m) return el("span", { class: "key none", title: say("Tonalità non riconosciuta") }, "–");
  return el("span", { class: "key " + m[2].toLowerCase(), style: `--h:${hue(+m[1])}` }, k);
}
/** Tonalita e BPM insieme: le due cose che servono per mixare. */
function keyTile(k, bpm) {
  const m = keyParts(k); return el("div", { class: "tile " + (m ? m[2].toLowerCase() : "none"), style: m && `--h:${hue(+m[1])}` }, el("b", {}, m ? k : "–"), el("span", {}, num(bpm)));
}
const T = (id) => S.tracks.get(id);

// ---------- forma d'onda ----------
async function wave(id) {
  if (!S.waves.has(id)) S.waves.set(id, fetch(`/wave/${id}?k=${TOKEN}`).then(async (r) => r.ok ? new Uint8Array(await r.arrayBuffer()) : null).catch(() => null));
  return S.waves.get(id);
}
const COLORS = getComputedStyle(document.documentElement);
const colors = () => ["--low", "--mid", "--high", "--beat", "--sheet", "--dot", "--muted"].map((v) => COLORS.getPropertyValue(v).trim());
let BAND = colors();                                       // bassi, medi, acuti e segni, inizio frase, sfondo, punti spenti, scritte
/** Il colore di una tonalita per i disegni: la tela non capisce light-dark(), quindi lo si chiede alla pagina. */
const tones = new Map(), probe = el("i", { hidden: true }); document.body.append(probe);
function tone(k) { if (!tones.has(k)) { probe.style.color = keyColor(k); tones.set(k, getComputedStyle(probe).color); } return tones.get(k); }
/** Prepara una tela nitida e la restituisce pulita, in punti della pagina. */
function pen(c, w = c.clientWidth, h = c.clientHeight) {
  const dpr = devicePixelRatio || 1; if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h); return g;
}
const spot = (g, x, y, r) => { g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); };

// ---------- copertine ----------
const noCover = new Set();                                 // brani senza copertina: non si richiede ogni volta
const blankCover = () => el("span", { class: "cover" });
const cover = (id) => noCover.has(id) ? blankCover() : el("img", { class: "cover", alt: "", loading: "lazy", src: `/cover/${id}?k=${TOKEN}`, onerror: (e) => { noCover.add(id); e.target.replaceWith(blankCover()); } });
/** Copertina con l'ascolto sopra. */
const framed = (picture, play) => el("div", { class: "art" }, picture, play);
const art = (id, fn, label = say("Ascolta")) => { const box = framed(cover(id), ico("play", label, fn)); box.dataset.id = id; box.lastChild.append(icon("bars"), icon("pause")); return box; };

// ---------- la volpe: nel marchio e, a punti, dove non c'e ancora niente ----------
const FOX = [["M4.4 4.2 9.6 8.2h4.8l5.2-4v8.4L12 19.8l-7.6-7.2z", 2], ["M4.4 12.6 8.6 15l3.4 4.8zM19.6 12.6 15.4 15 12 19.8z", 0], ["m5.2 6.5 2.9 2.3-2.9 1.8zM18.8 6.5l-2.9 2.3 2.9 1.8z", 5], ["M11.2 17.4h1.6v1.2h-1.6z", 5]], FOX_N = 33, foxes = {};
/** Un occhio, cinque righe di cinque punti: il resto e pelo. */
const EYES = { open: [" ooo ", " ooo ", " ooo ", " ooo ", " ooo "], half: ["     ", "     ", "ooooo", " ooo ", " ooo "], shut: ["     ", "     ", "o   o", " ooo ", "     "], joy: ["     ", "  o  ", " o o ", "o   o", "     "] }, ZED = ["####", "  # ", " #  ", "####"];
/** La faccia di adesso: palpebre (1 aperte, 0 chiuse), orecchio che si muove (-1 sinistro, 1 destro), contentezza, sonno. */
const FACE = { l: 1, r: 1, ear: 0, joy: false, nap: 0 }, mouse = { x: 0, y: 0, at: performance.now(), saw: "" }, calm = matchMedia("(prefers-reduced-motion: reduce)"), brand = document.querySelector(".brand svg");
/** I punti della testa senza occhi, calcolati una volta per ogni posizione delle orecchie. */
const foxDots = (ear) => foxes[ear] ||= (() => {
  const shapes = FOX.map(([d, color]) => [new Path2D(d), color]), flat = new OffscreenCanvas(1, 1).getContext("2d"), unit = 21 / FOX_N;
  return Array.from({ length: FOX_N * FOX_N }, (_, n) => {
    let x = 1.5 + (n % FOX_N + .5) * unit, color = 5; const y = 1.5 + (Math.floor(n / FOX_N) + .5) * unit;
    if (ear && y < 8.2 && x > 12 === ear > 0) x -= ear * (8.2 - y) * .32;
    for (const [path, k] of shapes) if (flat.isPointInPath(path, x, y)) color = k;
    return color;
  });
})();
/** Da che parte guarda: verso il puntatore, un passo per lato. */
function gaze(n) { const b = n.getBoundingClientRect(), way = (d) => calm.matches || !mouse.saw || Math.abs(d) < 60 ? 0 : Math.sign(d); return [way(mouse.x - b.x - b.width / 2), way(mouse.y - b.y - b.height / 2)]; }
function drawFox(c) {
  const step = 7, side = FOX_N * step, g = pen(c, side, side), dots = [...foxDots(FACE.ear)], [gx, gy] = gaze(c); const [dark, light] = +/\d+/.exec(BAND[4]) < 128 ? [4, 2] : [2, 4]; c.style.width = c.style.height = side + "px";
  for (const [at, lid] of [[11, FACE.nap ? 0 : FACE.l], [21, FACE.nap ? 0 : FACE.r]]) {
    const look = FACE.joy ? "joy" : lid > .75 ? "open" : lid > .25 ? "half" : "shut";
    EYES[look].forEach((row, j) => [...row].forEach((ch, i) => { if (ch !== " ") dots[at + gx + i - 2 + (14 + gy + j) * FOX_N] = 1; }));
    if (look === "open") { for (const j of [15, 16]) dots[at + gx + (j + gy) * FOX_N] = dark; if (light === 4) dots[at + gx + 1 + (14 + gy) * FOX_N] = light; }
  }
  dots.forEach((color, n) => { g.globalAlpha = color === 0 ? .5 : 1; g.fillStyle = BAND[color]; spot(g, (n % FOX_N + .5) * step, (Math.floor(n / FOX_N) + .5) * step, color === 5 ? 1 : 2.5); }); g.globalAlpha = 1;
  for (let k = 0; k < FACE.nap - 1; k++) { g.fillStyle = BAND[6]; ZED.forEach((row, j) => [...row].forEach((ch, i) => { if (ch === "#") spot(g, ([13, 17, 13][k] + i + .5) * step, ([9, 5, 1][k] + j - 1 + .5) * step, 1.9); })); }
}
/** Cambia espressione, nel marchio e nelle volpi a punti che si vedono. */
function face(change) {
  Object.assign(FACE, change); const [x, y] = gaze(brand);
  for (const [k, v] of [["--l", FACE.nap ? .12 : Math.max(.12, FACE.l)], ["--r", FACE.nap ? .12 : Math.max(.12, FACE.r)], ["--x", x * .8 + "px"], ["--y", y * .7 + "px"], ["--el", FACE.ear < 0 ? 1 : 0], ["--er", FACE.ear > 0 ? 1 : 0]]) brand.style.setProperty(k, v);
  brand.classList.toggle("joy", FACE.joy);
  for (const c of document.querySelectorAll("canvas.fox")) if (c.offsetParent) drawFox(c);
}
const rest = (ms) => new Promise((done) => setTimeout(done, ms));
/** I gesti: ogni passo e palpebra sinistra, palpebra destra, orecchio, durata in millesimi. */
const BLINK = [[.5, .5, 0, 45], [0, 0, 0, 95], [.5, .5, 0, 50]], GESTURES = [
  [.46, BLINK],
  [.68, [...BLINK, [1, 1, 0, 130], ...BLINK]],
  [.78, [[.5, .5, 0, 170], [0, 0, 0, 380], [.5, .5, 0, 190]]],
  [.85, [[.5, 1, -1, 60], [0, 1, -1, 300], [.5, 1, 0, 60]]],
  [.92, [[1, .5, 1, 60], [1, 0, 1, 300], [1, .5, 0, 60]]],
  [1, [[1, 1, -1, 110], [1, 1, 0, 90], [1, 1, 1, 110], [1, 1, 0, 90], ...BLINK]],
];
let acting = false;
async function gesture(steps) { if (acting) return; acting = true; for (const [l, r, ear, ms] of steps) { face({ l, r, ear }); await rest(ms); } face({ l: 1, r: 1, ear: 0 }); acting = false; }
/** Vive da sola: sbatte gli occhi ogni due o tre secondi, mai uguale, e dopo tre minuti senza nessuno si addormenta. */
async function alive() {
  for (;;) {
    await rest(FACE.nap ? 900 : 1100 + Math.random() * 2600); if (document.hidden) continue;
    if (performance.now() - mouse.at > 180000 && beatAt === null) { face({ nap: FACE.nap % 4 + 1 }); continue; }
    const dice = calm.matches ? 0 : Math.random(); if (!FACE.joy) await gesture(GESTURES.find(([top]) => dice < top)[1]);
  }
}
function notice(e) {
  if (e.type === "pointermove" && FACE.joy && beatAt === null && !e.target.closest?.(".fox") && !brand.contains(e.target)) face({ joy: false });      // la volpe sotto il puntatore e stata tolta: nessuno le ha detto che sei andato via
  const woke = FACE.nap; mouse.at = performance.now(); if (e.type === "pointermove") { mouse.x = e.clientX; mouse.y = e.clientY; }
  const saw = [brand, ...document.querySelectorAll("canvas.fox")].map((n) => gaze(n)).join(); if (woke || saw !== mouse.saw) { mouse.saw = saw; face({ nap: 0 }); } if (woke) gesture(GESTURES[1][1]);
}
for (const kind of ["pointermove", "pointerdown", "keydown"]) addEventListener(kind, notice, { passive: true });
/** Con la musica annuisce a ogni battito della griglia e ogni quattro battute e contenta; anche il metronomo del lettore va al tempo vero. */
let beatAt = null;
function dance(pos, t) {
  const arm = document.querySelectorAll("#p-grid .arm"), on = pos !== null && t?.bpm > 0 && !calm.matches;
  if (!on) { if (beatAt !== null) { beatAt = null; brand.style.translate = ""; for (const n of arm) n.style.rotate = ""; face({ joy: false }); } return; }
  let bpm = t.bpm; while (bpm > 200) bpm /= 2;
  const beat = (pos - (t.first_beat || 0)) * bpm / 60, part = beat - Math.floor(beat), joy = Math.floor(beat / 16) % 4 === 3; beatAt = beat;
  brand.style.translate = `0 ${((1 - part) ** 3 * 1.8).toFixed(2)}px`; for (const n of arm) n.style.rotate = `${(33.7 * Math.cos(Math.PI * beat) - 33.7).toFixed(1)}deg`;
  if (joy !== FACE.joy) face({ joy });
}
/** Se ci passi sopra e contenta, se la tocchi fa l'occhiolino. */
function pet(n) { n.addEventListener("pointerenter", () => face({ joy: true })); n.addEventListener("pointerleave", () => face({ joy: false })); n.addEventListener("click", () => { face({ joy: false }); gesture(GESTURES[4][1]); }); return n; }
function fox(c = el("canvas", { class: "fox" })) { c.setAttribute("aria-hidden", "true"); drawFox(c); return pet(c); }
const nothing = (title, text) => el("div", { class: "empty" }, fox(), el("b", {}, title), el("span", {}, text));
document.querySelectorAll("canvas.fox").forEach((c) => fox(c)); pet(brand); alive();

const strips = new WeakMap();
function drawWave(canvas, data, opt = {}) {
  const w = canvas.clientWidth, h = canvas.clientHeight, dpr = devicePixelRatio || 1;
  if (!w) return;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
  const g = canvas.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
  if (!data) return;
  const d = opt.duration || 1;
  if (opt.pos === undefined) bars(g, w, h, data, opt);
  else {
    // Mentre suona l'onda si disegna una volta sola: a ogni passo si copia, piu chiara dove e gia passata.
    const sign = [canvas.width, canvas.height, opt.start, opt.end, d, BAND[2]].join(); let s = strips.get(canvas);
    if (!s || s.data !== data || s.sign !== sign) {
      s = { data, sign, c: new OffscreenCanvas(canvas.width, canvas.height) }; const o = s.c.getContext("2d"); o.setTransform(dpr, 0, 0, dpr, 0, 0); bars(o, w, h, data, opt); strips.set(canvas, s);
    }
    const x = Math.min(w, Math.max(0, opt.pos / d * w)), cut = (from, to, alpha) => { if (to - from < .5) return; g.globalAlpha = alpha; g.drawImage(s.c, from * dpr, 0, (to - from) * dpr, canvas.height, from, 0, to - from, h); };
    cut(0, x, 1); cut(x, w, .55);
  }
  g.globalAlpha = 1;
  for (const [at, kind] of opt.cues || []) if (kind === "drop") { const x = at / d * w; g.fillStyle = BAND[2]; g.beginPath(); g.moveTo(x - 4, 0); g.lineTo(x + 4, 0); g.lineTo(x, 6); g.fill(); }
  for (const [at, , , , color] of opt.hot || []) { const x = at / d * w; g.fillStyle = color || BAND[3]; g.beginPath(); g.moveTo(x - 4, h); g.lineTo(x + 4, h); g.lineTo(x, h - 6); g.fill(); }
  if (opt.pos !== undefined) { g.fillStyle = BAND[2]; g.fillRect(opt.pos / d * w - 1, 0, 2, h); }
}
function bars(g, w, h, data, opt) {
  const n = data.length / 3, step = opt.step || 3, count = Math.floor(w / step), d = opt.duration || 1;
  [[0, 1], [1, .72], [2, .42]].forEach(([band, scale]) => {
    g.fillStyle = BAND[band];
    for (let i = 0; i < count; i++) {
      const a = Math.floor(i * n / count), b = Math.max(a + 1, Math.floor((i + 1) * n / count)), t = i / count * d; let m = 0;
      for (let j = a; j < b; j++) m = Math.max(m, data[band * n + j]);
      g.globalAlpha = opt.end === undefined || (t >= opt.start && t <= opt.end) ? 1 : .18; const y = Math.max(1, m / 255 * h * scale); g.fillRect(i * step, h - y, step - 1, y);
    }
  });
  g.globalAlpha = 1;
}
