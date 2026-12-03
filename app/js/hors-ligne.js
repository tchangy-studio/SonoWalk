// SonoWalk — musique hors ligne : albums et files gardés dans le téléphone (IndexedDB), lus sans réseau.
// Un morceau gardé par plusieurs albums ou profils n'est stocké qu'une fois ; il part quand plus rien ne le garde.
// Ce qui se fait sans réseau (écoutes, nouvelles playlists) attend dans une file et part au retour à la maison.

import { lisible } from './subsonic.js';
import { NATIF, natif } from './natif.js';

const BASE = 'sonowalk-hors-ligne';
const POCHETTES = 'sonowalk-pochettes-v1';     // même cache que le service worker
const QUALITES = {
  leger: { nom: 'Léger (MP3 192 kbps, ~1,5 Mo/min)', params: { format: 'mp3', maxBitRate: 192 } },
  bon: { nom: 'Bon (MP3 320 kbps, ~2,4 Mo/min)', params: { format: 'mp3', maxBitRate: 320 } },
  original: { nom: 'Original (FLAC si dispo, lourd)', params: { format: 'raw' } },
};
export { QUALITES };

const req = (r) => new Promise((ok, ko) => { r.onsuccess = () => ok(r.result); r.onerror = () => ko(r.error); });
const fini = (tx) => new Promise((ok, ko) => { tx.oncomplete = ok; tx.onerror = () => ko(tx.error); tx.onabort = () => ko(tx.error); });

function ouvrirBase() {
  return new Promise((ok, ko) => {
    const r = indexedDB.open(BASE, 1);
    r.onupgradeneeded = () => {
      const db = r.result;
      db.createObjectStore('titres', { keyPath: 'id' });            // { id, meta, blob, taille, le }
      db.createObjectStore('collections', { keyPath: 'cle' });      // { cle, profil, id, type, nom, artiste, coverArt, titres:[id], le }
    };
    r.onsuccess = () => ok(r.result);
    r.onerror = () => ko(r.error);
  });
}

export class HorsLigne {
  constructor() {
    this.db = null;
    this.profil = null;
    this.api = null;
    this.urls = new Map();          // id → URL d'objet en cours
    this.travaux = [];              // collections à télécharger
    this.enCours = null;            // { cle, nom, fait, total }
    this.ecouteurs = new Set();
    this.progres = new Set();       // progression fine (octets du titre en cours), sans tout redessiner
  }
  // la page dit si l'écoute a besoin de toute la connexion (titre en cours qui manque de réserve, saccades)
  async _ceder() {
    while (this.priorite?.()) {
      if (this.enCours && !this.enCours.enPause) { this.enCours.enPause = true; this._progresser(true); }
      await new Promise((ok) => setTimeout(ok, 700));
    }
    if (this.enCours?.enPause) { this.enCours.enPause = false; this._progresser(true); }
  }
  surProgression(f) { this.progres.add(f); return () => this.progres.delete(f); }
  _progresser(forcer = false) {
    const m = Date.now();
    if (!forcer && m - (this._dernierProgres || 0) < 250) return;
    this._dernierProgres = m;
    this.progres.forEach((f) => { try { f(this.enCours); } catch { /* rien */ } });
  }

  async base() { return this.db || (this.db = await ouvrirBase()); }
  contexte(profil, api) { this.profil = profil; this.api = api; }
  surChangement(f) { this.ecouteurs.add(f); return () => this.ecouteurs.delete(f); }
  _prevenir() { this.ecouteurs.forEach((f) => { try { f(); } catch { /* rien */ } }); }

  get qualite() { return localStorage.getItem('sonowalk.hors-ligne.qualite') || 'leger'; }
  set qualite(q) { if (QUALITES[q]) localStorage.setItem('sonowalk.hors-ligne.qualite', q); }
  get limiteMo() { return this.profil?.hors_ligne_mo ?? (this.profil?.type === 'parent' ? 4000 : 1000); }

  // ---------------------------------------------------------- lecture
  async aTitre(id) {
    const db = await this.base();
    return !!(await req(db.transaction('titres').objectStore('titres').getKey(id)));
  }

  async source(id) {
    if (this.urls.has(id)) return this.urls.get(id);
    const db = await this.base();
    const t = await req(db.transaction('titres').objectStore('titres').get(id));
    if (!t) return null;
    if (t.natif) return `natif:hl/${id}`;
    for (const [k, u] of this.urls) { URL.revokeObjectURL(u); this.urls.delete(k); }   // une seule à la fois
    const u = URL.createObjectURL(t.blob);
    this.urls.set(id, u);
    return u;
  }

  async collections(profil = this.profil?.id) {
    const db = await this.base();
    const toutes = await req(db.transaction('collections').objectStore('collections').getAll());
    return toutes.filter((c) => c.profil === profil).sort((a, b) => b.le - a.le);
  }

  async collection(id, profil = this.profil?.id) {
    const db = await this.base();
    return req(db.transaction('collections').objectStore('collections').get(`${profil}|${id}`));
  }

  // titres complets (métadonnées) d'une collection, seulement ceux vraiment présents
  async titresDe(col) {
    const db = await this.base();
    const st = db.transaction('titres').objectStore('titres');
    const res = [];
    for (const id of col.titres) { const t = await req(st.get(id)); if (t) res.push(t.meta); }
    return res;
  }

  async idsGardes() {
    const db = await this.base();
    return new Set(await req(db.transaction('titres').objectStore('titres').getAllKeys()));
  }

  async tousLesTitres() {
    const vus = new Map();
    for (const c of await this.collections()) for (const t of await this.titresDe(c)) vus.set(t.id, t);
    return [...vus.values()];
  }

  // ---------------------------------------------------------- place
  async place() {
    const db = await this.base();
    const titres = await req(db.transaction('titres').objectStore('titres').getAll());
    const taille = new Map(titres.map((t) => [t.id, t.taille]));
    const moi = new Set();
    for (const c of await this.collections()) c.titres.forEach((id) => moi.add(id));
    let profil = 0;
    moi.forEach((id) => { profil += taille.get(id) || 0; });
    const appareil = titres.reduce((s, t) => s + t.taille, 0);
    let libre = null;
    if (NATIF) libre = natif.libre();
    else try { const e = await navigator.storage.estimate(); libre = e.quota - e.usage; } catch { /* pas dispo */ }
    return { profil, appareil, limite: this.limiteMo * 1e6, libre };
  }

  // ---------------------------------------------------------- téléchargement
  // col : { type: 'album'|'file', id, nom, artiste, coverArt, annee, titres: [objets titre Subsonic] }
  async garder(col) {
    if (!this.api || !this.profil) throw new Error('Aucun profil ouvert.');
    if (this.limiteMo <= 0) throw new Error('La musique hors ligne n’est pas autorisée pour ce profil (Gérer).');
    try { await navigator.storage?.persist?.(); } catch { /* le navigateur décide */ }
    const db = await this.base();
    const cle = `${this.profil.id}|${col.id}`;
    const fiche = { cle, profil: this.profil.id, id: col.id, type: col.type, nom: col.nom, artiste: col.artiste || '',
      coverArt: col.coverArt || col.titres.find((t) => t.coverArt)?.coverArt || null, annee: col.annee || null,
      titres: [], prevus: col.titres.map((t) => t.id), le: Date.now() };
    const existante = await this.collection(col.id);
    if (existante) fiche.titres = existante.titres.filter((id) => fiche.prevus.includes(id));
    const tx = db.transaction('collections', 'readwrite');
    tx.objectStore('collections').put(fiche);
    await fini(tx);
    this.travaux.push({ cle, titres: col.titres, nom: col.nom });
    this._prevenir();
    if (!this.enCours) this._travailler();
  }

  enAttente(id) { return this.enCours?.cle.endsWith(`|${id}`) || this.travaux.some((t) => t.cle.endsWith(`|${id}`)); }

  async _travailler() {
    while (this.travaux.length) {
      const travail = this.travaux.shift();
      this.enCours = { cle: travail.cle, nom: travail.nom, fait: 0, total: travail.titres.length, erreur: '' };
      this._prevenir();
      await this._pochettes(travail.titres);
      for (const t of travail.titres) {
        try {
          await this._un(travail.cle, t);
        } catch (e) {
          this.enCours.erreur = e.message;
          this._prevenir();
          if (e.arret) { this.travaux = []; break; }
        }
        this.enCours.fait += 1;
        this.enCours.pct = 0;
        this._prevenir();
        this._progresser(true);
      }
    }
    this.enCours = null;
    this._prevenir();
    this._progresser(true);
  }

  async _un(cle, t) {
    const db = await this.base();
    const col = await req(db.transaction('collections').objectStore('collections').get(cle));
    if (!col) { const e = new Error('Annulé.'); e.arret = true; throw e; }   // supprimée pendant le téléchargement
    if (!(await this.aTitre(t.id))) {
      await this._ceder();
      const p = await this.place();
      const estime = (t.duration || 240) * (QUALITES[this.qualite].params.maxBitRate || 900) * 125;
      if (p.profil + estime > p.limite) { const e = new Error('Place maximale atteinte pour ce profil.'); e.arret = true; throw e; }
      if (p.libre !== null && estime * 2 > p.libre) { const e = new Error('Le téléphone n’a plus assez de place.'); e.arret = true; throw e; }
      const params = this.qualite === 'original' && !lisible(t.suffix) ? QUALITES.bon.params : QUALITES[this.qualite].params;
      let blob = null, taille = 0;
      if (NATIF) {
        const r = await natif.garder(t.id, this.api.url('stream', { id: t.id, ...params }));
        if (!r?.ok) throw new Error(`« ${t.title} » non téléchargé (${r?.erreur || 'erreur'}).`);
        taille = r.taille;
      } else {
        const rep = await fetch(this.api.url('stream', { id: t.id, ...params }));
        if (!rep.ok) throw new Error(`« ${t.title} » non téléchargé (${rep.status}).`);
        // lu par morceaux pour montrer l'avancement du titre (taille connue, ou estimée d'après la durée)
        const attendu = Number(rep.headers.get('Content-Length')) || (t.duration || 240) * (QUALITES[this.qualite].params.maxBitRate || 900) * 125;
        const morceaux = [];
        let recu = 0;
        if (this.enCours) { this.enCours.titre = t.title; this.enCours.pct = 0; }
        const lecteur = rep.body.getReader();
        for (;;) {
          await this._ceder();
          const { done, value } = await lecteur.read();
          if (done) break;
          morceaux.push(value);
          recu += value.length;
          if (this.enCours) { this.enCours.pct = Math.min(0.99, recu / attendu); this._progresser(); }
        }
        blob = new Blob(morceaux, { type: rep.headers.get('Content-Type') || 'audio/mpeg' });
        taille = blob.size;
      }
      const tx = db.transaction('titres', 'readwrite');
      tx.objectStore('titres').put({ id: t.id, meta: { ...t, horsLigne: true }, blob, natif: NATIF, taille, le: Date.now(), qualite: this.qualite });
      await fini(tx);
    }
    const tx = db.transaction('collections', 'readwrite');
    const st = tx.objectStore('collections');
    const c = await req(st.get(cle));
    if (c && !c.titres.includes(t.id)) { c.titres.push(t.id); c.titres.sort((a, b) => c.prevus.indexOf(a) - c.prevus.indexOf(b)); st.put(c); }
    await fini(tx);
  }

  async _pochettes(titres) {
    const ids = [...new Set(titres.map((t) => t.coverArt).filter(Boolean))];
    try {
      const c = await caches.open(POCHETTES);
      for (const id of ids) {
        for (const taille of [600, 300]) {
          const cle = `${location.origin}/rest/getCoverArt?id=${encodeURIComponent(id)}&size=${taille}`;
          if (await c.match(cle)) continue;
          const r = await fetch(this.api.pochette(id, taille));
          if (r.ok) await c.put(cle, r);
        }
      }
    } catch { /* pas de pochette : le disque de couleur prendra le relais */ }
  }

  // morceaux que plus aucune collection ne garde (aucun profil, aucun album, plus dans la file en cours)
  async nettoyer() {
    const db = await this.base();
    const toutes = await req(db.transaction('collections').objectStore('collections').getAll());
    const gardes = new Set(toutes.flatMap((c) => [...c.titres, ...(c.prevus || [])]));
    const tx = db.transaction('titres', 'readwrite');
    const st = tx.objectStore('titres');
    for (const k of await req(st.getAllKeys())) if (!gardes.has(k)) { st.delete(k); if (NATIF) natif.oublierFichier(k); }
    await fini(tx);
  }

  async oublier(id) {
    const db = await this.base();
    const cle = `${this.profil.id}|${id}`;
    this.travaux = this.travaux.filter((t) => t.cle !== cle);
    let tx = db.transaction('collections', 'readwrite');
    tx.objectStore('collections').delete(cle);
    await fini(tx);
    // les morceaux que plus rien ne garde (aucun profil, aucun album) partent
    const toutes = await req(db.transaction('collections').objectStore('collections').getAll());
    const gardes = new Set(toutes.flatMap((c) => [...c.titres, ...(c.prevus || [])]));
    tx = db.transaction('titres', 'readwrite');
    const st = tx.objectStore('titres');
    for (const k of await req(st.getAllKeys())) if (!gardes.has(k)) { st.delete(k); if (NATIF) natif.oublierFichier(k); }
    await fini(tx);
    this._prevenir();
  }

  // ---------------------------------------------------------- ce qui attend le réseau
  _cleAttente() { return `sonowalk.attente.${this.profil?.id}`; }
  _attente() { try { return JSON.parse(localStorage.getItem(this._cleAttente()) || '[]'); } catch { return []; } }
  mettreEnAttente(action) {
    const a = this._attente();
    a.push({ ...action, le: Date.now() });
    try { localStorage.setItem(this._cleAttente(), JSON.stringify(a.slice(-2000))); } catch { /* plein */ }
  }

  nombreEnAttente() { return this._attente().length; }

  async envoyerAttente() {
    if (!this.api || !this.profil) return 0;
    const a = this._attente();
    const reste = [];
    let envoyes = 0;
    for (const x of a) {
      try {
        if (x.type === 'ecoute') await this.api.appel('scrobble', { id: x.id, time: x.le, submission: true });
        else if (x.type === 'playlist') await this.api.creerPlaylist(x.nom, x.titres);
        envoyes += 1;
      } catch { reste.push(x); }
    }
    try { localStorage.setItem(this._cleAttente(), JSON.stringify(reste)); } catch { /* rien */ }
    return envoyes;
  }
}

// ---------------------------------------------------------- session gardée sur l'appareil
// Sans réseau, le serveur ne peut pas vérifier les codes : on rouvre seulement les profils déjà ouverts sur ce
// téléphone, et l'on n'y trouve que la musique téléchargée.
const CLE_SESSIONS = 'sonowalk.sessions-hors-ligne';
export function garderSession(donnees) {
  try {
    const s = JSON.parse(localStorage.getItem(CLE_SESSIONS) || '{}');
    s[donnees.profil.id] = { ...donnees, le: Date.now() };
    localStorage.setItem(CLE_SESSIONS, JSON.stringify(s));
    localStorage.setItem('sonowalk.dernier-profil', donnees.profil.id);
  } catch { /* rien */ }
}
export function sessionsGardees() { try { return JSON.parse(localStorage.getItem(CLE_SESSIONS) || '{}'); } catch { return {}; } }
export function oublierSession(pid) {
  const s = sessionsGardees(); delete s[pid];
  try { localStorage.setItem(CLE_SESSIONS, JSON.stringify(s)); } catch { /* rien */ }
}
export function profilsGardes(liste) { try { localStorage.setItem('sonowalk.profils', JSON.stringify(liste)); } catch { /* rien */ } }
export function profilsEnCache() { try { return JSON.parse(localStorage.getItem('sonowalk.profils') || '[]'); } catch { return []; } }
