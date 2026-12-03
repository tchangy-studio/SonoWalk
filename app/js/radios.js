// SonoWalk — radios en direct : le catalogue (toutes les radios du pays), la recherche et les favorites de chaque profil.
// Le son passe par le serveur de SonoWalk (/api/radios/flux/…) : l'égaliseur marche donc aussi sur les radios.
// Serveur injoignable (hors de la maison, serveur arrêté) : le navigateur garde lui-même le catalogue (Radio Browser,
// annuaire libre, rafraîchi chaque semaine) et écoute les radios directement, sans égaliseur (03/12).
import { api } from './profils.js';

// ---------- catalogue direct (sans serveur) : même tri que le serveur (app/radios.py) ----------
const ANNUAIRES = ['https://de1.api.radio-browser.info', 'https://de2.api.radio-browser.info', 'https://fi1.api.radio-browser.info'];
const CLE_DIRECT = 'sonowalk.radios.directes';
const SEMAINE = 7 * 86400e3;
const cleNom = (n) => n.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '');
// page en https : le navigateur refuse le son et les images en http
const accepte = (u) => /^https:\/\//.test(u || '') || (location.protocol === 'http:' && /^http:\/\//.test(u || ''));
function trier(brut) {
  const gardees = new Map();
  for (const x of brut) {
    const nom = String(x.name || '').split(/\s+/).filter(Boolean).join(' ').slice(0, 60);
    const url = String(x.url_resolved || x.url || '').trim();
    const codec = String(x.codec || '').toUpperCase();
    if (!nom || !accepte(url) || !x.lastcheckok || codec.includes('H.264')) continue;
    const s = { id: x.stationuuid, nom, url, hls: !!x.hls, codec: codec === 'UNKNOWN' ? '' : codec, debit: Number(x.bitrate) || 0,
      genre: String(x.tags || '').split(',').map((t) => t.trim()).filter(Boolean).join(', ').slice(0, 60),
      logoUrl: accepte(x.favicon) ? x.favicon : '', logo: accepte(x.favicon), clics: Number(x.clickcount) || 0, direct: true };
    const k = cleNom(nom), d = gardees.get(k);
    const rang = (y) => [y.hls ? 1 : 0, -y.clics, -y.debit];
    const mieux = !d || rang(s) < rang(d) || (rang(s)[0] === rang(d)[0] && (rang(s)[1] < rang(d)[1] || (rang(s)[1] === rang(d)[1] && rang(s)[2] < rang(d)[2])));
    if (mieux) gardees.set(k, s);
  }
  return [...gardees.values()].sort((a, b) => b.clics - a.clics);
}
async function catalogueDirect() {
  let c = null;
  try { c = JSON.parse(localStorage.getItem(CLE_DIRECT) || 'null'); } catch { /* rien */ }
  const frais = c && c.stations?.length && Date.now() - c.le < SEMAINE && c.https === (location.protocol === 'https:');
  if (frais || !navigator.onLine) return c?.stations || [];
  for (const base of ANNUAIRES) {
    try {
      let brut = [], debut = 0;
      for (;;) {
        const r = await fetch(`${base}/json/stations/bycountrycodeexact/FR?hidebroken=true&order=clickcount&reverse=true&limit=1000&offset=${debut}`);
        if (!r.ok) throw new Error(r.status);
        const page = await r.json();
        brut = brut.concat(page);
        if (page.length < 1000 || debut > 20000) break;
        debut += 1000;
      }
      const stations = trier(brut);
      if (stations.length < 20) continue;
      try { localStorage.setItem(CLE_DIRECT, JSON.stringify({ le: Date.now(), https: location.protocol === 'https:', stations })); } catch { /* plein */ }
      return stations;
    } catch { /* annuaire suivant */ }
  }
  return c?.stations || [];
}

const $ = (sel) => document.querySelector(sel);
const sansAccent = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const ETOILE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9-5.2-2.8-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z"/></svg>';
// les radios arrivent avec des étiquettes brutes (anglais, français, fautes) : on en tire un seul genre lisible, en français
const GENRES = [
  [/g[eé]n[eéa]rali|generalist/, 'Généraliste'], [/news|info|actualit/, 'Info'], [/talk|d[eé]bat|debate/, 'Débats'], [/sport/, 'Sport'],
  [/kids|enfant|children/, 'Enfants'], [/humour|comedy|rire/, 'Humour'], [/jazz/, 'Jazz'], [/classical|classique|^classics?$|, classics?\b|\bclassic\b(?! rock| hits)/, 'Classique'],
  [/hip.?hop|\brap\b|urban|rnb|r&b/, 'Rap & RnB'], [/metal|rock/, 'Rock'], [/electro|dance|house|techno|edm|trance/, 'Électro'],
  [/reggae|\bdub\b/, 'Reggae'], [/oldies|80|90|70|nostalgi|2000|gold|crooner/, 'Nostalgie'], [/chill|lounge|ambient|lofi/, 'Chill'],
  [/funk|soul|disco|groove|blues/, 'Soul & Funk'], [/world|afro|latino|africa|outre-mer/, 'Musiques du monde'],
  [/chanson|vari[eé]t|french|fran[cç]ais/, 'Chanson française'], [/pop|hits|top ?40/, 'Hits'],
  [/culture|drama|science|features/, 'Culture'], [/christian|gospel|catholi|chr[eé]tien/, 'Chrétienne'], [/local/, 'Locale'],
];
const genreLisible = (g) => { const t = (g || '').toLowerCase(); const r = GENRES.find(([m]) => m.test(t)); return r ? r[1] : ''; };
const MAX = 120;      // lignes affichées : au-delà, on invite à chercher

export function initRadios({ etat, toast, jouer }) {
  let stations = null;
  let favoris = new Set();
  let tri = 'ecoutees';
  let pour = null;          // profil pour lequel le catalogue a été chargé
  let direct = false;       // serveur injoignable : catalogue et son en direct
  const cleFavoris = () => `sonowalk.radios.favoris.${etat.profil?.id || 'telephone'}`;
  const favorisGardes = () => { try { return JSON.parse(localStorage.getItem(cleFavoris()) || '[]'); } catch { return []; } };
  const garderFavoris = () => { try { localStorage.setItem(cleFavoris(), JSON.stringify([...favoris])); } catch { /* plein */ } };

  function couleur(nom) {
    let h = 0;
    for (const c of nom) h = (h * 31 + c.codePointAt(0)) % 360;
    return `hsl(${h} 55% 62%)`;
  }

  function ligne(s) {
    const d = document.createElement('div');
    d.className = 'ligne-radio';
    d.innerHTML = '<button class="radio-jouer"><span class="radio-logo"></span><span class="radio-texte"><b></b><small></small></span></button>'
      + `<button class="radio-favori" aria-label="Favorite">${ETOILE}</button>`;
    const logo = d.querySelector('.radio-logo');
    logo.style.setProperty('--c', couleur(s.nom));
    logo.textContent = s.nom.trim().charAt(0).toUpperCase();
    if (s.logo) {
      // pas de chargement différé : une image « lazy » qui n'est pas visible dans la page ne se charge jamais
      const img = new Image();
      img.alt = '';
      img.onload = () => { logo.textContent = ''; logo.append(img); };
      img.src = s.direct ? s.logoUrl : `/api/radios/logo/${s.id}`;      // gardé sur notre serveur (ou pris chez la radio, hors de la maison)
    }
    d.querySelector('b').textContent = s.nom;
    d.querySelector('small').textContent = [genreLisible(s.genre), [(s.codec || '').toUpperCase(), s.debit ? `${s.debit} kbps` : ''].filter(Boolean).join(' ')].filter(Boolean).join(' · ');
    d.querySelector('.radio-jouer').onclick = () => jouer(s);
    const f = d.querySelector('.radio-favori');
    f.setAttribute('aria-pressed', String(favoris.has(s.id)));
    f.onclick = async () => {
      const garde = !favoris.has(s.id);
      if (!direct) {
        const r = await api('/api/radios/favori', { methode: 'PUT', json: { id: s.id, garde } });
        if (!r.ok) return toast('Favorite non enregistrée : le serveur ne répond pas');
      }
      if (garde) favoris.add(s.id); else favoris.delete(s.id);
      garderFavoris();
      f.setAttribute('aria-pressed', String(garde));
      if (tri === 'favoris') dessiner();
    };
    return d;
  }

  function dessiner() {
    const q = sansAccent($('#radios-cherche').value.trim());
    let l = stations || [];
    if (tri === 'favoris') l = l.filter((s) => favoris.has(s.id));
    if (q) l = l.filter((s) => s.cle.includes(q));
    if (tri === 'az') l = l.slice().sort((a, b) => a.nom.localeCompare(b.nom, 'fr', { sensitivity: 'base' }));
    else if (tri === 'ecoutees' && !q) l = [...l.filter((s) => favoris.has(s.id)), ...l.filter((s) => !favoris.has(s.id))];   // tes favorites d'abord
    $('#liste-radios').replaceChildren(...l.slice(0, MAX).map(ligne));
    let msg = '';
    if (!stations) msg = 'Chargement des radios…';
    else if (!stations.length) msg = 'Le catalogue des radios se prépare, reviens dans une minute.';
    else if (!l.length) msg = tri === 'favoris' && !q ? 'Aucune favorite pour l’instant : touche l’étoile d’une radio.' : 'Aucune radio à ce nom.';
    else if (l.length > MAX) msg = `${l.length} radios : les ${MAX} premières sont affichées, cherche par nom ou par genre pour trouver les autres.`;
    else msg = `${l.length} radio${l.length > 1 ? 's' : ''}`;
    $('#etat-radios').textContent = msg;
  }

  async function afficher() {
    const actuel = !stations || !stations.length || pour !== etat.profil?.id || direct;
    if (actuel) {
      dessiner();
      const r = etat.horsLigne ? { ok: false, status: 0 } : await api('/api/radios');
      if (r.ok) {
        direct = false;
        stations = r.data.stations.map((s) => ({ ...s, cle: sansAccent(`${s.nom} ${s.genre}`) }));
        favoris = new Set(r.data.favoris);
        garderFavoris();                  // pour les retrouver hors de la maison
      } else if (r.status === 0 || r.status >= 500) {
        // serveur injoignable : les radios directement depuis Internet
        if (!navigator.onLine) { stations = []; $('#liste-radios').replaceChildren(); $('#etat-radios').textContent = 'Les radios ont besoin d’Internet.'; return; }
        $('#etat-radios').textContent = 'Serveur injoignable : recherche des radios sur Internet…';
        const l = await catalogueDirect();
        if (!l.length) { $('#etat-radios').textContent = 'Les radios ne répondent pas, réessaie dans un instant.'; return; }
        direct = true;
        stations = l.map((s) => ({ ...s, cle: sansAccent(`${s.nom} ${s.genre}`) }));
        favoris = new Set(favorisGardes());
      } else { $('#etat-radios').textContent = 'Le serveur ne répond pas, réessaie dans un instant.'; return; }
      pour = etat.profil?.id;
    }
    dessiner();
    if (direct) $('#etat-radios').textContent += ' · hors de la maison : son direct, sans égaliseur';
  }

  $('#radios-cherche').addEventListener('input', dessiner);
  document.querySelectorAll('[data-radios]').forEach((b) => {
    b.onclick = () => {
      tri = b.dataset.radios;
      document.querySelectorAll('[data-radios]').forEach((x) => x.classList.toggle('actif', x === b));
      dessiner();
    };
  });
  return { afficher };
}
