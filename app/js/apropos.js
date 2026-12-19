// SonoWalk — « À propos » (19/12/2026) : qui fait l'appli, la soutenir, et merci à ceux qui la soutiennent.
// Les soutiens viennent de soutiens.json, livré avec l'appli : seulement les personnes qui ont demandé
// à apparaître dans SonoWalk (pas dans les autres applis Tchangy Studio), retirées sur simple demande.

export const KOFI = 'https://ko-fi.com/tchangystudio';

export function nomsSoutiens(donnees) {
  const l = (donnees && Array.isArray(donnees.soutiens)) ? donnees.soutiens : [];
  return l.map((s) => (s && typeof s.nom === 'string' ? s.nom.trim() : '')).filter(Boolean).slice(0, 500);
}

export async function ouvrirApropos({ fenetre }) {
  const zone = document.createElement('div');
  zone.className = 'apropos';
  zone.innerHTML = `<p><b>SonoWalk</b>, le lecteur de musique de la maison.</p>
    <p class="discret">Fait par Tchangy Studio, en binôme avec Claude, sur le temps libre d'un papa de 4 enfants. Pas de pub, pas de compte, ta musique reste chez toi.</p>
    <a class="bouton apropos-kofi" target="_blank" rel="noopener">☕ Soutenir sur Ko-fi</a>
    <h3>Merci à nos soutiens</h3>
    <ul class="apropos-soutiens"></ul>
    <p class="discret apropos-comment">Pour apparaître ici, écris « SonoWalk » dans ton message Ko-fi. Ton nom n'apparaît que dans cette appli, et il est retiré sur simple demande.</p>`;
  zone.querySelector('.apropos-kofi').href = KOFI;
  fenetre('À propos', zone);
  const liste = zone.querySelector('.apropos-soutiens');
  let noms = [];
  try { noms = nomsSoutiens(await (await fetch('soutiens.json', { cache: 'no-cache' })).json()); } catch { /* hors ligne sans copie : liste vide */ }
  if (!noms.length) {
    const li = document.createElement('li');
    li.className = 'discret';
    li.textContent = 'Personne pour l’instant : la place est libre 😉';
    liste.append(li);
    return;
  }
  for (const n of noms) {
    const li = document.createElement('li');
    li.textContent = n;
    liste.append(li);
  }
}
