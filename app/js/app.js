// SonoWalk — appli principale
import { Subsonic } from './subsonic.js';
import { api, demanderCode, demanderImages, installation, codeOublie, gerer, quandFenetre, fenetre } from './profils.js';
import { initDiffusion } from './diffusion.js';
import { empreintePourProfil, empreintePourGerer, proposerEmpreinte, etatEmpreinte, basculerEmpreinte } from './empreinte.js';
import { initRadios } from './radios.js';
import { peindreAvatar } from './avatar.js';
import { regrouper, premierArtiste, cleArtiste, estGenerique, plat } from './regroupe.js';
import { HorsLigne, QUALITES, garderSession, sessionsGardees, profilsGardes, profilsEnCache } from './hors-ligne.js';
import { Egaliseur, BANDES, NOMS_BANDES, PREREGLAGES, REGLAGE_DEFAUT, normaliser } from './egaliseur.js';
import { AudioWeb, doitFondre, appliquerVitesse } from './audio-web.js';
import { Karaoke } from './karaoke.js';
import { ouvrirBilan } from './bilan.js';
import { ouvrirApropos } from './apropos.js';
import { initParoles } from './paroles.js';
import { NATIF, natif, AudioNatif, ApiTelephone, profilTelephone, garderProfilTelephone, demanderServeur, afficherBienvenue,
  completerProfils, completerMenu, afficherBoutique, carteFileGardee } from './natif.js';

const $ = (sel, racine = document) => racine.querySelector(sel);
const ICONE_LUNE = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
const ICONE_SOLEIL = '<svg aria-hidden="true" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
const ICONE_LECTURE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l13-7.5z"/></svg>';
const ICONE_PAUSE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5h4v14H6zM14 5h4v14h-4z"/></svg>';

const etat = {
  profils: [],
  profil: null,
  api: null,
  skins: [],
  file: [],
  index: -1,
  aleatoire: false,
  historique: [],
  tri: 'newest',
  horsLigne: false,
};
const hl = new HorsLigne();

// ---------- Profils (gardés sur le serveur, comme le thème et le skin de chacun) ----------
async function chargerProfils() {
  const r = await api('/api/profils');
  if (r.ok) { etat.profils = r.data.profils; profilsGardes(r.data.profils); return r.data; }
  if (r.status === 0) {          // pas de réseau : les profils déjà ouverts sur ce téléphone
    const s = sessionsGardees();
    etat.profils = profilsEnCache().filter((p) => s[p.id]);
    return { installe: true, horsLigne: true };
  }
  etat.profils = [];
  return null;
}
function majProfil(champs) {
  Object.assign(etat.profil, champs);
  const s = sessionsGardees()[etat.profil.id];
  if (s) garderSession({ ...s, profil: etat.profil });
  if (etat.profil.local) garderProfilTelephone(etat.profil);
  else if (!etat.horsLigne) api('/api/moi/preferences', { methode: 'PUT', json: champs });
}

// ---------- Navigation ----------
// position de défilement de chaque écran : « retour » ramène à l'endroit où l'on était (pas tout en haut)
const defilement = {};
function afficher(nom, { pousser = true } = {}) {
  const actuel = document.querySelector('.ecran:not([hidden])');
  if (actuel) defilement[actuel.id] = window.scrollY;
  if (pousser && actuel && actuel.id !== `ecran-${nom}`) {
    etat.historique.push(actuel.id.replace('ecran-', ''));
    noterRetour(retourEcran);
  }
  document.querySelectorAll('.ecran').forEach((e) => { e.hidden = e.id !== `ecran-${nom}`; });
  const connecte = nom !== 'profils';
  $('#onglets').hidden = !connecte;
  $('#mini-lecteur').hidden = !connecte || nom === 'lecteur' || etat.index < 0;
  document.querySelectorAll('#onglets button').forEach((b) => b.classList.toggle('actif', b.dataset.ecran === nom));
  // retour, ou onglet déjà visité : même endroit qu'avant ; nouvel album : en haut
  const garder = !pousser || (nom === 'biblio' && defilement['ecran-biblio']);
  window.scrollTo(0, garder ? (defilement[`ecran-${nom}`] || 0) : 0);
  if (nom === 'skins') afficherSkins();
  if (nom === 'radios') radios.afficher();
  if (nom === 'upgrade') afficherUpgrade();
  if (nom === 'hors-ligne') afficherHorsLigne();
}
function retourEcran() { afficher(etat.historique.pop() || 'biblio', { pousser: false }); }
// bouton « < » de l'appli : il passe par l'historique du navigateur, pour que la touche retour du téléphone reste d'accord
function retour() { if (pileRetour.length) history.back(); else retourEcran(); }

// ---------- Touche retour du téléphone ----------
// Chaque écran, artiste ou fenêtre ouvert note dans l'historique du navigateur ce qu'il faut défaire : la touche
// retour d'Android revient alors en arrière dans l'appli au lieu de la fermer. Tout en bas, un premier appui
// prévient, le second (dans les 2,5 s) ferme l'appli.
const pileRetour = [];     // [{defaire}] du plus ancien au plus récent
let retoursIgnores = 0;    // retours en arrière lancés par l'appli elle-même : rien à défaire
let garde = false;
function noterRetour(defaire) {
  const e = { defaire };
  pileRetour.push(e);
  history.pushState({ sonowalk: pileRetour.length }, '');
  return e;
}
// ce qui a été défait par un bouton de l'appli (fenêtre fermée…) : son entrée d'historique s'en va aussi
function oublierRetour(e) {
  const i = pileRetour.lastIndexOf(e);
  if (i < 0) return;
  pileRetour.splice(i, 1);
  if (i === pileRetour.length) { retoursIgnores += 1; history.back(); }
}
function viderRetour() {
  const n = pileRetour.length;
  pileRetour.length = 0;
  etat.historique = [];
  if (n) { retoursIgnores += 1; history.go(-n); }
}
function armerGarde() {
  if (garde) return;
  history.pushState({ sonowalk: 'garde' }, '');
  garde = true;
}
window.addEventListener('popstate', () => {
  if (retoursIgnores > 0) { retoursIgnores -= 1; return; }
  const e = pileRetour.pop();
  if (e) { e.defaire(); return; }
  garde = false;
  toast('Appuie encore sur retour pour quitter');
  setTimeout(armerGarde, 2500);
});
armerGarde();
quandFenetre((d) => {
  let parRetour = false;
  const e = noterRetour(() => { parRetour = true; d.close(); });
  d.addEventListener('close', () => { if (!parRetour) oublierRetour(e); });
});

// ---------- Thème ----------
function appliquerTheme(theme) {
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]').content = theme === 'sombre' ? '#111114' : '#F6F3EE';
  natif?.barres(theme === 'sombre' ? '#111114' : '#F6F3EE', theme !== 'sombre');
  document.querySelectorAll('[data-action="theme"]').forEach((b) => {
    b.innerHTML = theme === 'sombre' ? ICONE_SOLEIL : ICONE_LUNE;
    b.setAttribute('aria-label', theme === 'sombre' ? 'Passer en thème clair' : 'Passer en thème sombre');
  });
}
function basculerTheme() {
  const theme = document.documentElement.dataset.theme === 'sombre' ? 'clair' : 'sombre';
  appliquerTheme(theme);
  if (etat.profil) majProfil({ theme });
}

// ---------- Skins ----------
async function chargerSkins() {
  try {
    const ids = await (await fetch('skins/index.json', { cache: 'no-cache' })).json();   // jamais une vieille liste de skins
    etat.skins = (await Promise.all(ids.map(async (id) => {
      try { return await (await fetch(`skins/${id}/skin.json`, { cache: 'no-cache' })).json(); } catch { return null; }
    }))).filter(Boolean);
  } catch { etat.skins = []; }
  if (!etat.horsLigne && etat.profil) {
    const r = await api('/api/skins/importes');
    // skins du serveur (importés, boutique) : ils remplacent un skin du même nom (un skin acheté présent des deux côtés)
    if (r.ok) { const vus = new Set(r.data.skins.map((s) => s.id)); etat.skins = etat.skins.filter((s) => !s.base && !vus.has(s.id)).concat(r.data.skins); }
  }
}
function appliquerSkin(id) {
  const skin = etat.skins.find((s) => s.id === id) || etat.skins[0];
  if (!skin) return;
  $('#lecteur').dataset.skin = skin.id;
  natif?.skin(skin.id);
  $('#nom-skin').textContent = `Skin : ${skin.nom}`;
  (skin.polices || []).forEach((url) => {
    if (!document.querySelector(`link[href="${url}"]`)) {
      const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = url; document.head.append(l);
    }
  });
  $('#css-skin').href = skin.css ? `${skin.base || `skins/${skin.id}/`}${skin.css}?v=${encodeURIComponent(skin.version || '')}` : '';
  $('#mini-lecteur').dataset.skin = skin.id;
  habillerMini();
}
// Le mini-lecteur reprend l'aspect du skin : on recopie ses variables (couleurs, écran, boutons)
const VARIABLES_SKIN = ['--l-fond', '--l-bord-clair', '--l-bord-sombre', '--l-rayon', '--l-titre', '--lcd-fond', '--lcd-texte',
  '--lcd-police', '--lcd-lueur', '--lcd-rayon', '--b-fond', '--b-texte', '--b-rayon', '--b-bord', '--b-principal'];
function habillerMini() {
  const st = getComputedStyle($('#lecteur'));
  const mini = $('#mini-lecteur');
  VARIABLES_SKIN.forEach((v) => mini.style.setProperty(v, st.getPropertyValue(v)));
  // lisibilité (02/12) : un fond uni pour le verre dépoli, et un écran dont le texte se lit toujours.
  // Ex. K7 : écran transparent et texte brun foncé, illisible sur le fond anthracite du mini-lecteur.
  const fond = couleurUnie(st.getPropertyValue('--l-fond'));
  mini.style.setProperty('--l-fond-uni', fond ? fond.css : '');
  let ecran = couleurUnie(st.getPropertyValue('--lcd-fond'));
  if (!ecran || ecran.a < 0.5) {
    ecran = couleurUnie(st.getPropertyValue('--file-fond')) || fond;
    if (ecran) mini.style.setProperty('--lcd-fond', ecran.css);
  }
  const texte = couleurUnie(st.getPropertyValue('--lcd-texte'));
  if (ecran && (!texte || contraste(texte, ecran) < 4.5)) {
    mini.style.setProperty('--lcd-texte', luminance(ecran) > 0.3 ? '#17161A' : '#F4F1EC');
    mini.style.setProperty('--lcd-lueur', 'none');
  }
}
// première couleur d'une valeur CSS (couleur seule ou dégradé) ; null pour « transparent » ou rien
function couleurUnie(v) {
  const m = (v || '').match(/#[0-9a-f]{3,8}\b|rgba?\([^)]*\)|hsla?\([^)]*\)/i);
  if (!m) return null;
  const t = document.createElement('i');
  t.style.color = m[0];
  document.body.append(t);
  const n = (getComputedStyle(t).color.match(/[\d.]+/g) || []).map(Number);
  t.remove();
  if (n.length < 3) return null;
  return { r: n[0], g: n[1], b: n[2], a: n.length > 3 ? n[3] : 1, css: `rgb(${n[0]}, ${n[1]}, ${n[2]})` };
}
function luminance(c) {
  const f = (x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
}
function contraste(a, b) {
  const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}
$('#css-skin').addEventListener('load', habillerMini);
// ---------- Skin perso (« Créer mon skin ») : couleurs, forme et police choisies par le profil, CSS fabriqué ici ----------
const POLICES_PERSO = {
  vt323: { nom: 'Pixel', css: "'VT323', monospace", url: 'https://fonts.googleapis.com/css2?family=VT323&display=swap' },
  orbitron: { nom: 'Futuriste', css: "'Orbitron', sans-serif", url: 'https://fonts.googleapis.com/css2?family=Orbitron:wght@500;700;900&display=swap' },
  sharetech: { nom: 'Machine', css: "'Share Tech Mono', monospace", url: 'https://fonts.googleapis.com/css2?family=Share+Tech+Mono&display=swap' },
  exo2: { nom: 'Moderne', css: "'Exo 2', sans-serif", url: 'https://fonts.googleapis.com/css2?family=Exo+2:wght@600;800&display=swap' },
};
function cssPerso(d, cible = 'perso') {
  const pol = POLICES_PERSO[d.police] || POLICES_PERSO.orbitron;
  if (!document.querySelector(`link[href="${pol.url}"]`)) { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = pol.url; document.head.append(l); }
  const sel = `[data-skin="${cible}"]`;
  return `${sel} {
  --l-fond: linear-gradient(180deg, ${d.fond1} 0%, ${d.fond2} 100%); --l-bord-clair: ${d.fond1}; --l-bord-sombre: ${d.fond2}; --l-rayon: ${d.rayon}px;
  --l-titre: ${d.accent}; --l-police-titre: ${pol.css};
  --lcd-fond: ${d.ecran}; --lcd-texte: ${d.texte}; --lcd-police: ${pol.css}; --lcd-lueur: ${d.lueur ? `0 0 7px ${d.texte}99` : 'none'}; --lcd-rayon: ${Math.min(d.rayon, 16)}px;
  --spectre-bas: ${d.texte}; --spectre-milieu: ${d.texte}; --spectre-haut: ${d.accent};
  --b-fond: ${d.boutons}; --b-texte: ${d.texteBoutons}; --b-rayon: ${d.ronds ? '50%' : `${Math.round(d.rayon / 2)}px`}; --b-bord: 1px solid ${d.fond2};
  --b-principal: ${d.accent};
  --file-fond: ${d.ecran}; --file-texte: ${d.texte}; --file-actif-fond: ${d.accent}; --file-actif-texte: ${d.ecran};
}
.lecteur${sel} { box-shadow: 0 10px 28px #00000055; }
.lecteur${sel} .lcd { border: 2px solid ${d.fond2}; }
.lecteur${sel} .lecteur-titre { letter-spacing: .25em; font-weight: 700; }
.lecteur${sel} .lcd-pochette:not([hidden]) { display: block; flex: none; width: 46px; height: 46px; border-radius: ${d.ronds ? '50%' : `${Math.min(d.rayon, 10)}px`}; object-fit: cover; }
.lecteur${sel} .file-pochette { display: block; flex: none; width: 30px; height: 30px; border-radius: ${d.ronds ? '50%' : '4px'}; object-fit: cover; }
.lecteur${sel} .file li button { align-items: center; gap: 8px; }
.lecteur${sel} .commandes .principal svg { fill: ${d.ecran}; }
.lecteur${sel} .progression, .lecteur${sel} .volume input, .lecteur${sel} .eq-bande input { accent-color: ${d.accent}; }`;
}
let skinPerso = null;
function poserSkinPerso(d) {
  skinPerso = d;
  let st = document.getElementById('css-perso');
  if (!st) { st = document.createElement('style'); st.id = 'css-perso'; document.head.append(st); }
  st.textContent = cssPerso(d) + '\n' + cssPerso(d, 'perso-apercu');
  const pol = POLICES_PERSO[d.police] || POLICES_PERSO.orbitron;
  const entree = { id: 'perso', nom: d.nom, description: 'Ton skin à toi', auteur: etat.profil?.nom || '', polices: [pol.url], css: null, perso: true };
  etat.skins = etat.skins.filter((s) => s.id !== 'perso').concat(entree);
}
async function chargerSkinPerso() {
  if (etat.horsLigne) return;
  const r = await api('/api/moi/skin-perso');
  if (r.ok && r.data.enregistre) poserSkinPerso(r.data.skin);
  if (etat.profil?.skin === 'perso') appliquerSkin('perso');
}
async function editerSkinPerso() {
  const r = await api('/api/moi/skin-perso');
  const d = { ...(r.ok ? r.data.skin : {}) };
  const zone = document.createElement('div');
  zone.className = 'editeur-skin';
  const couleurs = [['fond1', 'Boîtier (haut)'], ['fond2', 'Boîtier (bas)'], ['ecran', 'Écran'], ['texte', 'Texte de l’écran'],
    ['boutons', 'Boutons'], ['texteBoutons', 'Symboles des boutons'], ['accent', 'Couleur vive (titre, lecture)']];
  zone.innerHTML = `<div class="lecteur" data-skin="perso-apercu" style="max-width:100%;margin-bottom:12px">
      <div class="lecteur-titre"><span>SONOWALK</span><i class="voyant"></i></div>
      <div class="lcd"><div class="lcd-haut"><span class="lcd-temps">02:47</span><span class="lcd-infos">MP3</span></div>
        <div class="lcd-ligne"><div class="lcd-defile"><span>Daft Punk – One More Time</span></div></div></div>
      <div class="commandes"><button type="button"><svg viewBox="0 0 24 24"><path d="M6 5h3v14H6zM20 5v14L9 12z"/></svg></button>
        <button type="button" class="principal"><svg viewBox="0 0 24 24"><path d="M7 4.5v15l13-7.5z"/></svg></button>
        <button type="button"><svg viewBox="0 0 24 24"><path d="M4 5v14l11-7zM15 5h3v14h-3z"/></svg></button></div></div>
    <label style="display:block;margin:6px 0">Nom <input data-k="nom" maxlength="30" style="width:100%"></label>
    <div style="display:grid;grid-template-columns:1fr auto;gap:6px 10px;align-items:center">
      ${couleurs.map(([k, n]) => `<span>${n}</span><input type="color" data-k="${k}">`).join('')}
    </div>
    <label style="display:block;margin:10px 0 4px">Arrondi <input type="range" min="0" max="30" data-k="rayon" style="width:100%"></label>
    <label style="display:block;margin:4px 0"><input type="checkbox" data-k="ronds"> Boutons ronds</label>
    <label style="display:block;margin:4px 0"><input type="checkbox" data-k="lueur"> Écran lumineux</label>
    <label style="display:block;margin:8px 0">Police <select data-k="police">${Object.entries(POLICES_PERSO).map(([k, p]) => `<option value="${k}">${p.nom}</option>`).join('')}</select></label>
    <div class="rangee" style="display:flex;gap:8px;margin-top:12px"><button type="button" class="bouton" data-ok>Enregistrer et utiliser</button>
      <button type="button" class="bouton secondaire" data-non>Annuler</button></div>`;
  const champs = zone.querySelectorAll('[data-k]');
  champs.forEach((c) => {
    const k = c.dataset.k;
    if (c.type === 'checkbox') c.checked = !!d[k]; else c.value = d[k] ?? '';
    c.addEventListener('input', () => {
      d[k] = c.type === 'checkbox' ? c.checked : (c.type === 'range' ? Number(c.value) : c.value);
      apercu();
    });
  });
  let st = document.getElementById('css-perso-apercu');
  if (!st) { st = document.createElement('style'); st.id = 'css-perso-apercu'; document.head.append(st); }
  const apercu = () => { st.textContent = cssPerso(d, 'perso-apercu'); };
  apercu();
  const f = fenetre('Créer mon skin', zone);
  zone.querySelector('[data-non]').onclick = () => f.close();
  zone.querySelector('[data-ok]').onclick = async () => {
    const rep = await api('/api/moi/skin-perso', { methode: 'PUT', json: { ...d, appliquer: true } });
    if (!rep.ok) { toast(rep.data.detail || 'Enregistrement impossible.'); return; }
    poserSkinPerso(rep.data.skin);
    await majProfil({ skin: 'perso' });
    appliquerSkin('perso');
    f.close();
    afficherSkins();
    toast(`Skin « ${rep.data.skin.nom} » appliqué`);
  };
}
function afficherSkins() {
  const grille = $('#grille-skins');
  const creer = document.createElement('button');
  creer.className = 'bouton secondaire';
  creer.textContent = skinPerso ? '✎ Modifier mon skin' : '＋ Créer';
  creer.title = 'Tes couleurs, ta forme de boutons, ta police';
  creer.onclick = () => (etat.horsLigne ? toast('Il faut le réseau de la maison.') : editerSkinPerso());
  const imp = document.createElement('button');
  imp.className = 'bouton secondaire';
  imp.textContent = '⇪ Importer (.zip)';
  imp.title = 'Fichier .zip de skin SonoWalk (skin.json + skin.css + images)';
  imp.onclick = () => {
    if (etat.horsLigne) { toast('Il faut le réseau de la maison.'); return; }
    const choix = document.createElement('input');
    choix.type = 'file'; choix.accept = '.zip,.wsz,application/zip';
    choix.onchange = async () => {
      const f = choix.files[0];
      if (!f) return;
      toast('Import…');
      const rep = await fetch('/api/skins/importer', { method: 'POST', body: f, credentials: 'same-origin', headers: { 'Content-Type': 'application/zip' } });
      const d = await rep.json().catch(() => ({}));
      if (!rep.ok) { toast(d.detail || 'Import impossible.'); return; }
      await chargerSkins();
      if (skinPerso) poserSkinPerso(skinPerso);
      majProfil({ skin: d.skin.id }); appliquerSkin(d.skin.id); afficherSkins();
      toast(`Skin « ${d.skin.nom} » importé et appliqué`);
    };
    choix.click();
  };
  let actionsSkins = $('#actions-skins');
  if (!actionsSkins) { actionsSkins = document.createElement('div'); actionsSkins.id = 'actions-skins'; actionsSkins.className = 'actions-skins'; grille.before(actionsSkins); }
  if (etat.profil?.local) actionsSkins.replaceChildren(); else actionsSkins.replaceChildren(creer, imp);   // créer, importer : sur le serveur
  if (NATIF) afficherBoutique(grille, { toast, appliquer: async (id) => {
    await chargerSkins(); if (skinPerso) poserSkinPerso(skinPerso);
    majProfil({ skin: id }); appliquerSkin(id); afficherSkins();
  } });
  grille.replaceChildren(...etat.skins.map((s) => {
    const b = document.createElement('button');
    b.className = 'carte-skin';
    b.setAttribute('aria-pressed', String(s.id === (etat.profil.skin || 'retro-99')));
    b.innerHTML = `${s.apercu ? `<img src="skins/${echapper(s.id)}/${echapper(encodeURI(s.apercu))}" alt="">` : ''}<b></b><small></small>`;
    b.querySelector('b').textContent = s.nom;
    b.querySelector('small').textContent = `${s.description}${s.boutique ? ' · boutique' : s.base ? ' · importé' : ''}`;
    if (s.id === (etat.profil.skin || 'retro-99')) b.insertAdjacentHTML('beforeend', '<span class="badge-actif">Actif</span>');
    if (s.base && s.apercu) b.querySelector('img')?.setAttribute('src', `${s.base}${s.apercu}`);
    if (s.base && !s.boutique && (s.importe_par === etat.profil.id || etat.profil.type === 'parent')) {
      const x = document.createElement('span');
      x.textContent = 'Retirer'; x.className = 'discret'; x.style.cssText = 'text-decoration:underline;align-self:flex-end';
      x.onclick = async (ev) => {
        ev.stopPropagation();
        if (!confirm(`Retirer le skin « ${s.nom} » ?`)) return;
        const rep = await api(`/api/skins/${s.id}`, { methode: 'DELETE' });
        if (!rep.ok) { toast(rep.data.detail || 'Impossible.'); return; }
        if (etat.profil.skin === s.id) { majProfil({ skin: 'retro-99' }); appliquerSkin('retro-99'); }
        await chargerSkins(); if (skinPerso) poserSkinPerso(skinPerso); afficherSkins();
      };
      b.append(x);
    }
    b.onclick = () => { majProfil({ skin: s.id }); appliquerSkin(s.id); afficherSkins(); toast(`Skin « ${s.nom} » appliqué`); };
    return b;
  }));
}

// ---------- Profils ----------
const initiale = (nom) => (nom || '?').trim().charAt(0).toUpperCase();
const ICONE_CADENAS = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2.5"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>';
function afficherProfils() {
  const liste = $('#liste-profils');
  const boutons = etat.profils.map((p) => {
    const b = document.createElement('button');
    b.className = 'profil' + (p.actif ? '' : ' inactif');
    b.innerHTML = '<span></span><b></b><small></small>';
    const av = b.querySelector('span');
    peindreAvatar(av, p);
    // profil protégé par un code : un petit cadenas sur le coin de l'avatar (au lieu d'un texte qui décale les cartes)
    if (p.actif && (p.type === 'parent' || p.a_code_image)) {
      av.insertAdjacentHTML('beforeend', `<i class="cadenas" data-garder title="${p.type === 'parent' ? 'Code' : 'Code image'}">${ICONE_CADENAS}</i>`);
    }
    b.querySelector('b').textContent = p.nom;
    b.querySelector('small').textContent = p.actif ? '' : 'Pas activé';
    b.onclick = () => choisirProfil(p);
    return b;
  });
  const g = document.createElement('button');
  g.className = 'profil gerer';
  g.innerHTML = '<span>⚙</span><b>Gérer</b><small>Espace adulte</small>';
  g.onclick = ouvrirGerer;
  liste.replaceChildren(...boutons, g);
  if (NATIF) completerProfils(liste, ouvrirTelephone);
}
// Menu du profil (clic sur l'avatar) : changer de profil, Gérer (adultes), outils — accessible de partout
function ouvrirMenuMoi() {
  const p = etat.profil;
  if (!p) return;
  const zone = document.createElement('div');
  zone.className = 'menu-moi';
  zone.innerHTML = `<div class="menu-moi-tete"><span class="pastille"></span><div><b></b><small></small></div></div>
    <button type="button" class="menu-moi-item" data-m="profils"><span>⇄</span>Changer de profil</button>
    ${!p.local && !etat.horsLigne ? `<button type="button" class="menu-moi-item" data-m="bilan"><span>🎁</span>Mon bilan ${new Date().getFullYear()}</button>` : ''}
    ${p.type === 'parent' ? `<button type="button" class="menu-moi-item" data-m="gerer"><span>⚙</span>Gérer les profils et la maison</button>
    <a class="menu-moi-item" href="/telecharger/SonoWalk-Rip.exe" download><span>💿</span>SonoWalk Rip pour Windows (rip des CD)</a>` : ''}
    <button type="button" class="menu-moi-item" data-m="apropos"><span>ℹ</span>À propos et soutiens</button>`;
  const pastille = zone.querySelector('.pastille');
  peindreAvatar(pastille, p);
  zone.querySelector('b').textContent = p.nom;
  zone.querySelector('small').textContent = p.local ? 'Musique du téléphone' : p.type === 'parent' ? 'Adulte' : 'Enfant';
  const d = fenetre('Mon profil', zone);
  zone.querySelector('[data-m="profils"]').onclick = () => { d.close(); actions_profils(); };
  const bb = zone.querySelector('[data-m="bilan"]');
  if (bb) bb.onclick = () => { d.close(); ouvrirBilan({ api, fenetre, poserPochette, toast }); };
  zone.querySelector('[data-m="apropos"]').onclick = () => { d.close(); ouvrirApropos({ fenetre }); };
  const g = zone.querySelector('[data-m="gerer"]');
  if (g) g.onclick = () => { d.close(); ouvrirGerer(); };
  if (p.type === 'parent' && !p.local) etatEmpreinte(etat.profils.find((x) => x.id === p.id) || p).then((actif) => {
    if (actif === null || !zone.isConnected) return;
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'menu-moi-item';
    b.innerHTML = `<span>👆</span>${actif ? 'Désactiver l’empreinte sur ce téléphone' : 'Ouvrir mon profil avec l’empreinte'}`;
    b.onclick = async () => {
      d.close();
      const demanderLeCode = async () => {
        const r = await demanderCode({ titre: p.nom, texte: 'Ton code, pour l’associer à ton empreinte.',
          verifier: async (c) => { const v = await api('/api/connexion', { methode: 'POST', json: { profil: p.id, pin: c } }); return v.ok ? { ok: true } : { erreur: v.data.detail }; } });
        return r && r.code;
      };
      await basculerEmpreinte(etat.profils.find((x) => x.id === p.id) || p, actif, demanderLeCode, toast);
    };
    (g || zone.querySelector('[data-m="profils"]')).after(b);
  });
  if (NATIF) completerMenu(zone, d, { profil: p, telephone: ouvrirTelephone, profils: () => actions_profils(), serveur: () => demanderServeur({ fenetre, toast }) });
}
let actions_profils = () => {};
async function ouvrirGerer() {
  const adultes = etat.profils.filter((p) => p.type === 'parent');
  const verifier = async (code) => { const r = await api('/api/gerer/ouvrir', { methode: 'POST', json: { pin: code } }); return r.ok ? { ok: true } : { erreur: r.data.detail }; };
  const ok = await demanderCode({
    titre: 'Gérer les profils', texte: 'Code d’un adulte.', verifier,
    oubli: adultes.length === 1 ? () => codeOublie(adultes[0], toast) : null,
    empreinte: await empreintePourGerer(adultes, verifier),
  });
  if (ok) gerer(toast, async () => { await chargerProfils(); afficherProfils(); rafraichirMoi(); });
}
// après Gérer : le profil ouvert reprend son nom, sa couleur et son avatar tels qu'enregistrés (sinon l'ancien restait affiché)
function rafraichirMoi() {
  if (!etat.profil) return;
  const neuf = etat.profils.find((p) => p.id === etat.profil.id);
  if (!neuf) return;
  for (const k of ['nom', 'couleur', 'avatar', 'type']) etat.profil[k] = neuf[k];
  peindreAvatar($('#avatar'), etat.profil);
}
async function choisirProfil(p) {
  if (!p.actif) { toast(`Le profil de ${p.nom} n’est pas activé (Gérer).`); return; }
  if (etat.horsLigne) {
    const s = sessionsGardees()[p.id];
    if (s) { ouvrirProfil(s); return; }
    toast('Sans réseau, seuls les profils déjà ouverts sur ce téléphone sont disponibles.');
    return;
  }
  const connecter = async (corps) => {
    const r = await api('/api/connexion', { methode: 'POST', json: { profil: p.id, ...corps } });
    return r.ok ? { ok: r.data } : { erreur: r.data.detail };
  };
  let res;
  if (p.type === 'parent') {
    const verifier = (c) => connecter({ pin: c });
    res = await demanderCode({ titre: p.nom, texte: `Code de ${p.nom}.`, verifier, oubli: () => codeOublie(p, toast),
      empreinte: await empreintePourProfil(p, verifier) });
    const codeTape = res && !res.resultat.profil.pin_provisoire ? res.code : null;
    if (res && res.resultat.profil.pin_provisoire) {
      const nouveau = await demanderCode({ titre: 'Ton propre code', texte: `Bienvenue ${p.nom} ! Ce code était provisoire : choisis maintenant le tien.` });
      if (nouveau) {
        const r = await api('/api/pin/changer', { methode: 'POST', json: { profil: p.id, ancien: res.code, nouveau: nouveau.code } });
        toast(r.ok ? 'Code personnel enregistré.' : (r.data.detail || 'Code non changé.'));
      }
    }
    res = res && res.resultat;
    if (res && codeTape) setTimeout(() => proposerEmpreinte(p, codeTape, toast), 600);
  } else if (p.a_code_image) {
    res = await demanderImages({ titre: `Coucou ${p.nom} !`, texte: 'Touche tes 3 images secrètes.', verifier: (c) => connecter({ code_image: c }) });
    res = res && res.resultat;
  } else {
    const r = await connecter({});
    if (r.erreur) { toast(r.erreur); return; }
    res = r.ok;
  }
  if (res) ouvrirProfil(res);
}
// Appli Android : la musique du téléphone, sans serveur (profil « Ce téléphone » gardé sur l'appareil)
async function ouvrirTelephone() {
  if (!(await natif.permission())?.ok) {
    toast('SonoWalk a besoin de l’accès à la musique : Réglages Android → Applis → SonoWalk → Autorisations.');
    return;
  }
  ouvrirProfil({ profil: profilTelephone(), subsonic: null });
}
async function ouvrirProfil({ profil: p, subsonic }) {
  etat.profil = p;
  etat.api = subsonic ? new Subsonic({ serveur: location.origin, ...subsonic }) : new ApiTelephone();
  if (subsonic) garderSession({ profil: p, subsonic }); else etat.horsLigne = false;
  document.body.classList.toggle('mode-telephone', !subsonic);
  if (NATIF) {
    natif.session(subsonic ? { ...subsonic, profil: p.nom, skin: p.skin, type: p.type } : null);
    localStorage.setItem('sonowalk.android.source', subsonic ? 'serveur' : 'telephone');
  }
  hl.contexte(p, etat.api);
  majBandeauHorsLigne();
  if (subsonic && !etat.horsLigne) hl.envoyerAttente().then((n) => { if (n) toast(`${n} écoute(s) et playlist(s) envoyée(s) au serveur`); });
  appliquerTheme(p.theme || 'clair');
  appliquerSkin(p.skin || 'retro-99');
  skinPerso = null; etat.skins = etat.skins.filter((s) => s.id !== 'perso');
  chargerSkinPerso();
  chargerEq(p.egaliseur);
  const av = $('#avatar');
  peindreAvatar(av, p);
  etat.historique = [];
  afficher('biblio', { pousser: false });      // l'écran des profils n'est pas un « retour » possible
  if (subsonic && !etat.horsLigne) await Promise.race([chargerSansImage(), new Promise((ok) => setTimeout(ok, 1500))]);
  chargerAlbums();
  preparerMixes();
  repriseAuDemarrage();
  chercherJams();
  if (subsonic && !etat.horsLigne && !diffusion) diffusion = initDiffusion({ etat, audio, toast, apresChangement: majDiffusion });
  $('#mini-lecteur').hidden = etat.index < 0;
}

// ---------- Pochettes ----------
// Album sans image (fichiers sans pochette intégrée ni cover.jpg) : un disque aux couleurs tirées du nom,
// au lieu de l'icône d'image cassée du navigateur.
const echapper = (t) => String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function pochetteVide(nom = '') {
  let h = 2166136261;
  for (const c of nom) { h ^= c.codePointAt(0); h = Math.imul(h, 16777619) >>> 0; }
  const t1 = (h >>> 8) % 360, t2 = (t1 + 40) % 360;
  const initiales = nom.replace(/[[\]()]/g, '').split(/\s+/).filter(Boolean).slice(0, 2).map((m) => m[0]).join('').toUpperCase() || '♪';
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300">
    <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="hsl(${t1},55%,62%)"/><stop offset="1" stop-color="hsl(${t2},60%,42%)"/></linearGradient></defs>
    <rect width="300" height="300" fill="url(#g)"/>
    <circle cx="150" cy="150" r="96" fill="#17161A" opacity=".88"/>
    <circle cx="150" cy="150" r="78" fill="none" stroke="#ffffff22" stroke-width="2"/><circle cx="150" cy="150" r="60" fill="none" stroke="#ffffff18" stroke-width="2"/>
    <circle cx="150" cy="150" r="34" fill="hsl(${t1},55%,62%)"/><circle cx="150" cy="150" r="5" fill="#17161A"/>
    <text x="150" y="276" text-anchor="middle" font-family="Space Grotesk, sans-serif" font-weight="700" font-size="30" fill="#ffffffcc">${echapper(initiales)}</text></svg>`;
  return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
}
// Pochette : celle de Navidrome ; sinon celle trouvée par le serveur (Deezer / iTunes, en cache) ; sinon le disque de couleur
// plus.titre (un morceau) ou plus.id (un album) : le serveur s'en sert quand le nom de l'album ne donne rien ; plus.image : image déjà connue (logo d'une radio)
// Albums dont Navidrome n'a que son image par défaut (18/12) : la liste vient du serveur, gardée sur l'appareil
let albumsSansImage = new Set((() => { try { return JSON.parse(localStorage.getItem('sonowalk.sansImage') || '[]'); } catch { return []; } })());
let pochettesChoisies = (() => { try { return JSON.parse(localStorage.getItem('sonowalk.choisies') || '{}'); } catch { return {}; } })();
const albumDe = (coverArt) => (/^(?:al|dc)-([^_:]+)/.exec(String(coverArt || '')) || [])[1] || '';
function sansImage(coverArt) {
  const a = albumDe(coverArt);
  return !!a && (albumsSansImage.has(a) || a in pochettesChoisies);
}
async function chargerSansImage() {
  const r = await api('/api/pochettes/sans-image').catch(() => null);
  if (!r?.ok || !Array.isArray(r.data.albums)) return;
  albumsSansImage = new Set(r.data.albums);
  pochettesChoisies = r.data.choisies || {};
  try { localStorage.setItem('sonowalk.sansImage', JSON.stringify(r.data.albums)); localStorage.setItem('sonowalk.choisies', JSON.stringify(pochettesChoisies)); } catch { /* stockage plein */ }
}
function poserPochette(img, coverArt, taille, nom, artiste = '', plus = {}) {
  const idAlbum = albumDe(coverArt) || plus.albumId || '';
  const choisie = pochettesChoisies[idAlbum];         // pochette choisie par un adulte (18/12) : elle passe avant tout
  if (sansImage(coverArt) || choisie) coverArt = null;          // image par défaut de Navidrome : on prend celle trouvée par le serveur
  // « [Unknown Album] » est un fourre-tout : Navidrome lui donne l'image d'un de ses dossiers, fausse pour les autres titres.
  // On ne garde alors que l'image contenue dans le fichier lui-même (identifiant « mf-… »).
  const sansNom = /^\[?unknown album\]?$/i.test(String(nom || '').trim());
  if (sansNom && !String(coverArt || '').startsWith('mf-')) coverArt = null;
  const vide = pochetteVide(sansNom && plus.titre ? plus.titre : nom);
  // v : à changer quand le serveur corrige ses recherches de pochettes (sinon le téléphone garde l'ancienne image en cache)
  const quoi = { artiste: artiste || '', album: nom, ...(plus.titre ? { titre: plus.titre } : {}), ...(plus.id ? { id: plus.id } : {}), v: '5',
    ...(choisie ? { c: String(Math.round(choisie)) } : {}) };
  const enLigne = !etat.horsLigne && nom && !plus.image ? `/api/pochette?${new URLSearchParams(quoi)}` : null;
  const essais = [plus.image, coverArt ? etat.api.pochette(coverArt, taille) : null, enLigne, vide].filter(Boolean);
  let i = 0;
  img.onerror = () => { i += 1; if (i < essais.length) img.src = essais[i]; else img.onerror = null; };
  img.src = essais[0];
}

async function choisirPochette(a, idAlbum, img) {
  const grille = document.createElement('div');
  grille.className = 'choix-pochettes';
  grille.innerHTML = '<p class="discret">Recherche des pochettes…</p>';
  const d = fenetre(`Pochette de « ${a.name} »`, [grille]);
  const fermer = document.createElement('button');
  fermer.className = 'bouton secondaire'; fermer.textContent = 'Fermer'; fermer.onclick = () => d.close();
  d.querySelector('.fenetre-contenu').append(fermer);
  const r = await api(`/api/pochettes/propositions?${new URLSearchParams({ artiste: a.artist || '', album: a.name || '' })}`);
  if (!r.ok) { grille.innerHTML = ''; grille.textContent = r.data.detail || 'Recherche impossible.'; return; }
  if (!r.data.propositions.length) { grille.textContent = 'Aucune pochette trouvée pour cet album.'; return; }
  grille.replaceChildren(...r.data.propositions.map((p) => {
    const b = document.createElement('button');
    b.className = 'choix-pochette';
    b.innerHTML = '<img alt="" loading="lazy"><small></small>';
    b.querySelector('img').src = `/api/pochettes/proposition/${p.id}`;
    b.querySelector('img').onerror = () => b.remove();               // image disparue : on ne la propose pas
    b.querySelector('small').textContent = `${p.source} · ${p.artiste} — ${p.nom}`;
    b.onclick = async () => {
      const c = await api('/api/pochettes/choisir', { methode: 'POST', json: { albumId: idAlbum, artiste: a.artist || '', album: a.name || '', id: p.id } });
      if (!c.ok) { toast(c.data.detail || 'Choix impossible.'); return; }
      pochettesChoisies = { ...pochettesChoisies, [idAlbum]: c.data.le };
      try { localStorage.setItem('sonowalk.choisies', JSON.stringify(pochettesChoisies)); } catch { /* plein */ }
      poserPochette(img, null, 600, a.name, a.artist, { albumId: idAlbum });
      d.close();
      toast('Pochette changée pour tout le monde');
    };
    return b;
  }));
}

// ---------- Bibliothèque ----------
function carteAlbum(a) {
  const b = document.createElement('button');
  b.className = 'album';
  b.innerHTML = '<img alt="" loading="lazy"><b></b><small></small>';
  // « Titres sans album » d'un seul artiste : sa photo ; de plusieurs artistes : le disque générique
  const seul = a.sansAlbum && a.artist && !/ titres · \d+ artistes$/.test(a.artist);
  poserPochette(b.querySelector('img'), a.coverArt, 300, a.name, a.artist,
    seul && !etat.horsLigne ? { image: `/api/artiste/image?v=2&nom=${encodeURIComponent(a.artist)}` } : { id: a.id, albumId: a.id });
  b.querySelector('b').textContent = a.name;
  b.querySelector('small').textContent = a.artist || '';
  b.onclick = () => (a.ids ? ouvrirGroupe(a) : ouvrirAlbum(a.id));
  return b;
}
// La liste complète des albums est prise une fois par tri (1 600 chez nous), regroupée (voir regroupe.js),
// puis affichée par pages de 60 : la suite arrive en faisant défiler.
const listesAlbums = new Map();
async function tousLesAlbums(tri) {
  const vu = listesAlbums.get(tri);
  if (vu && Date.now() - vu.le < 120000) return vu.liste;
  const tout = [];
  for (;;) {
    const page = await etat.api.albums(tri, 500, tout.length);
    tout.push(...page);
    if (page.length < 500) break;
  }
  const d = await api('/api/bibliotheque/dossiers');      // titres sans étiquette rangés dans un dossier d'album
  // albums que Navidrome donne sans artiste : on prend celui du dossier (« MC Solaar/Cinquième As »)
  const artistes = (d.ok && d.data.artistes) || {};
  for (const a of tout) if (artistes[a.id]) a.artist = artistes[a.id];
  const liste = regrouper(tout, d.ok ? d.data.dossiers : [], { alpha: tri === 'alphabeticalByName' });
  listesAlbums.set(tri, { le: Date.now(), liste, brut: tout, dossiers: d.ok ? d.data.dossiers : [] });
  return liste;
}
// Bibliothèque par artiste : la liste des artistes, puis les albums de celui qu'on touche.
// Les variantes d'écriture d'un même artiste sont réunies (« Kyo » / « KYO », « Nelly, Jaheim » -> « Nelly »).
// photo de l'artiste : demandée seulement quand sa ligne arrive à l'écran (plus de mille artistes)
const photosArtistes = new IntersectionObserver((entrees) => {
  for (const e of entrees) {
    if (!e.isIntersecting) continue;
    photosArtistes.unobserve(e.target);
    const pastille = e.target.querySelector('.pastille');
    const img = new Image();
    img.alt = '';
    img.onload = () => { pastille.textContent = ''; pastille.append(img); };
    img.src = `/api/artiste/image?${new URLSearchParams({ v: 2, nom: e.target.dataset.nom })}`;      // v=2 : photos reprises avec la règle du nom identique (le téléphone gardait les anciennes 30 jours)
  }
}, { rootMargin: '300px' });
// Artistes de la bibliothèque, variantes d'écriture réunies : clé -> { cle, noms, albums, titres }
function groupesArtistes() {
  const groupes = new Map();
  for (const a of listesAlbums.get('alphabeticalByName')?.brut || []) {
    const k = estGenerique(a.artist) ? '' : cleArtiste(a.artist);
    if (!groupes.has(k)) groupes.set(k, { cle: k, noms: new Map(), albums: [], titres: 0 });
    const g = groupes.get(k);
    const n = k ? premierArtiste(a.artist) : 'Artistes divers';
    g.noms.set(n, (g.noms.get(n) || 0) + (a.songCount || 1));
    g.albums.push(a);
    g.titres += a.songCount || 0;
  }
  // Fautes de frappe dans les étiquettes (« Britny Spears », 1 titre, à côté de « Britney Spears », 54 titres) :
  // un petit groupe dont le nom est à une lettre près celui d'un groupe bien plus fourni le rejoint.
  const gros = [...groupes.values()].filter((g) => g.cle.length >= 6 && g.titres >= 5);
  for (const p of [...groupes.values()]) {
    if (p.cle.length < 6 || p.titres > 3) continue;
    const cible = gros.find((g) => g !== p && g.titres >= p.titres * 5 && g.cle[0] === p.cle[0]
      && Math.abs(g.cle.length - p.cle.length) <= 1 && aUneLettrePres(g.cle, p.cle));
    if (!cible) continue;
    cible.albums.push(...p.albums);
    cible.titres += p.titres;
    groupes.delete(p.cle);
  }
  return groupes;
}
// vrai si les deux mots ne diffèrent que d'une lettre (changée, en trop ou en moins)
function aUneLettrePres(a, b) {
  if (a === b) return true;
  if (a.length < b.length) [a, b] = [b, a];
  let i = 0;
  while (i < b.length && a[i] === b[i]) i += 1;
  return a.length === b.length ? a.slice(i + 1) === b.slice(i + 1) : a.slice(i + 1) === b.slice(i);
}
const nomDe = (g) => [...g.noms.entries()].sort((x, y) => y[1] - x[1])[0][0];      // l'écriture la plus fréquente
function ligneArtiste(g, nom, action) {
  const b = document.createElement('button');
  b.className = 'ligne-artiste artiste';
  b.innerHTML = '<i class="pastille"></i><span><b></b><small></small></span>';
  b.dataset.lettre = lettreIndex(nom);
  let h = 0;
  for (const c of nom) h = (h * 31 + c.codePointAt(0)) % 360;
  b.querySelector('.pastille').style.setProperty('--c', `hsl(${h} 55% 62%)`);
  b.querySelector('.pastille').textContent = nom.trim().charAt(0).toUpperCase();
  b.querySelector('b').textContent = nom;
  b.querySelector('small').textContent = `${g.titres} titre${g.titres > 1 ? 's' : ''}`;
  b.onclick = action;
  if (g.cle && !etat.horsLigne) { b.dataset.nom = nom; photosArtistes.observe(b); }
  return b;
}
// Index A-Z à droite de la liste des artistes : toucher (ou glisser sur) une lettre amène au premier artiste qui commence par elle
const lettreIndex = (nom) => { const c = (nom || '').trim().normalize('NFD').replace(/[̀-ͯ]/g, '').charAt(0).toUpperCase(); return c >= 'A' && c <= 'Z' ? c : '#'; };
(() => {
  const barre = document.createElement('nav');
  barre.id = 'index-az';
  barre.setAttribute('aria-label', 'Aller à la lettre');
  barre.innerHTML = ['#', ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'].map((l) => `<span data-l="${l}">${l}</span>`).join('');
  const bulle = document.createElement('div');
  bulle.id = 'index-bulle';
  document.body.append(barre, bulle);
  // la barre n'apparaît qu'une fois « Tes mixes du jour » sorti de l'écran (03/12 : elle passait sur la carte « Tes classiques »)
  const majVisible = () => {
    const mixes = document.querySelector('#ecran-biblio .mixes');
    barre.classList.toggle('visible', !!mixes && mixes.getBoundingClientRect().bottom < 0);
  };
  window.addEventListener('scroll', majVisible, { passive: true });
  majVisible();
  const aller = (x, y) => {
    const s = document.elementFromPoint(x, y)?.closest('#index-az span');
    if (!s) return;
    const lignes = [...document.querySelectorAll('#grille-albums > .ligne-artiste.artiste')];
    const ordre = '#ABCDEFGHIJKLMNOPQRSTUVWXYZ';
    const cible = lignes.find((r) => ordre.indexOf(r.dataset.lettre) >= ordre.indexOf(s.dataset.l)) || lignes[lignes.length - 1];
    if (!cible) return;
    window.scrollTo(0, cible.getBoundingClientRect().top + window.scrollY - 16);
    barre.querySelectorAll('span').forEach((x2) => x2.classList.toggle('vise', x2 === s));
    // bulle avec la lettre en gros, à gauche du doigt
    bulle.textContent = s.dataset.l;
    bulle.style.top = `${s.getBoundingClientRect().top + s.offsetHeight / 2}px`;
    bulle.classList.add('visible');
  };
  barre.addEventListener('pointerdown', (e) => { barre.setPointerCapture(e.pointerId); barre.classList.add('actif'); aller(e.clientX, e.clientY); });
  barre.addEventListener('pointermove', (e) => { if (barre.classList.contains('actif')) aller(e.clientX, e.clientY); });
  const fin = () => { barre.classList.remove('actif'); bulle.classList.remove('visible'); barre.querySelectorAll('.vise').forEach((x2) => x2.classList.remove('vise')); };
  barre.addEventListener('pointerup', fin); barre.addEventListener('pointercancel', fin);
})();
let defilementArtistes = 0;      // où l'on était dans la liste des artistes, pour y revenir
// Titres de l'artiste rangés dans des compilations (« Top 50 », bandes originales…) : la page de l'artiste, construite
// à partir de ses albums, ne les montrait jamais. Recherche sur le mot le plus long de son nom (« Hammer » trouve aussi
// « M.C. Hammer »), puis on ne garde que les titres de cet artiste hors de ses propres albums.
async function compilationsArtiste(g, cle, gen) {
  const nom = nomDe(g);
  const mot = nom.split(/\s+/).filter((m) => m.replace(/\W/g, '').length >= 3).sort((x, y) => y.length - x.length)[0] || nom;
  let r;
  try { r = await etat.api.recherche(mot); } catch { return; }
  if (gen !== pageAlbums.generation) return;                 // on a quitté la page entre-temps
  const siens = new Set(g.albums.map((a) => a.id));
  const titres = (r.song || []).filter((t) => cleArtiste(t.artist) === cle && !siens.has(t.albumId));
  if (!titres.length) return;
  const carte = carteAlbum({ id: `g:compil:${cle}`, name: 'Sur des compilations', artist: `${titres.length} titre${titres.length > 1 ? 's' : ''}`,
    coverArt: titres[0].coverArt, ids: [], extra: titres });
  $('#grille-albums .tete-artiste')?.after(carte);
}
// Tous les titres de l'artiste sous ses albums (demande de Tchangy Studio, 28/11) : même ligne que dans un album (menu au toucher,
// « + » pour la file, radio à partir du titre), précédée de « Tout lire ».
async function titresArtiste(g, gen) {
  const albums = g.albums.slice(0, 40);
  const lots = await Promise.all(albums.map((a) => etat.api.album(a.id).catch(() => null)));
  if (gen !== pageAlbums.generation) return;                 // on a quitté la page entre-temps
  const cle = g.cle;
  const titres = [];
  lots.filter(Boolean).forEach((x) => titres.push(...(x.song || []).filter((t) => !cle || !t.artist || cleArtiste(t.artist) === cle
    || (x.artist && cleArtiste(x.artist) === cle))));
  if (!titres.length) return;
  const bloc = document.createElement('section');
  bloc.className = 'titres-artiste';
  bloc.style.cssText = 'grid-column: 1 / -1; margin-top: 8px';
  bloc.innerHTML = '<div class="rangee" style="display:flex;align-items:center;justify-content:space-between;gap:8px"><h2 style="margin:8px 0"></h2>'
    + '<button class="bouton" type="button">Tout lire</button></div><ol class="pistes"></ol>';
  bloc.querySelector('h2').textContent = `${titres.length} titre${titres.length > 1 ? 's' : ''}`;
  bloc.querySelector('.bouton').onclick = () => lireFile(titres, 0);
  bloc.querySelector('.pistes').replaceChildren(...titres.map((t, i) => {
    return ligneTitre(t, titres, i, t.title, t.album);
  }));
  $('#grille-albums').append(bloc);
}
async function chargerArtistes(cle = null, { revenir = false } = {}) {
  const grille = $('#grille-albums');
  pageAlbums = { decalage: 0, fini: true, enCours: false, generation: pageAlbums.generation + 1 };
  const gen = pageAlbums.generation;
  if (cle === null) grille.replaceChildren();
  try { await tousLesAlbums('alphabeticalByName'); } catch (e) { if (await verifierReseau()) $('#etat-biblio').textContent = `Erreur : ${e.message}`; return; }
  if (gen !== pageAlbums.generation) return;
  const { dossiers } = listesAlbums.get('alphabeticalByName');
  const groupes = groupesArtistes();
  const fr = (x, y) => x.localeCompare(y, 'fr', { sensitivity: 'base' });
  if (cle !== null && groupes.has(cle)) {
    const g = groupes.get(cle);
    const ids = new Set(g.albums.map((a) => a.id));
    const sesDossiers = dossiers.filter((d) => d.albums.some((id) => ids.has(id)) || (cle && cleArtiste(d.artiste) === cle));
    const tete = document.createElement('div');
    tete.className = 'tete-artiste';
    tete.innerHTML = '<button class="puce">← Artistes</button><b></b>';
    tete.querySelector('b').textContent = nomDe(g);
    const versListe = () => chargerArtistes(null, { revenir: true });
    noterRetour(versListe);
    tete.querySelector('button').onclick = () => (pileRetour.length ? history.back() : versListe());
    grille.replaceChildren(tete, ...regrouper(g.albums, sesDossiers, { alpha: true }).map(carteAlbum));
    $('#etat-biblio').textContent = `${g.titres} titre${g.titres > 1 ? 's' : ''}`;
    window.scrollTo(0, 0);
    if (!etat.horsLigne) { compilationsArtiste(g, cle, gen); titresArtiste(g, gen); }
    return;
  }
  const liste = [...groupes.values()].map((g) => ({ g, nom: nomDe(g) })).sort((x, y) => fr(x.nom, y.nom));
  grille.replaceChildren(...liste.map(({ g, nom }) => ligneArtiste(g, nom, () => { defilementArtistes = window.scrollY; chargerArtistes(g.cle); })));
  $('#etat-biblio').textContent = `${liste.length} artistes`;
  if (revenir) window.scrollTo(0, defilementArtistes);
}
// Album regroupé : ses morceaux viennent de plusieurs albums de Navidrome
const groupesCharges = new Map();
async function ouvrirGroupe(g) {
  const cleGroupe = `${g.id}|${g.ids.length}|${g.ids[0] || ''}|${(g.extra || []).length}`;      // même nom de tuile, contenu différent selon l'artiste
  let a = groupesCharges.get(cleGroupe);
  if (!a && !etat.horsLigne) {
    const morceaux = [];
    for (let i = 0; i < g.ids.length; i += 12) {
      if (g.ids.length > 24) toast(`Chargement… ${Math.min(i + 12, g.ids.length)} / ${g.ids.length}`);
      const lot = await Promise.all(g.ids.slice(i, i + 12).map((id) => etat.api.album(id).catch(() => null)));
      lot.filter(Boolean).forEach((x) => morceaux.push(...(x.song || []).filter((t) => !g.exclus?.has(t.id))));
    }
    morceaux.push(...(g.extra || []));
    const fr = (x, y) => String(x || '').localeCompare(String(y || ''), 'fr', { sensitivity: 'base' });
    morceaux.sort(g.sansAlbum ? (x, y) => fr(x.artist, y.artist) || fr(x.title, y.title)
      : (x, y) => (x.discNumber || 1) - (y.discNumber || 1) || (x.track || 0) - (y.track || 0) || fr(x.title, y.title));
    if (!morceaux.length) { toast('Album indisponible pour l’instant.'); return; }
    a = { id: g.id, name: g.name, artist: g.sansAlbum ? `${morceaux.length} titres` : g.artist, coverArt: g.coverArt, year: g.year, song: morceaux,
      melange: g.sansAlbum || g.artist === 'Artistes divers' || !!g.extra?.length };
    groupesCharges.set(cleGroupe, a);
  }
  return ouvrirAlbum(g.id, a || null);
}
const PAGE_ALBUMS = 60;
let pageAlbums = { decalage: 0, fini: false, enCours: false, generation: 0 };
// Playlists enregistrées (« + PLAYLIST » sur la file) : tuiles comme les albums, ouvertes comme un album (28/11)
async function chargerPlaylists() {
  const grille = $('#grille-albums');
  pageAlbums = { decalage: 0, fini: true, enCours: false, generation: pageAlbums.generation + 1 };
  const gen = pageAlbums.generation;
  let liste;
  try { liste = await etat.api.playlists(); } catch (e) { if (await verifierReseau()) $('#etat-biblio').textContent = `Erreur : ${e.message}`; return; }
  if (gen !== pageAlbums.generation) return;
  liste.sort((x, y) => String(y.changed || y.created || '').localeCompare(String(x.changed || x.created || '')));
  const importer = document.createElement('button');
  importer.className = 'album importer-playlist';
  importer.innerHTML = '<span class="plus-import" aria-hidden="true">＋</span><b>Importer une playlist</b><small>Fichier, Deezer, YouTube…</small>';
  importer.onclick = () => importerPlaylist();
  grille.replaceChildren(...(etat.horsLigne ? [] : [importer]), ...liste.map((p) => {
    const b = document.createElement('button');
    b.className = 'album';
    b.innerHTML = '<img alt="" loading="lazy"><b></b><small></small>';
    poserPochette(b.querySelector('img'), p.coverArt, 300, p.name, '', { id: p.id });
    b.querySelector('b').textContent = p.name;
    b.querySelector('small').textContent = `${p.songCount || 0} titre${(p.songCount || 0) > 1 ? 's' : ''}${p.owner && p.owner !== etat.api.auth?.u ? ` · ${p.owner}` : ''}`;
    b.onclick = () => ouvrirPlaylist(p);
    return b;
  }));
  $('#etat-biblio').textContent = liste.length ? `${liste.length} playlist${liste.length > 1 ? 's' : ''}`
    : 'Aucune playlist : dans le lecteur, « + PLAYLIST » enregistre la file d’attente.';
}
// Import d'une playlist venue d'ailleurs (18/12) : fichier (M3U, CSV, XSPF, TXT) ou lien Deezer / Spotify.
// Le serveur ne garde que les titres retrouvés pour de bon dans la bibliothèque et liste les autres (rien n'est téléchargé).
async function importerPlaylist() {
  const zone = document.createElement('div');
  zone.className = 'import-playlist';
  zone.innerHTML = `
    <p class="discret">Exporte ta playlist en fichier (Exportify pour Spotify, TuneMyMusic pour Apple Music…)
      ou colle le lien d'une playlist publique Deezer, YouTube Music<span class="si-spotify" hidden> ou Spotify</span>.</p>
    <label class="bouton secondaire choisir-fichier">Choisir un fichier
      <input type="file" accept=".m3u,.m3u8,.xspf,.csv,.tsv,.txt,audio/x-mpegurl,text/csv,text/plain" hidden></label>
    <span class="nom-fichier discret"></span>
    <input type="url" class="lien" placeholder="ou colle un lien de playlist" autocomplete="off">
    <input type="text" class="nom" placeholder="Nom (facultatif)" maxlength="120" autocomplete="off">
    <div class="rangee-boutons"><button type="button" class="bouton lancer">Importer</button>
      <button type="button" class="bouton secondaire fermer">Fermer</button></div>
    <div class="resultat"></div>`;
  const d = fenetre('Importer une playlist', zone);
  const q = (s) => zone.querySelector(s);
  q('.fermer').onclick = () => d.close();
  api('/api/playlists/import/sources').then((r) => { if (r.ok && r.data.spotify) q('.si-spotify').hidden = false; });
  let fichier = null;
  q('input[type=file]').onchange = async (ev) => {
    const f = ev.target.files[0];
    if (!f) return;
    if (f.size > 2_000_000) { toast('Fichier trop gros (2 Mo au plus).'); return; }
    fichier = { nom: f.name, texte: await f.text() };
    q('.nom-fichier').textContent = f.name;
    q('.lien').value = '';
  };
  q('.lancer').onclick = async () => {
    const lien = q('.lien').value.trim();
    if (!lien && !fichier) { toast('Choisis un fichier ou colle un lien.'); return; }
    const corps = { nom: q('.nom').value.trim(), ...(lien ? { lien } : { texte: fichier.texte, fichier: fichier.nom }) };
    const b = q('.lancer');
    b.disabled = true; b.textContent = 'Recherche des titres…';
    const res = q('.resultat');
    res.replaceChildren();
    const r = await api('/api/playlists/importer', { methode: 'POST', json: corps });
    b.disabled = false; b.textContent = 'Importer';
    if (!r.ok) { res.textContent = r.data.detail || 'Import impossible.'; return; }
    const x = r.data;
    const titre = document.createElement('p');
    titre.innerHTML = '<b></b>';
    titre.querySelector('b').textContent = `« ${x.nom} » : ${x.trouves} titre${x.trouves > 1 ? 's' : ''} sur ${x.total} retrouvé${x.trouves > 1 ? 's' : ''} dans ta bibliothèque.`;
    res.append(titre);
    if (x.absents.length) {
      const p = document.createElement('p');
      p.className = 'discret';
      p.textContent = `Absents (${x.absents.length}) : ils sont dans la playlist, en rouge. Touche-en un pour l'acheter ; une fois dans la bibliothèque, il prend sa place tout seul.`;
      const ul = document.createElement('ul');
      ul.className = 'absents-import';
      for (const a of x.absents.slice(0, 300)) {
        const li = document.createElement('li');
        li.textContent = a.artiste ? `${a.artiste} — ${a.titre}` : a.titre;
        ul.append(li);
      }
      const copier = document.createElement('button');
      copier.type = 'button'; copier.className = 'bouton secondaire'; copier.textContent = 'Copier la liste des absents';
      copier.onclick = async () => {
        try { await navigator.clipboard.writeText(x.absents.map((a) => (a.artiste ? `${a.artiste} - ${a.titre}` : a.titre)).join('\n')); toast('Liste copiée'); }
        catch { toast('Copie impossible'); }
      };
      res.append(p, ul, copier);
    }
    if (x.playlist) {
      const ouvrir = document.createElement('button');
      ouvrir.type = 'button'; ouvrir.className = 'bouton'; ouvrir.textContent = 'Ouvrir la playlist';
      ouvrir.onclick = () => { d.close(); ouvrirPlaylist({ id: x.playlist, name: x.nom }); };
      res.append(ouvrir);
      if (etat.tri === 'playlists') chargerPlaylists();
    }
  };
}
async function ouvrirPlaylist(p) {
  let d;
  try { d = await etat.api.playlist(p.id); } catch { toast('Playlist indisponible.'); return; }
  const n = (d.entry || []).length;
  const source = { id: p.id, nom: d.name || p.name, titres: d.entry || [], a_moi: !(p.owner && p.owner !== etat.api.auth?.u) };
  await ouvrirAlbum(p.id, { id: p.id, name: d.name || p.name, artist: `Playlist · ${n} titre${n > 1 ? 's' : ''}`, coverArt: d.coverArt || p.coverArt,
    song: d.entry || [], melange: true });
  etat.vueSource = source;          // « Tout lire » ou un titre touché ici : la file vient de cette playlist (07/12)
  // supprimer : seulement ses propres playlists (celles des autres profils restent à eux)
  if (p.owner && p.owner !== etat.api.auth?.u) return;
  const rangee = $('#detail-album .rangee-boutons');
  if (!rangee) return;
  const b = document.createElement('button');
  b.className = 'bouton secondaire'; b.type = 'button'; b.textContent = 'Supprimer';
  rangee.append(b);
  b.onclick = async () => {
    if (!confirm(`Supprimer la playlist « ${d.name || p.name} » ? Les titres restent dans la bibliothèque.`)) return;
    try { await etat.api.appel('deletePlaylist', { id: p.id }); } catch (e) { toast(`Suppression impossible : ${e.message}`); return; }
    api(`/api/playlists/${encodeURIComponent(p.id)}/manquants`, { methode: 'DELETE' });
    toast('Playlist supprimée');
    etat.tri = 'playlists';
    document.querySelectorAll('[data-tri]').forEach((x) => x.classList.toggle('actif', x.dataset.tri === 'playlists'));
    afficher('biblio');
    chargerAlbums();
  };
  // retirer un titre de la playlist (07/12) : petite croix au bout de chaque ligne
  const entrees = d.entry || [];
  const lignes = [...$('#detail-album .pistes').querySelectorAll(':scope > li')];
  lignes.forEach((li, i) => {
    const x = document.createElement('button');
    x.className = 'retirer-titre'; x.type = 'button';
    x.setAttribute('aria-label', 'Retirer de la playlist'); x.title = 'Retirer de la playlist';
    x.textContent = '×';
    x.onclick = async (ev) => {
      ev.stopPropagation();
      const t = entrees[i];
      if (!t || !confirm(`Retirer « ${t.title} » de la playlist ? Le titre reste dans la bibliothèque.`)) return;
      try { await etat.api.appel('updatePlaylist', { playlistId: p.id, songIndexToRemove: i }); } catch (e) { toast(`Impossible de retirer le titre : ${e.message}`); return; }
      toast('Titre retiré de la playlist');
      ouvrirPlaylist(p);
    };
    li.append(x);
  });
  montrerManquants(p, lignes);
}
// Titres importés absents de la bibliothèque (19/12) : en rouge à leur place ; un toucher pour l'acheter.
// À chaque ouverture, le serveur regarde si certains sont arrivés (achetés, rippés) et les range dans la playlist.
async function montrerManquants(p, lignes) {
  const r = await api(`/api/playlists/${encodeURIComponent(p.id)}/manquants`);
  if (!r.ok || !$('#detail-album .pistes')) return;
  if (r.data.resolus) {
    toast(`${r.data.resolus} titre${r.data.resolus > 1 ? 's' : ''} arrivé${r.data.resolus > 1 ? 's' : ''} dans la bibliothèque : ajouté${r.data.resolus > 1 ? 's' : ''} à la playlist`);
    ouvrirPlaylist(p);
    return;
  }
  const liste = $('#detail-album .pistes');
  for (const m of r.data.manquants) {
    const li = document.createElement('li');
    li.className = 'piste-manquante';
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'piste';
    b.innerHTML = '<span><b></b><small>Pas dans la bibliothèque · toucher pour l’acheter</small></span>';
    b.querySelector('b').textContent = m.artiste ? `${m.artiste} — ${m.titre}` : m.titre;
    b.onclick = () => acheterManquant(m, p);
    li.append(b);
    const apres = lignes[m.apres - 1];
    if (m.apres <= 0) liste.prepend(li);
    else if (apres) apres.after(li);
    else liste.append(li);
    lignes.splice(Math.min(m.apres, lignes.length), 0, li);   // les absents suivants au même endroit restent dans l'ordre
  }
}
function acheterManquant(m, p) {
  const q = [m.artiste, m.titre].filter(Boolean).join(' ');
  const zone = document.createElement('div');
  zone.className = 'acheter-manquant';
  zone.innerHTML = `<p><b></b></p>
    <p class="discret">Achète-le (de préférence en FLAC), puis range-le dans la musique de la maison : à la prochaine ouverture de la playlist, il prend sa place tout seul.</p>
    <div class="rangee-boutons">
      <a class="bouton" data-b="qobuz" target="_blank" rel="noopener">Qobuz</a>
      <a class="bouton secondaire" data-b="bandcamp" target="_blank" rel="noopener">Bandcamp</a>
      <a class="bouton secondaire" data-b="7digital" target="_blank" rel="noopener">7digital</a></div>
    <div class="rangee-boutons"><button type="button" class="bouton secondaire" data-b="copier">Copier « artiste titre »</button>
      <button type="button" class="bouton secondaire" data-b="retirer">Retirer de la playlist</button></div>`;
  zone.querySelector('b').textContent = m.artiste ? `${m.artiste} — ${m.titre}` : m.titre;
  const e = encodeURIComponent(q);
  zone.querySelector('[data-b="qobuz"]').href = `https://www.qobuz.com/fr-fr/search?q=${e}`;
  zone.querySelector('[data-b="bandcamp"]').href = `https://bandcamp.com/search?q=${e}&item_type=t`;
  zone.querySelector('[data-b="7digital"]').href = `https://fr.7digital.com/search?q=${e}`;
  const d = fenetre('Titre absent', zone);
  zone.querySelector('[data-b="copier"]').onclick = async () => {
    try { await navigator.clipboard.writeText(q); toast('Copié'); } catch { toast('Copie impossible'); }
  };
  zone.querySelector('[data-b="retirer"]').onclick = async () => {
    if (!confirm(`Retirer « ${m.titre} » de la playlist ?`)) return;
    const r = await api(`/api/playlists/manquants/${m.id}`, { methode: 'DELETE' });
    if (!r.ok) { toast('Impossible pour l’instant'); return; }
    d.close(); toast('Titre retiré'); ouvrirPlaylist(p);
  };
}
async function chargerAlbums() {
  const grille = $('#grille-albums');
  $('#etat-biblio').textContent = 'Chargement…';
  if (etat.horsLigne) return chargerHorsLigne();
  if (etat.tri === 'artistes') return chargerArtistes();
  if (etat.tri === 'playlists') return chargerPlaylists();
  pageAlbums = { decalage: 0, fini: false, enCours: false, generation: pageAlbums.generation + 1 };
  grille.replaceChildren();
  await albumsSuivants();
}
// Onglet Favoris : les titres mis en favori (cœur dans la voiture, sur la notification) dans une tuile, avant les albums (22/12)
async function tuileTitresFavoris() {
  const titres = await Promise.resolve(etat.api.titresFavoris?.()).catch(() => null);
  if (!titres?.length) return null;
  const nb = `${titres.length} titre${titres.length > 1 ? 's' : ''}`;
  const b = document.createElement('button');
  b.className = 'album';
  b.innerHTML = '<img alt="" loading="lazy"><b></b><small></small>';
  poserPochette(b.querySelector('img'), titres[0].coverArt, 300, 'Titres favoris', '');
  b.querySelector('b').textContent = 'Titres favoris';
  b.querySelector('small').textContent = nb;
  b.onclick = () => ouvrirAlbum('favoris', { id: 'favoris', name: 'Titres favoris', artist: nb, coverArt: titres[0].coverArt, song: titres, melange: true });
  return b;
}
async function albumsSuivants() {
  if (pageAlbums.fini || pageAlbums.enCours || etat.horsLigne || etat.tri === 'artistes' || etat.tri === 'playlists') return;
  const gen = pageAlbums.generation;
  pageAlbums.enCours = true;
  try {
    const albums = (await tousLesAlbums(etat.tri)).slice(pageAlbums.decalage, pageAlbums.decalage + PAGE_ALBUMS);
    if (gen !== pageAlbums.generation) return;          // tri changé entre-temps
    const favoris = etat.tri === 'starred' && !pageAlbums.decalage ? await tuileTitresFavoris() : null;
    if (gen !== pageAlbums.generation) return;
    $('#grille-albums').append(...(favoris ? [favoris] : []), ...albums.map(carteAlbum));
    pageAlbums.decalage += albums.length;
    pageAlbums.fini = albums.length < PAGE_ALBUMS;
    $('#etat-biblio').textContent = pageAlbums.decalage ? (pageAlbums.fini ? `${pageAlbums.decalage} albums` : '')
      : (favoris ? '' : (etat.tri === 'starred' ? 'Aucun favori pour l’instant.' : 'Aucun album pour l’instant.'));
  } catch (e) {
    if (await verifierReseau()) $('#etat-biblio').textContent = `Erreur : ${e.message}`;
  } finally {
    if (gen === pageAlbums.generation) pageAlbums.enCours = false;
  }
}
new IntersectionObserver((entrees) => {
  if (entrees.some((e) => e.isIntersecting) && !$('#ecran-biblio').hidden && !$('#recherche').value.trim()) albumsSuivants();
}, { rootMargin: '600px' }).observe($('#etat-biblio'));
// Sans réseau : la bibliothèque montre ce qui est gardé sur le téléphone
async function chargerHorsLigne(filtre = '') {
  const f = filtre.trim().toLocaleLowerCase('fr');
  const cols = (await hl.collections()).filter((c) => c.titres.length
    && (!f || `${c.nom} ${c.artiste}`.toLocaleLowerCase('fr').includes(f)));
  $('#grille-albums').replaceChildren(...cols.map((c) => carteAlbum({ id: c.id, name: c.nom, artist: c.artiste, coverArt: c.coverArt })));
  $('#etat-biblio').textContent = cols.length ? '' : (f ? 'Rien trouvé dans ta musique hors ligne.'
    : 'Rien de gardé sur ce téléphone. À la maison, ouvre un album et touche « Hors ligne ».');
}
let minuterieRecherche;
function rechercher(texte) {
  clearTimeout(minuterieRecherche);
  minuterieRecherche = setTimeout(async () => {
    if (etat.horsLigne) return chargerHorsLigne(texte);
    if (!texte.trim()) return chargerAlbums();
    // La recherche de Navidrome fouille aussi les auteurs et compositeurs : « jackson » ramenait 50 Cent (Curtis Jackson)
    // ou une reprise de Michael Jackson. Ici on ne garde que ce qui porte les mots cherchés dans son artiste, son album ou son titre :
    // d'abord les albums de l'artiste, puis les albums au nom qui correspond, puis les titres.
    const mots = plat(texte).split(' ').filter(Boolean);
    const contient = (s) => { const p = plat(s); return mots.every((m) => p.includes(m)); };
    const [tous, r] = await Promise.all([tousLesAlbums('alphabeticalByName').catch(() => []), etat.api.recherche(texte).catch(() => ({}))]);
    if ($('#recherche').value !== texte) return;                 // une autre recherche a été tapée entre-temps
    const deLArtiste = tous.filter((a) => !a.sansAlbum && contient(a.artist || ''));
    const parNom = tous.filter((a) => !a.sansAlbum && !deLArtiste.includes(a) && contient(a.name || ''));
    const titres = (r.song || []).filter((t) => contient(`${t.artist || ''} ${t.title || ''}`))
      .sort((x, y) => Number(contient(y.title || '')) - Number(contient(x.title || ''))).slice(0, 60);
    const section = (nom) => { const d = document.createElement('div'); d.className = 'tete-artiste'; d.innerHTML = '<b></b>'; d.querySelector('b').textContent = nom; return d; };
    const artistes = [...groupesArtistes().values()].filter((g) => g.cle).map((g) => ({ g, nom: nomDe(g) })).filter((x) => contient(x.nom))
      .sort((x, y) => y.g.titres - x.g.titres).slice(0, 12);
    const albums = [...deLArtiste, ...parNom].slice(0, 80);
    const elements = [];
    if (artistes.length) {
      elements.push(section('Artistes'), ...artistes.map(({ g, nom }) => ligneArtiste(g, nom, () => {
        // on ouvre la fiche de l'artiste dans la vue « Artistes » (le bouton ← ramène à la liste des artistes)
        $('#recherche').value = '';
        etat.tri = 'artistes';
        document.querySelectorAll('[data-tri]').forEach((x) => x.classList.toggle('actif', x.dataset.tri === 'artistes'));
        chargerArtistes(g.cle);
      })));
    }
    if (albums.length) elements.push(section('Albums'), ...albums.map(carteAlbum));
    if (titres.length) {
      elements.push(section('Titres'), ...titres.map((t, i) => {
        const b = document.createElement('button');
        b.className = 'ligne-artiste ligne-titre';
        b.innerHTML = '<i class="pastille"><img alt="" loading="lazy"></i><span><b></b><small></small></span>'
          + '<span class="ajout-file" role="button" aria-label="Ajouter à la file d’attente">+</span>';
        poserPochette(b.querySelector('img'), t.coverArt, 100, t.album || t.title, t.artist, { titre: t.title });
        b.querySelector('b').textContent = t.title;
        b.querySelector('small').textContent = [t.artist, /unknown album/i.test(t.album || '') ? '' : t.album].filter(Boolean).join(' · ');
        b.querySelector('.ajout-file').onclick = (ev) => { ev.stopPropagation(); ajouterFile(t); };
        b.onclick = () => menuTitre(t);
        return b;
      }));
    }
    $('#grille-albums').replaceChildren(...elements);
    $('#etat-biblio').textContent = elements.length ? '' : 'Rien trouvé.';
  }, 300);
}
async function ouvrirAlbum(id, pret = null) {
  etat.vueSource = null;
  let a = pret;
  const local = await hl.collection(id);
  if (!a && !etat.horsLigne) a = await etat.api.album(id).catch(async () => { await verifierReseau(); return null; });
  if (!a && local) a = { id, name: local.nom, artist: local.artiste, coverArt: local.coverArt, year: local.annee, song: await hl.titresDe(local) };
  if (!a) { toast('Album indisponible sans réseau.'); return; }
  const zone = $('#detail-album');
  zone.innerHTML = `<div class="detail"><img alt=""><h1></h1><p class="discret"></p>
    <div class="rangee-boutons"><button class="bouton" id="tout-lire">Tout lire</button>
    <button class="bouton secondaire bouton-hl" id="garder-album"></button></div><ol class="pistes"></ol></div>`;
  const bHl = zone.querySelector('#garder-album');
  const majBouton = async () => {
    const c = await hl.collection(id);
    const attente = hl.enAttente(id);
    bHl.dataset.etat = attente ? 'cours' : (c ? (c.titres.length >= (a.song || []).length ? 'ok' : 'partiel') : 'non');
    bHl.textContent = { cours: `Téléchargement… ${hl.enCours?.cle.endsWith(`|${id}`) ? `${hl.enCours.fait}/${hl.enCours.total}` : ''}`,
      ok: '✓ Hors ligne', partiel: `Hors ligne ${c?.titres.length || 0}/${(a.song || []).length}`, non: '↓ Hors ligne' }[bHl.dataset.etat];
  };
  bHl.onclick = async () => {
    const e = bHl.dataset.etat;
    if (e === 'ok' || e === 'cours') {
      if (!confirm('Retirer cet album du téléphone ?')) return;
      await hl.oublier(id); toast('Album retiré du téléphone');
    } else {
      if (etat.horsLigne) { toast('Il faut le réseau pour télécharger.'); return; }
      try { await hl.garder({ type: 'album', id, nom: a.name, artiste: a.artist, coverArt: a.coverArt, annee: a.year, titres: a.song || [] }); toast('Téléchargement lancé'); }
      catch (err) { toast(err.message); }
    }
    majBouton();
  };
  const stop = hl.surChangement(() => { if (!document.contains(bHl)) stop(); else majBouton(); });
  majBouton();
  const premier = (a.song || [])[0];
  if (!a.coverArt && a.name === 'Titres sans album' && premier) {
    // pas d'album : l'image du premier morceau, retrouvée par le serveur d'après son artiste et son titre
    poserPochette(zone.querySelector('img'), premier.coverArt, 600, '[Unknown Album]', premier.artist, { titre: premier.title });
  } else poserPochette(zone.querySelector('img'), a.coverArt, 600, a.name, a.artist, { albumId: id, id });   // id : même recherche que la carte (19/12)
  // pochette fausse ou absente : un adulte choisit parmi plusieurs propositions (18/12)
  if (etat.profil?.type === 'parent' && !etat.horsLigne && a.name !== 'Titres sans album' && !a.melange) {
    const b = document.createElement('button');
    b.className = 'bouton secondaire'; b.textContent = 'Pochette…';
    b.onclick = () => choisirPochette(a, id, zone.querySelector('img'));
    zone.querySelector('.rangee-boutons').append(b);
  }
  zone.querySelector('h1').textContent = a.name;
  zone.querySelector('p').textContent = [a.artist, a.year].filter(Boolean).join(' · ');
  const titres = a.song || [];
  zone.querySelector('#tout-lire').onclick = () => lireFile(titres, 0);
  zone.querySelector('.pistes').replaceChildren(...titres.map((t, i) => {
    return ligneTitre(t, titres, i, a.melange ? t.title : `${t.track ? `${t.track}. ` : ''}${t.title}`,
      a.melange ? [t.artist, /unknown album/i.test(t.album || '') ? '' : t.album].filter(Boolean).join(' · ') : '');
  }));
  afficher('album');
}
// Texte trop long pour sa ligne : il défile doucement (aller-retour, avec une pause à chaque bout) pour qu'on puisse tout lire (03/12)
const surveillerDefile = new ResizeObserver((entrees) => {
  for (const { target: boite } of entrees) {
    const s = boite.firstElementChild;
    if (!s) continue;
    const ecart = s.scrollWidth - boite.clientWidth;
    boite.classList.toggle('defile', ecart > 2);
    if (ecart > 2) {
      boite.style.setProperty('--ecart', `${-ecart - 8}px`);
      boite.style.setProperty('--duree', `${Math.max(5, (ecart + 8) / 22 + 3).toFixed(1)}s`);
    }
  }
});
// Ligne d'un titre (album, fiche artiste, playlist) : titre et album empilés à gauche, durée + actions centrées à droite (03/12)
const ICONE_MIX = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 18V7l10-2.5v11"/><circle cx="7.5" cy="18" r="2.5"/><circle cx="17.5" cy="15.5" r="2.5"/><path d="M4 3v4M2 5h4"/></svg>';
function ligneTitre(t, titres, i, texte, sousTexte) {
  const li = document.createElement('li');
  li.innerHTML = '<button class="piste"><span class="piste-texte"><b><span></span></b><small><span></span></small></span><span class="piste-duree"></span></button>'
    + `<button class="radio-titre" aria-label="Mix à partir de ce titre" title="Mix à partir de ce titre">${ICONE_MIX}</button>`
    + '<button class="ajout-file" aria-label="Ajouter à la file d’attente">+</button>';
  li.querySelector('b span').textContent = texte;
  const sous = li.querySelector('small');
  if (sousTexte && !/unknown album/i.test(sousTexte)) sous.firstChild.textContent = sousTexte; else sous.remove();
  li.querySelectorAll('.piste-texte > *').forEach((x) => surveillerDefile.observe(x));
  li.querySelector('.piste-duree').textContent = duree(t.duration);
  // un titre touché : menu (lire maintenant = la liste à partir de ce titre) ; « + » l'ajoute en fin de file
  li.querySelector('.piste').onclick = () => menuTitre(t, titres, i);
  li.querySelector('.ajout-file').onclick = () => ajouterFile(t);
  li.querySelector('.radio-titre').onclick = () => lancerRadio(t);
  return li;
}
// « Radio » d'un titre : une playlist générée autour de lui (titres proches, même artiste, même genre)
async function lancerRadio(t) {
  if (etat.horsLigne) {
    const locaux = (await hl.tousLesTitres()).filter((x) => x.id !== t.id);
    const proches = locaux.filter((x) => x.artist === t.artist || (t.genre && x.genre === t.genre));
    const reste = locaux.filter((x) => !proches.includes(x));
    return remplacerFileRadio([t, ...melanger(proches), ...melanger(reste)].slice(0, 50));
  }
  toast(`Radio « ${t.title} »…`);
  const fiche = t.genre !== undefined ? t : await etat.api.titre(t.id).catch(() => t);
  const vus = new Set([fiche.id]);
  const garder = (liste, max) => melanger(liste).filter((x) => !vus.has(x.id) && vus.add(x.id)).slice(0, max);
  const similaires = await etat.api.similaires(fiche.id, 50);
  let file = garder(similaires, 30);
  if (file.length < 30 && fiche.artistId) file = file.concat(garder(await etat.api.titresArtiste(fiche.artistId).catch(() => []), 8));
  if (file.length < 40 && fiche.genre) file = file.concat(garder(await etat.api.parGenre(fiche.genre, 300).catch(() => []), 40 - file.length));
  if (file.length < 20) file = file.concat(garder(await etat.api.aleatoire(40), 30 - file.length));
  // l'artiste du départ revient de temps en temps, sans enchaîner deux titres du même artiste
  remplacerFileRadio([fiche, ...espacer(melanger(file))]);
  toast(`Radio « ${fiche.title} » : ${file.length + 1} titres`);
}
// Si le titre de départ est celui qui joue déjà, on remplace la file sans toucher au son (pas de coupure)
function remplacerFileRadio(titres) {
  const actuel = etat.file[etat.index];
  if (actuel && actuel.id === titres[0].id && audio.src && !etat.diffusion) {
    etat.file = [actuel, ...titres.slice(1)];
    etat.index = 0;
    afficherFile();
    sauverReprise();
    return;
  }
  lireFile(titres, 0);
}
const melanger = (l) => l.map((x) => [Math.random(), x]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
function espacer(liste) {
  const res = [];
  const reste = liste.slice();
  while (reste.length) {
    const i = reste.findIndex((x) => x.artist !== res[res.length - 1]?.artist);
    res.push(...reste.splice(i < 0 ? 0 : i, 1));
  }
  return res;
}

async function composerMix(type) {
  if (etat.horsLigne) return (await hl.tousLesTitres()).sort(() => Math.random() - 0.5).slice(0, 40);
  if (type === 'aleatoire') return etat.api.aleatoire(40);
  const albums = await etat.api.albums(type === 'frequent' ? 'frequent' : 'newest', 8);
  const detail = await Promise.all(albums.map((a) => etat.api.album(a.id)));
  return detail.flatMap((a) => a.song || []).sort(() => Math.random() - 0.5).slice(0, 40);
}
// Mixes préparés à l'ouverture et montrés sur leur tuile (4 pochettes + quelques artistes, demande de Tchangy Studio le 28/11) :
// on voit ce qu'on va écouter, et c'est bien cette file-là qui part au toucher.
const mixesPrets = {};
async function preparerMixes() {
  if (etat.horsLigne) return;
  for (const b of document.querySelectorAll('.mix[data-mix]')) {
    const type = b.dataset.mix;
    let titres;
    try { titres = await composerMix(type); } catch { continue; }
    if (!titres?.length) continue;
    mixesPrets[type] = titres;
    const vus = new Set(), images = [];
    for (const t of titres) {
      const cle = t.albumId || t.coverArt || t.album;
      if (!cle || vus.has(cle)) continue;
      vus.add(cle); images.push(t);
      if (images.length === 4) break;
    }
    const artistes = [...new Set(titres.map((t) => t.artist).filter(Boolean))].slice(0, 3);
    b.querySelector('.mix-collage')?.remove();
    b.querySelector('.mix-artistes')?.remove();
    const collage = document.createElement('span');
    collage.className = 'mix-collage';
    images.forEach((t) => { const img = document.createElement('img'); img.alt = ''; img.loading = 'lazy';
      poserPochette(img, t.coverArt, 160, t.album || t.title, t.artist, { titre: t.title, image: t.image }); collage.append(img); });
    const noms = document.createElement('span');
    noms.className = 'mix-artistes';
    noms.textContent = artistes.join(', ') + (titres.length > 3 ? '…' : '');
    b.prepend(collage);
    b.append(noms);
    b.classList.add('avec-images');
  }
}
async function lancerMix(type) {
  const titres = mixesPrets[type] || await composerMix(type);
  if (titres.length) lireFile(titres, 0);
}

// ---------- Lecture ----------
const audio = NATIF ? new AudioNatif() : new AudioWeb($('#audio'));
const parolesUi = initParoles({ audio, etat, panneau: $('#paroles'), liste: $('#paroles-lignes'), info: $('#paroles-info'), boutonTrad: $('#paroles-fr') });
let analyseur;
let karaoke = null, karaokeVoulu = false;      // mode karaoké (voix retirée)
// une radio est jouée comme une file d'un seul « titre », sans fin : le lecteur, le mini-lecteur et l'égaliseur servent tels quels
function lireRadio(s) {
  if (etat.diffusion) { toast('Arrête d’abord la diffusion : les radios vers un appareil arrivent bientôt'); return; }
  if (s.direct && !NATIF) toast('Hors de la maison : la radio est écoutée directement, sans égaliseur');
  lireFile([{ id: `radio:${s.id}`, radio: true, direct: !!s.direct, url: s.direct || s.hls ? s.url : `/api/radios/flux/${s.id}`, title: s.nom, artist: 'Radio en direct',
    album: s.nom, duration: 0, suffix: s.codec, bitRate: s.debit, image: s.direct ? (s.logoUrl || null) : s.logo ? `/api/radios/logo/${s.id}` : null }], 0);
}
const radios = initRadios({ etat, toast, jouer: lireRadio });
function lireFile(titres, index) {
  etat.file = titres.slice();
  const vs = etat.vueSource;
  etat.fileSource = vs && vs.a_moi && titres === vs.titres ? { id: vs.id, nom: vs.nom, profil: etat.profil?.id } : null;
  try { localStorage.setItem('sonowalk.fileSource', JSON.stringify(etat.fileSource)); } catch { /* rien */ }
  if (etat.diffusion && diffusion) {      // la musique est sur un appareil : c'est lui qui joue la nouvelle file, pas le téléphone
    etat.index = -1;                      // l'affichage se met à jour dès que l'appareil confirme
    afficherFile();
    diffusion.nouvelleFile(index);
    afficher('lecteur');
    return;
  }
  lireIndex(index);
  afficher('lecteur');
}
// File en cours gardée d'avance sur l'appareil (03/12) : si le serveur ou le wifi coupe, la musique continue.
// Une seule « File en cours » dans Hors ligne : une nouvelle file prend sa place. En données mobiles : les 2 titres suivants,
// en gardant ceux déjà téléchargés de la même file.
// (L'appli Android fait la même chose dans son propre cache.)
// Appelé à chaque titre lancé (nouvelle file, file reprise après un rechargement, titre ajouté, titre suivant) :
// seuls les titres qui manquent sont téléchargés ; ceux qui ne sont plus dans la file laissent la place.
let minuterieFileGardee = 0, fileGardee = '';
function garderFileEnCours(titres, index) {
  if (NATIF || etat.horsLigne || !etat.profil || etat.profil.local || etat.diffusion) return;
  const morceaux = titres.filter((t) => t && !t.radio && t.id);
  if (!morceaux.length) return;
  clearTimeout(minuterieFileGardee);
  minuterieFileGardee = setTimeout(async () => {          // la musique d'abord, les téléchargements ensuite
    const c = navigator.connection;
    const mobile = !!c && (c.saveData || c.type === 'cellular' || /^(slow-)?[23]g$/.test(c.effectiveType || ''));
    const debut = Math.max(0, morceaux.indexOf(titres[index]));
    const ordre = morceaux.slice(debut).concat(morceaux.slice(0, debut));
    // données mobiles : les 2 suivants en plus de ceux déjà gardés de cette file (elle grossit au fil de l'écoute,
    // jusqu'à la place du profil) ; une nouvelle file, elle, remplace l'ancienne
    let choix = ordre.slice(0, 200);
    if (mobile) {
      const deja = await hl.idsGardes().catch(() => new Set());
      const suivants = new Set(ordre.slice(0, 3).map((t) => t.id));
      choix = morceaux.filter((t) => suivants.has(t.id) || deja.has(t.id));
    }
    const cle = choix.map((t) => t.id).join('|');
    if (cle === fileGardee) return;
    fileGardee = cle;
    try {
      await hl.garder({ type: 'file', id: 'file-en-cours', nom: 'File en cours', artiste: `gardée automatiquement · ${choix.length} titres`, titres: choix });
      await hl.nettoyer();
    } catch { fileGardee = ''; /* hors ligne non autorisé pour ce profil, ou place maximale atteinte */ }
  }, 4000);
}
// titres tels que l'appli Android les attend (adresse du son, pochette, et le titre complet pour le retrouver)
async function fileNative() {
  const gardes = await hl.idsGardes().catch(() => new Set());
  return etat.file.map((t) => {
    const c = t.coverArt && !sansImage(t.coverArt) ? String(t.coverArt) : '';
    return { id: String(t.id), uri: t.radio ? t.url : gardes.has(t.id) ? `natif:hl/${t.id}` : etat.api.flux(t.id, t.suffix),
      titre: t.title || '', artiste: t.artist || '', album: t.album || '', duree: t.duration || 0, radio: !!t.radio,
      piste: Number(t.track) || 0, albumId: t.albumId ? String(t.albumId) : '',
      pochette: t.image || (c ? etat.api.pochette(c, 600) : ''), cle: c ? (c.startsWith('tel-a') ? `tel:${c.slice(5)}` : `srv:${c}`) : '',
      // pas d'image dans le fichier : la pochette trouvée par le serveur, comme dans la page (07/12, notification Android)
      secours: !t.radio && !c.startsWith('tel-a') && (t.album || t.title)
        ? `/api/pochette?${new URLSearchParams({ artiste: t.artist || '', album: t.album || t.title, ...(t.title ? { titre: t.title } : {}), v: '5' })}` : '',
      js: JSON.stringify(t) };
  });
}
async function lireIndex(i, { lecture = true, position = 0, deNatif = false, fondu = 0 } = {}) {
  if (i < 0 || i >= etat.file.length) return;
  etat.index = i;
  const t = etat.file[i];
  const local = t.radio || deNatif ? null : await hl.source(t.id).catch(() => null);      // gardé sur le téléphone : pas de réseau utilisé
  if (etat.file[etat.index] !== t) return;                     // un autre titre a été choisi entre-temps
  if (!deNatif && !local && etat.horsLigne && await verifierReseau() === false) {      // le réseau est peut-être revenu (wifi retrouvé) : on vérifie d'abord
    if (etat.file[etat.index] !== t) return;
    toast(`Hors ligne : « ${t.title} » n’est pas téléchargé sur le téléphone`);
    if (etat.index + 1 < etat.file.length) lireIndex(etat.index + 1, { lecture });
    return;
  }
  if (etat.file[etat.index] !== t) return;
  if (!NATIF) garderFileEnCours(etat.file, i);
  if (NATIF) {
    if (!deNatif) {
      const titres = await fileNative();
      if (etat.file[etat.index] !== t) return;
      audio.lireFile(titres, i, { position, lecture, aleatoire: etat.aleatoire, repetition: etat.repetition });
    }
  } else {
    const davance = prendrePrecharge(t.id);                      // déjà chargé pendant le titre précédent : départ immédiat
    const url = t.radio ? (t.direct ? `direct:${t.url}` : t.url) : (local || davance || etat.api.flux(t.id, t.suffix));
    if (!(fondu && audio.fondre?.(url, fondu))) {
      audio.src = url;
      if (position) audio.addEventListener('loadedmetadata', () => { audio.currentTime = position; }, { once: true });
      if (lecture) audio.play().catch(() => toast('Touche ▶ pour reprendre la musique'));
    }
  }
  demarrerSpectre();
  $('#titre-defile').textContent = t.radio ? `${t.title} – en direct ***` : `${i + 1}. ${t.artist} – ${t.title} (${duree(t.duration)}) ***`;
  const infos = [t.suffix?.toUpperCase(), t.bitRate ? `${t.bitRate} kbps` : null, t.samplingRate ? `${Math.round(t.samplingRate / 1000)} kHz` : null];
  $('#infos-audio').textContent = infos.filter(Boolean).join(' · ') || '—';
  $('#mini-titre').textContent = t.title;
  $('#mini-artiste').textContent = t.artist || '';
  poserPochette($('#mini-pochette'), t.coverArt, 100, t.album || t.title, t.artist, { titre: t.title, image: t.image });
  poserPochette($('#lcd-pochette'), t.coverArt, 160, t.album || t.title, t.artist, { titre: t.title, image: t.image });
  $('#lcd-pochette').hidden = false;
  afficherFile();
  if ('mediaSession' in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({
      title: t.title, artist: t.artist, album: t.album,
      artwork: [{ src: t.coverArt ? etat.api.pochette(t.coverArt, 512) : pochetteVide(t.album || t.title), sizes: '512x512' }],
    });
  }
}
// ---------- Préchargement : le titre suivant est téléchargé pendant que le titre en cours joue ----------
const pre = { id: null, url: null, arret: null, index: -1, enCours: null };
function indexSuivant() {
  if (!etat.file.length) return -1;
  if (etat.aleatoire) {
    // tiré au sort d'avance (et gardé) pour que le titre préchargé soit bien celui qui sera joué
    if (pre.index < 0 || pre.index >= etat.file.length || pre.index === etat.index) {
      pre.index = Math.floor(Math.random() * etat.file.length);
      if (pre.index === etat.index && etat.file.length > 1) pre.index = (pre.index + 1) % etat.file.length;
    }
    return pre.index;
  }
  if (etat.index + 1 < etat.file.length) return etat.index + 1;
  return etat.repetition === 'tout' ? 0 : -1;
}
function oublierPrecharge() {
  pre.arret?.abort();
  if (pre.url) URL.revokeObjectURL(pre.url);
  pre.id = null; pre.url = null; pre.arret = null;
}
function prendrePrecharge(id) {
  if (pre.enCours) { URL.revokeObjectURL(pre.enCours); pre.enCours = null; }   // la copie du titre précédent ne sert plus
  pre.index = -1;
  if (pre.id !== id || !pre.url) { oublierPrecharge(); return null; }
  pre.enCours = pre.url;
  pre.id = null; pre.url = null; pre.arret = null;
  return pre.enCours;
}
async function precharger() {
  if (etat.horsLigne || etat.diffusion || !etat.api || Date.now() - (pre.echec || 0) < 30000) return;
  const t = etat.file[indexSuivant()];
  if (!t || t === etat.file[etat.index] || pre.id === t.id) return;
  oublierPrecharge();
  pre.id = t.id;
  const arret = new AbortController();
  pre.arret = arret;
  try {
    if (await hl.source(t.id).catch(() => null)) return;     // déjà gardé sur le téléphone
    const r = await fetch(etat.api.flux(t.id, t.suffix), { signal: arret.signal });
    if (!r.ok) throw new Error(String(r.status));
    const copie = await r.blob();
    if (pre.id === t.id && pre.arret === arret) pre.url = URL.createObjectURL(copie);
  } catch {
    if (pre.id === t.id && pre.arret === arret) { pre.id = null; pre.arret = null; pre.echec = Date.now(); }   // nouvel essai dans 30 s au plus tôt
  }
}

function suivant() {
  if (etat.diffusion) return diffusion.commande('suivant');
  if (NATIF) return audio.suivant();
  if (etat.aleatoire) return lireIndex(indexSuivant());
  if (etat.index + 1 < etat.file.length) lireIndex(etat.index + 1);
  else if (etat.repetition === 'tout' && etat.file.length) lireIndex(0);
}
function precedent() {
  if (etat.diffusion) return diffusion.commande('precedent');
  if (NATIF) return audio.precedent();
  if (audio.currentTime > 3) { audio.currentTime = 0; return; }
  lireIndex(Math.max(0, etat.index - 1));
}
// ---------- Diffusion : pendant qu'un appareil joue, les commandes du lecteur le pilotent ----------
let diffusion = null;
const minuterieVolumeDiffusion = { t: 0 };
function majDiffusion(opts = {}) {
  const d = etat.diffusion;
  $('#bandeau-diffusion').hidden = !d;
  $('#lecteur').classList.toggle('diffuse', !!d);
  if (!d) {
    if (opts.reprendre) lireIndex(opts.reprendre.index, { lecture: true, position: opts.reprendre.position });
    return;
  }
  $('#bandeau-diffusion span').textContent = `Diffusion sur ${d.cible?.nom || 'un appareil'}${d.erreur ? ` — ${d.erreur}` : ''}`;
  if (typeof d.index === 'number' && d.index !== etat.index && etat.file[d.index]) {
    etat.index = d.index;
    const t = etat.file[d.index];
    $('#titre-defile').textContent = `${d.index + 1}. ${t.artist} – ${t.title} (${duree(t.duration)}) ***`;
    $('#mini-titre').textContent = t.title; $('#mini-artiste').textContent = t.artist || '';
    poserPochette($('#mini-pochette'), t.coverArt, 100, t.album || t.title, t.artist, { titre: t.title, image: t.image });
    poserPochette($('#lcd-pochette'), t.coverArt, 160, t.album || t.title, t.artist, { titre: t.title, image: t.image });
    afficherFile();
  }
  const pos = Math.floor(d.position || 0);
  $('#temps').textContent = `${String(Math.floor(pos / 60)).padStart(2, '0')}:${String(pos % 60).padStart(2, '0')}`;
  if (d.duree) $('#progression').value = Math.round((pos / d.duree) * 1000);
  const joue = d.etat === 'lecture';
  $('#lecteur').classList.toggle('en-lecture', joue);
  $('#bouton-lecture').innerHTML = joue ? ICONE_PAUSE : ICONE_LECTURE;
  if (typeof d.volume === 'number' && document.activeElement !== $('#volume')) $('#volume').value = Math.round(d.volume * 100);
}

function basculerLecture() {
  if (etat.diffusion) return diffusion.commande(etat.diffusion.etat === 'lecture' ? 'pause' : 'lecture');
  if (etat.index < 0) return;
  if (audio.paused) audio.play(); else pauseVoulue();
}
// 17/12 : la musique s'arrêtait écran éteint quand le lecteur changeait de source (hors ligne ↔ réseau, secours) sans
// relancer. On retient si l'utilisateur veut de la musique ; une pause qu'il n'a pas demandée est relancée toute seule.
let veutJouer = false;
function pauseVoulue() { veutJouer = false; audio.pause(); }
// Titre touché dans la recherche ou un album : il passe tout de suite, inséré juste après le titre en cours,
// sans effacer la file (avant, la file était remplacée par ce seul titre). File vide : il la commence.
function lireMaintenant(t) {
  if (!etat.file.length || etat.index < 0) { lireFile([t], 0); return; }
  const i = etat.index + 1;
  etat.file.splice(i, 0, t);
  afficherFile();
  if (etat.diffusion && diffusion) {
    diffusion.majFile().then(() => diffusion.commande('index', i));      // l'appareil apprend la file, puis saute au titre
  } else lireIndex(i);
  afficher('lecteur');
}
// Titre touché : on propose, comme sur la télé (28/11) — lire maintenant, lire ensuite, ou ajouter à la fin.
// « Lire maintenant » remplace la file (demande de Tchangy Studio, 28/11) : par l'album ou la liste d'où vient le titre, à partir
// de lui, sinon par ce seul titre. « Lire ensuite » et « Ajouter » gardent la file.
function menuTitre(t, liste = null, rang = 0) {
  const boutons = [['Lire maintenant', 'bouton', () => (liste ? lireFile(liste, rang) : lireFile([t], 0))],
    ['Lire ensuite', 'bouton secondaire', () => lireEnsuite(t)],
    ['Ajouter à la fin de la file', 'bouton secondaire', () => ajouterFile(t)],
    ...(!etat.diffusion && t.id && !t.radio ? jams.map((j) => [`🎉 Ajouter au Jam de ${j.nom} (${j.cible})`, 'bouton secondaire', () => ajouterAuJam(j, [t])]) : []),
    ['Annuler', 'bouton secondaire', null]];
  const zone = document.createElement('div');
  zone.className = 'menu-titre';
  const d = fenetre(t.artist ? `${t.title} — ${t.artist}` : t.title, zone);
  for (const [nom, classe, action] of boutons) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = classe; b.textContent = nom;
    b.style.cssText = 'display:block;width:100%;margin:.4em 0';
    b.onclick = () => { d.close(); action?.(); };
    zone.append(b);
  }
}
// ---------- Jam familial (18/12) : ajouter ses titres à la diffusion d'un autre profil ----------
let jams = [];
async function chercherJams() {
  if (!etat.profil || etat.profil.local || etat.horsLigne || document.hidden) return;
  const r = await api('/api/jam').catch(() => null);
  jams = r?.ok ? r.data.jams : [];
  const b = $('#bandeau-jam');
  if (!b) return;
  const j = !etat.diffusion && jams[0];
  if (j && b.dataset.vu !== j.proprio) {
    b.querySelector('span').textContent = `🎉 Jam de ${j.nom} sur ${j.cible}${j.titre ? ` : ${j.titre}` : ''} — touche un titre pour l’ajouter`;
    b.hidden = false;
  } else if (!j) b.hidden = true;
}
setInterval(chercherJams, 30000);
document.addEventListener('visibilitychange', chercherJams);
async function ajouterAuJam(j, titres) {
  const r = await api('/api/jam/ajouter', { methode: 'POST', json: { proprio: j.proprio, titres: titres.map((t) => t.id) } });
  if (!r.ok) { toast(r.data.detail || 'Ajout impossible.'); chercherJams(); return; }
  toast(titres.length > 1 ? `${titres.length} titres ajoutés au Jam de ${j.nom}` : `« ${titres[0].title} » ajouté au Jam de ${j.nom}`);
}
function lireEnsuite(t) {
  if (!etat.file.length || etat.index < 0) { ajouterFile(t); return; }
  etat.file.splice(etat.index + 1, 0, t);
  afficherFile();
  if (etat.diffusion && diffusion) diffusion.majFile();
  toast(`« ${t.title} » passera après le titre en cours`);
}
function ajouterFile(t) {
  if (!etat.file.length) { etat.file = [t]; lireIndex(0); afficherFile(); toast(`Lecture de « ${t.title} »`); return; }   // on reste sur l'album
  etat.file.push(t);
  afficherFile();
  if (etat.diffusion && diffusion) diffusion.majFile();      // l'appareil doit connaître le titre ajouté
  toast(`« ${t.title} » ajouté à la file`);
}
function afficherFile() {
  hl.idsGardes().then((g) => document.querySelectorAll('#file-attente li').forEach((li, i) => li.classList.toggle('garde', g.has(etat.file[i]?.id)))).catch(() => {});
  $('#file-attente').replaceChildren(...etat.file.map((t, i) => {
    const li = document.createElement('li');
    li.className = i === etat.index ? 'actif' : '';
    li.innerHTML = '<button><img class="file-pochette" alt="" width="40" height="40" loading="lazy"><span class="file-titre"><span></span></span><span></span>'
      + '</button>';
    poserPochette(li.querySelector('img'), t.coverArt, 80, t.album || t.title, t.artist, { titre: t.title, image: t.image });
    const a = li.querySelector('.file-titre'), b = li.querySelector('button > span:last-of-type');
    a.firstElementChild.textContent = `${i + 1}. ${t.artist} – ${t.title}${t.par ? ` (de ${t.par})` : ''}`;
    surveillerDefile.observe(a);          // titre trop long : il défile (07/12)
    b.textContent = duree(t.duration);
    glisserPourRetirer(li, () => retirerDeLaFile(i));      // glisser le titre vers la gauche le retire (07/12)
    li.querySelector('button').onclick = async () => {
      if (Date.now() - (li._glisse || 0) < 500) return;      // c'était un glissé, pas un toucher
      if (!etat.diffusion) return lireIndex(i);
      if (typeof etat.diffusion.total === 'number' && etat.diffusion.total !== etat.file.length) await diffusion.majFile();
      diffusion.commande('index', i);
    };
    return li;
  }));
}
// Glisser une ligne vers la gauche (au doigt ou à la souris) : au-delà d'un tiers de la largeur, elle part et `action` est appelée
function glisserPourRetirer(li, action) {
  const btn = li.querySelector('button');
  let x0 = null, y0 = 0, dx = 0, actif = false;
  const remettre = () => { btn.style.transition = 'transform .2s'; btn.style.transform = ''; setTimeout(() => { btn.style.transition = ''; }, 220); li.classList.remove('glisse', 'retirer-pret'); };
  li.addEventListener('pointerdown', (e) => { if (e.pointerType === 'mouse' && e.button !== 0) return; x0 = e.clientX; y0 = e.clientY; dx = 0; actif = false; });
  li.addEventListener('pointermove', (e) => {
    if (x0 === null) return;
    const ddx = e.clientX - x0, ddy = e.clientY - y0;
    if (!actif) {
      if (Math.abs(ddy) > 10 && Math.abs(ddy) > Math.abs(ddx)) { x0 = null; return; }        // défilement vertical de la file
      if (Math.abs(ddx) < 12 || ddx > 0) return;
      actif = true; li.classList.add('glisse');
      try { li.setPointerCapture(e.pointerId); } catch { /* rien */ }
    }
    dx = Math.min(0, ddx);
    btn.style.transform = `translateX(${dx}px)`;
    li.classList.toggle('retirer-pret', dx < -li.clientWidth / 3);
  });
  li.addEventListener('pointerup', () => {
    if (x0 === null) return;
    x0 = null;
    if (!actif) return;
    li._glisse = Date.now();
    if (dx < -li.clientWidth / 3) {
      btn.style.transition = 'transform .18s ease-in'; btn.style.transform = 'translateX(-105%)';
      setTimeout(action, 170);
    } else remettre();
  });
  li.addEventListener('pointercancel', () => { if (actif) remettre(); x0 = null; });
}
// Retirer un titre de la file d'attente (07/12) : la lecture continue ; si c'est le titre en cours, on passe au suivant
async function retirerDeLaFile(i) {
  if (i < 0 || i >= etat.file.length) return;
  const t = etat.file[i];
  const enCours = i === etat.index;
  const joue = etat.diffusion ? etat.diffusion.etat === 'lecture' : !audio.paused;
  etat.file.splice(i, 1);
  if (i < etat.index) etat.index--;
  toast(`« ${t.title} » retiré de la file`);
  if (!etat.file.length) {
    etat.index = -1;
    if (etat.diffusion && diffusion) { await diffusion.majFile(); diffusion.commande('pause'); } else pauseVoulue();
    afficherFile();
    return;
  }
  if (enCours) {
    const n = Math.min(etat.index, etat.file.length - 1);
    afficherFile();
    if (etat.diffusion && diffusion) { await diffusion.majFile(); diffusion.commande('index', n); }
    else lireIndex(n, { lecture: joue });
    return;
  }
  afficherFile();
  if (etat.diffusion && diffusion) diffusion.majFile();
  else if (NATIF) {
    const titres = await fileNative();
    audio.lireFile(titres, etat.index, { position: audio.currentTime || 0, lecture: joue, aleatoire: etat.aleatoire, repetition: etat.repetition });
  } else garderFileEnCours(etat.file, etat.index);
}
function duree(s) {
  if (!s && s !== 0) return '';
  s = Math.floor(s);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

// ---------- Égaliseur (10 bandes, façon Winamp), réglé par profil ----------
let egaliseur = null, reglageEq = normaliser(REGLAGE_DEFAUT), minuterieEq;
function construireEq() {
  const zone = $('#eq-bandes');
  zone.replaceChildren(...[['PRÉ', -1], ...NOMS_BANDES.map((n, i) => [n, i])].map(([nom, i]) => {
    const l = document.createElement('label');
    l.className = 'eq-bande' + (i < 0 ? ' eq-preampli' : '');
    l.innerHTML = '<input type="range" min="-12" max="12" step="1"><span></span>';
    const inp = l.querySelector('input');
    inp.setAttribute('aria-label', i < 0 ? 'Préampli' : `${BANDES[i]} Hz`);
    inp.dataset.bande = i;
    l.querySelector('span').textContent = nom;
    inp.oninput = () => {
      const v = Number(inp.value);
      if (i < 0) reglageEq.preampli = v; else reglageEq.gains[i] = v;
      reglageEq.nom = ''; $('#eq-preset').value = '';
      majEq();
    };
    return l;
  }));
  $('#eq-preset').replaceChildren(new Option('Perso', ''), ...Object.keys(PREREGLAGES).map((n) => new Option(n, n)));
  $('#eq-preset').onchange = (e) => {
    if (!e.target.value) return;
    reglageEq.gains = PREREGLAGES[e.target.value].slice(); reglageEq.nom = e.target.value;
    afficherEq(); majEq();
  };
  $('#eq-actif').onclick = () => { reglageEq.actif = !reglageEq.actif; afficherEq(); majEq(); };
  $('#eq-zero').onclick = () => { reglageEq.gains = PREREGLAGES['Plat'].slice(); reglageEq.preampli = 0; reglageEq.nom = 'Plat'; afficherEq(); majEq(); };
}
function afficherEq() {
  document.querySelectorAll('#eq-bandes input').forEach((inp) => {
    const i = Number(inp.dataset.bande);
    inp.value = i < 0 ? reglageEq.preampli : reglageEq.gains[i];
  });
  $('#eq-preset').value = PREREGLAGES[reglageEq.nom] ? reglageEq.nom : '';
  $('#eq-actif').setAttribute('aria-pressed', String(reglageEq.actif));
  $('#egaliseur').classList.toggle('eteint', !reglageEq.actif);
}
function majEq() {
  egaliseur?.appliquer(reglageEq);
  natif?.egaliseur(reglageEq);
  clearTimeout(minuterieEq);   // enregistré sur le profil, sans inonder le serveur pendant qu'on glisse
  minuterieEq = setTimeout(() => { if (etat.profil) majProfil({ egaliseur: reglageEq }); }, 800);
}
// ---------- Reprise après rechargement de la page ----------
// La page rechargée coupe forcément le son : on garde la file, le titre et la position (par profil, sur cet
// appareil) pour repartir au même endroit. Le navigateur peut exiger un toucher sur ▶ pour relancer le son.
const cleReprise = () => etat.profil && `sonowalk.reprise.${etat.profil.id}`;
function sauverReprise() {
  if (!cleReprise() || etat.index < 0 || !etat.file.length) return;
  partagerReprise(document.visibilityState === 'hidden');
  try {
    localStorage.setItem(cleReprise(), JSON.stringify({ file: etat.file, index: etat.index, position: audio.currentTime || 0,
      enLecture: !audio.paused, repetition: etat.repetition || 'non', aleatoire: !!etat.aleatoire, le: Date.now() }));
  } catch { /* stockage plein ou navigation privée */ }
}
function restaurerReprise({ lecture = true } = {}) {
  let r = null;
  try { r = JSON.parse(localStorage.getItem(cleReprise()) || 'null'); } catch { /* rien */ }
  if (NATIF && reprendreFileNative()) return;      // l'appli joue déjà : on la suit au lieu de relancer
  if (!r || !Array.isArray(r.file) || !r.file.length || Date.now() - r.le > 12 * 3600e3) return;
  etat.file = r.file;
  etat.aleatoire = !!r.aleatoire;
  $('[data-action=aleatoire]')?.setAttribute('aria-pressed', String(etat.aleatoire));
  etat.repetition = r.repetition || 'non';
  const rep = $('#bouton-repet');
  if (rep) { rep.dataset.mode = etat.repetition; rep.setAttribute('aria-pressed', String(etat.repetition !== 'non')); }
  audio.modes?.(etat.aleatoire, etat.repetition);
  lireIndex(Math.min(r.index, r.file.length - 1), { lecture: lecture && !!r.enLecture, position: r.position || 0 });
}
// ---------- Reprendre sur cet appareil (18/12) ----------
// Chaque appareil dit au serveur où il en est (titre, position, file). En ouvrant SonoWalk ailleurs avec le même profil,
// un bandeau propose « Reprendre ici » ; l'appareil d'avant, s'il jouait encore, se met en pause tout seul.
const APPAREIL = (NATIF && natif.appareil()) || (() => {
  try {
    let a = localStorage.getItem('sonowalk.appareil');
    if (!a) { a = crypto.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`; localStorage.setItem('sonowalk.appareil', a); }
    return a;
  } catch { return `sans-stockage-${Math.random().toString(36).slice(2)}`; }
})();
function nomAppareil() {
  if (NATIF) return "l'appli Android";
  const ua = navigator.userAgent;
  const os = /Android/.test(ua) ? 'Android' : /iPhone|iPad/.test(ua) ? 'iPhone' : /CrOS/.test(ua) ? 'Chromebook' : /Windows/.test(ua) ? 'Windows'
    : /Mac OS X/.test(ua) ? 'Mac' : /Linux/.test(ua) ? 'Linux' : 'un autre appareil';
  const nav = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : '';
  return nav ? `${nav} sur ${os}` : os;
}
function cleFile(file) {
  let h = 5381;
  for (const c of file.map((t) => t.id).join('|')) h = ((h << 5) + h + c.charCodeAt(0)) | 0;
  return `${file.length}-${(h >>> 0).toString(36)}`;
}
const partage = { cle: '', envoye: 0, index: -1, enLecture: null, le: 0, enCours: false };
async function partagerReprise(force = false) {
  if (NATIF) return;                                // dans l'appli, c'est le service de lecture qui s'en charge (Reprise.kt)
  if (!etat.profil || etat.profil.local || etat.horsLigne || etat.diffusion || etat.index < 0 || !etat.file.length || partage.enCours) return;
  const enLecture = !audio.paused;
  if (!force && partage.index === etat.index && partage.enLecture === enLecture && (!enLecture || Date.now() - partage.envoye < 15000)) return;
  const debut = Math.max(0, etat.index - 50), file = etat.file.slice(debut, debut + 300), cle = cleFile(file);
  const corps = { appareil: APPAREIL, nom: nomAppareil(), index: etat.index - debut, position: audio.currentTime || 0, enLecture,
    repetition: etat.repetition || 'non', aleatoire: !!etat.aleatoire, cle, depuis: partage.le };
  partage.envoye = Date.now(); partage.index = etat.index; partage.enLecture = enLecture;
  partage.enCours = true;
  try {
    if (cle !== partage.cle) corps.file = file;
    let r = await api('/api/moi/reprise', { methode: 'PUT', json: corps });
    if (r.ok && r.data.besoinFile) { corps.file = file; r = await api('/api/moi/reprise', { methode: 'PUT', json: corps }); }
    if (!r.ok) return;
    if (r.data.reprisAilleurs) {                     // un autre appareil a repris la lecture : on lui laisse la place
      partage.le = 0; partage.cle = '';
      if (!audio.paused) { pauseVoulue(); audio.pause(); toast(`La musique continue sur ${r.data.reprisAilleurs}`); }
      return;
    }
    if (r.data.le) { partage.le = r.data.le; partage.cle = cle; }
  } finally { partage.enCours = false; }
}
let repriseProposee = null;
async function lectureAilleurs() {
  if (!etat.profil || etat.profil.local || etat.horsLigne) return null;
  const r = await api('/api/moi/reprise');
  const d = r.ok ? r.data : null;
  if (!d?.file?.length || d.appareil === APPAREIL || Date.now() / 1000 - d.le > 12 * 3600) return null;
  return d.file[d.index] ? d : null;
}
function proposerReprise(d) {
  const t = d.file[d.index];
  repriseProposee = d;
  const b = $('#bandeau-reprise');
  b.querySelector('span').textContent = `${d.enLecture ? 'En cours' : 'En pause'} sur ${d.nom} : ${t.title || ''}${t.artist ? ` — ${t.artist}` : ''}`;
  b.hidden = false;
}
async function repriseAuDemarrage() {
  let local = null;
  try { local = JSON.parse(localStorage.getItem(cleReprise()) || 'null'); } catch { /* rien */ }
  const d = await lectureAilleurs().catch(() => null);
  const plusRecent = d && (!local?.le || d.le * 1000 > local.le);
  restaurerReprise({ lecture: !plusRecent });        // ce qu'on écoutait ici, sans relancer le son si c'est ailleurs que ça joue
  if (plusRecent) proposerReprise(d);
}
function reprendreIci() {
  const d = repriseProposee;
  $('#bandeau-reprise').hidden = true;
  repriseProposee = null;
  if (!d) return;
  etat.file = d.file;
  etat.aleatoire = !!d.aleatoire; etat.repetition = d.repetition || 'non';
  $('[data-action=aleatoire]')?.setAttribute('aria-pressed', String(etat.aleatoire));
  const rep = $('#bouton-repet');
  if (rep) { rep.dataset.mode = etat.repetition; rep.setAttribute('aria-pressed', String(etat.repetition !== 'non')); }
  audio.modes?.(etat.aleatoire, etat.repetition);
  partage.cle = ''; partage.le = 0;
  lireIndex(d.index, { lecture: true, position: d.position || 0 }).then(() => partagerReprise(true));
  afficher('lecteur');
}
document.addEventListener('visibilitychange', async () => {      // retour sur l'appli : la musique a peut-être continué ailleurs
  if (document.visibilityState !== 'visible' || !audio.paused) return;
  const d = await lectureAilleurs().catch(() => null);
  if (d && d.le > partage.le) proposerReprise(d);
});
setInterval(sauverReprise, 5000);
window.addEventListener('pagehide', sauverReprise);
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') sauverReprise(); });
// 17/12 : écran éteint ou autre appli → lecture sans Web Audio (sinon Chrome Android coupe la musique), retour au premier plan → égaliseur
document.addEventListener('visibilitychange', () => { if (!NATIF && analyseur) audio.basculer?.(document.visibilityState === 'hidden'); });

function chargerEq(r) { reglageEq = normaliser(r || REGLAGE_DEFAUT); afficherEq(); egaliseur?.appliquer(reglageEq); natif?.egaliseur(reglageEq); afficherFondu(); }

// Spectre : Web Audio si le serveur autorise CORS, sinon animation simulée
function demarrerSpectre() {
  if (analyseur !== undefined) return;
  if (NATIF) { analyseur = null; lancerBoucleSon(); return; }
  try {
    const ctx = new AudioContext();
    analyseur = ctx.createAnalyser();
    analyseur.fftSize = 2048;             // ~21 Hz par case : de quoi séparer vraiment basses, médiums et aigus
    analyseur.smoothingTimeConstant = 0.6;
    egaliseur = new Egaliseur(ctx);
    egaliseur.appliquer(reglageEq);
    karaoke = new Karaoke(ctx);                                           // voix retirée à la demande, avant l'égaliseur
    karaoke.sortie.connect(egaliseur.entree);
    karaoke.actif = karaokeVoulu;
    if (audio.brancher) audio.brancher(ctx, karaoke.entree);          // deux éléments : fondu enchaîné possible
    else ctx.createMediaElementSource(audio.element || audio).connect(karaoke.entree);
    egaliseur.sortie.connect(analyseur).connect(ctx.destination);
    audio.addEventListener('play', () => ctx.resume());
  } catch { analyseur = null; }
  lancerBoucleSon();
}
let boucleSon = false;
let donneesSon = null;
function lancerBoucleSon() { if (!boucleSon) { boucleSon = true; requestAnimationFrame(dessinerSpectre); } }
// Valeurs du son pour les skins animés (28/11) : --basses, --mediums, --aigus (0 à 1, lissées), --battement (saute à 1 sur un
// coup de grosse caisse puis retombe), --avance (position dans le titre, 0 à 1). Posées sur le lecteur et le mini-lecteur.
const son = { basses: 0, mediums: 0, aigus: 0, battement: 0, fond: 0, avance: 0, pose: 0 };
function majVariablesSon(b, m, a) {
  const lisse = (x, y) => x * 0.65 + y * 0.35;
  son.basses = lisse(son.basses, b); son.mediums = lisse(son.mediums, m); son.aigus = lisse(son.aigus, a);
  son.fond = son.fond * 0.95 + b * 0.05;
  son.battement = b > 0.35 && b - son.fond > 0.12 && son.battement < 0.5 ? 1 : son.battement * 0.86;
  const d = etat.diffusion;
  son.avance = d ? (d.duree ? Math.min(1, (d.position || 0) / d.duree) : 0)
    : (audio.duration && isFinite(audio.duration) ? audio.currentTime / audio.duration : 0);
  const maintenant = performance.now();
  if (maintenant - son.pose < 33) return;                  // 30 fois par seconde suffisent
  son.pose = maintenant;
  for (const el of [$('#lecteur'), $('#mini-lecteur')]) {
    if (!el) continue;
    el.style.setProperty('--basses', son.basses.toFixed(3));
    el.style.setProperty('--mediums', son.mediums.toFixed(3));
    el.style.setProperty('--aigus', son.aigus.toFixed(3));
    el.style.setProperty('--battement', son.battement.toFixed(3));
    el.style.setProperty('--avance', son.avance.toFixed(4));
  }
}
function dessinerSpectre() {
  const canvas = $('#spectre');
  const c = canvas.getContext('2d');
  const style = getComputedStyle($('#lecteur'));
  const w = canvas.width, h = canvas.height, nb = 20;
  // 30/11 : avant, 32 cases de 690 Hz -> les « basses » allaient jusqu'à 2,7 kHz et les « aigus » au-delà de 9 kHz.
  // Maintenant : vraies bandes en Hz (basses 40-250, médiums 250-4000, aigus 4000-14000) et spectre en échelle log.
  const barres = new Array(nb).fill(0);
  let b = 0, m = 0, a = 0, sn = null;
  const diffuse = etat.diffusion && etat.diffusion.etat === 'lecture';
  if (analyseur && !audio.paused && !audio.estDirect) {
    if (!donneesSon || donneesSon.length !== analyseur.frequencyBinCount) donneesSon = new Uint8Array(analyseur.frequencyBinCount);
    analyseur.getByteFrequencyData(donneesSon);
    const hzParCase = analyseur.context.sampleRate / analyseur.fftSize;
    const bande = (f0, f1) => {
      const i0 = Math.max(1, Math.floor(f0 / hzParCase)), i1 = Math.max(i0 + 1, Math.ceil(f1 / hzParCase));
      let t = 0; for (let i = i0; i < i1 && i < donneesSon.length; i++) t += donneesSon[i];
      return t / (i1 - i0) / 255;
    };
    for (let i = 0; i < nb; i++) {
      const f0 = 40 * Math.pow(400, i / nb), f1 = 40 * Math.pow(400, (i + 1) / nb);   // 40 Hz -> 16 kHz
      barres[i] = Math.min(1, bande(f0, f1) * (0.85 + 0.35 * i / (nb - 1)));           // léger relevé des aigus, comme un vrai afficheur
    }
    b = bande(40, 250); m = bande(250, 4000); a = bande(4000, 14000);
  } else if (NATIF && !audio.paused && !diffuse && (sn = natif.spectre())) {
    for (let i = 0; i < nb; i++) barres[i] = sn[3 + i] || 0;
    [b, m, a] = sn;
  } else if (!audio.paused && !etat.diffusion) {
    // navigateur sans Web Audio : rythme simulé à ~120 battements/min
    // (19/12 : plus pendant une diffusion — le son est sur l'appareil, le téléphone n'a rien de vrai à montrer)
    const t = Date.now() / 1000, coup = Math.pow(Math.max(0, Math.sin(t * Math.PI * 2)), 6);
    for (let i = 0; i < nb; i++) barres[i] = Math.min(1, (i < 4 ? 90 + 160 * coup : 70 + 90 * Math.abs(Math.sin(t * (1.3 + i / 9) + i))) * (1 - i / 40) / 255);
    b = (barres[0] + barres[1] + barres[2] + barres[3]) / 4;
    m = barres.slice(4, 13).reduce((x, y) => x + y, 0) / 9;
    a = barres.slice(13).reduce((x, y) => x + y, 0) / (nb - 13);
  }
  majVariablesSon(b, m, a);
  canvas.style.visibility = etat.diffusion ? 'hidden' : '';
  c.clearRect(0, 0, w, h);
  const grad = c.createLinearGradient(0, h, 0, 0);
  grad.addColorStop(0, style.getPropertyValue('--spectre-bas').trim() || '#3BFF6B');
  grad.addColorStop(0.6, style.getPropertyValue('--spectre-milieu').trim() || '#F2C14E');
  grad.addColorStop(1, style.getPropertyValue('--spectre-haut').trim() || '#FF5C3A');
  c.fillStyle = grad;
  const larg = w / nb;
  for (let i = 0; i < nb; i++) {
    const hb = Math.max(2, barres[i] * h);
    c.fillRect(i * larg + 1, h - hb, larg - 2, hb);
  }
  requestAnimationFrame(dessinerSpectre);
}

audio.addEventListener('timeupdate', () => {
  const t = Math.floor(audio.currentTime);
  $('#temps').textContent = `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(t % 60).padStart(2, '0')}`;
  if (audio.duration) $('#progression').value = Math.round((audio.currentTime / audio.duration) * 1000);
  if (!NATIF && t >= 8 && !audio.paused) precharger();                  // le titre est lancé pour de bon : on prépare le suivant
  if (!NATIF) verifierFondu();
});
// ---------- Karaoké (18/12) : la voix retirée sur l'appareil qui joue (page, appli Android, ou diffusion) ----------
function basculerKaraoke(v) {
  karaokeVoulu = !!v;
  etat.karaoke = karaokeVoulu;
  $('#paroles-karaoke')?.setAttribute('aria-pressed', String(karaokeVoulu));
  if (NATIF) natif.karaoke(karaokeVoulu);
  else if (karaoke) karaoke.actif = karaokeVoulu;
  if (etat.diffusion) diffusion?.karaoke?.(karaokeVoulu);
  toast(karaokeVoulu ? 'Karaoké : voix retirée — à toi de chanter 🎤' : 'Karaoké terminé : la voix revient');
}
// ---------- Slowed / Nightcore (18/12, « ça rajoute du gadget ») ----------
// Vitesse et hauteur changent ensemble. Pas enregistré : on revient en normal au prochain lancement.
const EFFETS_VITESSE = { normal: 1, slowed: 0.85, nightcore: 1.25 };
let effetVitesse = 'normal';
function choisirVitesse(nom) {
  if (!(nom in EFFETS_VITESSE)) nom = 'normal';
  effetVitesse = nom;
  const r = EFFETS_VITESSE[nom];
  etat.vitesse = r;
  if (etat.diffusion) diffusion?.vitesse?.(r);      // 20/12 : pendant une diffusion, c'est le serveur qui change la vitesse
  if (NATIF) natif.vitesse(r);
  else if ('vitesse' in Object.getPrototypeOf(audio)) audio.vitesse = r;
  else appliquerVitesse([audio.element || audio], r);
  document.querySelectorAll('[data-vitesse]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.vitesse === nom)));
}
document.querySelectorAll('[data-vitesse]').forEach((b) => b.addEventListener('click', () => {
  const nom = b.dataset.vitesse === effetVitesse ? 'normal' : b.dataset.vitesse;
  choisirVitesse(nom);
  toast({ normal: 'Vitesse normale', slowed: 'Slowed : plus lent, plus grave 🐌', nightcore: 'Nightcore : plus vite, plus aigu ⚡' }[nom]);
}));
// ---------- Fondu enchaîné (18/12) : réglage par profil, 0 = sans ----------
const cleFondu = () => `sonowalk.fondu.${etat.profil?.id ?? ''}`;
function reglageFondu() { try { return Math.max(0, Math.min(12, Number(localStorage.getItem(cleFondu())) || 0)); } catch { return 0; } }
function afficherFondu() {
  const champ = $('#fondu'), sortie = $('#fondu-val');
  if (!champ) return;
  if (NATIF) natif.fondu(reglageFondu());        // dans l'appli, c'est elle qui fait le fondu
  champ.value = String(reglageFondu());
  sortie.textContent = reglageFondu() ? `${reglageFondu()} s` : 'non';
}
$('#fondu')?.addEventListener('input', (e) => {
  try { localStorage.setItem(cleFondu(), String(e.target.value)); } catch { /* stockage refusé */ }
  if (NATIF) natif.fondu(Number(e.target.value));
  afficherFondu();
});
let fonduDepuis = null;
function verifierFondu() {
  const duree = reglageFondu();
  const t = etat.file[etat.index];
  if (!duree || !t || fonduDepuis === t || etat.diffusion || etat.repetition === 'un' || audio.paused) return;
  const d = audio.duration;
  if (!isFinite(d) || d < duree * 3 || d - audio.currentTime > duree) return;
  const i = indexSuivant();
  if (!doitFondre(t, etat.file[i], { aleatoire: etat.aleatoire }) || !audio.peutFondre?.()) return;
  fonduDepuis = t;
  if (etat.horsLigne) hl.mettreEnAttente({ type: 'ecoute', id: t.id }); else etat.api?.scrobbler(t.id);   // son « ended » ne viendra pas
  lireIndex(i, { fondu: duree });
}
audio.addEventListener('play', () => {
  $('#lecteur').classList.add('en-lecture');
  $('#bouton-lecture').innerHTML = ICONE_PAUSE;
  $('#bouton-lecture').setAttribute('aria-label', 'Pause');
  $('#mini-lecture').innerHTML = ICONE_PAUSE; $('#mini-lecteur').classList.add('en-lecture');
});
audio.addEventListener('pause', () => {
  $('#lecteur').classList.remove('en-lecture');
  $('#bouton-lecture').innerHTML = ICONE_LECTURE;
  $('#bouton-lecture').setAttribute('aria-label', 'Lecture');
  $('#mini-lecture').innerHTML = ICONE_LECTURE; $('#mini-lecteur').classList.remove('en-lecture');
});
// appli Android : elle enchaîne les titres elle-même ; la page suit et note les écoutes
audio.addEventListener('transition', (e) => { if (etat.file[e.detail] && !etat.diffusion) lireIndex(e.detail, { deNatif: true }); });
audio.addEventListener('fintitre', (e) => {
  const t = etat.file.find((x) => String(x.id) === String(e.detail));
  if (!t || t.radio || !etat.api) return;
  if (etat.horsLigne) hl.mettreEnAttente({ type: 'ecoute', id: t.id }); else etat.api.scrobbler(t.id);
});
audio.addEventListener('erreurtitre', (e) => toast(e.detail || 'Titre illisible : on passe au suivant'));
audio.addEventListener('fileexterne', reprendreFileNative);
// aléatoire activé ou coupé depuis la voiture ou la notification (l'appli l'a déjà fait, on ne fait que l'afficher)
audio.addEventListener('aleatoire', (e) => { etat.aleatoire = !!e.detail; $('[data-action=aleatoire]')?.setAttribute('aria-pressed', String(etat.aleatoire)); });
function reprendreFileNative() {
  const f = audio.fileActuelle?.();
  if (!f) return false;
  etat.file = f.titres.map((x) => { try { return JSON.parse(x.js); } catch { return { id: x.id, title: x.titre, artist: x.artiste, album: x.album, duration: x.duree }; } });
  lireIndex(Math.max(0, Math.min(f.index, etat.file.length - 1)), { deNatif: true });
  return true;
}
audio.addEventListener('ended', () => {
  if (NATIF) return;
  const t = etat.file[etat.index];
  if (t && !t.radio) {
    if (etat.horsLigne) hl.mettreEnAttente({ type: 'ecoute', id: t.id });
    else etat.api.scrobbler(t.id);
  }
  if (etat.repetition === 'un') { audio.currentTime = 0; audio.play().catch(() => {}); return; }
  suivant();
});

// ---------- Playlists & partage ----------
// File venue d'une de ses playlists : « + PLAYLIST » propose de la mettre à jour (07/12)
function sourceDeLaFile() {
  let s = etat.fileSource;
  if (s === undefined) { try { s = JSON.parse(localStorage.getItem('sonowalk.fileSource') || 'null'); } catch { s = null; } }
  return s && s.profil === etat.profil?.id ? s : null;
}
// File lancée avant la mise à jour, reprise après un rechargement… : on cherche parmi ses playlists celle qui lui ressemble
// le plus (au moins la moitié des titres en commun)
async function playlistProche() {
  try {
    const moi = etat.api.auth?.u;
    const l = (await etat.api.playlists()).filter((p) => !p.owner || !moi || p.owner === moi).slice(0, 30);
    const ids = new Set(etat.file.map((t) => t.id));
    let mieux = null, score = 0;
    for (const p of l) {
      const d = await etat.api.playlist(p.id);
      const e = (d.entry || []).map((t) => t.id);
      if (!e.length) continue;
      const communs = e.filter((x) => ids.has(x)).length;
      const s = communs / Math.max(e.length, ids.size);
      if (communs / e.length >= 0.5 && s > score) { score = s; mieux = { id: p.id, nom: d.name || p.name, profil: etat.profil?.id }; }
    }
    return mieux;
  } catch { return null; }
}
async function sauverPlaylist() {
  if (!etat.file.length) return;
  const src = !etat.horsLigne && (sourceDeLaFile() || await playlistProche());
  if (src) {
    const choix = await new Promise((ok) => {
      const zone = document.createElement('div');
      zone.className = 'menu-titre';
      const d = fenetre('Enregistrer la file', zone);
      for (const [nom, classe, v] of [[`Mettre à jour « ${src.nom} »`, 'bouton', 'maj'], ['Nouvelle playlist', 'bouton secondaire', 'nouvelle'], ['Annuler', 'bouton secondaire', null]]) {
        const b = document.createElement('button');
        b.type = 'button'; b.className = classe; b.textContent = nom;
        b.style.cssText = 'display:block;width:100%;margin:.4em 0';
        b.onclick = () => { d.close(); ok(v); };
        zone.append(b);
      }
      d.addEventListener('close', () => ok(null));
    });
    if (!choix) return;
    if (choix === 'maj') {
      try { await etat.api.majPlaylist(src.id, etat.file.map((t) => t.id)); } catch (e) { toast(`Mise à jour impossible : ${e.message}`); return; }
      toast(`Playlist « ${src.nom} » mise à jour`);
      return;
    }
  }
  const nom = prompt('Nom de la playlist ?', `Mix du ${new Date().toLocaleDateString('fr-FR')}`);
  if (!nom) return;
  if (etat.horsLigne) {
    hl.mettreEnAttente({ type: 'playlist', nom, titres: etat.file.map((t) => t.id) });
    toast('Playlist gardée : elle partira au serveur au retour du réseau');
    return;
  }
  await etat.api.creerPlaylist(nom, etat.file.map((t) => t.id));
  toast('Playlist enregistrée');
  // la file correspond maintenant à cette nouvelle playlist : la prochaine fois, on pourra la mettre à jour
  try {
    const l = await etat.api.playlists();
    const p = l.filter((x) => x.name === nom).sort((x, y) => String(y.created || '').localeCompare(String(x.created || '')))[0];
    if (p) { etat.fileSource = { id: p.id, nom, profil: etat.profil?.id }; localStorage.setItem('sonowalk.fileSource', JSON.stringify(etat.fileSource)); }
  } catch { /* rien */ }
}
async function partager() {
  const t = etat.file[etat.index];
  if (!t) return;
  try {
    const url = await etat.api.partager(t.albumId || t.id, `${t.artist} – ${t.album}`);
    if (!url) throw new Error('lien vide');
    if (navigator.share) await navigator.share({ title: t.album, url });
    else { await navigator.clipboard.writeText(url); toast('Lien copié'); }
  } catch {
    toast('Partage impossible (activer le partage dans Navidrome)');
  }
}

// ---------- À upgrader ----------
// « À upgrader » : albums de faible qualité, triés par écoutes ; un adulte note ce qu'il compte en faire
const upg = { albums: [], peut: false, tri: 'ecoutes', filtre: 'a-traiter', montres: 60 };
const STATUTS_UPG = { cd: 'J’ai le CD', acheter: 'À acheter', ok: 'Ça me va' };
async function afficherUpgrade() {
  const zone = $('#contenu-upgrade');
  zone.innerHTML = '<p class="discret">Chargement… (la première fois, une demi-minute)</p>';
  const r = await api('/api/upgrade');
  if (!r.ok) { zone.innerHTML = `<p class="discret">${echapper(r.data.detail || 'Liste indisponible.')}</p>`; return; }
  upg.albums = r.data.albums; upg.peut = r.data.peut_modifier; upg.montres = 60;
  if (!upg.albums.length) { zone.innerHTML = '<p class="discret">Pas encore de rapport : l’analyse de la bibliothèque tourne chaque dimanche.</p>'; return; }
  dessinerUpgrade();
}
function dessinerUpgrade() {
  const zone = $('#contenu-upgrade');
  const compte = (f) => upg.albums.filter((a) => (f === 'a-traiter' ? !a.statut : a.statut === f)).length;
  let liste = upg.albums.filter((a) => (upg.filtre === 'a-traiter' ? !a.statut : a.statut === upg.filtre));
  const tris = { ecoutes: (x, y) => y.ecoutes - x.ecoutes || x.dossier.localeCompare(y.dossier, 'fr'),
    debit: (x, y) => (x.debit || 0) - (y.debit || 0), az: (x, y) => x.dossier.localeCompare(y.dossier, 'fr') };
  liste = liste.sort(tris[upg.tri]);
  const filtres = [['a-traiter', 'À traiter'], ['cd', '💿 J’ai le CD'], ['acheter', '🛒 À acheter'], ['ok', '✓ Ça me va']];
  zone.innerHTML = `<p class="discret">Commence par ce que tu écoutes le plus. Un meilleur fichier (CD extrait en FLAC, achat en sans perte)
    déposé dans « à importer » remplacera l’ancien une fois la musique sur le NAS.</p>
    <nav class="filtres filtres-defile">${filtres.map(([k, n]) => `<button class="puce${upg.filtre === k ? ' actif' : ''}" data-upg-filtre="${k}">${n} (${compte(k)})</button>`).join('')}</nav>
    <div class="upg-tri"><span class="discret petit">${liste.length} album${liste.length > 1 ? 's' : ''}</span>
      <label>Trier par <select data-upg-tri>${[['ecoutes', 'Les plus écoutés'], ['debit', 'Pire qualité'], ['az', 'A → Z']]
    .map(([k, n]) => `<option value="${k}"${upg.tri === k ? ' selected' : ''}>${n}</option>`).join('')}</select></label></div>
    <div class="liste-upgrade"></div>`;
  zone.querySelectorAll('[data-upg-filtre]').forEach((b) => { b.onclick = () => { upg.filtre = b.dataset.upgFiltre; upg.montres = 60; dessinerUpgrade(); }; });
  $('[data-upg-tri]', zone).onchange = (e) => { upg.tri = e.target.value; upg.montres = 60; dessinerUpgrade(); };
  const conteneur = $('.liste-upgrade', zone);
  conteneur.replaceChildren(...liste.slice(0, upg.montres).map(ligneUpgrade));
  if (liste.length > upg.montres) {
    const plus = document.createElement('button');
    plus.className = 'bouton secondaire'; plus.textContent = `Afficher plus (${liste.length - upg.montres} restants)`;
    plus.onclick = () => { upg.montres += 100; dessinerUpgrade(); };
    conteneur.append(plus);
  }
  if (!liste.length) conteneur.innerHTML = '<p class="discret">Rien ici.</p>';
}
function ligneUpgrade(a) {
  const d = document.createElement('div');
  d.className = 'ligne-upgrade';
  d.innerHTML = `<img alt="" width="52" height="52" loading="lazy"><span class="upg-texte"><b></b><small class="discret"></small></span>
    <span class="badge"></span><div class="upg-actions"></div>`;
  const [artiste, ...reste] = a.dossier.split('/');
  poserPochette($('img', d), a.coverArt, 100, a.album || reste.join('/'), a.artiste || artiste);
  $('b', d).textContent = a.dossier;
  $('small', d).textContent = `${a.ecoutes ? `${a.ecoutes} écoute${a.ecoutes > 1 ? 's' : ''} · ` : ''}${a.raisons.join(', ')}`;
  $('.badge', d).textContent = a.categorie === 'faux_sans_perte' ? 'Faux FLAC' : (a.debit ? `${a.debit} kbps` : 'Avec perte');
  if (a.albumId) { $('.upg-texte', d).onclick = () => ouvrirAlbum(a.albumId); $('.upg-texte', d).style.cursor = 'pointer'; }
  const actions = $('.upg-actions', d);
  if (upg.peut) {
    Object.entries({ cd: '💿 J’ai le CD', acheter: '🛒 Acheter', ok: '✓ Ça me va' }).forEach(([k, n]) => {
      const b = document.createElement('button');
      b.className = `upg-action${a.statut === k ? ' actif' : ''}`; b.textContent = n; b.title = STATUTS_UPG[k];
      b.onclick = async () => {
        const statut = a.statut === k ? null : k;
        const r = await api('/api/upgrade/statut', { methode: 'PUT', json: { dossier: a.dossier, statut } });
        if (!r.ok) return toast(r.data.detail || 'Non enregistré.');
        a.statut = statut;
        toast(statut ? `${STATUTS_UPG[statut]} : ${a.dossier}` : 'Remis à traiter');
        dessinerUpgrade();
      };
      actions.append(b);
    });
  }
  if (a.statut === 'acheter' || upg.filtre === 'acheter') {
    const q = encodeURIComponent(`${a.artiste || artiste} ${a.album || reste.join(' ')}`);
    actions.insertAdjacentHTML('beforeend', `<a class="upg-action" href="https://www.qobuz.com/fr-fr/search?q=${q}" target="_blank" rel="noopener">Qobuz ↗</a>
      <a class="upg-action" href="https://bandcamp.com/search?q=${q}" target="_blank" rel="noopener">Bandcamp ↗</a>`);
  }
  return d;
}

// ---------- Divers ----------
let minuterieToast;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg; t.hidden = false;
  clearTimeout(minuterieToast);
  minuterieToast = setTimeout(() => { t.hidden = true; }, 2500);
}

document.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-action], [data-ecran], [data-mix], [data-tri]');
  if (!el) return;
  if (el.dataset.ecran) return afficher(el.dataset.ecran);
  if (el.dataset.mix) return lancerMix(el.dataset.mix);
  if (el.dataset.tri) {
    etat.tri = el.dataset.tri;
    document.querySelectorAll('[data-tri]').forEach((b) => b.classList.toggle('actif', b === el));
    return chargerAlbums();
  }
  const actions = {
    'menu-moi': () => ouvrirMenuMoi(),
    theme: basculerTheme,
    profils: async () => { viderRetour(); sauverReprise(); pauseVoulue(); etat.profil = null; etat.file = []; etat.index = -1; etat.diffusion = null; if (!etat.horsLigne) api('/api/deconnexion', { methode: 'POST' }); await chargerProfils(); afficherProfils(); afficher('profils', { pousser: false }); },
    retour,
    lecteur: () => afficher('lecteur'),
    skins: () => afficher('skins'),
    lecture: basculerLecture,
    suivant,
    precedent,
    aleatoire: () => { etat.aleatoire = !etat.aleatoire; el.setAttribute('aria-pressed', String(etat.aleatoire)); audio.modes?.(etat.aleatoire, etat.repetition); },
    repetition: () => {   // non → toute la file → ce titre → non (comme Winamp)
      etat.repetition = { non: 'tout', tout: 'un', un: 'non' }[etat.repetition || 'non'];
      el.dataset.mode = etat.repetition;
      audio.modes?.(etat.aleatoire, etat.repetition);
      el.setAttribute('aria-pressed', String(etat.repetition !== 'non'));
      el.setAttribute('aria-label', `Répétition : ${{ non: 'non', tout: 'toute la file', un: 'ce titre' }[etat.repetition]}`);
      toast({ non: 'Répétition désactivée', tout: 'Répéter toute la file', un: 'Répéter ce titre' }[etat.repetition]);
    },
    egaliseur: () => { const z = $('#egaliseur'); z.hidden = !z.hidden; el.setAttribute('aria-pressed', String(!z.hidden)); },
    paroles: () => { el.setAttribute('aria-pressed', String(parolesUi.basculer())); },
    karaoke: () => basculerKaraoke(!karaokeVoulu),
    'sauver-playlist': sauverPlaylist,
    partager: () => { document.querySelector('dialog.fenetre')?.close(); partager(); },
    diffuser: () => (etat.profil?.local ? toast('Diffuser demande un serveur SonoWalk.') : etat.horsLigne ? toast('Diffuser demande le réseau de la maison.') : diffusion?.ouvrir()),
    radio: () => {
      document.querySelector('dialog.fenetre')?.close();
      const t = etat.file[etat.index];
      if (t) lancerRadio(t); else toast('Lance d’abord un titre.');
    },
    'garder-file': async () => {
      document.querySelector('dialog.fenetre')?.close();
      if (!etat.file.length) return toast('La file est vide.');
      if (etat.horsLigne) return toast('Il faut le réseau pour télécharger.');
      const nom = `File du ${new Date().toLocaleDateString('fr-FR')} ${new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })}`;
      try { await hl.garder({ type: 'file', id: `file-${Date.now()}`, nom, artiste: `${etat.file.length} titres`, titres: etat.file }); toast('Téléchargement de la file lancé'); }
      catch (err) { toast(err.message); }
    },
    revenir: () => diffusion?.revenir(),
    'reprendre-ici': reprendreIci,
    'reprise-non': () => { $('#bandeau-reprise').hidden = true; repriseProposee = null; },
    'jam-non': () => { const b = $('#bandeau-jam'); b.hidden = true; b.dataset.vu = jams[0]?.proprio || ''; },
    plus: () => {
      const d = document.createElement('dialog'); d.className = 'fenetre';
      d.innerHTML = '<div class="fenetre-corps"><h2>File d’attente</h2><div class="rangee" style="justify-content:flex-start">'
        + '<button type="button" class="bouton secondaire" data-action="radio">Radio à partir du titre en cours</button>'
        + '<button type="button" class="bouton secondaire" data-action="garder-file">Garder la file hors ligne</button>'
        + '<button type="button" class="bouton secondaire" data-action="partager">Partager un lien d’écoute</button>'
        + '<button type="button" class="bouton secondaire" data-fermer>Fermer</button></div></div>';
      document.body.append(d); d.addEventListener('close', () => d.remove());
      d.querySelector('[data-fermer]').onclick = () => d.close(); d.showModal();
    },
  };
  actions_profils = actions.profils;
  actions[el.dataset.action]?.();
});
$('#recherche').addEventListener('input', (e) => rechercher(e.target.value));
$('#progression').addEventListener('change', (e) => {
  if (etat.diffusion?.duree) diffusion.commande('aller', (e.target.value / 1000) * etat.diffusion.duree);
});
$('#progression').addEventListener('input', (e) => {
  if (etat.diffusion) return;
  if (audio.duration) audio.currentTime = (e.target.value / 1000) * audio.duration;
});
$('#volume').addEventListener('input', (e) => {
  if (!etat.diffusion) { audio.volume = e.target.value / 100; return; }
  clearTimeout(minuterieVolumeDiffusion.t);
  minuterieVolumeDiffusion.t = setTimeout(() => diffusion.commande('volume', e.target.value / 100), 250);
});
if ('mediaSession' in navigator) {
  navigator.mediaSession.setActionHandler('nexttrack', suivant);
  navigator.mediaSession.setActionHandler('previoustrack', precedent);
  // boutons lecture / pause de l'écran verrouillé et du casque (17/12)
  try {
    navigator.mediaSession.setActionHandler('play', () => { if (!etat.diffusion) audio.play().catch(() => {}); });
    navigator.mediaSession.setActionHandler('pause', () => { if (!etat.diffusion) pauseVoulue(); });
  } catch { /* navigateur sans ces actions */ }
  audio.addEventListener('play', () => { navigator.mediaSession.playbackState = 'playing'; });
  audio.addEventListener('pause', () => { navigator.mediaSession.playbackState = 'paused'; });
}

// ---------- Réseau / hors ligne ----------
async function verifierReseau() {
  if (etat.profil?.local) return true;
  let ok = false;
  try {
    const c = new AbortController(); const m = setTimeout(() => c.abort(), 4000);
    ok = (await fetch('/api/profils', { cache: 'no-store', signal: c.signal })).ok;
    clearTimeout(m);
  } catch { ok = false; }
  const avant = etat.horsLigne;
  etat.horsLigne = !ok;
  if (avant !== etat.horsLigne) {
    majBandeauHorsLigne();
    if (etat.profil) {
      if (!etat.horsLigne) {
        toast('De retour sur le réseau de la maison');
        hl.envoyerAttente();
        if (!diffusion) diffusion = initDiffusion({ etat, audio, toast, apresChangement: majDiffusion });
      } else toast('Plus de réseau : ta musique hors ligne prend le relais');
      if (!$('#ecran-biblio').hidden) chargerAlbums();
    }
  }
  return ok;
}
function majBandeauHorsLigne() {
  document.body.classList.toggle('hors-ligne', etat.horsLigne);
  $('#bandeau-hors-ligne').hidden = !etat.horsLigne;
}
window.addEventListener('online', verifierReseau);
window.addEventListener('offline', verifierReseau);
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') verifierReseau(); });
// passer de la 4G au wifi de la maison ne déclenche ni « online » ni « offline » : l'appli restait hors ligne (28/11/2026).
// On regarde donc aussi les changements de connexion, et toutes les 15 s tant qu'on est hors ligne.
navigator.connection?.addEventListener?.('change', verifierReseau);
setInterval(() => { if (etat.horsLigne && document.visibilityState === 'visible') verifierReseau(); }, 15000);

const mo = (o) => (o >= 1e9 ? `${(o / 1e9).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Go` : `${Math.round(o / 1e6)} Mo`);
async function afficherHorsLigne() {
  const zone = $('#contenu-hors-ligne');
  const p = await hl.place();
  const cols = await hl.collections();
  const pct = p.limite ? Math.min(100, Math.round((p.profil / p.limite) * 100)) : 100;
  zone.innerHTML = `<section class="hl-carte">
      <div class="hl-chiffres"><b>${mo(p.profil)}</b><span>sur ${p.limite ? mo(p.limite) : '0 Mo'}</span></div>
      <div class="hl-jauge"><i style="width:${pct}%"></i></div>
      <p class="discret petit">Place de ${echapper(etat.profil.nom)} (réglée dans Gérer)${p.libre !== null ? ` · ${mo(p.libre)} libres sur le téléphone` : ''}</p>
    </section>
    <section><h2>Qualité des téléchargements</h2><div class="hl-qualites">${Object.entries(QUALITES_COURTES)
    .map(([k, [n, d]]) => `<button class="hl-q${k === hl.qualite ? ' actif' : ''}" data-q="${k}" aria-pressed="${k === hl.qualite}"><b>${n}</b><small>${d}</small></button>`).join('')}</div></section>
    <p class="discret" id="hl-cours"></p><p class="discret" id="hl-attente"></p><div class="hl-liste"></div>`;
  const carteFile = NATIF ? carteFileGardee() : null;
  if (carteFile) zone.querySelector('.hl-carte').after(carteFile);
  zone.querySelectorAll('[data-q]').forEach((b) => {
    b.onclick = () => {
      hl.qualite = b.dataset.q;
      zone.querySelectorAll('[data-q]').forEach((x) => { x.classList.toggle('actif', x === b); x.setAttribute('aria-pressed', String(x === b)); });
      toast('Qualité enregistrée pour les prochains téléchargements');
    };
  });
  const n = hl.nombreEnAttente();
  $('#hl-attente').textContent = n ? `${n} écoute(s) ou playlist(s) attendent le réseau de la maison.` : '';
  if (hl.enCours) $('#hl-cours').textContent = `Téléchargement : ${hl.enCours.nom} — ${hl.enCours.fait}/${hl.enCours.total}${hl.enCours.erreur ? ` (${hl.enCours.erreur})` : ''}`;
  $('.hl-liste', zone).replaceChildren(...cols.map((c) => {
    const l = document.createElement('div');
    l.className = 'hl-ligne';
    l.innerHTML = '<img alt="" width="48" height="48"><span><b></b><small></small></span><button class="bouton secondaire petit">Retirer</button>';
    poserPochette(l.querySelector('img'), c.coverArt, 300, c.nom, c.artiste);
    l.querySelector('b').textContent = c.nom;
    l.querySelector('small').textContent = `${c.artiste ? `${c.artiste} · ` : ''}${c.titres.length}/${(c.prevus || c.titres).length} titres`;
    l.querySelector('span').onclick = () => ouvrirAlbumOuFile(c);
    l.querySelector('button').onclick = async () => { if (confirm(`Retirer « ${c.nom} » du téléphone ?`)) { await hl.oublier(c.id); afficherHorsLigne(); } };
    return l;
  }));
  if (cols.length) {
    zone.insertAdjacentHTML('beforeend', '<p class="discret petit">Pour garder un album : ouvre-le et touche « Hors ligne ». Pour garder la file d’attente : bouton ⋯ du lecteur.</p>');
  } else {
    $('.hl-liste', zone).innerHTML = `<div class="hl-vide">${ILLU_HORS_LIGNE}<h3>Aucun morceau hors ligne</h3>
      <p>Rien de gardé sur ce téléphone pour l’instant. Pour écouter sans connexion, ouvre un album et touche « Hors ligne », ou utilise le menu ⋯ du lecteur.</p>
      <button class="bouton accent" data-hl-biblio>Parcourir la bibliothèque</button></div>`;
    $('[data-hl-biblio]', zone).onclick = () => afficher('biblio');
  }
}
const QUALITES_COURTES = { leger: ['Éco', 'MP3 192 kbps · ~1,5 Mo/min'], bon: ['Bonne', 'MP3 320 kbps · ~2,4 Mo/min'], original: ['Originale', 'FLAC si dispo · lourd'] };
const ILLU_HORS_LIGNE = `<svg class="hl-illu" viewBox="0 0 200 140" aria-hidden="true">
  <path d="M52 112a27 27 0 0 1-5-53.6A40 40 0 0 1 124 42a31 31 0 0 1 30 30.5A20 20 0 0 1 150 112z" fill="var(--surface)" stroke="var(--bord)" stroke-width="3"/>
  <rect x="80" y="46" width="40" height="68" rx="8" fill="var(--fond)" stroke="var(--texte)" stroke-width="3"/>
  <path d="M103 64v20M103 64l8 3" stroke="var(--accent-fond)" stroke-width="4" stroke-linecap="round" fill="none"/>
  <circle cx="97" cy="85" r="6" fill="var(--accent-fond)"/>
  <path d="M142 40v14M152 36v14M142 40l10-4" stroke="var(--texte)" stroke-width="2.5" stroke-linecap="round" fill="none"/>
  <circle cx="139" cy="55" r="4" fill="var(--texte)"/><circle cx="149" cy="51" r="4" fill="var(--texte)"/>
  <circle cx="130" cy="106" r="14" fill="var(--accent)"/>
  <path d="M130 99v12M125 106l5 5 5-5" stroke="#FFFFFF" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
async function ouvrirAlbumOuFile(c) {
  if (c.type === 'album') return ouvrirAlbum(c.id);
  const titres = await hl.titresDe(c);
  if (titres.length) lireFile(titres, 0);
}
hl.surChangement(() => { if (!$('#ecran-hors-ligne').hidden) afficherHorsLigne(); });
// Téléchargement de la file en cours : une barre sous « File d'attente » (et la ligne d'état de l'écran Hors ligne)
function majProgression(c) {
  let z = $('#hl-file-progression');
  if (!z) {
    z = document.createElement('div');
    z.id = 'hl-file-progression';
    z.innerHTML = '<span></span><i><b></b></i>';
    $('#file-attente').before(z);
  }
  if (c) {
    const total = c.total || 1, part = Math.min(1, (c.fait + (c.pct || 0)) / total);
    const texte = `${c.cle?.endsWith('|file-en-cours') ? 'File gardée sur le téléphone' : `Téléchargement : ${c.nom}`} · ${c.fait}/${total}${c.enPause ? ' · en pause, priorité à l’écoute' : c.titre ? ` · ${c.titre} ${Math.round((c.pct || 0) * 100)} %` : ''}`;
    z.querySelector('span').textContent = texte;
    z.querySelector('b').style.width = `${Math.round(part * 100)}%`;
    z.hidden = false;
    z.classList.remove('fini');
    z.classList.toggle('pause', !!c.enPause);
    const ligne = $('#hl-cours');
    if (ligne && !$('#ecran-hors-ligne').hidden) ligne.textContent = texte;
  } else if (!z.hidden) {
    z.querySelector('span').textContent = '✓ File gardée sur le téléphone : la musique continue même si le serveur coupe';
    z.querySelector('b').style.width = '100%';
    z.classList.add('fini');
    clearTimeout(majProgression.t);
    majProgression.t = setTimeout(() => { z.hidden = true; }, 5000);
  }
  if (!c || c.pct === 0) afficherFileGardes();
}
function afficherFileGardes() {
  hl.idsGardes().then((g) => document.querySelectorAll('#file-attente li').forEach((li, i) => li.classList.toggle('garde', g.has(etat.file[i]?.id)))).catch(() => {});
}
if (!NATIF) hl.surProgression(majProgression);
// Priorité à l'écoute (03/12) : le téléchargement de la file attend quand le titre en cours a moins de 20 s d'avance
// chargée, et pendant 20 s après une saccade (le lecteur attend des données).
let ecouteFragileJusqua = 0;
audio.addEventListener('waiting', () => { ecouteFragileJusqua = Date.now() + 20000; });

// ---------- Reprise après coupure réseau (08/12) ----------
// En 5G/VPN, un trou réseau arrêtait net le titre en cours. Maintenant : si le titre est déjà téléchargé
// sur le téléphone, on bascule sur cette copie à la même seconde ; sinon on réessaie le flux (5 fois max).
const reprise = { id: null, essais: 0, pos: 0, attente: null };
audio.addEventListener('timeupdate', () => {
  const t = etat.file[etat.index];
  if (t && audio.currentTime > 0) { if (reprise.id !== t.id) { reprise.id = t.id; reprise.essais = 0; } reprise.pos = audio.currentTime; }
});
async function reprendreApresCoupure({ localSeulement = false } = {}) {
  if (NATIF || etat.diffusion) return;
  const t = etat.file[etat.index];
  if (!t || t.radio) return;
  if (reprise.id !== t.id) { reprise.id = t.id; reprise.essais = 0; reprise.pos = 0; }
  const local = await hl.source(t.id).catch(() => null);
  if (etat.file[etat.index] !== t) return;
  if (local && audio.src === local) return;                      // déjà sur la copie du téléphone
  if (!local && localSeulement) return;
  if (!local) {
    if (reprise.essais >= 5) { toast('Réseau coupé : touche ▶ pour reprendre'); return; }
    reprise.essais += 1;
    await new Promise((r) => setTimeout(r, 2000 * reprise.essais));
    if (etat.file[etat.index] !== t) return;
  }
  const pos = reprise.pos;
  audio.src = local || etat.api.flux(t.id, t.suffix);
  if (pos) audio.addEventListener('loadedmetadata', () => { audio.currentTime = pos; }, { once: true });
  audio.play().catch(() => {});
  if (local) toast('Réseau coupé : la musique continue depuis le téléphone');
}
audio.addEventListener('error', () => reprendreApresCoupure());
audio.addEventListener('play', () => { if (!NATIF) veutJouer = true; });
audio.addEventListener('pause', () => {
  if (NATIF || !veutJouer || etat.diffusion || audio.ended) return;
  clearTimeout(reprise.gardien);
  reprise.gardien = setTimeout(() => {
    if (!veutJouer || !audio.paused || etat.diffusion || etat.index < 0) return;
    audio.play().catch(() => reprendreApresCoupure());
  }, 1500);
});
// casque débranché : Chrome met en pause exprès (on ne relance pas, comme une vraie pause)
navigator.mediaDevices?.addEventListener?.('devicechange', () => { if (audio.paused) veutJouer = false; });
// Le réseau peut aussi « geler » sans erreur : après 8 s d'attente, on passe sur la copie téléchargée si elle existe.
audio.addEventListener('waiting', () => {
  clearTimeout(reprise.attente);
  const avant = audio.currentTime;
  reprise.attente = setTimeout(() => { if (!audio.paused && audio.currentTime === avant) reprendreApresCoupure(); }, 8000);
});
audio.addEventListener('playing', () => clearTimeout(reprise.attente));
hl.priorite = () => {
  if (NATIF || audio.paused || audio.estDirect) return false;
  if (Date.now() < ecouteFragileJusqua) return true;
  const el = audio.element || audio;
  if (!isFinite(el.duration) || !el.buffered) return false;
  let fin = 0;
  for (let i = 0; i < el.buffered.length; i++) if (el.buffered.start(i) <= el.currentTime + 1) fin = Math.max(fin, el.buffered.end(i));
  return fin < el.duration - 1 && fin - el.currentTime < 20;
};

if (!NATIF && 'serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => { /* certificat non reconnu, navigation privée… */ });

// ---------- Démarrage ----------
appliquerTheme('clair');
construireEq(); afficherEq();
await chargerSkins();
appliquerSkin('retro-99');
lancerBoucleSon();
if (NATIF && !natif.serveur()) {
  // appli Android sans serveur : la musique du téléphone (ou le choix, au premier lancement)
  if (localStorage.getItem('sonowalk.android.source') === 'telephone') await ouvrirTelephone();
  if (!etat.profil) {
    afficherBienvenue({ telephone: ouvrirTelephone, serveur: () => demanderServeur({ fenetre, toast }) });
    afficher('profils', { pousser: false });
  }
} else await demarrerAvecServeur();
async function demarrerAvecServeur() {
const infos = await chargerProfils();
etat.horsLigne = !!infos?.horsLigne;
majBandeauHorsLigne();
afficherProfils();
afficher('profils', { pousser: false });
if (NATIF && localStorage.getItem('sonowalk.android.source') === 'telephone') {
  await ouvrirTelephone();
} else if (etat.horsLigne) {                       // sans réseau : on rouvre le dernier profil ouvert sur ce téléphone
  const s = sessionsGardees()[localStorage.getItem('sonowalk.dernier-profil')];
  if (s) ouvrirProfil(s);
} else if (infos && !infos.installe) {
  await installation(toast);
  await chargerProfils(); afficherProfils();
  gerer(toast, async () => { await chargerProfils(); afficherProfils(); });
} else {
  const moi = await api('/api/moi');          // toujours connecté (cookie) : on reprend directement
  if (moi.ok) ouvrirProfil(moi.data);
}
}
