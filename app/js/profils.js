// SonoWalk — profils gardés sur le serveur (/api) : codes, première installation, Gérer.
// Chaque profil a son compte Navidrome, créé par le serveur ; la page ne reçoit qu'un jeton Subsonic.

import { peindreAvatar, choixAvatar } from './avatar.js';

const $ = (sel, racine = document) => racine.querySelector(sel);
export const COULEURS = ['#FF8A3D', '#F2C14E', '#7FD1B9', '#4FB3FF', '#FF8FB1', '#B8E05A', '#C9C3B8', '#A78BFA'];

// Code image des enfants : 9 dessins simples (même principe que Retro Home)
const ic = (corps) => `<svg viewBox="0 0 48 48" aria-hidden="true" style="stroke:none">${corps}</svg>`;
export const IMAGES = [
  ic('<path d="M24 42C9 32 4 24 4 16a10 10 0 0 1 20-4 10 10 0 0 1 20 4c0 8-5 16-20 26z" fill="#ef4444"/>'),
  ic('<path d="M24 3l6.2 13.4 14.6 1.6-10.9 9.8 3.1 14.4L24 34.8 11 42.2l3.1-14.4L3.2 18l14.6-1.6z" fill="#facc15"/>'),
  ic('<circle cx="24" cy="24" r="10" fill="#fb923c"/><g stroke="#fb923c" stroke-width="4" stroke-linecap="round"><path d="M24 3v6M24 39v6M3 24h6M39 24h6M9 9l4 4M35 35l4 4M39 9l-4 4M13 35l-4 4"/></g>'),
  ic('<path d="M31 5a19 19 0 1 0 12 30A16 16 0 0 1 31 5z" fill="#eab308"/>'),
  ic('<path d="M13 38a9 9 0 0 1-1-18 12 12 0 0 1 23-2 10 10 0 0 1 1 20z" fill="#60a5fa"/>'),
  ic('<g fill="#f472b6"><circle cx="24" cy="12" r="8"/><circle cx="35" cy="21" r="8"/><circle cx="31" cy="34" r="8"/><circle cx="17" cy="34" r="8"/><circle cx="13" cy="21" r="8"/></g><circle cx="24" cy="24" r="6" fill="#fde047"/>'),
  ic('<path d="M24 4 40 30H8z" fill="#22c55e"/><path d="M24 14 42 38H6z" fill="#16a34a"/><rect x="20" y="37" width="8" height="8" rx="1" fill="#92400e"/>'),
  ic('<ellipse cx="21" cy="24" rx="15" ry="10" fill="#2dd4bf"/><path d="M34 24 45 14v20z" fill="#14b8a6"/><circle cx="13" cy="21" r="2.4" fill="#17161A"/>'),
  ic('<path d="M24 5 44 22H4z" fill="#f87171"/><rect x="9" y="21" width="30" height="22" fill="#d6d3d1"/><rect x="20" y="29" width="8" height="14" fill="#a16207"/>'),
];
const NOMS_IMAGES = ['cœur', 'étoile', 'soleil', 'lune', 'nuage', 'fleur', 'sapin', 'poisson', 'maison'];

export async function api(url, { methode = 'GET', json } = {}) {
  const o = { method: methode, credentials: 'same-origin' };
  if (json !== undefined) { o.body = JSON.stringify(json); o.headers = { 'Content-Type': 'application/json' }; }
  let r;
  try { r = await fetch(url, o); } catch { return { ok: false, status: 0, data: { detail: 'Le serveur ne répond pas.' } }; }
  const data = await r.json().catch(() => ({}));
  return { ok: r.ok, status: r.status, data };
}

// ---------- Fenêtres ----------
// L'appli peut se faire prévenir à chaque fenêtre ouverte (touche retour du téléphone : voir app.js)
let surFenetre = null;
export function quandFenetre(f) { surFenetre = f; }

export function fenetre(titre, contenu) {
  const d = document.createElement('dialog');
  d.className = 'fenetre';
  // pas de <form method="dialog"> ici : sur téléphone, la touche Entrée du clavier fermait la fenêtre sans enregistrer
  d.innerHTML = `<div class="fenetre-corps"><h2></h2><div class="fenetre-contenu"></div></div>`;
  $('h2', d).textContent = titre;
  $('.fenetre-contenu', d).append(...[].concat(contenu));
  document.body.append(d);
  d.addEventListener('close', () => d.remove());
  d.showModal();
  surFenetre?.(d);
  return d;
}
export const el = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; };

// Code à 4 chiffres. `verifier(code)` renvoie {ok} ou {erreur} ; sans `verifier`, on choisit un code (2 fois).
export function demanderCode({ titre, texte, verifier, oubli, empreinte }) {
  return new Promise((resoudre) => {
    let saisie = '', premier = null, occupe = false;
    const zone = el(`<div class="code">
      <p class="discret"></p><div class="points"><span></span><span></span><span></span><span></span></div>
      <div class="pave"></div><p class="erreur" role="alert"></p>
      <div class="rangee"><button type="button" class="bouton" data-empreinte hidden>👆 Empreinte</button>
      <button type="button" class="bouton secondaire" data-oubli hidden>Code oublié ?</button>
      <button type="button" class="bouton secondaire" data-annuler>Annuler</button></div></div>`);
    $('p', zone).textContent = texte || '';
    const d = fenetre(titre, zone);
    const dessiner = () => zone.querySelectorAll('.points span').forEach((s, i) => s.classList.toggle('plein', i < saisie.length));
    const echec = (m) => { $('.erreur', zone).textContent = m; setTimeout(() => { saisie = ''; dessiner(); }, 350); };
    const touche = async (k) => {
      if (occupe) return;
      if (k === 'del') { saisie = saisie.slice(0, -1); dessiner(); return; }
      if (saisie.length >= 4) return;
      saisie += k; dessiner();
      if (saisie.length < 4) return;
      if (verifier) {
        occupe = true; const r = await verifier(saisie); occupe = false;
        if (r && r.ok) { d.close(); resoudre({ code: saisie, resultat: r.ok }); } else echec((r && r.erreur) || 'Code incorrect');
      } else if (premier === null) {
        premier = saisie; saisie = ''; dessiner(); $('p', zone).textContent = 'Tape le même code une deuxième fois.'; $('.erreur', zone).textContent = '';
      } else if (saisie === premier) { d.close(); resoudre({ code: saisie }); }
      else { premier = null; echec('Les deux codes sont différents, on recommence.'); $('p', zone).textContent = texte || ''; }
    };
    $('.pave', zone).append(...['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0', 'del'].map((k) => {
      if (!k) return document.createElement('span');
      const b = el(`<button type="button" class="touche">${k === 'del' ? '⌫' : k}</button>`);
      if (k === 'del') b.setAttribute('aria-label', 'Effacer');
      b.onclick = () => touche(k);
      return b;
    }));
    const clavier = (e) => { if (/^[0-9]$/.test(e.key)) touche(e.key); else if (e.key === 'Backspace') touche('del'); };
    document.addEventListener('keydown', clavier);
    d.addEventListener('close', () => { document.removeEventListener('keydown', clavier); resoudre(null); });
    $('[data-annuler]', zone).onclick = () => d.close();
    if (oubli) { const b = $('[data-oubli]', zone); b.hidden = false; b.onclick = () => { d.close(); oubli(); }; }
    if (empreinte) {
      const b = $('[data-empreinte]', zone);
      const essayer = async () => {
        if (occupe) return;
        occupe = true; const r = await empreinte(); occupe = false;
        if (r && r.ok) { d.close(); resoudre({ code: null, resultat: r.ok }); }
        else if (r && r.erreur) $('.erreur', zone).textContent = r.erreur;
      };
      b.hidden = false; b.onclick = essayer;
      setTimeout(essayer, 250);   // proposée d'emblée ; « Code » dans la fenêtre d'Android revient au pavé
    }
  });
}

// Code image : 3 dessins parmi 9
export function demanderImages({ titre, texte, verifier }) {
  return new Promise((resoudre) => {
    let saisie = [];
    const zone = el(`<div class="code"><p class="discret"></p><div class="cases"><span></span><span></span><span></span></div>
      <div class="grille-images"></div><p class="erreur" role="alert"></p>
      <div class="rangee"><button type="button" class="bouton secondaire" data-effacer>Effacer</button>
      <button type="button" class="bouton secondaire" data-annuler>Annuler</button></div></div>`);
    $('p', zone).textContent = texte || '';
    const d = fenetre(titre, zone);
    const dessiner = () => zone.querySelectorAll('.cases span').forEach((s, i) => { s.innerHTML = saisie[i] != null ? IMAGES[saisie[i]] : ''; });
    $('.grille-images', zone).append(...IMAGES.map((svg, i) => {
      const b = el(`<button type="button" class="touche-image" aria-label="${NOMS_IMAGES[i]}">${svg}</button>`);
      b.onclick = async () => {
        if (saisie.length >= 3) return;
        saisie.push(i); dessiner();
        if (saisie.length < 3) return;
        const code = [...saisie];
        if (!verifier) { d.close(); resoudre({ code }); return; }
        const r = await verifier(code);
        if (r && r.ok) { d.close(); resoudre({ code, resultat: r.ok }); return; }
        $('.erreur', zone).textContent = (r && r.erreur) || 'Oups, ce n’est pas ça. Réessaie !';
        setTimeout(() => { saisie = []; dessiner(); }, 450);
      };
      return b;
    }));
    $('[data-effacer]', zone).onclick = () => { saisie.pop(); dessiner(); };
    $('[data-annuler]', zone).onclick = () => d.close();
    d.addEventListener('close', () => resoudre(null));
  });
}

export function montrerCle(cle) {
  return new Promise((resoudre) => {
    const zone = el(`<div class="code"><p class="discret">Voici la <b>clé de secours</b> : elle permet de remettre un code adulte oublié.
      Note-la et range-la à part (dans ton gestionnaire de mots de passe par exemple) : elle ne sera plus jamais affichée.</p>
      <div class="cle"></div><label class="coche"><input type="checkbox"> J’ai noté la clé de secours</label>
      <button type="button" class="bouton" disabled>Continuer</button></div>`);
    $('.cle', zone).textContent = cle;
    const d = fenetre('Clé de secours', zone);
    d.addEventListener('cancel', (e) => e.preventDefault());
    $('input', zone).onchange = (e) => { $('button', zone).disabled = !e.target.checked; };
    $('button', zone).onclick = () => { d.close(); resoudre(); };
  });
}

// ---------- Première installation ----------
export function installation(toast, avecAdmin = false) {
  return new Promise((resoudre) => {
    // Installation neuve : SonoWalk crée lui-même l'administrateur de Navidrome, il n'y a que le prénom et le code à donner.
    // Si un Navidrome existait déjà avec son administrateur, ses identifiants sont demandés une fois (puis pas gardés).
    const zone = el(`<form class="formulaire" novalidate>
      <p class="discret">Première mise en route : ton prénom, puis ton code à 4 chiffres. C’est tout.</p>
      <label>Ton prénom<input name="nom" required autocomplete="off" maxlength="30"></label>
      <div class="admin-navidrome"${avecAdmin ? '' : ' hidden'}>
        <p class="discret">Ton Navidrome a déjà un administrateur. SonoWalk en a besoin une seule fois pour créer son propre compte,
        puis ce mot de passe n’est pas gardé.</p>
        <label>Administrateur Navidrome<input name="nd_utilisateur" autocomplete="username"></label>
        <label>Mot de passe Navidrome<input name="nd_mot_de_passe" type="password" autocomplete="current-password"></label>
      </div>
      <button type="submit" class="bouton">Choisir mon code</button><p class="erreur" role="alert"></p></form>`);
    const d = fenetre('Bienvenue dans SonoWalk', zone);
    d.addEventListener('cancel', (e) => e.preventDefault());
    zone.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const f = Object.fromEntries(new FormData(zone));
      if (!f.nom.trim() || (avecAdmin && (!f.nd_utilisateur || !f.nd_mot_de_passe))) { $('.erreur', zone).textContent = 'Tous les champs sont nécessaires.'; return; }
      if (!avecAdmin) { delete f.nd_utilisateur; delete f.nd_mot_de_passe; }
      d.close();
      const choix = await demanderCode({ titre: 'Ton code', texte: `Choisis le code à 4 chiffres de ${f.nom.trim()}. Il protège l’espace Gérer.` });
      if (!choix) { resoudre(installation(toast, avecAdmin)); return; }
      const r = await api('/api/installation', { methode: 'POST', json: { ...f, nom: f.nom.trim(), pin: choix.code } });
      if (!r.ok && r.data.admin_requis) { toast(r.data.detail); resoudre(installation(toast, true)); return; }
      if (!r.ok) { toast(r.data.detail || 'Installation impossible.'); resoudre(installation(toast, avecAdmin)); return; }
      await montrerCle(r.data.cle_secours);
      resoudre(r.data);
    });
  });
}

// ---------- Code oublié ----------
export function codeOublie(profil, toast) {
  const zone = el(`<form class="formulaire"><p class="discret"></p>
    <label>Clé de secours<input name="cle" autocomplete="off" spellcheck="false" autocapitalize="characters" placeholder="XXXX-XXXX-XXXX-XXXX"></label>
    <button class="bouton" type="submit">Continuer</button>
    <p class="discret petit">Clé perdue ? Sur le serveur : <code>docker exec -it sonowalk-api python -m app.outils reset-code "${profil.nom.replace(/"/g, '')}" 1234</code> pose un code provisoire.</p></form>`);
  $('p', zone).textContent = `Tape la clé de secours notée à l’installation, puis ${profil.nom} choisira un nouveau code.`;
  const d = fenetre('Code oublié', zone);
  zone.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const cle = new FormData(zone).get('cle').trim();
    if (!cle) return;
    d.close();
    const choix = await demanderCode({ titre: 'Nouveau code', texte: `Choisis le nouveau code de ${profil.nom}.` });
    if (!choix) return;
    const r = await api('/api/pin/secours', { methode: 'POST', json: { profil: profil.id, cle, nouveau: choix.code } });
    toast(r.ok ? `Nouveau code enregistré pour ${profil.nom}.` : (r.data.detail || 'Clé de secours refusée.'));
  });
}

// ---------- Gérer ----------
export async function gerer(toast, apres) {
  const r = await api('/api/gerer/profils');
  if (!r.ok) { toast(r.data.detail || 'Accès refusé.'); return; }
  let brouillon = r.data.profils.map((p) => ({ ...p }));
  const zone = el(`<div class="gerer"><div class="maj-banniere" data-maj hidden></div><p class="discret">Chaque profil a son compte Navidrome (créé automatiquement), ses playlists,
    son thème et son skin, sur tous les appareils. Les enfants peuvent avoir un code image, ou aucun code.</p>
    <div class="liste-gerer grille-profils"></div>
    <p class="discret">Touche une personne pour ouvrir sa fiche. Les changements sont pris en compte avec « Enregistrer ».</p>
    <details class="gerer-diffusion"><summary><span>Sécurité</span></summary>
      <p class="discret">La clé de secours permet de retrouver l’accès si tous les codes adultes sont oubliés.</p>
      <div class="rangee"><button type="button" class="bouton secondaire petit" data-cle>Nouvelle clé de secours</button></div></details>
    <details class="gerer-diffusion"><summary><span>Home Assistant</span><i class="etat-section" data-ha-etat>…</i></summary>
      <p class="discret">Pour lister les enceintes et télés connues de Home Assistant dans « Diffuser ».
      Jeton : profil Home Assistant → Sécurité → Jetons d’accès longue durée.</p>
      <input data-ha-url type="url" placeholder="http://10.0.0.x:8123" aria-label="Adresse de Home Assistant" autocomplete="off">
      <input data-ha-jeton type="password" placeholder="Jeton d’accès longue durée" aria-label="Jeton Home Assistant" autocomplete="off">
      <div class="rangee"><button type="button" class="bouton secondaire petit" data-ha-effacer>Délier</button>
      <button type="button" class="bouton petit" data-ha-ok>Relier</button></div></details>
    <details class="gerer-rip gerer-diffusion"><summary><span>Rip des CD — Windows</span></summary>
      <p class="discret">SonoWalk Rip : une petite appli près de l’horloge du PC. Un CD audio inséré est rippé en FLAC
      (titres et pochette MusicBrainz, vérification AccurateRip), déposé sur le NAS, puis éjecté.</p>
      <div class="rangee"><a class="bouton petit" href="/telecharger/SonoWalk-Rip.exe" download>Télécharger SonoWalk Rip · 76 Mo</a></div></details>
    <div class="rangee pied-fenetre"><button type="button" class="bouton secondaire" data-fermer>Fermer</button>
    <button type="button" class="bouton" data-enregistrer>Enregistrer</button></div></div>`);
  // pastille d'état dans le titre « Diffusion » : on sait si Home Assistant est relié sans ouvrir la section
  const etatHa = (h) => {
    const b = $('[data-ha-etat]', zone);
    const ok = !!(h && h.url && h.jeton_enregistre);
    b.textContent = ok ? 'Relié' : 'Non relié';
    b.classList.toggle('ok', ok);
  };
  const d = fenetre('Gérer les profils', zone);
  montrerMaj($('[data-maj]', zone));
  api('/api/gerer/diffusion').then((h) => {
    if (!h.ok) return;
    $('[data-ha-url]', zone).value = h.data.url || '';
    $('[data-ha-jeton]', zone).placeholder = h.data.jeton_enregistre ? 'Jeton enregistré (laisser vide pour le garder)' : 'Jeton d’accès longue durée';
    etatHa(h.data);
  });
  const relier = async (corps) => {
    const h = await api('/api/gerer/diffusion', { methode: 'PUT', json: corps });
    $('[data-ha-jeton]', zone).value = '';
    if (!h.ok) { toast(h.data.detail || 'Home Assistant injoignable.'); return; }
    $('[data-ha-jeton]', zone).placeholder = h.data.jeton_enregistre ? 'Jeton enregistré (laisser vide pour le garder)' : 'Jeton d’accès longue durée';
    etatHa(corps.effacer ? null : { url: corps.url || $('[data-ha-url]', zone).value, ...h.data });
    toast(corps.effacer ? 'Home Assistant délié.' : `Home Assistant relié : ${h.data.lecteurs} lecteur(s).`);
  };
  $('[data-ha-ok]', zone).onclick = () => relier({ url: $('[data-ha-url]', zone).value, jeton: $('[data-ha-jeton]', zone).value });
  $('[data-ha-effacer]', zone).onclick = () => relier({ effacer: true });
  d.addEventListener('close', async () => { await api('/api/gerer/fermer', { methode: 'POST' }); apres && apres(); });

  const enregistrer = async () => {
    brouillon.forEach((p) => { p.nom = (p.nom || '').trim(); });
    if (brouillon.some((p) => !p.nom)) { toast('Donne un prénom à chaque profil.'); return false; }
    const rep = await api('/api/gerer/profils', { methode: 'PUT', json: brouillon });
    if (!rep.ok) { toast(rep.data.detail || 'Enregistrement refusé.'); return false; }
    brouillon = rep.data.profils.map((p) => ({ ...p }));
    if (rep.data.erreurs && rep.data.erreurs.length) toast(`Compte Navidrome non créé — ${rep.data.erreurs[0]}`);
    return true;
  };
  // une fiche par personne (comme TchangyFlix) : tous ses réglages, dans sa propre fenêtre
  const ficheDe = (p, rafraichir, fermer) => {
    const prise = (c) => brouillon.some((x) => x !== p && x.couleur === c);   // couleur déjà portée par un autre profil
    const ligne = el(`<div class="ligne-profil" style="--c:${p.couleur}">
      <span class="pastille"></span><input class="nom" maxlength="30" placeholder="Prénom" aria-label="Prénom">
      <select aria-label="Type"><option value="enfant">Enfant</option><option value="parent">Adulte</option></select>
      <label class="coche"><input type="checkbox" data-actif> Actif</label>
      <label class="hl-limite">Hors ligne <select data-hl aria-label="Place pour la musique hors ligne">
        ${[[0, 'aucune'], [500, '500 Mo'], [1000, '1 Go'], [2000, '2 Go'], [4000, '4 Go'], [8000, '8 Go'], [16000, '16 Go'], [32000, '32 Go']]
    .map(([v, n]) => `<option value="${v}">${n}</option>`).join('')}</select></label>
      <div class="options"></div>
      <div class="couleurs">${COULEURS.map((c) => `<button type="button" style="--s:${c}" class="${c === p.couleur ? 'choisie' : ''}${prise(c) ? ' prise' : ''}" data-c="${c}" aria-label="Couleur${prise(c) ? ' (déjà prise)' : ''}"></button>`).join('')}</div>
      <div class="zone-avatar"><p class="fiche-titre">Avatar</p></div>
      <button type="button" class="bouton secondaire petit" data-suppr>Supprimer</button></div>`);
    peindreAvatar($('.pastille', ligne), p);
    $('.zone-avatar', ligne).append(choixAvatar(p, rafraichir));
    const nom = $('.nom', ligne); nom.value = p.nom || ''; nom.oninput = () => { p.nom = nom.value; };
    nom.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); nom.blur(); } };
    nom.setAttribute('enterkeyhint', 'done');
    const type = $('select', ligne); type.value = p.type || 'enfant'; type.onchange = () => { p.type = type.value; rafraichir(); };
    const hl = $('[data-hl]', ligne);
    hl.value = String(p.hors_ligne_mo ?? (p.type === 'parent' ? 4000 : 1000));
    hl.onchange = () => { p.hors_ligne_mo = Number(hl.value); };
    const actif = $('[data-actif]', ligne); actif.checked = p.actif !== false; actif.onchange = () => { p.actif = actif.checked; };
    const opts = $('.options', ligne);
    if (p.type === 'enfant') {
      const code = el(`<span class="code-image">Code : <b></b></span>`);
      $('b', code).innerHTML = p.code_image ? p.code_image.map((k) => IMAGES[k]).join('') : 'aucun';
      const b = el(`<button type="button" class="bouton secondaire petit">${p.code_image ? 'Changer' : 'Définir'}</button>`);
      b.onclick = async () => { const c = await demanderImages({ titre: `Code image de ${p.nom || 'l’enfant'}`, texte: 'Choisis 3 images. Ce code reste visible ici.' }); if (c) { p.code_image = c.code; rafraichir(); } };
      opts.append(code, b);
      if (p.code_image) { const s = el('<button type="button" class="bouton secondaire petit">Sans code</button>'); s.onclick = () => { p.code_image = null; rafraichir(); }; opts.append(s); }
    } else {
      if (p.a_pin) {
        const c = el('<button type="button" class="bouton secondaire petit">Changer le code</button>');
        c.onclick = async () => {
          const ancien = await demanderCode({ titre: 'Code actuel', texte: `Code actuel de ${p.nom}.`, verifier: async (x) => ({ ok: x }) });
          if (!ancien) return;
          const nouveau = await demanderCode({ titre: 'Nouveau code', texte: `Choisis le nouveau code de ${p.nom}.` });
          if (!nouveau) return;
          const rep = await api('/api/pin/changer', { methode: 'POST', json: { profil: p.id, ancien: ancien.code, nouveau: nouveau.code } });
          toast(rep.ok ? `Nouveau code enregistré pour ${p.nom}.` : (rep.data.detail || 'Code actuel incorrect.'));
        };
        opts.append(c);
      }
      const t = el(`<button type="button" class="bouton secondaire petit">${p.a_pin ? 'Code provisoire (oubli)' : 'Définir un code provisoire'}</button>`);
      t.onclick = async () => {
        const c = await demanderCode({ titre: 'Code provisoire', texte: `Code provisoire pour ${p.nom || 'ce profil'} : il devra le remplacer par le sien à sa première connexion.` });
        if (!c || !(await enregistrer())) return;
        const cible = brouillon.find((x) => x.nom === (p.nom || '').trim() && x.type === 'parent') || p;
        const rep = await api('/api/gerer/pin-provisoire', { methode: 'POST', json: { profil: cible.id, pin: c.code } });
        if (rep.ok) { cible.a_pin = true; cible.pin_provisoire = true; rafraichir(); toast('Code provisoire défini.'); } else toast(rep.data.detail || 'Code refusé.');
      };
      opts.append(t);
      if (p.pin_provisoire) opts.append(el('<span class="etiquette">Code provisoire</span>'));
      else if (!p.a_pin) opts.append(el('<span class="etiquette">Sans code</span>'));
    }
    ligne.querySelectorAll('.couleurs button').forEach((b) => { b.onclick = () => { p.couleur = b.dataset.c; rafraichir(); }; });
    $('[data-suppr]', ligne).onclick = () => { if (!confirm(`Supprimer le profil de ${p.nom || 'ce profil'} ? (ses playlists restent dans Navidrome)`)) return; brouillon.splice(brouillon.indexOf(p), 1); fermer(); };
    ligne.classList.add('fiche');
    return ligne;
  };
  const ouvrirFiche = (p) => {
    const boite = el('<div class="fiche-profil"></div>');
    let d = null;
    const fermer = () => d && d.close();
    const ok = el('<div class="rangee"><button type="button" class="bouton">Terminé</button></div>');
    ok.querySelector('button').onclick = () => {
      if (!(p.nom || '').trim()) { toast('Donne un prénom à ce profil.'); return; }
      fermer();
    };
    const rafraichir = () => boite.replaceChildren(ficheDe(p, rafraichir, fermer), ok);
    rafraichir();
    d = fenetre(p.nom ? `Fiche de ${p.nom}` : 'Nouveau profil', boite);
    d.addEventListener('close', () => dessiner());
  };
  const dessiner = () => {
    const liste = $('.liste-gerer', zone);
    const vignettes = brouillon.map((p) => {
      const v = el(`<button type="button" class="profil vignette-gerer${p.actif === false ? ' inactif' : ''}"><span></span><b></b><small></small></button>`);
      peindreAvatar($('span', v), p);
      $('b', v).textContent = p.nom || 'Sans nom';
      $('small', v).textContent = p.actif === false ? 'Pas activé' : (p.type === 'parent' ? 'Adulte' : 'Enfant');
      v.onclick = () => ouvrirFiche(p);
      return v;
    });
    const ajout = el('<button type="button" class="profil gerer"><span>+</span><b>Ajouter</b><small>Nouveau profil</small></button>');
    ajout.onclick = () => {
      const p = { id: null, nom: '', type: 'enfant', actif: true, hors_ligne_mo: 1000, couleur: COULEURS.find((c) => !brouillon.some((x) => x.couleur === c)) || COULEURS[brouillon.length % COULEURS.length], avatar: null, code_image: null };
      brouillon.push(p); ouvrirFiche(p);
    };
    liste.replaceChildren(...vignettes, ajout);
  };
  $('[data-cle]', zone).onclick = async () => {
    if (!confirm('Créer une nouvelle clé de secours ? L’ancienne ne marchera plus.')) return;
    const rep = await api('/api/gerer/cle-secours', { methode: 'POST' });
    if (rep.ok) await montrerCle(rep.data.cle_secours); else toast(rep.data.detail || 'Impossible.');
  };
  $('[data-fermer]', zone).onclick = () => d.close();
  $('[data-enregistrer]', zone).onclick = async () => { if (await enregistrer()) { toast('Profils enregistrés.'); d.close(); } };
  dessiner();
}

// Mise à jour en un clic (19/12/2026) : seulement sur une installation neuve (images toutes prêtes, service sonowalk-maj).
async function montrerMaj(boite) {
  const r = await api('/api/gerer/maj');
  if (!r.ok || !r.data.geree) return;
  const v = r.data;
  if (!v.nouvelle) {                       // rien à installer, mais quelque chose à dire (0.3.8)
    const nv = v.navidrome || (v.maj && v.maj.navidrome) || {};
    let texte = '';
    if (v.maj && v.maj.en_cours) texte = `Mise à jour en cours : ${v.maj.etape || ''}`;
    else if (nv.erreur) texte = `Navidrome (le moteur de musique) est resté en version ${nv.installe} : ${nv.erreur}.`;
    else if (v.erreur && /injoignable/.test(v.erreur)) texte = 'Le service de mise à jour est arrêté. À faire une seule fois, dans le dossier de SonoWalk sur le serveur (rien n’est perdu) : docker compose down && docker compose pull && docker compose up -d';
    boite.hidden = !texte;
    if (texte) { boite.innerHTML = '<p class="discret"></p>'; $('p', boite).textContent = texte; }
    if (v.maj && v.maj.en_cours) setTimeout(() => { if (boite.isConnected) montrerMaj(boite); }, 4000);
    return;
  }
  boite.hidden = false;
  boite.innerHTML = `<b></b><p class="discret"></p><p class="discret maj-etape"></p>
    <div class="rangee"><button type="button" class="bouton petit" data-maj-ok>Mettre à jour</button></div>`;
  $('b', boite).textContent = `Nouvelle version : SonoWalk ${v.disponible}`;
  $('p', boite).textContent = `${v.message ? `${v.message} · ` : ''}installée : ${v.installee}. Version signée Tchangy Studio ; si elle ne démarre pas, l'ancienne revient toute seule.`;
  $('[data-maj-ok]', boite).onclick = async (ev) => {
    if (!confirm(`Installer SonoWalk ${v.disponible} ? La musique s'arrête une minute.`)) return;
    ev.target.disabled = true;
    const etape = $('.maj-etape', boite);
    const l = await api('/api/gerer/maj', { methode: 'POST' });
    if (!l.ok) { etape.textContent = l.data.detail || 'Mise à jour impossible.'; ev.target.disabled = false; return; }
    const suivre = async () => {
      const e = await api('/api/gerer/maj').catch(() => null);
      const m = e && e.ok ? e.data.maj : null;
      if (m && m.etape) etape.textContent = m.etape;
      if (m && !m.en_cours && m.resultat) {
        if (m.resultat.ok) { etape.textContent = `SonoWalk ${m.resultat.version} installé : rechargement…`; setTimeout(() => location.reload(), 2500); }
        else { etape.textContent = `Échec (${m.resultat.erreur}) : la version ${m.resultat.version} a été remise.`; ev.target.disabled = false; }
        return;
      }
      setTimeout(suivre, 3000);            // pendant le redémarrage le serveur ne répond pas : on réessaie
    };
    setTimeout(suivre, 3000);
  };
}
