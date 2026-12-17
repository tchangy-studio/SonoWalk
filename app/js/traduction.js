// SonoWalk — traduction des paroles en français, faite sur l'appareil (navigateur, téléphone, appli Android).
// Moteur : Firefox Translations (Bergamot, WebAssembly, Mozilla, MPL-2.0), copié dans vendor/bergamot.
// Modèles : fournis par le serveur SonoWalk (/api/trad/…, embarqués dans son image, empreintes vérifiées),
// gardés sur l'appareil après le premier usage : la traduction marche ensuite hors ligne.
// Espagnol, italien, allemand, portugais : traduits vers l'anglais puis vers le français.
import { BatchTranslator } from '../vendor/bergamot/translator.js';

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

class Traducteur extends BatchTranslator {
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

let moteur = null;
function lancer() {
  if (!moteur) {
    const w = new URL('../vendor/bergamot/worker/translator-worker.js', import.meta.url);
    moteur = new Traducteur({ workerUrl: w.protocol === 'file:' ? w.pathname : w.href, workers: 1, pivotLanguage: 'en', downloadTimeout: 0 });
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
