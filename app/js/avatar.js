// SonoWalk — avatar de chaque profil : son initiale sur sa couleur (par défaut), un animal ou un objet de musique,
// ou son initiale sur un dégradé, ou un personnage dessiné. Valeur gardée sur le serveur : null, « e:<emoji> », « d:<0-7> » ou « p:<0-11> ».
export const AVATARS = {
  animaux: ['🦊', '🐱', '🐻', '🐼', '🐨', '🐶', '🐰', '🦁', '🐯', '🐸', '🐵', '🦄', '🐧', '🐙', '🦉', '🐢'],
  musique: ['🎧', '📻', '🎸', '🎹', '🥁', '🎷', '🎺', '🎻', '💿', '🎤', '🎵', '📼'],
};
// avatars illustrés (planches fournies par Tchangy Studio, découpées en ronds) : app/avatars/<famille>-NN.webp
export const IMAGES_AVATAR = {
  personnages: Array.from({ length: 12 }, (_, i) => `perso-${String(i + 1).padStart(2, '0')}`),
  animaux: Array.from({ length: 12 }, (_, i) => `animal-${String(i + 1).padStart(2, '0')}`),
  musique: Array.from({ length: 12 }, (_, i) => `musique-${String(i + 1).padStart(2, '0')}`),
};
const IMAGES_OK = new Set(Object.values(IMAGES_AVATAR).flat());
export const DEGRADES = [
  'linear-gradient(135deg, #FF8A3D, #E0457B)', 'linear-gradient(135deg, #4FB3FF, #A78BFA)', 'linear-gradient(135deg, #7FD1B9, #2F80ED)',
  'linear-gradient(135deg, #F2C14E, #FF6B3D)', 'linear-gradient(135deg, #B8E05A, #1FA59A)', 'linear-gradient(135deg, #FF8FB1, #7C5CFF)',
  'linear-gradient(135deg, #6366F1, #06B6D4)', 'linear-gradient(135deg, #F43F5E, #F59E0B)',
];
const initiale = (nom) => (nom || '?').trim().charAt(0).toUpperCase();

// Personnages dessinés ici (création maison) : teint, coiffure, couleur des cheveux, haut, accessoire, lunettes, barbe
const PEAUX = ['#FFDBB4', '#F2C9A0', '#E0AC69', '#C68642', '#A5694F', '#8D5524'];
export const PERSONNAGES = [
  { peau: 1, coiffure: 'court', cheveux: '#5A3A22', haut: '#F2C14E', accessoire: 'casque', lunettes: true },
  { peau: 0, coiffure: 'boucles', cheveux: '#6B3E1E', haut: '#FF8FB1', accessoire: 'bonnet', couleurAcc: '#4F6BD8' },
  { peau: 2, coiffure: 'court', cheveux: '#2B1B12', haut: '#2EB8A0', accessoire: 'casquette', couleurAcc: '#2F80ED', barbe: true },
  { peau: 3, coiffure: 'long', cheveux: '#1E1410', haut: '#7FD1B9', accessoire: 'casque', lunettes: true },
  { peau: 0, coiffure: 'court', cheveux: '#C1501F', haut: '#4FB3FF' },
  { peau: 4, coiffure: 'chignon', cheveux: '#1E1410', haut: '#A78BFA', accessoire: 'casque' },
  { peau: 5, coiffure: 'chauve', cheveux: '#1E1410', haut: '#FF8A3D', accessoire: 'casque', barbe: true },
  { peau: 4, coiffure: 'boucles', cheveux: '#151010', haut: '#F2C14E' },
  { peau: 1, coiffure: 'court', cheveux: '#3A2616', haut: '#E0457B', accessoire: 'casquette', couleurAcc: '#17161A' },
  { peau: 0, coiffure: 'long', cheveux: '#E5B85C', haut: '#B8E05A', accessoire: 'casque' },
  { peau: 2, coiffure: 'court', cheveux: '#D9B26A', haut: '#4F6BD8', lunettes: true },
  { peau: 1, coiffure: 'chignon', cheveux: '#BDB7B0', haut: '#C9C3B8', lunettes: true },
];
export function svgPersonnage(i) {
  const p = PERSONNAGES[i];
  if (!p) return '';
  const peau = PEAUX[p.peau], ch = p.cheveux, acc = p.couleurAcc || '#FF8A3D';
  const derriere = p.coiffure === 'long' ? `<path d="M16 31Q15 12 32 12Q49 12 48 31L50 50Q44 49 43 41H21Q20 49 14 50Z" fill="${ch}"/>`
    : p.coiffure === 'boucles' ? `<g fill="${ch}"><circle cx="18" cy="27" r="6"/><circle cx="46" cy="27" r="6"/><circle cx="17" cy="36" r="5"/><circle cx="47" cy="36" r="5"/></g>` : '';
  const dessus = {
    court: `<path d="M18 29Q17 13 32 13Q47 13 46 29Q43 20 32 21Q22 20 18 29Z" fill="${ch}"/>`,
    long: `<path d="M18 30Q17 13 32 13Q47 13 46 30Q44 21 36 20Q30 25 19 25Z" fill="${ch}"/>`,
    boucles: `<g fill="${ch}"><circle cx="21" cy="21" r="6"/><circle cx="27" cy="16" r="6"/><circle cx="34" cy="15" r="6"/><circle cx="41" cy="18" r="6"/><circle cx="45" cy="24" r="5"/><circle cx="19" cy="27" r="4"/></g>`,
    chignon: `<circle cx="32" cy="11" r="6" fill="${ch}"/><path d="M18 29Q17 14 32 14Q47 14 46 29Q42 21 32 21Q22 21 18 29Z" fill="${ch}"/>`,
    chauve: '',
  }[p.coiffure] || '';
  const accessoire = {
    casque: `<path d="M14 31Q14 9 32 9Q50 9 50 31" fill="none" stroke="#2A2A2E" stroke-width="3.2" stroke-linecap="round"/>
      <rect x="10.5" y="26" width="7" height="12" rx="3.5" fill="${acc}" stroke="#2A2A2E" stroke-width="1.5"/>
      <rect x="46.5" y="26" width="7" height="12" rx="3.5" fill="${acc}" stroke="#2A2A2E" stroke-width="1.5"/>`,
    bonnet: `<path d="M17 25Q17 7 32 7Q47 7 47 25Z" fill="${acc}"/><rect x="15.5" y="21" width="33" height="7" rx="3.5" fill="${acc}" stroke="#00000030" stroke-width="1.2"/><circle cx="32" cy="6" r="3.5" fill="${acc}"/>`,
    casquette: `<path d="M18 24Q18 10 32 10Q46 10 46 24Z" fill="${acc}"/><path d="M30 23.5H54Q53 28 44 27.5L30 26Z" fill="${acc}" stroke="#00000033" stroke-width="1"/>`,
  }[p.accessoire] || '';
  const barbe = p.barbe ? `<path d="M19 32Q20 47 32 47Q44 47 45 32Q42 40 32 40Q22 40 19 32Z" fill="${ch}"/>` : '';
  const lunettes = p.lunettes ? `<g fill="#FFFFFF33" stroke="#1E1E22" stroke-width="1.8"><circle cx="26.5" cy="30" r="4.4"/><circle cx="37.5" cy="30" r="4.4"/><path d="M30.9 30H33.1" fill="none"/></g>` : '';
  return `<svg viewBox="0 0 64 64" aria-hidden="true">${derriere}
    <path d="M9 66Q10 47 32 47Q54 47 55 66Z" fill="${p.haut}"/><rect x="28" y="40" width="8" height="8" fill="${peau}"/>
    <circle cx="32" cy="30" r="14" fill="${peau}"/>${barbe}
    <g fill="#1E1E22"><circle cx="26.5" cy="30" r="1.7"/><circle cx="37.5" cy="30" r="1.7"/></g>
    <path d="M27.5 36Q32 39.5 36.5 36" fill="none" stroke="${p.barbe ? '#F4E6D0' : '#7A3B2A'}" stroke-width="1.8" stroke-linecap="round"/>
    ${dessus}${accessoire}${lunettes}</svg>`;
}

// habille un carré/rond (span, bouton) avec l'avatar du profil ; garde les enfants marqués [data-garder] (ex. le cadenas)
export function peindreAvatar(el, p) {
  const gardes = [...el.querySelectorAll(':scope > [data-garder]')];
  const a = p.avatar || '';
  el.classList.remove('av-emoji', 'av-degrade', 'av-perso', 'av-image');
  el.style.background = p.couleur;
  if (a.startsWith('i:') && IMAGES_OK.has(a.slice(2))) {
    el.innerHTML = `<img src="avatars/${a.slice(2)}.webp" alt="" draggable="false">`;
    el.classList.add('av-image');
    el.style.background = 'transparent';
  } else if (a.startsWith('p:') && PERSONNAGES[Number(a.slice(2))]) {
    el.innerHTML = svgPersonnage(Number(a.slice(2)));
    el.classList.add('av-perso');
    el.style.background = `color-mix(in srgb, ${p.couleur} 40%, #FFFFFF)`;
  } else if (a.startsWith('e:')) {
    el.textContent = a.slice(2);
    el.classList.add('av-emoji');
    el.style.background = `color-mix(in srgb, ${p.couleur} 45%, #FFFFFF)`;
  } else if (a.startsWith('d:') && DEGRADES[Number(a.slice(2))]) {
    el.textContent = initiale(p.nom);
    el.classList.add('av-degrade');
    el.style.background = DEGRADES[Number(a.slice(2))];
  } else {
    el.textContent = initiale(p.nom);
  }
  el.append(...gardes);
}

// sélecteur d'avatar pour la fiche d'un profil : onglets Initiale / Animaux / Musique / Dégradés
export function choixAvatar(p, change) {
  const boite = document.createElement('div');
  boite.className = 'choix-avatar';
  const ongletDe = (a) => (a.startsWith('i:') ? (a.slice(2).startsWith('perso') ? 'personnages' : a.slice(2).startsWith('animal') ? 'animaux' : 'musique')
    : a.startsWith('p:') ? 'personnages' : a.startsWith('e:') ? (AVATARS.musique.includes(a.slice(2)) ? 'musique' : 'animaux') : a.startsWith('d:') ? 'degrades' : 'initiale');
  let onglet = ongletDe(p.avatar || '');
  const dessiner = () => {
    const onglets = [['initiale', 'Initiale'], ['personnages', '🧑 Personnages'], ['animaux', '🦊 Animaux'], ['musique', '🎵 Musique'], ['degrades', '🎨 Dégradés']];
    let valeurs;
    if (IMAGES_AVATAR[onglet]) valeurs = IMAGES_AVATAR[onglet].map((n) => `i:${n}`);
    else if (onglet === 'degrades') valeurs = DEGRADES.map((_, i) => `d:${i}`);
    else valeurs = [''];
    boite.innerHTML = `<div class="choix-avatar-onglets">${onglets.map(([k, n]) => `<button type="button" class="puce${k === onglet ? ' actif' : ''}" data-o="${k}">${n}</button>`).join('')}</div>
      <div class="choix-avatar-grille"></div>${IMAGES_AVATAR[onglet] ? '<p class="discret petit credit-avatar">Illustrations créées avec Gemini (Google)</p>' : ''}`;
    boite.querySelectorAll('[data-o]').forEach((b) => { b.onclick = () => { onglet = b.dataset.o; dessiner(); }; });
    const grille = boite.querySelector('.choix-avatar-grille');
    valeurs.forEach((v) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'avatar-choix' + ((p.avatar || '') === v ? ' choisi' : '');
      b.setAttribute('aria-label', v ? `Avatar ${v.slice(2)}` : 'Initiale');
      peindreAvatar(b, { ...p, avatar: v || null });
      b.onclick = () => { p.avatar = v || null; change(); };
      grille.append(b);
    });
  };
  dessiner();
  return boite;
}
