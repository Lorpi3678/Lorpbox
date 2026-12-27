"use strict";
// ---------- lingua dei testi ----------
/** L'italiano sta nel codice ed e la chiave: in english.js c'e la frase inglese. Se manca, resta l'italiano. */
const LANG = document.documentElement.lang;
/** Una frase, con le parti variabili tra graffe: say("Brano {n} di {m}", { n: 2, m: 9 }). `lang` serve solo a chi mostra un'altra lingua. */
const say = (text, parts, lang = LANG) => ((lang === "en" && ENGLISH[text]) || text).replace(/\{(\w+)\}/g, (all, k) => parts && k in parts ? parts[k] : all);
/** Singolare o plurale: many(n, "1 brano", "{n} brani"). Il numero e {n}, le altre parti si aggiungono. */
const many = (n, one, more, parts) => say(n === 1 ? one : more, { n, ...parts });
/** Il segno dei decimali: riceve un numero scritto con il punto. */
const decimal = (text) => LANG === "it" ? String(text).replace(".", ",") : String(text);
/** I generi restano in italiano nei dati e nelle cartelle: genreName per mostrarli, genreValue per cio che l'utente scrive o sceglie. */
const genreName = (g) => (LANG === "en" && ENGLISH_GENRES[g]) || g;
const genreValue = (text) => LANG === "it" || [...S.tracks.values()].some((t) => t.genre === text.trim()) ? text : Object.keys(ENGLISH_GENRES).find((g) => ENGLISH_GENRES[g].toLowerCase() === text.trim().toLowerCase()) || text;

/** I testi fermi di index.html: scritte, suggerimenti, segnaposto, etichette. Si fa una volta sola, prima che gli altri file li usino. */
if (LANG !== "it") {
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const n = walk.currentNode, text = n.data.trim(); if (text && !n.parentElement.closest("script, style")) n.data = n.data.replace(text, () => say(text)); }
  for (const name of ["title", "placeholder", "aria-label", "value"]) for (const n of document.querySelectorAll(name === "value" ? "input:not([type])" : `[${name}]`)) if (n.hasAttribute(name)) n.setAttribute(name, say(n.getAttribute(name)));
}
document.documentElement.dataset.said = "";
