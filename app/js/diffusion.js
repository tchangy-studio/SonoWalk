// SonoWalk — « Diffuser » : envoyer la file vers un appareil de la maison et piloter depuis le téléphone.
// Deux groupes : les lecteurs connus de Home Assistant, et ce qu'on trouve autour (Chromecast, DLNA).
import { api, fenetre, el } from './profils.js';

const $ = (sel, racine = document) => racine.querySelector(sel);
const ICONES = {
  ha: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11 12 4l9 7"/><path d="M5 10v10h14V10"/></svg>',
  cast: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 18a3 3 0 0 1 3 3M3 14a7 7 0 0 1 7 7M3 10a11 11 0 0 1 11 11"/><path d="M3 7V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-5"/></svg>',
  dlna: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="2" width="12" height="20" rx="2"/><circle cx="12" cy="14" r="4"/><circle cx="12" cy="6" r="1"/></svg>',
  tel: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/></svg>',
};

// L'appli fournit : etat (file, index), audio, toast, et des fonctions pour se resynchroniser.
export function initDiffusion({ etat, audio, toast, apresChangement }) {
  let suivi = null;
  let fileV = null;      // version de la file côté serveur : si elle change sans nous (titre ajouté depuis la télé), on la reprend
  const noterV = (d) => { const v = d?.file_v ?? d?.en_cours?.file_v; if (typeof v === 'number') fileV = v; };

  async function reprendreFile() {
    const r = await api('/api/diffusion/file');
    if (!r.ok || !Array.isArray(r.data.file)) return;
    etat.file = r.data.file;
    etat.index = -1;            // l'écran sera redessiné au prochain apresChangement (titre, pochette, file)
    fileV = r.data.file_v;
  }

  const titresPourServeur = () => etat.file.map((t) => ({
    id: t.id, title: t.title, artist: t.artist, album: t.album, coverArt: t.coverArt, duration: t.duration,
  }));

  async function lancer(cible, d) {
    d.close();
    if (!etat.file.length) { toast('Choisis d’abord quelque chose à écouter.'); return; }
    toast(`Envoi vers ${cible.nom}…`);
    const r = await api('/api/diffusion/lancer', { methode: 'POST', json: {
      cible: { type: cible.type, id: cible.id, nom: cible.nom }, file: titresPourServeur(),
      index: Math.max(0, etat.index), position: audio.currentTime || 0, karaoke: !!etat.karaoke, vitesse: etat.vitesse || 1 } });
    if (!r.ok) { toast(r.data.detail || 'Diffusion impossible.'); return; }
    audio.pause();
    etat.diffusion = { ...r.data, cible };
    noterV(r.data);
    suivre();
    apresChangement();
    toast(`Musique sur ${cible.nom}`);
  }

  // Pendant une diffusion, on choisit autre chose à écouter (un album, un titre de la recherche…) :
  // la nouvelle file part vers le même appareil, sans repasser par « Diffuser ».
  async function nouvelleFile(index) {
    const cible = etat.diffusion?.cible;
    if (!cible) return;
    const r = await api('/api/diffusion/lancer', { methode: 'POST', json: {
      cible: { type: cible.type, id: cible.id, nom: cible.nom }, file: titresPourServeur(), index: Math.max(0, index), position: 0, karaoke: !!etat.karaoke, vitesse: etat.vitesse || 1 } });
    if (!r.ok) { toast(r.data.detail || 'Diffusion impossible.'); return; }
    etat.diffusion = { ...r.data, cible };
    noterV(r.data);
    apresChangement();
  }

  // Titre ajouté (ou file modifiée) pendant une diffusion, sans changer de morceau : l'appareil continue de jouer,
  // seule sa file est mise à jour. Le rang du titre en cours est celui du téléphone, que le serveur vérifie par l'identifiant.
  async function majFile() {
    if (!etat.diffusion) return;
    const r = await api('/api/diffusion/commande', { methode: 'POST', json: { action: 'file',
      valeur: { file: titresPourServeur(), index: Math.max(0, etat.index) } } });
    if (!r.ok) { toast(r.data.detail || 'L’appareil n’a pas pris la file.'); return; }
    noterV(r.data);
    if (r.data.en_cours) { etat.diffusion = { ...etat.diffusion, ...r.data.en_cours }; apresChangement(); }
  }

  async function revenir() {
    // on ne reprend à la position de l'appareil que si c'est bien le même titre qui est dans la file du téléphone
    const index = etat.diffusion?.index ?? etat.index;
    const meme = etat.file[index] && etat.diffusion?.titre && etat.file[index].id === etat.diffusion.titre.id;
    const position = meme ? (etat.diffusion?.position || 0) : 0;
    await api('/api/diffusion/commande', { methode: 'POST', json: { action: 'arreter' } });
    etat.diffusion = null;
    clearInterval(suivi); suivi = null;
    apresChangement({ reprendre: { index, position } });
    toast('Musique de retour sur le téléphone');
  }

  function suivre() {
    clearInterval(suivi);
    let sansSession = 0;      // réponses d'affilée « aucune diffusion » : il en faut plusieurs avant de lâcher (serveur qui redémarre)
    suivi = setInterval(async () => {
      const r = await api('/api/diffusion/etat');
      if (!r.ok) return;                                   // serveur injoignable un instant : on garde la main, on réessaie
      if (!r.data.en_cours) {
        sansSession += 1;
        if (sansSession === 5 && etat.diffusion) { etat.diffusion = null; apresChangement(); }
        return;                                            // on continue d'écouter : si la diffusion revient, on la reprend
      }
      sansSession = 0;
      const d = r.data.en_cours, v = d.file_v;
      // le téléphone et l'appareil ne jouent plus la même file (modifiée depuis la télé, appli rouverte…) : on se recale
      const decale = typeof d.total === 'number' && (etat.file.length !== d.total || (d.titre?.id && etat.file[d.index]?.id !== d.titre.id));
      if ((typeof v === 'number' && v !== fileV && (fileV !== null || etat.diffusion)) || decale) await reprendreFile();
      else if (typeof v === 'number') fileV = v;
      const retrouvee = !etat.diffusion;
      etat.diffusion = { ...(etat.diffusion || {}), ...r.data.en_cours };
      if (retrouvee) audio.pause();
      apresChangement();
    }, 2000);
  }

  async function commande(action, valeur) {
    const r = await api('/api/diffusion/commande', { methode: 'POST', json: { action, valeur } });
    if (!r.ok) { toast(r.data.detail || 'L’appareil ne répond pas.'); return; }
    if (r.data.en_cours) { etat.diffusion = { ...etat.diffusion, ...r.data.en_cours }; apresChangement(); }
  }

  function ligne(a, d) {
    const b = el(`<button type="button" class="appareil${a.dispo === false ? ' indispo' : ''}"><span class="appareil-icone">${ICONES[a.type] || ICONES.cast}</span>
      <span class="appareil-texte"><b></b><small></small></span></button>`);
    $('b', b).textContent = a.nom;
    $('small', b).textContent = a.detail || '';
    if (etat.diffusion?.cible?.id === a.id) b.classList.add('actif');
    b.onclick = () => lancer(a, d);
    return b;
  }

  async function ouvrir(forcer = false) {
    const zone = el(`<div class="diffuser">
      <div class="groupe"><button type="button" class="appareil" data-tel><span class="appareil-icone">${ICONES.tel}</span>
        <span class="appareil-texte"><b>Ce téléphone</b><small></small></span></button></div>
      <h3>Home Assistant</h3><div class="groupe" data-ha><p class="discret">Recherche…</p></div>
      <h3>Autour de toi</h3><div class="groupe" data-autour><p class="discret">Recherche sur le réseau…</p></div>
      <div class="rangee"><button type="button" class="bouton secondaire" data-rechercher>Rechercher à nouveau</button>
      <button type="button" class="bouton secondaire" data-fermer>Fermer</button></div></div>`);
    const d = fenetre('Diffuser', zone);
    const tel = $('[data-tel]', zone);
    $('small', tel).textContent = etat.diffusion ? 'Ramener la musique ici' : 'En cours';
    if (!etat.diffusion) tel.classList.add('actif');
    tel.onclick = () => { d.close(); if (etat.diffusion) revenir(); };
    $('[data-fermer]', zone).onclick = () => d.close();
    $('[data-rechercher]', zone).onclick = () => { d.close(); ouvrir(true); };
    const r = await api(`/api/diffusion/appareils${forcer ? '?forcer=true' : ''}`);
    if (!r.ok) { const pe = document.createElement('p'); pe.className = 'erreur'; pe.textContent = r.data.detail || 'Serveur injoignable.'; $('[data-ha]', zone).replaceChildren(pe); $('[data-autour]', zone).replaceChildren(); return; }
    const ha = $('[data-ha]', zone), aut = $('[data-autour]', zone);
    if (!r.data.ha_configure) ha.innerHTML = '<p class="discret">Pas encore relié : un adulte peut le faire dans Gérer → Diffusion.</p>';
    else if (r.data.erreur_ha) { ha.replaceChildren(el('<p class="erreur"></p>')); $('p', ha).textContent = r.data.erreur_ha; }
    else ha.replaceChildren(...(r.data.home_assistant.length ? r.data.home_assistant.map((a) => ligne(a, d)) : [el('<p class="discret">Aucun lecteur dans Home Assistant.</p>')]));
    aut.replaceChildren(...(r.data.autour.length ? r.data.autour.map((a) => ligne(a, d)) : [el('<p class="discret">Rien trouvé sur le réseau.</p>')]));
  }

  // reprise d'une diffusion déjà en cours (rechargement de la page, autre appareil du même profil)
  api('/api/diffusion/etat').then(async (r) => {
    if (r.ok && r.data.en_cours) { await reprendreFile(); etat.diffusion = r.data.en_cours; suivre(); apresChangement(); }
  });

  const karaoke = (v) => commande('karaoke', !!v);
  const vitesse = (r) => commande('vitesse', Number(r) || 1);      // slowed / nightcore (20/12), fait par le serveur
  return { ouvrir, commande, revenir, nouvelleFile, majFile, karaoke, vitesse };
}
