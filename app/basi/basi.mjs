// Ponte tra Lorpbox e dj-claude: prende uno stile di dj-claude, uno di casa o del codice Strudel
// e lo scrive in un WAV a tempo e in tonalita, senza suonarlo e senza chiavi a pagamento.
// Uso: node basi.mjs <cartella dj-claude> <cartella campioni>, richiesta JSON da stdin, risposta JSON su stdout.
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { STYLES } from './stili.mjs';

const [, , root, cache] = process.argv;
const say = (o) => process.stdout.write(JSON.stringify(o));
console.log = console.info = console.warn = () => {};
const lib = (name) => import(pathToFileURL(join(root, 'node_modules', name)).href);
const RATE = 44100;

// ---------- campioni: si scaricano una volta sola, poi funziona anche senza rete ----------
mkdirSync(cache, { recursive: true });
const net = globalThis.fetch;
globalThis.fetch = async (url) => {
  const file = join(cache, createHash('sha1').update(String(url)).digest('hex'));
  if (existsSync(file)) return new Response(readFileSync(file));
  if (!String(url).startsWith('https://raw.githubusercontent.com/')) throw new Error('indirizzo non previsto');
  const r = await net(url);
  if (!r.ok) throw new Error('campione non trovato');
  const data = Buffer.from(await r.arrayBuffer());
  writeFileSync(file, data);
  return new Response(data);
};

// ---------- effetti che nel motore da terminale mancano ----------
/** Distorsione e bit ridotti: stesse formule dei moduli di superdough, ma con un nodo che c'e ovunque. */
function shaperNode(ac, kind, params) {
  const node = new WaveShaperNode(ac), curve = new Float32Array(4097), post = params.postgain ?? 1;
  for (let i = 0; i < curve.length; i++) {
    const x = (i / (curve.length - 1)) * 2 - 1;
    if (kind.startsWith('distort')) { const k = Math.expm1(params.distort ?? 0); curve[i] = ((1 + k) * x) / (1 + k * Math.abs(x)) * post; }
    else if (kind.startsWith('shape')) { const s = Math.min(params.shape ?? 0, .99), k = (2 * s) / (1 - s); curve[i] = ((1 + k) * x) / (1 + k * Math.abs(x)) * post; }
    else if (kind.startsWith('crush')) { const q = 2 ** (Math.max(1, params.crush ?? 8) - 1); curve[i] = Math.round(x * q) / q; }
    else curve[i] = x;
  }
  node.curve = curve; if (kind.startsWith('distort')) node.oversample = '4x';
  return node;
}
/** Il "supersaw" e una pila di denti di sega leggermente stonati. */
function supersaw(ac, p) {
  const out = new GainNode(ac, { gain: .4 }), n = Math.min(9, p.voices ?? 5);
  for (let i = 0; i < n; i++) {
    const o = new OscillatorNode(ac, { type: 'sawtooth', frequency: p.frequency ?? 220, detune: n > 1 ? ((i / (n - 1)) * 2 - 1) * 100 * (p.freqspread ?? .2) : 0 });
    const pan = new StereoPannerNode(ac, { pan: n > 1 ? ((i / (n - 1)) * 2 - 1) * (p.panspread ?? .6) : 0 });
    o.connect(pan).connect(out); o.start(p.begin ?? 0); o.stop(p.end ?? 1);
  }
  return out;
}
function impulse(ac, seconds) {
  const n = Math.max(1, Math.round(Math.min(8, Math.max(.1, seconds)) * RATE)), b = ac.createBuffer(2, n, RATE);
  for (let c = 0; c < 2; c++) {
    const d = new Float32Array(n); let seed = 7 + c * 13, low = 0, sum = 0;
    for (let i = 0; i < n; i++) { seed = (seed * 16807) % 2147483647; const soft = .9 - .75 * (i / n); low += soft * ((seed / 1073741823.5 - 1) - low); d[i] = low * 10 ** ((-3 * i) / n); sum += d[i] * d[i]; }
    const g = 1 / Math.sqrt(sum); for (let i = 0; i < n; i++) d[i] *= g; b.copyToChannel(d, c);
  }
  return b;
}

const ALIAS = { oh: 'ho', rim: 'rs' };
const MODES = { major: [0, 2, 4, 5, 7, 9, 11], minor: [0, 2, 3, 5, 7, 8, 10], dorian: [0, 2, 3, 5, 7, 9, 10], phrygian: [0, 1, 3, 5, 7, 8, 10], lydian: [0, 2, 4, 6, 7, 9, 11],
  mixolydian: [0, 2, 4, 5, 7, 9, 10], 'minor pentatonic': [0, 3, 5, 7, 10], 'major pentatonic': [0, 2, 4, 7, 9], blues: [0, 3, 5, 6, 7, 10] };
const NAMES = { c: 0, d: 2, e: 4, f: 5, g: 7, a: 9, b: 11 };
function midi(v) {
  if (v.freq > 0) return 69 + 12 * Math.log2(v.freq / 440);
  if (typeof v.note === 'number') return v.note;
  const m = /^([a-g])([#sbf]*)(-?\d*)$/i.exec(v.note ?? '');
  return m ? NAMES[m[1].toLowerCase()] + [...m[2]].reduce((s, c) => s + ('#s'.includes(c) ? 1 : -1), 0) + 12 * ((m[3] === '' ? 3 : +m[3]) + 1) : null;
}
const MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], MINOR = [6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17];
/** Numero sulla ruota Camelot (1-12) delle note usate: maggiore e relativa minore hanno le stesse note. */
function wheel(notes) {
  const h = Array(12).fill(0); for (const [m, w] of notes) h[((Math.round(m) % 12) + 12) % 12] += w;
  const all = h.reduce((a, b) => a + b) || 1; let best = [-9, 8];
  for (let k = 0; k < 12; k++) for (const [prof, shift] of [[MAJOR, 0], [MINOR, 3]]) {
    const mean = (a) => a.reduce((x, y) => x + y) / 12, x = h, y = prof.map((_, i) => prof[(i - k + 12) % 12]), mx = mean(x), my = mean(y);
    const r = x.reduce((s, v, i) => s + (v - mx) * (y[i] - my), 0) / (Math.sqrt(x.reduce((s, v) => s + (v - mx) ** 2, 0) * y.reduce((s, v) => s + (v - my) ** 2, 0)) || 1);
    // Le note sono esatte: conta prima di tutto quante stanno nella scala, poi il peso della tonica.
    const inside = [0, 2, 4, 5, 7, 9, 11].reduce((s, d) => s + h[(k + shift + d) % 12], 0) / all, score = r + 4 * inside;
    if (score > best[0]) best = [score, ((((k + shift) % 12) * 7 + 7) % 12) + 1];
  }
  return best[1];
}

async function main() {
  const ask = JSON.parse(readFileSync(0, 'utf8'));
  const { PRESETS } = await lib('dj-claude/dist/lib/presets.js');
  if (ask.list) return say({ styles: STYLES.map(({ name, family, bpm }) => ({ name, family, bpm })), presets: PRESETS.map((p) => ({ name: p.name, bpm: Math.round(2 * Number(/\.cpm\((\d+(?:\.\d+)?)\)/.exec(p.code)?.[1] ?? 60)) })) });

  const beat = 60 / ask.bpm, music = ask.bars * 4 * beat, total = music + ask.tail;
  await lib('dj-claude/dist/audio/polyfill.js');
  const Live = globalThis.AudioContext; let ac = new OfflineAudioContext(2, 128, RATE);
  const core = await lib('@strudel/core/dist/index.mjs'), mini = await lib('@strudel/mini/dist/index.mjs');
  const web = await lib('@strudel/webaudio/dist/index.mjs'), dough = await lib('superdough/dist/index.mjs');
  for (const m of [core, mini]) for (const [k, v] of Object.entries(m)) if (k !== 'default') globalThis[k] = v;
  mini.miniAllStrings(); web.setLogger?.(() => {});

  // Il motore chiede un AudioContext: riceve quello che scrive su file.
  const proto = Object.getPrototypeOf(ac);
  for (const k of Object.getOwnPropertyNames(Live.prototype)) if (/^create|^adjust/.test(k) && !(k in proto)) proto[k] = Live.prototype[k];
  proto.createReverb = function (d, fade, lp, dim, ir) {
    const c = this.createConvolver(); c.normalize = false;
    c.generate = (dur = 2, f, l, dm, i) => { Object.assign(c, { duration: dur, fade: f, lp: l, dim: dm, ir: i }); if (!c.done) { c.buffer = impulse(this, dur); c.done = true; } };
    c.generate(d, fade, lp, dim, ir); return c;
  };
  globalThis.AudioContext = function () { return ac; };
  globalThis.AudioWorkletNode = function (ctx, kind) {
    const p = {}, params = { get: (k) => ({ set value(v) { p[k] = v; }, get value() { return p[k]; }, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {} }) };
    const gate = new GainNode(ctx); let made = null;
    // I parametri arrivano dopo la creazione: il nodo vero nasce al primo collegamento.
    const real = () => (made ??= kind.startsWith('supersaw') ? supersaw(ctx, p) : kind.startsWith('lfo') ? new GainNode(ctx, { gain: 0 }) : shaperNode(ctx, kind, p));
    const wire = gate.connect.bind(gate);
    gate.connect = (to, ...r) => { const n = real(); if (!gate.wired) { wire(n); gate.wired = true; } return n.connect(to, ...r); };
    Object.defineProperty(gate, 'parameters', { value: params }); Object.defineProperty(gate, 'port', { value: { postMessage() {} } });
    return gate;
  };
  await web.registerSynthSounds?.();
  await web.samples('github:tidalcycles/Dirt-Samples/master').catch(() => { throw new Error('Il primo loop richiede una connessione a Internet per scaricare i suoni di dj-claude.'); });

  // Il tempo lo decide Lorpbox: quello scritto nel codice serve solo a capire quanti battiti ha un ciclo.
  let cpm = 0; const P = core.Pattern.prototype, note = (n) => { cpm ||= Number(n) || 0; };
  P.cpm = function (n) { note(n); return this; }; P.pattern ??= function () { return this; };
  // Due funzioni di Strudel che dj-claude usa nei suoi stili ma non carica: senza, quegli stili restano muti.
  P.scale ??= function (name) {
    const [tonic, ...mode] = String(name).split(':'), steps = MODES[mode.join(' ')] ?? MODES.minor, base = midi({ note: tonic });
    return this.withValue((v) => { const { n = 0, ...rest } = typeof v === 'object' ? v : { n: v }, i = Math.round(Number(n)), k = steps.length; return { ...rest, note: base + steps[((i % k) + k) % k] + 12 * Math.floor(i / k) }; });
  };
  const arp = P.arp; P.arp = function (x) { return arp.call(this, core.reify(x === 'up' ? '0 1 2 3' : x === 'down' ? '3 2 1 0' : x)); };
  Object.assign(globalThis, { setcpm: note, setCpm: note, setcps: (n) => note(n * 60), setCps: (n) => note(n * 60), samples: async () => {} });
  const own = STYLES.find((p) => p.name === ask.style), preset = PRESETS.find((p) => p.name === ask.preset), code = own?.code ?? preset?.code ?? ask.code;
  if (!code) throw new Error('Manca lo stile.');
  let pattern;
  try { pattern = (await core.evaluate(code)).pattern; } catch (e) { throw new Error('Il codice Strudel ha un errore: ' + e.message.slice(0, 160)); }
  if (!pattern?.queryArc) throw new Error('Il codice non produce musica.');
  const beats = ask.beats || (own ? 4 : preset ? 2 : !cpm ? 4 : cpm < 45 ? 4 : cpm < 105 ? 2 : 1), cps = 1 / (beats * beat);

  const cycles = Math.ceil((ask.bars * 4) / beats), haps = [];
  for (let c = 0; c < cycles; c++) for (const h of pattern.queryArc(c, c + 1)) if (h.hasOnset?.() && typeof h.value === 'object') haps.push(h);
  if (haps.length > 40000) throw new Error('Troppe note: riduci la lunghezza del loop o i BPM.');
  const list = haps.map((h) => { const v = { ...h.value, ...(ALIAS[h.value.s] && { s: ALIAS[h.value.s] }) }, m = v.note === undefined && v.freq === undefined ? null : midi(v); return { h, v, m, t: Number(h.whole.begin) / cps, d: Number(h.duration) / cps }; });
  const part = (x) => (x.m === null || x.v.orbit === 5 ? 'drums' : x.m < 48 ? 'bass' : 'melody');
  const tuned = list.filter((x) => x.m !== null && x.v.orbit !== 5); let shift = 0, from = null;
  if (tuned.length && ask.key) { from = own ? 4 : wheel(tuned.map((x) => [x.m, x.d])); shift = (((ask.key - from) * 7) % 12 + 12) % 12; if (shift > 6) shift -= 12; }

  // Per entrare o uscire da un brano: prima la batteria, poi il basso, poi la melodia (o al contrario).
  const window = { intro: { bass: [.5, 1], melody: [.75, 1] }, outro: { bass: [0, .5], melody: [0, .25] } }[ask.shape] ?? {};
  const open = (x) => { const w = window[part(x)]; return !w || (x.t >= w[0] * music - 1e-6 && x.t < w[1] * music - 1e-6); };
  let used = 0; const failed = new Set(), jobs = [], step = 2 * 4 * beat, mix = [new Float32Array(Math.ceil(total * RATE)), new Float32Array(Math.ceil(total * RATE))];
  const keep = list.filter((x) => x.t < music - 1e-6 && open(x) && (!ask.parts || ask.parts.includes(part(x))));
  // A pezzi di due battute, ognuno con la sua coda, poi sommati: con tutte le note insieme il motore rallenta moltissimo.
  for (let at = 0; at < music - 1e-6; at += step) {
    const mine = keep.filter((x) => x.t >= at - 1e-6 && x.t < at + step - 1e-6); if (!mine.length) continue;
    const from0 = Math.round(at * RATE), long = Math.max(step, ...mine.map((x) => x.t - at + x.d + (Number(x.v.release) || 0))) + 3;
    ac = new OfflineAudioContext(2, Math.ceil(Math.min(long, total - at + .01) * RATE), RATE);
    dough.setDefaultAudioContext(); dough.resetGlobalEffects(); dough.initializeAudioOutput();
    for (const x of mine) {
      if (x.m !== null && shift) { if (x.v.freq > 0) x.v.freq *= 2 ** (shift / 12); else x.v.note = x.m + shift; }
      try { await dough.superdough(x.v, `=${Math.max(0, x.t - from0 / RATE)}`, x.d); used++; } catch (e) { failed.add(String(e.message).slice(0, 80)); }
    }
    jobs.push(ac.startRendering().then((b) => { for (let c = 0; c < 2; c++) { const d = b.getChannelData(c), m = mix[c], n = Math.min(d.length, m.length - from0); for (let i = 0; i < n; i++) m[from0 + i] += d[i]; } }));
    if (jobs.length >= 3) await jobs.shift();
  }
  await Promise.all(jobs);
  if (!used) throw new Error(failed.size ? [...failed][0] : 'Con questi elementi il loop è vuoto.');
  const [L, R] = mix, n = L.length;
  let peak = 0; for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(L[i]), Math.abs(R[i]));
  if (!(peak > 1e-4)) throw new Error('Il loop creato non contiene audio.');
  const raw = new Float32Array(n * 2); for (let i = 0; i < n; i++) { raw[2 * i] = L[i]; raw[2 * i + 1] = R[i]; }
  writeFileSync(ask.out, Buffer.from(raw.buffer));
  say({ seconds: music, notes: used, shift, from, beats, peak, failed: [...failed].slice(0, 3) });
}
main().then(() => process.exit(0), (e) => { say({ error: e.message || String(e) }); process.exit(1); });
