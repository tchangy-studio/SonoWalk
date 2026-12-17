// Paroles synchronisées (17/12/2026, idée reprise de Butler Music).
// 1) d'abord celles de Navidrome (getLyricsBySongId : fichier .lrc à côté du morceau, ou paroles dans les tags),
// 2) sinon celles que le serveur SonoWalk trouve sur LRCLIB (base libre et gratuite), gardées en cache sur le serveur.
// Synchronisées : la ligne en cours s'allume et défile toute seule ; toucher une ligne y amène la musique.

const cache = new Map();          // id du titre -> { lignes: [{t (s) | null, texte}], synchro, source }

export function lireLrc(texte) {
  const lignes = [];
  let decalage = 0;
  for (const brute of String(texte || '').split(/\r?\n/)) {
    const off = brute.match(/^\[offset:\s*([+-]?\d+)\]/i);
    if (off) { decalage = Number(off[1]) / 1000; continue; }
    const temps = [...brute.matchAll(/\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]/g)];
    const texteLigne = brute.replace(/\[[^\]]*\]/g, '').trim();
    if (!temps.length) { if (texteLigne && !/^\[[a-z]+:/i.test(brute)) lignes.push({ t: null, texte: texteLigne }); continue; }
    for (const m of temps) lignes.push({ t: Number(m[1]) * 60 + Number(m[2].replace(':', '.')) - decalage, texte: texteLigne });
  }
  const synchro = lignes.some((l) => l.t !== null);
  if (synchro) lignes.sort((a, b) => (a.t ?? 0) - (b.t ?? 0));
  return { lignes: lignes.filter((l, i) => !(synchro && l.t === null)), synchro };
}

function depuisNavidrome(corps) {
  const liste = corps?.lyricsList?.structuredLyrics || [];
  const choix = liste.find((x) => x.synced) || liste[0];
  if (!choix?.line?.length) return null;
  const off = (Number(choix.offset) || 0) / 1000;
  return {
    synchro: !!choix.synced,
    lignes: choix.line.map((l) => ({ t: choix.synced ? Number(l.start || 0) / 1000 - off : null, texte: String(l.value || '').trim() })),
    source: 'bibliothèque',
  };
}

async function chercher(titre, api) {
  if (cache.has(titre.id)) return cache.get(titre.id);
  let res = null;
  try { res = depuisNavidrome(await api.appel('getLyricsBySongId', { id: titre.id })); } catch { /* serveur sans paroles */ }
  if (!res || !res.synchro) {
    try {
      const q = new URLSearchParams({ artiste: titre.artist || '', titre: titre.title || '', album: titre.album || '', duree: String(titre.duration || '') });
      const r = await fetch(`/api/paroles?${q}`, { credentials: 'same-origin' });
      if (r.ok) {
        const d = await r.json();
        const lrc = d.synchro ? lireLrc(d.synchro) : null;
        if (lrc?.lignes.length) res = { ...lrc, source: 'LRCLIB' };
        else if (!res && d.texte) res = { synchro: false, lignes: d.texte.split(/\r?\n/).map((x) => ({ t: null, texte: x.trim() })), source: 'LRCLIB' };
        else if (!res && d.instrumental) res = { synchro: false, lignes: [], instrumental: true, source: 'LRCLIB' };
      }
    } catch { /* hors ligne ou serveur ancien */ }
  }
  res = res || { synchro: false, lignes: [] };
  cache.set(titre.id, res);
  return res;
}

export function initParoles({ audio, etat, panneau, liste, info }) {
  let courant = null, donnees = null, actuelle = -1, chargement = 0;

  function afficher(d) {
    donnees = d; actuelle = -1;
    liste.textContent = '';
    if (!d.lignes.length) {
      info.textContent = d.instrumental ? 'Morceau instrumental' : 'Pas de paroles trouvées pour ce titre';
      return;
    }
    info.textContent = d.synchro ? `Paroles synchronisées · ${d.source}` : `Paroles · ${d.source}`;
    d.lignes.forEach((l, i) => {
      const li = document.createElement('li');
      li.textContent = l.texte || '♪';
      if (d.synchro && l.t !== null) {
        li.tabIndex = 0;
        li.addEventListener('click', () => { if (!etat.diffusion) { audio.currentTime = Math.max(0, l.t); if (audio.paused) audio.play().catch(() => {}); } });
      }
      liste.appendChild(li);
    });
    requestAnimationFrame(() => suivre(true));
  }

  async function charger() {
    const t = etat.file[etat.index];
    if (!t || panneau.hidden) return;
    if (courant === t.id && donnees) return;
    courant = t.id; donnees = null; liste.textContent = '';
    if (t.radio) { info.textContent = 'Pas de paroles pour la radio'; return; }
    if (!etat.api) { info.textContent = 'Paroles indisponibles hors ligne'; return; }
    info.textContent = 'Recherche des paroles…';
    const n = ++chargement;
    const d = await chercher(t, etat.api);
    if (n === chargement && courant === t.id) afficher(d);
  }

  function suivre(forcer = false) {
    if (!donnees?.synchro || panneau.hidden) return;
    const pos = audio.currentTime + 0.25;
    let i = -1;
    for (let k = 0; k < donnees.lignes.length; k++) { if (donnees.lignes[k].t !== null && donnees.lignes[k].t <= pos) i = k; else if (donnees.lignes[k].t > pos) break; }
    if (i === actuelle && !forcer) return;
    liste.children[actuelle]?.classList.remove('actuelle');
    actuelle = i;
    const li = liste.children[i];
    if (li) {
      li.classList.add('actuelle');
      const dans = li.getBoundingClientRect().top - liste.getBoundingClientRect().top + liste.scrollTop;
      liste.scrollTo({ top: Math.max(0, dans - liste.clientHeight / 2 + li.offsetHeight / 2), behavior: forcer ? 'auto' : 'smooth' });
    }
  }

  audio.addEventListener('timeupdate', () => {
    if (panneau.hidden) return;
    const t = etat.file[etat.index];
    if (t && t.id !== courant) charger(); else suivre();
  });

  return {
    basculer() { panneau.hidden = !panneau.hidden; if (!panneau.hidden) { courant = null; charger(); } return !panneau.hidden; },
    ouvert: () => !panneau.hidden,
  };
}
