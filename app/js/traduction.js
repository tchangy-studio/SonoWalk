// SonoWalk — traduction des paroles en français, faite sur l'appareil (navigateur, téléphone, appli Android).
// Moteur : Firefox Translations (Bergamot, WebAssembly, Mozilla, MPL-2.0), copié dans vendor/bergamot.
// Modèles : fournis par le serveur SonoWalk (/api/trad/…, embarqués dans son image, empreintes vérifiées),
// gardés sur l'appareil après le premier usage : la traduction marche ensuite hors ligne.
// Espagnol, italien, allemand, portugais : traduits vers l'anglais puis vers le français.
import { BatchTranslator, TranslatorBacking } from '../vendor/bergamot/translator.js';

export const LANGUES_TRADUITES = ['en', 'es', 'it', 'de', 'pt'];
const CACHE = 'sonowalk-trad-v1';
let BASE = '';

// Anglais parlé des chansons (« provokin' », « wanna », « 'til ») → anglais standard, sinon le modèle invente des mots.
const ORAL = [
  [/\b(\w+)in['’](?=\W|$)/gi, '$1ing'],
  [/\bwan['’]/gi, 'want to'], [/\bwanna\b/gi, 'want to'], [/\bgonna\b/gi, 'going to'], [/\bgotta\b/gi, 'have to'],
  [/\bgimme\b/gi, 'give me'], [/\blemme\b/gi, 'let me'], [/\bkinda\b/gi, 'kind of'], [/\boutta\b/gi, 'out of'],
  [/\bain['’]t\b/gi, 'is not'], [/['’]til\b/gi, 'until'], [/['’]cause\b/gi, 'because'], [/\bcuz\b/gi, 'because'],
  [/['’]em\b/gi, 'them'], [/\by['’]all\b/gi, 'you all'], [/\bya\b/gi, 'you'], [/\bnothin\b/gi, 'nothing'],
  [/\bhoes\b/gi, 'women'],
];
export function normaliserOral(ligne) {
  return ORAL.reduce((l, [motif, rempl]) => l.replace(motif, rempl), ligne);
}

export function disponible() {
  return typeof WebAssembly === 'object' && typeof Worker === 'function';
}

async function ouvrirCache() {
  try { return typeof caches === 'object' ? await caches.open(CACHE) : null; } catch { return null; }
}

class Fond extends TranslatorBacking {
  // navigateur / appli : worker créé depuis les fichiers lus par la page (voir preparerWorker) ; Node (tests) : tel quel
  async loadWorker() {
    if (typeof window === 'undefined') return super.loadWorker();
    urlWorker = urlWorker || preparerWorker().catch((e) => { urlWorker = null; throw e; });
    const url = await urlWorker;
    const Vrai = globalThis.Worker;
    globalThis.Worker = function Worker() { return new Vrai(url); };
    try { return super.loadWorker(); } finally { globalThis.Worker = Vrai; }
  }

  // la liste des modèles : du serveur, sinon la copie gardée (hors ligne)
  async loadModelRegistery() {
    const url = new URL('/api/trad/registre', BASE || location.href).href;
    const c = await ouvrirCache();
    let registre;
    try {
      const r = await fetch(url, { credentials: 'omit', cache: 'no-cache' });
      if (!r.ok) throw new Error(`liste des modèles : ${r.status}`);
      registre = await r.json();
      c?.put(url, new Response(JSON.stringify(registre))).catch(() => {});
    } catch (e) {
      const vu = await c?.match(url);
      if (!vu) throw e;
      registre = await vu.json();
    }
    return Object.entries(registre).map(([cle, files]) => ({ from: cle.slice(0, 2), to: cle.slice(2, 4), files }));
  }

  // les fichiers des modèles : gardés sur l'appareil après le premier téléchargement
  async fetch(url, empreinte, extra) {
    const complet = new URL(url, BASE || location.href).href;
    const c = await ouvrirCache();
    const vu = await c?.match(complet);
    if (vu) return vu.arrayBuffer();
    const buf = await super.fetch(complet, empreinte, extra);
    c?.put(complet, new Response(buf.slice(0))).catch(() => {});
    return buf;
  }
}

// Le moteur tourne dans un worker. Dans l'appli Android, la page est servie par l'appli elle-même et les requêtes
// faites depuis un worker ne passent pas par elle : la page lit donc les 3 fichiers du moteur et les donne au worker
// (adresses blob:). Même chose dans un navigateur, pour qu'il n'y ait qu'une seule façon de faire.
let urlWorker = null;
async function preparerWorker() {
  const base = new URL('../vendor/bergamot/worker/', import.meta.url);
  const lire = async (nom, comme) => {
    const r = await fetch(new URL(nom, base));
    if (!r.ok) throw new Error(`moteur de traduction : ${nom} (${r.status})`);
    return r[comme]();
  };
  const [js, emscripten, wasm] = await Promise.all([lire('translator-worker.js', 'text'), lire('bergamot-translator-worker.js', 'text'),
    lire('bergamot-translator-worker.wasm', 'arrayBuffer')]);
  const blob = (contenu, type) => URL.createObjectURL(new Blob([contenu], { type }));
  const adapte = js
    .replace("self.fetch(new URL('./bergamot-translator-worker.wasm', self.location))", `self.fetch(${JSON.stringify(blob(wasm, 'application/wasm'))})`)
    .replace('WebAssembly.instantiateStreaming(response, {', 'response.arrayBuffer().then((octets) => WebAssembly.instantiate(octets, {')
    .replace('}).then(({instance}) => accept(instance))', '})).then(({instance}) => accept(instance))')
    .replace("self.importScripts('bergamot-translator-worker.js')", `self.importScripts(${JSON.stringify(blob(emscripten, 'text/javascript'))})`);
  return blob(adapte, 'text/javascript');
}

let moteur = null;
function lancer() {
  if (!moteur) {
    const options = { registryUrl: 'about:blank', workers: 1, pivotLanguage: 'en', downloadTimeout: 0 };   // modèles : seulement ceux du serveur SonoWalk
    moteur = new BatchTranslator(options, new Fond(options));
  }
  return moteur;
}

/** Traduit les lignes (même ordre, lignes vides gardées). base : adresse du serveur, seulement hors navigateur (tests). */
export async function traduire(lignes, langue = 'en', base = '') {
  if (base) BASE = base;
  const from = LANGUES_TRADUITES.includes(langue) ? langue : 'en';
  const tr = lancer();
  return Promise.all(lignes.map(async (texte) => {
    const t = String(texte || '').trim();
    if (!t || t === '♪') return '';
    const r = await tr.translate({ from, to: 'fr', text: from === 'en' ? normaliserOral(t) : t, html: false });
    return r.target.text.replace(/(\p{L})\s*['’]\s*(?=\p{L})/gu, "$1'").trim();
  }));
}

export function arreter() { moteur?.delete(); moteur = null; }
