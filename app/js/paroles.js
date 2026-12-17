// Paroles synchronisées (17/12/2026, idée reprise de Butler Music).
// 1) d'abord celles de Navidrome (getLyricsBySongId : fichier .lrc à côté du morceau, ou paroles dans les tags),
// 2) sinon celles que le serveur SonoWalk trouve sur LRCLIB (base libre et gratuite), gardées en cache sur le serveur.
// Synchronisées : la ligne en cours est centrée, le mot chanté s'allume ; toucher une ligne y amène la musique.
// Mots : temps exacts si le fichier les donne (LRC « enrichi » : <mm:ss.xx>mot), sinon estimés dans la ligne.
// Traduction en français à la demande (bouton FR) : faite par le serveur, en local (traduction.py).

const cache = new Map();          // id du titre -> { lignes: [{t, texte, mots?}], synchro, source }
const RE_MOT = /<(\d{1,3}):(\d{1,2}(?:\.\d{1,3})?)>/g;

function motsEnrichis(texte, decalage) {
  if (!RE_MOT.test(texte)) return null;
  RE_MOT.lastIndex = 0;
  const mots = [];
  const morceaux = texte.split(/(<\d{1,3}:\d{1,2}(?:\.\d{1,3})?>)/);
  let t = null;
  for (const m of morceaux) {
    const tm = m.match(/^<(\d{1,3}):(\d{1,2}(?:\.\d{1,3})?)>$/);
    if (tm) { t = Number(tm[1]) * 60 + Number(tm[2]) - decalage; continue; }
    for (const mot of m.split(/(\s+)/)) if (mot.trim()) { mots.push({ t, texte: mot, exact: t !== null }); t = null; }
  }
  return mots.length ? mots : null;
}

export function lireLrc(texte) {
  const lignes = [];
  let decalage = 0;
  for (const brute of String(texte || '').split(/\r?\n/)) {
    const off = brute.match(/^\[offset:\s*([+-]?\d+)\]/i);
    if (off) { decalage = Number(off[1]) / 1000; continue; }
    const temps = [...brute.matchAll(/\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]/g)];
    const reste = brute.replace(/\[[^\]]*\]/g, '');
    const mots = motsEnrichis(reste, decalage);
    const texteLigne = reste.replace(RE_MOT, '').replace(/\s+/g, ' ').trim();
    if (!temps.length) { if (texteLigne && !/^\[[a-z]+:/i.test(brute)) lignes.push({ t: null, texte: texteLigne }); continue; }
    for (const m of temps) lignes.push({ t: Number(m[1]) * 60 + Number(m[2].replace(':', '.')) - decalage, texte: texteLigne, ...(mots ? { mots } : {}) });
  }
  const synchro = lignes.some((l) => l.t !== null);
  if (synchro) lignes.sort((a, b) => (a.t ?? 0) - (b.t ?? 0));
  return { lignes: lignes.filter((l) => !(synchro && l.t === null)), synchro };
}

// Mots de chaque ligne avec un temps : exacts s'ils sont connus, sinon répartis selon la longueur des mots
// entre le début de la ligne et la suivante (en ne comptant pas les longs blancs instrumentaux).
export function tempsDesMots(lignes) {
  lignes.forEach((l, i) => {
    if (l.t === null) return;
    const mots = l.mots ? l.mots.map((m) => ({ ...m })) : l.texte.split(/\s+/).filter(Boolean).map((texte) => ({ texte, t: null }));
    const suivante = lignes.slice(i + 1).find((x) => x.t !== null)?.t ?? l.t + 4;
    const lettres = mots.reduce((s, m) => s + m.texte.length + 1, 0) || 1;
    const duree = Math.max(0.4, Math.min(suivante - l.t, lettres * 0.085 + 0.6));
    let cumul = 0;
    for (const m of mots) {
      if (m.t === null) m.t = l.t + (cumul / lettres) * duree;
      cumul += m.texte.length + 1;
    }
    l.mots = mots;
  });
  return lignes;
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
  if (res.synchro) tempsDesMots(res.lignes);
  cache.set(titre.id, res);
  return res;
}

export function initParoles({ audio, etat, panneau, liste, info, boutonTrad }) {
  let courant = null, donnees = null, actuelle = -1, motActuel = -1, chargement = 0, traduire = false;

  function afficher(d) {
    donnees = d; actuelle = -1; motActuel = -1;
    liste.textContent = '';
    boutonTrad.hidden = !d.lignes.length;
    if (!d.lignes.length) {
      info.textContent = d.instrumental ? 'Morceau instrumental' : 'Pas de paroles trouvées pour ce titre';
      return;
    }
    const exacts = d.lignes.some((l) => l.mots?.some((m) => m.exact));
    info.textContent = d.synchro ? `Synchronisées${exacts ? ' au mot près' : ''} · ${d.source}` : `Paroles · ${d.source}`;
    d.lignes.forEach((l) => {
      const li = document.createElement('li');
      const vo = document.createElement('span');
      vo.className = 'vo';
      if (d.synchro && l.mots?.length) {
        l.mots.forEach((m, k) => {
          const s = document.createElement('span');
          s.className = 'mot'; s.textContent = m.texte;
          vo.appendChild(s);
          if (k < l.mots.length - 1) vo.appendChild(document.createTextNode(' '));
        });
      } else vo.textContent = l.texte || '♪';
      li.appendChild(vo);
      if (d.synchro && l.t !== null) {
        li.tabIndex = 0;
        li.addEventListener('click', () => { if (!etat.diffusion) { audio.currentTime = Math.max(0, l.t); if (audio.paused) audio.play().catch(() => {}); } });
      }
      liste.appendChild(li);
    });
    if (traduire) ajouterTraduction();
    requestAnimationFrame(() => suivre(true));
  }

  async function ajouterTraduction() {
    const d = donnees;
    if (!d?.lignes.length) return;
    if (!d.fr) {
      boutonTrad.textContent = '…';
      try {
        const r = await fetch('/api/paroles/traduire', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ lignes: d.lignes.map((l) => l.texte) }) });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'Traduction indisponible');
        d.fr = (await r.json()).lignes;
      } catch (e) {
        boutonTrad.textContent = 'FR'; traduire = false; boutonTrad.setAttribute('aria-pressed', 'false');
        info.textContent = e.message; return;
      }
      boutonTrad.textContent = 'FR';
    }
    if (donnees !== d || !traduire) return;
    [...liste.children].forEach((li, i) => {
      const fr = d.fr[i];
      if (fr && fr.trim() && fr.trim().toLowerCase() !== d.lignes[i].texte.trim().toLowerCase() && !li.querySelector('.fr')) {
        const s = document.createElement('span'); s.className = 'fr'; s.textContent = fr; li.appendChild(s);
      }
    });
    requestAnimationFrame(() => suivre(true));
  }

  async function charger() {
    const t = etat.file[etat.index];
    if (!t || panneau.hidden) return;
    if (courant === t.id && donnees) return;
    courant = t.id; donnees = null; liste.textContent = ''; boutonTrad.hidden = true;
    if (t.radio) { info.textContent = 'Pas de paroles pour la radio'; return; }
    if (!etat.api) { info.textContent = 'Paroles indisponibles hors ligne'; return; }
    info.textContent = 'Recherche des paroles…';
    const n = ++chargement;
    const d = await chercher(t, etat.api);
    if (n === chargement && courant === t.id) afficher(d);
  }

  function suivre(forcer = false) {
    if (!donnees?.synchro || panneau.hidden) return;
    const pos = audio.currentTime + 0.2;
    const L = donnees.lignes;
    let i = -1;
    for (let k = 0; k < L.length; k++) { if (L[k].t !== null && L[k].t <= pos) i = k; else if (L[k].t > pos) break; }
    if (i !== actuelle || forcer) {
      const ancien = liste.children[actuelle];
      if (ancien) { ancien.classList.remove('actuelle'); ancien.querySelectorAll('.mot').forEach((s) => s.classList.remove('chante', 'en-cours')); }
      actuelle = i; motActuel = -1;
      const li = liste.children[i];
      if (li) {
        li.classList.add('actuelle');
        const dans = li.getBoundingClientRect().top - liste.getBoundingClientRect().top + liste.scrollTop;
        liste.scrollTo({ top: Math.max(0, dans - liste.clientHeight / 2 + li.offsetHeight / 2), behavior: forcer ? 'auto' : 'smooth' });
      }
    }
    // le mot en cours dans la ligne en cours
    const mots = L[actuelle]?.mots, spans = liste.children[actuelle]?.querySelectorAll('.mot');
    if (!mots || !spans) return;
    let m = -1;
    for (let k = 0; k < mots.length; k++) { if (mots[k].t <= pos) m = k; else break; }
    if (m === motActuel) return;
    motActuel = m;
    spans.forEach((s, k) => { s.classList.toggle('chante', k < m); s.classList.toggle('en-cours', k === m); });
  }

  audio.addEventListener('timeupdate', () => {
    if (panneau.hidden) return;
    const t = etat.file[etat.index];
    if (t && t.id !== courant) charger(); else suivre();
  });
  // timeupdate ne passe que ~4 fois par seconde : pour suivre les mots, on regarde à chaque image tant que c'est ouvert
  const boucle = () => { if (!panneau.hidden && !audio.paused && !document.hidden) suivre(); requestAnimationFrame(boucle); };
  requestAnimationFrame(boucle);

  boutonTrad.addEventListener('click', () => {
    traduire = !traduire;
    boutonTrad.setAttribute('aria-pressed', String(traduire));
    if (traduire) ajouterTraduction(); else { liste.querySelectorAll('.fr').forEach((s) => s.remove()); requestAnimationFrame(() => suivre(true)); }
  });

  return {
    basculer() { panneau.hidden = !panneau.hidden; if (!panneau.hidden) { courant = null; charger(); } return !panneau.hidden; },
    ouvert: () => !panneau.hidden,
  };
}
