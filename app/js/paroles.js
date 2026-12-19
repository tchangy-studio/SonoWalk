// Paroles synchronisées (17/12/2026, idée reprise de Butler Music).
// 1) d'abord celles de Navidrome (getLyricsBySongId : fichier .lrc à côté du morceau, ou paroles dans les tags),
// 2) sinon celles que le serveur SonoWalk trouve sur LRCLIB (base libre et gratuite), gardées en cache sur le serveur.
// Synchronisées : la ligne en cours est centrée, le mot chanté s'allume ; toucher une ligne y amène la musique.
// Mots : allumés un par un seulement si le fichier donne leur temps exact (LRC « enrichi » : <mm:ss.xx>mot).
// Traduction en français à la demande (bouton FR) : faite sur l'appareil (traduction.js, moteur Firefox Translations).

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

// Mots : seulement quand le fichier donne le temps de chaque mot (LRC enrichi). Pas d'estimation (choix de Tchangy Studio,
// 17/12 : « on ne fait pas d'approximation, on reste pro ») : sans temps par mot, c'est la ligne entière qui s'allume.
// Un mot sans temps dans une ligne enrichie prend celui du mot précédent (jamais un temps inventé).
export function tempsDesMots(lignes) {
  lignes.forEach((l) => {
    if (l.t === null || !l.mots?.some((m) => m.exact)) { delete l.mots; return; }
    let dernier = l.t;
    l.mots = l.mots.map((m) => { const r = { ...m, t: m.t ?? dernier }; dernier = r.t; return r; });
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
      const r = await fetch(`/api/paroles?${q}`, { credentials: 'same-origin', cache: 'no-cache' });
      if (r.ok) {
        const d = await r.json();
        const lrc = d.synchro ? lireLrc(d.synchro) : null;
        if (lrc?.lignes.length) res = { ...lrc, source: 'LRCLIB' };
        else if (!res && d.texte) res = { synchro: false, lignes: d.texte.split(/\r?\n/).map((x) => ({ t: null, texte: x.trim() })), source: 'LRCLIB' };
        else if (!res && d.instrumental) res = { synchro: false, lignes: [], instrumental: true, source: 'LRCLIB' };
        else if (!res && d.refuse) res = { synchro: false, lignes: [], refuse: true, source: 'LRCLIB' };
      }
    } catch { /* hors ligne ou serveur ancien */ }
  }
  res = res || { synchro: false, lignes: [] };
  res.artiste = titre.artist || ''; res.titre = titre.title || '';
  if (res.synchro) tempsDesMots(res.lignes);
  if (res.synchro) {                                   // décalage réglé pour ce titre (paroles en avance / en retard)
    try {
      const q = new URLSearchParams({ artiste: titre.artist || '', titre: titre.title || '' });
      const r = await fetch(`/api/paroles/decalage?${q}`, { credentials: 'same-origin', cache: 'no-cache' });
      if (r.ok) res.decalage = Number((await r.json()).decalage) || 0;
    } catch { /* hors ligne : sans décalage */ }
    res.artiste = titre.artist || ''; res.titre = titre.title || '';
  }
  if (res.synchro) cache.set(titre.id, res);   // sans minutage : on redemandera au serveur (il peut trouver mieux)
  return res;
}

// Langue des paroles, sans rien télécharger : on compte les petits mots les plus courants de chaque langue.
const MOTS_LANGUE = {
  en: 'the you and i to a it me my is in that your we on of be don\'t i\'m it\'s all no what so love just know can for this with like oh yeah baby',
  fr: 'je tu le la les et de des un une est pas que qui en moi toi mon ma ne on dans pour sur c\'est j\'ai elle il nous vous mais plus au du',
  es: 'el la que de y me no te en mi tu lo es un una por con se yo para como pero qué más amor quiero eres porque mis todo',
  it: 'il la che di e non mi ti un una è per con io tu sei ma come più amore cosa sono questo anche nel della',
  de: 'ich du die der das und nicht ist ein eine mich dich mir dir wir es zu in mit auf so sie was wie auch noch nur',
  pt: 'o a que de e não me eu você um uma é do da em meu minha te com para mais por se tudo quero amor sou',
};
const ENSEMBLES = Object.fromEntries(Object.entries(MOTS_LANGUE).map(([k, v]) => [k, new Set(v.split(' '))]));
export const NOMS_LANGUE = { en: 'anglais', fr: 'français', es: 'espagnol', it: 'italien', de: 'allemand', pt: 'portugais' };

export function detecterLangue(lignes) {
  const mots = lignes.map((l) => l.texte || '').join(' ').toLowerCase().replace(/[’]/g, "'").match(/[\p{L}']+/gu) || [];
  if (mots.length < 8) return '?';
  const scores = Object.entries(ENSEMBLES).map(([k, s]) => [k, mots.reduce((n, m) => n + (s.has(m) ? 1 : 0), 0)]).sort((a, b) => b[1] - a[1]);
  const [[premier, a], [, b]] = scores;
  return a >= 4 && a >= b * 1.3 ? premier : '?';
}

export function initParoles({ audio, etat, panneau, liste, info, boutonTrad }) {
  const oublierParoles = () => { cache.forEach((v, k) => { if (v === donnees) cache.delete(k); }); };
  let courant = null, donnees = null, actuelle = -1, motActuel = -1, chargement = 0, traduire = false;

  function afficher(d) {
    donnees = d; actuelle = -1; motActuel = -1;
    liste.textContent = '';
    // FR : caché si la chanson est déjà en français, grisé pour une langue que le traducteur ne connaît pas
    d.langue = d.langue || detecterLangue(d.lignes);
    const traduisible = typeof WebAssembly === 'object' && ['en', 'es', 'it', 'de', 'pt', '?'].includes(d.langue);
    boutonTrad.hidden = !d.lignes.length || d.langue === 'fr';
    boutonTrad.disabled = !traduisible;
    boutonTrad.title = traduisible ? 'Traduire en français (sur cet appareil)'
      : NOMS_LANGUE[d.langue] ? `Paroles en ${NOMS_LANGUE[d.langue]} : traduction pas encore disponible` : 'Traduction impossible sur cet appareil';
    if (!d.lignes.length) {
      info.textContent = d.instrumental ? 'Morceau instrumental' : d.refuse ? 'Paroles masquées : signalées fausses pour ce titre'
        : 'Pas de paroles trouvées pour ce titre';
      return;
    }
    const exacts = d.lignes.some((l) => l.mots?.some((m) => m.exact));
    info.textContent = d.synchro ? `Synchronisées${exacts ? ' au mot près' : ''} · ${d.source}` : `Paroles · ${d.source}`;
    // Paroles d'une autre chanson (LRCLIB se trompe parfois) : un adulte peut les masquer pour ce titre (19/12)
    if (d.source === 'LRCLIB' && etat.profil?.type === 'parent' && !etat.profil?.local) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'paroles-fausses'; b.textContent = 'Pas les bonnes paroles ?';
      b.onclick = async () => {
        if (!confirm(`Masquer ces paroles pour « ${d.titre} » ? Elles ne s'afficheront plus, pour personne.`)) return;
        try {
          const r = await fetch('/api/paroles/fausses', { method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ artiste: d.artiste, titre: d.titre, fausses: true }) });
          if (!r.ok) throw new Error();
          oublierParoles();
          liste.replaceChildren();
          info.textContent = 'Paroles masquées : signalées fausses pour ce titre';
          boutonTrad.hidden = true;
        } catch { b.textContent = 'Impossible pour l’instant, réessaie'; }
      };
      info.append(' · ', b);
    }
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
        li.addEventListener('click', () => { if (!etat.diffusion) { audio.currentTime = Math.max(0, l.t + (d.decalage || 0)); if (audio.paused) audio.play().catch(() => {}); } });
      }
      liste.appendChild(li);
    });
    if (traduire && traduisible) ajouterTraduction();
    else if (traduisible) prechaufferTraduction(d);
    afficherDecalage();
    requestAnimationFrame(() => suivre(true));
  }

  // Réglage du décalage (− / +) : seulement pour des paroles synchronisées, gardé sur le serveur pour ce titre
  const boiteDecalage = document.getElementById('paroles-decalage');
  let minuterieDecalage = 0;
  function afficherDecalage() {
    if (!boiteDecalage) return;
    boiteDecalage.hidden = !donnees?.synchro;
    const v = donnees?.decalage || 0;
    boiteDecalage.querySelector('output').textContent = v ? `${v > 0 ? '+' : '−'}${Math.abs(v).toFixed(1).replace('.', ',')} s` : 'calé';
  }
  boiteDecalage?.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-pas]');
    const d = donnees;
    if (!b || !d?.synchro) return;
    d.decalage = Math.round(((d.decalage || 0) + Number(b.dataset.pas)) * 10) / 10;
    afficherDecalage();
    suivre(true);
    clearTimeout(minuterieDecalage);
    minuterieDecalage = setTimeout(() => {
      fetch('/api/paroles/decalage', { method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ artiste: d.artiste, titre: d.titre, decalage: d.decalage }) }).catch(() => {});
    }, 1000);
  });

  // Le traducteur se prépare en fond dès que les paroles s'affichent (wifi seulement) : FR répond tout de suite ensuite
  let prechauffe = false;
  function prechaufferTraduction(d) {
    const c = navigator.connection;
    if (prechauffe || (c && (c.saveData || c.type === 'cellular'))) return;
    const ligne = d.lignes.find((l) => l.texte && l.texte !== '♪')?.texte;
    if (!ligne) return;
    prechauffe = true;
    setTimeout(() => { import('./traduction.js').then((m) => m.traduire([ligne], d.langue)).catch(() => { prechauffe = false; }); }, 1500);
  }

  async function ajouterTraduction() {
    const d = donnees;
    if (!d?.lignes.length) return;
    if (!d.fr) {
      boutonTrad.textContent = '…';
      const avant = info.textContent;
      const lent = setTimeout(() => { if (donnees === d) info.textContent = 'Préparation du traducteur (1re fois)…'; }, 1500);
      try {
        const { traduire: traduireIci } = await import('./traduction.js');   // chargé seulement au premier appui sur FR
        d.fr = await traduireIci(d.lignes.map((l) => l.texte), d.langue);
      } catch (e) {
        clearTimeout(lent);
        boutonTrad.textContent = 'FR'; traduire = false; boutonTrad.setAttribute('aria-pressed', 'false');
        info.textContent = `Traduction impossible : ${e?.message || e}`; return;
      }
      clearTimeout(lent);
      if (donnees === d) info.textContent = avant;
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
    const pos = audio.currentTime + 0.2 - (donnees.decalage || 0);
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
