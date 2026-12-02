// SonoWalk — avatar de chaque profil : son initiale sur sa couleur (par défaut), un animal ou un objet de musique,
// ou son initiale sur un dégradé. Valeur gardée sur le serveur : null, « e:<emoji> » ou « d:<0-7> ».
export const AVATARS = {
  animaux: ['🦊', '🐱', '🐻', '🐼', '🐨', '🐶', '🐰', '🦁', '🐯', '🐸', '🐵', '🦄', '🐧', '🐙', '🦉', '🐢'],
  musique: ['🎧', '📻', '🎸', '🎹', '🥁', '🎷', '🎺', '🎻', '💿', '🎤', '🎵', '📼'],
};
export const DEGRADES = [
  'linear-gradient(135deg, #FF8A3D, #E0457B)', 'linear-gradient(135deg, #4FB3FF, #A78BFA)', 'linear-gradient(135deg, #7FD1B9, #2F80ED)',
  'linear-gradient(135deg, #F2C14E, #FF6B3D)', 'linear-gradient(135deg, #B8E05A, #1FA59A)', 'linear-gradient(135deg, #FF8FB1, #7C5CFF)',
  'linear-gradient(135deg, #6366F1, #06B6D4)', 'linear-gradient(135deg, #F43F5E, #F59E0B)',
];
const initiale = (nom) => (nom || '?').trim().charAt(0).toUpperCase();

// habille un carré/rond (span, bouton) avec l'avatar du profil ; garde les enfants marqués [data-garder] (ex. le cadenas)
export function peindreAvatar(el, p) {
  const gardes = [...el.querySelectorAll(':scope > [data-garder]')];
  const a = p.avatar || '';
  el.classList.remove('av-emoji', 'av-degrade');
  el.style.background = p.couleur;
  if (a.startsWith('e:')) {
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
  const ongletDe = (a) => (a.startsWith('e:') ? (AVATARS.musique.includes(a.slice(2)) ? 'musique' : 'animaux') : a.startsWith('d:') ? 'degrades' : 'initiale');
  let onglet = ongletDe(p.avatar || '');
  const dessiner = () => {
    const onglets = [['initiale', 'Initiale'], ['animaux', '🦊 Animaux'], ['musique', '🎵 Musique'], ['degrades', '🎨 Dégradés']];
    let valeurs;
    if (onglet === 'animaux' || onglet === 'musique') valeurs = AVATARS[onglet].map((e) => `e:${e}`);
    else if (onglet === 'degrades') valeurs = DEGRADES.map((_, i) => `d:${i}`);
    else valeurs = [''];
    boite.innerHTML = `<div class="choix-avatar-onglets">${onglets.map(([k, n]) => `<button type="button" class="puce${k === onglet ? ' actif' : ''}" data-o="${k}">${n}</button>`).join('')}</div>
      <div class="choix-avatar-grille"></div>`;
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
