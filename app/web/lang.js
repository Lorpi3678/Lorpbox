"use strict";
// ---------- scheda Lingua ----------
const TONGUES = [["it", "Italiano", "Riavvia in italiano"], ["en", "English", "Riavvia in inglese"]];
const SECTIONS = [["set", "Scaletta"], ["lib", "Libreria"], ["mix", "Brani compatibili"], ["get", "Download"], ["find", "Scopri"], ["base", "Loop"], ["lang", "Lingua"], ["opt", "Impostazioni"]];
let tongue = LANG;
/** Il riquadro a destra parla gia la lingua scelta: e la prova di come sara. */
function drawLang() {
  const [code, name, go] = TONGUES.find(([k]) => k === tongue), here = code === LANG, tell = (text) => say(text, null, code);
  $("lang-list").replaceChildren(...TONGUES.map(([k, label]) => el("button", { type: "button", lang: k, "aria-pressed": String(k === tongue), onclick: () => { tongue = k; drawLang(); $("lang-list").querySelector("[aria-pressed=true]").focus(); } }, el("span", {}, label), k === LANG && el("small", {}, say("in uso")))));
  $("lang-view").lang = code; $("lang-title").textContent = name; $("lang-info").textContent = tell(here ? "Lingua in uso" : "Non ancora applicata"); $("lang-go").textContent = tell(go); $("lang-go").disabled = here;
  const block = (title, hint, ...body) => el("div", { class: "block set" }, el("div", {}, el("h2", {}, tell(title)), el("p", { class: "hint" }, tell(hint))), el("div", { class: "fields" }, ...body));
  $("lang-body").replaceChildren(block("Anteprima", "Le sezioni di Lorpbox", el("ul", { class: "sections" }, ...SECTIONS.map(([mark, text]) => el("li", {}, icon(mark), tell(text))))),
    block("Riavvio", "Pochi secondi", el("p", {}, tell("Lorpbox si riapre in questa lingua. La musica si interrompe; scaletta, libreria e download in coda restano come sono."))),
    block("File e cartelle", "Restano uguali", el("p", {}, tell("Cartelle, brani e generi già salvati mantengono il loro nome sul disco: cambia solo il modo in cui vengono mostrati."))));
}
$("lang-go").addEventListener("click", guard((e) => { const b = e.currentTarget; return busy(b, async () => {
  if (albums) throw new Error(say("È in corso il download di un album: attendi la fine o interrompilo.", null, tongue));
  const before = b.textContent; b.textContent = say("Riavvio in corso…", null, tongue);
  try { clearTimeout(draftTimer); if (S.tracks.size) await api("draft", draft()); await api("settings", { lang: tongue }); } catch (x) { b.textContent = before; throw x; }
  history.replaceState({ tongue }, ""); location.reload(); await new Promise(() => {});
}); }));
/** Dopo il riavvio si resta qui, con la conferma. */
function backFromLang() { if (history.state?.tongue !== LANG) return; history.replaceState(null, ""); tab("lang"); toast(say("Lorpbox è in italiano")); }
