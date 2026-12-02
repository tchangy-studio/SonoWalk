// SonoWalk — radios en direct : le catalogue (toutes les radios du pays), la recherche et les favorites de chaque profil.
// Le son passe par le serveur de SonoWalk (/api/radios/flux/…) : l'égaliseur marche donc aussi sur les radios.
import { api } from './profils.js';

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
      img.src = `/api/radios/logo/${s.id}`;      // gardé sur notre serveur
    }
    d.querySelector('b').textContent = s.nom;
    d.querySelector('small').textContent = [genreLisible(s.genre), [(s.codec || '').toUpperCase(), s.debit ? `${s.debit} kbps` : ''].filter(Boolean).join(' ')].filter(Boolean).join(' · ');
    d.querySelector('.radio-jouer').onclick = () => jouer(s);
    const f = d.querySelector('.radio-favori');
    f.setAttribute('aria-pressed', String(favoris.has(s.id)));
    f.onclick = async () => {
      const garde = !favoris.has(s.id);
      const r = await api('/api/radios/favori', { methode: 'PUT', json: { id: s.id, garde } });
      if (!r.ok) return toast('Favorite non enregistrée : le serveur ne répond pas');
      if (garde) favoris.add(s.id); else favoris.delete(s.id);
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
    if (etat.horsLigne) { stations = []; $('#liste-radios').replaceChildren(); $('#etat-radios').textContent = 'Les radios ont besoin du réseau.'; return; }
    if (!stations || !stations.length || pour !== etat.profil?.id) {
      dessiner();
      const r = await api('/api/radios');
      if (!r.ok) { $('#etat-radios').textContent = 'Le serveur ne répond pas, réessaie dans un instant.'; return; }
      stations = r.data.stations.map((s) => ({ ...s, cle: sansAccent(`${s.nom} ${s.genre}`) }));
      favoris = new Set(r.data.favoris);
      pour = etat.profil?.id;
    }
    dessiner();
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
