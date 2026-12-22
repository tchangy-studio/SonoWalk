// SonoWalk — pont vers l'appli Android (inerte dans un navigateur : NATIF vaut false).
// Dans l'appli Android, la page est livrée dans l'APK et le son est joué par l'appli native (Media3) :
// arrière-plan, écran verrouillé, Android Auto, égaliseur et spectre calculés sur le vrai son.
// La musique du téléphone est lue sans aucun serveur (ApiTelephone, mêmes méthodes que le client Subsonic).

const P = window.SonoWalkAndroid || null;
export const NATIF = !!P;

// ---------- appels asynchrones vers l'appli (réponse rendue par window.__natif.r) ----------
let numero = 0;
const attentes = new Map();
if (NATIF) {
  window.__natif = {
    r(id, json) {
      const f = attentes.get(id);
      if (!f) return;
      attentes.delete(id);
      let v = null;
      try { v = JSON.parse(json); } catch { /* réponse vide */ }
      f(v);
    },
  };
}
function appel(nom, args = {}) {
  return new Promise((ok) => {
    const id = ++numero;
    attentes.set(id, ok);
    P.appel(id, nom, JSON.stringify(args));
  });
}

// ---------- requêtes vers le serveur autres que GET (les GET passent directement par l'appli) ----------
// La page vit sur https://appassets.androidplatform.net : l'appli relaie /api, /rest et /share vers le serveur choisi,
// avec ses propres cookies. Les envois (POST, PUT, DELETE) passent par ici, car l'appli ne voit pas leur contenu autrement.
const vers64 = (buf) => {
  const o = new Uint8Array(buf);
  let s = '';
  for (let i = 0; i < o.length; i += 0x8000) s += String.fromCharCode.apply(null, o.subarray(i, i + 0x8000));
  return btoa(s);
};
const depuis64 = (b) => { const s = atob(b || ''); const o = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) o[i] = s.charCodeAt(i); return o; };
if (NATIF) {
  const fetchOrigine = window.fetch.bind(window);
  window.fetch = async (entree, init) => {
    const req = new Request(entree, init);
    const u = new URL(req.url);
    if (u.origin !== location.origin || req.method === 'GET' || req.method === 'HEAD' || !/^\/(api|rest|share)\//.test(u.pathname)) return fetchOrigine(entree, init);
    const corps = await req.arrayBuffer();
    const entetes = {};
    req.headers.forEach((v, k) => { entetes[k] = v; });
    const r = await appel('requete', { methode: req.method, chemin: u.pathname + u.search, entetes, corps: corps.byteLength ? vers64(corps) : '' });
    if (!r || r.erreur) throw new TypeError('Failed to fetch');
    const vide = r.statut === 204 || r.statut === 304;
    return new Response(vide ? null : depuis64(r.corps), { status: r.statut, headers: r.entetes || {} });
  };
}

// ---------- ce que l'appli expose ----------
export const natif = NATIF ? {
  version: () => P.version(),
  serveur: () => P.serveur(),                       // adresse du serveur choisi, '' si aucun
  permission: () => appel('permission'),            // accès à la musique du téléphone
  essayerServeur: (adresse) => appel('essayerServeur', { adresse }),
  chercherServeurs: () => appel('chercherServeurs'),
  oublierServeur: () => P.oublierServeur(),
  session: (s) => P.session(JSON.stringify(s || {})),      // pour Android Auto : profil ouvert et son jeton Subsonic
  skin: (id) => P.skin(String(id || '')),
  barres: (couleur, clair) => P.barres(couleur, !!clair),
  egaliseur: (r) => P.egaliseur(JSON.stringify(r || {})),
  fondu: (s) => P.fondu?.(Number(s) || 0),
  karaoke: (v) => P.karaoke?.(!!v),
  vitesse: (r) => P.vitesse?.(Number(r) || 1),       // slowed / nightcore, fait par l'appli (ExoPlayer)                  // voix retirée par l'appli (Egaliseur.kt)            // fondu enchaîné, fait par l'appli (deux lecteurs)
  appareil: () => P.appareil?.() || '',               // identifiant du téléphone pour « reprendre sur cet appareil »
  spectre: () => { const s = P.spectre(); return s ? s.split(',').map(Number) : null; },
  telephone: (m, args = {}) => appel('telephone', { m, ...args }),
  empreinte: (args = {}) => appel('empreinte', args),            // empreinte d'Android (Empreinte.kt)
  garder: (id, url) => appel('garder', { id, url }),
  favoris: () => { try { return JSON.parse(P.favoris?.() || '[]'); } catch { return []; } },   // titres du téléphone mis en favori (voiture, notification)
  oublierFichier: (id) => P.oublierFichier(String(id)),
  libre: () => Number(P.libre()),
  fileGardee: () => { try { return JSON.parse(P.fileGardee()); } catch { return null; } },
} : null;

// ---------- le lecteur : mêmes propriétés et événements qu'un <audio>, le son est dans l'appli ----------
// La file entière est confiée à l'appli (elle enchaîne les titres même écran éteint) ; la page suit :
//  « transition » (detail = index joué), « fintitre » (detail = id terminé, pour les écoutes),
//  « fileexterne » (la file a été changée ailleurs : Android Auto, casque…), « erreurtitre »,
//  « aleatoire » (detail = activé ou non, changé ailleurs que dans la page).
export class AudioNatif extends EventTarget {
  constructor() {
    super();
    this.s = { pos: 0, dur: NaN, pause: true, index: -1, sig: '', fin: 0, err: 0, n: 0 };
    this._sig = '';
    this._fin = null;
    this._err = null;
    this._volume = 1;
    this._src = '';
    setInterval(() => this._sonder(), 250);
  }
  get paused() { return this.s.pause; }
  get currentTime() { return this.s.pos; }
  set currentTime(v) { this.s.pos = Number(v) || 0; P.aller(Math.round(this.s.pos * 1000)); }
  get duration() { return this.s.dur; }
  get volume() { return this._volume; }
  set volume(v) { this._volume = Math.max(0, Math.min(1, Number(v))); P.volume(this._volume); }
  get src() { return this._src; }
  set src(u) { this._src = u; }
  play() { P.lecture(); return Promise.resolve(); }
  pause() { P.pause(); }
  suivant() { P.suivant(); }
  precedent() { P.precedent(); }
  modes(aleatoire, repetition) { this._alea = !!aleatoire; this._aleaLe = Date.now(); P.modes(!!aleatoire, String(repetition || 'non')); }
  // titres : [{ id, uri, titre, artiste, album, pochette, cle, duree, radio, js }]
  lireFile(titres, index, { position = 0, lecture = true, aleatoire = false, repetition = 'non' } = {}) {
    const sig = titres.map((t) => t.uri).join('\n');
    const cle = this._cle(sig);
    this.modes(aleatoire, repetition);
    if (cle === this._attendue && this.s.sig === cle && this.s.n === titres.length) {
      P.allerA(index, Math.round(position * 1000), lecture);
    } else {
      P.lireFile(JSON.stringify({ titres, index, position: Math.round(position * 1000), lecture, cle }));
      this._depuis = Date.now();
    }
    this._attendue = cle;
    this._externe = null;
    this.s.index = index;
  }
  // file actuellement dans l'appli (titres tels que la page les avait donnés), pour la reprendre
  fileActuelle() {
    try {
      const f = JSON.parse(P.file() || 'null');
      if (!f || !f.titres?.length) return null;
      this._attendue = f.cle;
      this._externe = null;
      this.s.index = f.index;
      return f;
    } catch { return null; }
  }
  _cle(sig) { let h = 0; for (let i = 0; i < sig.length; i++) h = (h * 31 + sig.charCodeAt(i)) | 0; return `p${sig.length}-${h}`; }
  _emettre(nom, detail) { this.dispatchEvent(new CustomEvent(nom, { detail })); }
  _sonder() {
    let e;
    try { e = JSON.parse(P.etat()); } catch { return; }
    const avant = this.s;
    const s = { pos: e.pos / 1000, dur: e.dur > 0 ? e.dur / 1000 : NaN, pause: !e.joue, index: e.index, sig: e.cle, fin: e.fin, err: e.err, n: e.n };
    this.s = s;
    if (this._fin === null) { this._fin = e.fin; this._err = e.err; }
    const autre = e.n && e.cle !== this._attendue;
    if (autre) {
      // juste après un envoi, l'appli joue encore l'ancienne file un court instant : on ne conclut qu'après 3 s
      if (Date.now() - (this._depuis || 0) > 3000 && this._externe !== e.cle) { this._externe = e.cle; this._emettre('fileexterne'); }
    } else if (e.index !== avant.index && e.index >= 0) this._emettre('transition', e.index);
    if (e.fin !== this._fin) { this._fin = e.fin; if (e.finId) this._emettre('fintitre', e.finId); }
    if (e.err !== this._err) { this._err = e.err; this._emettre('erreurtitre', e.errMsg || ''); }
    // aléatoire touché dans la voiture ou sur la notification : la page suit
    if (e.n && e.alea !== undefined && e.alea !== this._alea && Date.now() - (this._aleaLe || 0) > 1500) { this._alea = e.alea; this._emettre('aleatoire', e.alea); }
    if (s.pause !== avant.pause) this._emettre(s.pause ? 'pause' : 'play');
    if (isFinite(s.dur) && (!isFinite(avant.dur) || e.index !== avant.index)) this._emettre('loadedmetadata');
    if (!s.pause || s.pos !== avant.pos) this._emettre('timeupdate');
    if (e.fini && !avant.fini) this._emettre('ended');
    this.s.fini = e.fini;
  }
}

// ---------- la musique du téléphone : mêmes méthodes que le client Subsonic ----------
const CLE_PLAYLISTS = 'sonowalk.telephone.playlists';
const CLE_ECOUTES = 'sonowalk.telephone.ecoutes';
const lire = (cle, defaut) => { try { return JSON.parse(localStorage.getItem(cle) || 'null') ?? defaut; } catch { return defaut; } };
const ecrire = (cle, v) => { try { localStorage.setItem(cle, JSON.stringify(v)); } catch { /* plein */ } };

export class ApiTelephone {
  constructor() { this.auth = { u: 'telephone' }; this.local = true; }
  async _t(m, args) { const r = await natif.telephone(m, args); if (r?.erreur) throw new Error(r.erreur); return r; }
  ping() { return Promise.resolve({ status: 'ok' }); }
  url() { return ''; }
  async albums(type = 'newest', taille = 60, decalage = 0) {
    if (type === 'starred') return [];      // sur le téléphone, on met en favori des titres, pas des albums
    if (type === 'frequent' || type === 'recent') {
      const ecoutes = lire(CLE_ECOUTES, {});
      const tous = await this._t('albums', { type: 'newest', taille: 100000, decalage: 0 });
      const score = (a) => (type === 'frequent' ? ecoutes[a.id]?.n : ecoutes[a.id]?.le) || 0;
      return tous.filter(score).sort((x, y) => score(y) - score(x)).slice(decalage, decalage + taille);
    }
    return this._t('albums', { type, taille, decalage });
  }
  album(id) { return this._t('album', { id }); }
  aleatoire(taille = 30) { return this._t('aleatoire', { taille }); }
  recherche(texte) { return this._t('recherche', { texte }); }
  titre(id) { return this._t('titre', { id }); }
  titresFavoris() { return this._t('titres', { ids: natif.favoris() }); }
  similaires() { return Promise.resolve([]); }
  parGenre(genre, n = 200) { return this._t('genre', { genre, n }); }
  titresArtiste(id) { return this._t('artiste', { id }); }
  async playlists() {
    return lire(CLE_PLAYLISTS, []).map((p) => ({ id: p.id, name: p.name, songCount: p.ids.length, owner: 'telephone', created: p.le }));
  }
  async playlist(id) {
    const p = lire(CLE_PLAYLISTS, []).find((x) => x.id === id);
    if (!p) throw new Error('Playlist introuvable');
    const titres = await this._t('titres', { ids: p.ids });
    return { id: p.id, name: p.name, owner: 'telephone', songCount: titres.length, entry: titres };
  }
  async majPlaylist(id, ids) {
    const l = lire(CLE_PLAYLISTS, []);
    const p = l.find((x) => x.id === id);
    if (!p) throw new Error('Playlist introuvable');
    p.ids = ids.filter((i) => String(i).startsWith('tel-t'));
    ecrire(CLE_PLAYLISTS, l);
    return { status: 'ok' };
  }
  async creerPlaylist(nom, ids) {
    const l = lire(CLE_PLAYLISTS, []);
    l.push({ id: `tel-p${Date.now()}`, name: nom, ids: ids.filter((i) => String(i).startsWith('tel-t')), le: new Date().toISOString() });
    ecrire(CLE_PLAYLISTS, l);
    return { status: 'ok' };
  }
  async appel(methode, params = {}) {
    if (methode === 'deletePlaylist') { ecrire(CLE_PLAYLISTS, lire(CLE_PLAYLISTS, []).filter((p) => p.id !== params.id)); return { status: 'ok' }; }
    if (methode === 'updatePlaylist') {      // retirer un titre (même paramètre que Subsonic : songIndexToRemove)
      const l = lire(CLE_PLAYLISTS, []);
      const p = l.find((x) => x.id === params.playlistId);
      const i = Number(params.songIndexToRemove);
      if (p && i >= 0 && i < p.ids.length) { p.ids.splice(i, 1); ecrire(CLE_PLAYLISTS, l); }
      return { status: 'ok' };
    }
    if (methode === 'scrobble') return this.scrobbler(params.id);
    return { status: 'ok' };
  }
  async partager() { throw new Error('Le partage demande un serveur SonoWalk.'); }
  async scrobbler(id) {
    const t = await this.titre(id).catch(() => null);
    if (!t?.albumId) return;
    const e = lire(CLE_ECOUTES, {});
    const a = e[t.albumId] || { n: 0, le: 0 };
    e[t.albumId] = { n: a.n + 1, le: Date.now() };
    ecrire(CLE_ECOUTES, e);
  }
  pochette(id, taille = 400) { return id ? `/natif/pochette/${encodeURIComponent(id)}?t=${taille}` : ''; }
  flux(id) { return `natif:tel/${String(id).replace(/^tel-t/, '')}`; }
}

// ---------- le profil « Ce téléphone » (gardé sur le téléphone) ----------
const CLE_PROFIL = 'sonowalk.telephone.profil';
export function profilTelephone() {
  return { id: 'telephone', nom: 'Ce téléphone', type: 'local', local: true, actif: true, couleur: '#FF8A3D', avatar: 'd:2',
    theme: 'clair', skin: 'retro-99', egaliseur: null, ...lire(CLE_PROFIL, {}) };
}
export function garderProfilTelephone(p) {
  const { theme, skin, egaliseur, couleur, avatar, police } = p;
  ecrire(CLE_PROFIL, { theme, skin, egaliseur, couleur, avatar, police });
}

// ---------- écrans propres à l'appli ----------
const echap = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// Adresse du serveur : « 192.168.1.20:8090 », « sonowalk.home », « https://musique.exemple.fr »…
// ou recherche sur le réseau ; et pour qui n'a pas encore de serveur, le guide d'installation.
export function demanderServeur({ fenetre, toast }) {
  return new Promise((fini) => {
    const actuel = natif.serveur();
    const z = document.createElement('div');
    z.className = 'natif-serveur';
    z.innerHTML = `<button type="button" class="bouton accent natif-chercher" data-chercher>Chercher sur le réseau</button>
      <div class="natif-trouves"></div>
      <p class="discret">Ou tape l’adresse du serveur, telle que tu l’ouvres dans le navigateur :</p>
      <label class="champ"><span>Adresse</span><input type="url" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false"
        placeholder="192.168.1.20:8090" value="${echap(actuel.replace(/^https?:\/\//, ''))}"></label>
      <p class="discret petit" data-etat></p>
      <div class="natif-actions">
        ${actuel ? '<button type="button" class="bouton secondaire" data-oublier>Oublier ce serveur</button>' : ''}
        <button type="button" class="bouton" data-essayer>Se connecter</button>
      </div>
      <button type="button" class="lien natif-installer" data-installer>Je n’ai pas encore de serveur SonoWalk</button>`;
    const d = fenetre(actuel ? 'Serveur SonoWalk' : 'Se connecter à un serveur', z);
    const champ = z.querySelector('input');
    const etat = z.querySelector('[data-etat]');
    const brancher = async (a) => {
      etat.textContent = 'Connexion…';
      const r = await natif.essayerServeur(a);
      if (!r?.ok) { etat.textContent = r?.erreur || 'Aucun serveur SonoWalk à cette adresse.'; return; }
      d.close();
      toast(`Serveur trouvé : ${r.adresse}`);
      localStorage.setItem('sonowalk.android.source', 'serveur');
      fini(true);
      setTimeout(() => location.reload(), 600);
    };
    const essayer = () => { const a = champ.value.trim(); if (a) brancher(a); else champ.focus(); };
    z.querySelector('[data-essayer]').onclick = essayer;
    champ.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); essayer(); } });
    const zoneTrouves = z.querySelector('.natif-trouves');
    const bChercher = z.querySelector('[data-chercher]');
    bChercher.onclick = async () => {
      bChercher.disabled = true;
      bChercher.textContent = 'Recherche sur le réseau…';
      zoneTrouves.innerHTML = '';
      const r = await natif.chercherServeurs();
      bChercher.disabled = false;
      bChercher.textContent = 'Chercher à nouveau';
      const l = r?.serveurs || [];
      if (!l.length) {
        zoneTrouves.innerHTML = `<p class="discret petit">${echap(r?.erreur || `Aucun serveur SonoWalk trouvé sur ce réseau (${r?.reseau || 'wifi'}). Le téléphone et le serveur doivent être sur le même wifi.`)}</p>`;
        return;
      }
      zoneTrouves.replaceChildren(...l.map((s) => {
        const b = document.createElement('button');
        b.type = 'button'; b.className = 'natif-trouve';
        b.innerHTML = '<b></b><small></small>';
        b.querySelector('b').textContent = s.adresse;
        b.querySelector('small').textContent = s.installe ? (s.profils.length ? s.profils.join(', ') : 'Aucun profil') : 'Tout neuf : à mettre en route';
        b.onclick = () => brancher(s.adresse);
        return b;
      }));
    };
    z.querySelector('[data-installer]').onclick = () => { d.close(); guideInstallation({ fenetre, toast }).then(fini); };
    z.querySelector('[data-oublier]')?.addEventListener('click', () => {
      if (!confirm('Oublier ce serveur ? La musique du téléphone reste disponible.')) return;
      natif.oublierServeur();
      localStorage.setItem('sonowalk.android.source', 'telephone');
      d.close(); fini(true);
      location.reload();
    });
    d.addEventListener('close', () => fini(false), { once: true });
  });
}

// ---------- Installer un serveur SonoWalk (guide pas à pas, sans rien avoir à chercher) ----------
const DEPOT = 'https://raw.githubusercontent.com/tchangy-studio/SonoWalk/main/deploy/installation';
const GUIDES = {
  nas: {
    nom: 'NAS', titre: 'Sur un NAS (UGREEN, Synology, QNAP…)',
    etapes: [
      'Ouvre l’appli Docker du NAS (UGREEN : Docker ; Synology : Container Manager ; QNAP : Container Station).',
      'Crée un « Projet » nommé sonowalk et colle le fichier de configuration (bouton ci-dessous pour l’envoyer sur ton ordinateur).',
      'Dans ce fichier, mets le chemin de ta musique sur le NAS à la place de ${MUSIQUE_DIR…} (exemple : /volume1/Musique).',
      'Démarre le projet, attends une minute, puis reviens ici et touche « C’est installé ».',
    ],
    commande: '', fichier: `${DEPOT}/NAS.md`,
  },
  windows: {
    nom: 'PC Windows', titre: 'Sur le PC de la maison (Windows)',
    etapes: [
      'Installe Docker Desktop (gratuit) depuis docker.com et lance-le.',
      'Ouvre PowerShell et colle la commande ci-dessous (bouton « Envoyer » pour la recevoir sur le PC).',
      'Choisis le dossier de ta musique dans la fenêtre qui s’ouvre. C’est tout : SonoWalk démarre tout seul.',
      'Laisse le PC allumé quand tu veux écouter, puis reviens ici et touche « C’est installé ».',
    ],
    commande: `irm ${DEPOT}/installer.ps1 | iex`,
  },
  linux: {
    nom: 'Raspberry Pi / Linux', titre: 'Sur un Raspberry Pi ou un ordinateur Linux',
    etapes: [
      'Il faut Docker (sur un Raspberry Pi : curl -fsSL https://get.docker.com | sh).',
      'Dans le terminal, colle la commande ci-dessous et indique le dossier de ta musique quand elle le demande.',
      'Attends le message « SonoWalk est prêt ! », puis reviens ici et touche « C’est installé ».',
    ],
    commande: `curl -fsSL ${DEPOT}/installer.sh | sh`,
  },
};
export function guideInstallation({ fenetre, toast }) {
  return new Promise((fini) => {
    let choix = 'nas';
    const z = document.createElement('div');
    z.className = 'natif-guide';
    const d = fenetre('Installer SonoWalk à la maison', z);
    const dessiner = () => {
      const g = GUIDES[choix];
      z.innerHTML = `<p class="discret">Le serveur garde toute ta musique, les profils de la famille, les radios et la diffusion vers la télé.
        Il tourne chez toi : rien ne part ailleurs. Il faut une machine allumée à la maison :</p>
        <div class="natif-onglets">${Object.entries(GUIDES).map(([k, x]) => `<button type="button" class="puce${k === choix ? ' actif' : ''}" data-g="${k}">${x.nom}</button>`).join('')}</div>
        <h3>${echap(g.titre)}</h3>
        <ol class="natif-etapes">${g.etapes.map((e) => `<li>${echap(e)}</li>`).join('')}</ol>
        ${g.commande ? `<pre class="natif-commande">${echap(g.commande)}</pre>` : ''}
        <div class="natif-actions">
          <button type="button" class="bouton secondaire" data-envoyer>${g.commande ? 'Envoyer la commande' : 'Envoyer le guide'}</button>
          ${g.commande ? '<button type="button" class="bouton secondaire" data-copier>Copier</button>' : ''}
          <button type="button" class="bouton accent" data-fait>C’est installé</button>
        </div>`;
      z.querySelectorAll('[data-g]').forEach((b) => { b.onclick = () => { choix = b.dataset.g; dessiner(); }; });
      z.querySelector('[data-envoyer]').onclick = () => P.partager('Installer SonoWalk',
        `${g.titre}\n\n${g.etapes.map((e, i) => `${i + 1}. ${e}`).join('\n')}\n\n${g.commande || `Guide et fichier de configuration : ${g.fichier}\nFichier : ${DEPOT}/docker-compose.yml`}\n`);
      z.querySelector('[data-copier]')?.addEventListener('click', async () => {
        try { await navigator.clipboard.writeText(g.commande); toast('Commande copiée'); } catch { toast('Copie impossible : utilise « Envoyer »'); }
      });
      z.querySelector('[data-fait]').onclick = () => { d.close(); demanderServeur({ fenetre, toast }).then(fini); setTimeout(() => document.querySelector('.natif-chercher')?.click(), 300); };
    };
    dessiner();
  });
}

const ICONE_TEL = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M10.5 18.5h3"/></svg>';
const ICONE_MAISON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 11 12 4l8.5 7"/><path d="M6 9.5V20h12V9.5"/><path d="M10 20v-5.5h4V20"/></svg>';

// Premier lancement sans serveur : deux portes d'entrée
export function afficherBienvenue({ telephone, serveur }) {
  const ecran = document.getElementById('ecran-profils');
  ecran.querySelector('h1').textContent = 'Bienvenue dans SonoWalk';
  ecran.querySelector('h1 + p').textContent = 'Ta musique, tes skins, ton égaliseur, tes radios. L’appli est gratuite et rien n’est collecté.';
  const liste = document.getElementById('liste-profils');
  liste.className = 'natif-portes';
  liste.innerHTML = `<button type="button" class="natif-porte" data-p="tel"><i>${ICONE_TEL}</i><b>La musique de ce téléphone</b>
      <small>Sans compte et sans serveur : SonoWalk lit les morceaux déjà présents sur le téléphone.</small></button>
    <button type="button" class="natif-porte" data-p="srv"><i>${ICONE_MAISON}</i><b>Mon serveur SonoWalk</b>
      <small>Toute la bibliothèque de la maison, les profils, les radios, le hors ligne et la diffusion vers la télé.</small></button>`;
  liste.querySelector('[data-p=tel]').onclick = telephone;
  liste.querySelector('[data-p=srv]').onclick = serveur;
}

// Sur l'écran « Qui écoute ? » du serveur : une carte de plus pour la musique du téléphone
export function completerProfils(liste, telephone) {
  const b = document.createElement('button');
  b.className = 'profil natif-tel';
  b.innerHTML = `<span>${ICONE_TEL}</span><b>Ce téléphone</b><small>Sans serveur</small>`;
  b.onclick = telephone;
  liste.append(b);
}

// Menu du profil : passer du téléphone au serveur et inversement, adresse du serveur
export function completerMenu(zone, d, { profil, telephone, profils, serveur }) {
  zone.querySelector('a[href*="SonoWalk-Rip"]')?.remove();          // outil Windows : rien à faire sur le téléphone
  const ajout = (icone, texte, f) => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'menu-moi-item';
    b.innerHTML = `<span>${icone}</span>`;
    b.append(texte);
    b.onclick = () => { d.close(); f(); };
    zone.append(b);
  };
  if (profil.local) {
    const ch = zone.querySelector('[data-m="profils"]');
    if (ch) ch.remove();
    if (natif.serveur()) ajout('⇄', 'Profils du serveur SonoWalk', profils);
    else ajout('🏠', 'Se connecter à un serveur SonoWalk', serveur);
  } else {
    ajout('📱', 'Musique de ce téléphone', telephone);
  }
  if (natif.serveur()) ajout('🔧', 'Adresse du serveur', serveur);
  const v = document.createElement('p');
  v.className = 'discret petit natif-version';
  v.textContent = `SonoWalk pour Android ${natif.version()} · rien n’est collecté · illustrations de profil créées avec Gemini (Google)`;
  zone.append(v);
}

// ---------- Hors ligne : la file en cours, gardée d'avance sans rien demander ----------
export function carteFileGardee() {
  const f = natif.fileGardee();
  if (!f || !f.titres) return null;
  const mo = f.octets >= 1e9 ? `${(f.octets / 1e9).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Go` : `${Math.round(f.octets / 1e6)} Mo`;
  const s = document.createElement('section');
  s.className = 'hl-carte hl-file';
  s.innerHTML = `<div class="hl-chiffres"><b>${f.entiers}/${f.titres}</b><span>titres de la file en cours gardés · ${mo}</span></div>
    <div class="hl-jauge"><i style="width:${Math.round((f.entiers / f.titres) * 100)}%"></i></div>
    <p class="discret petit">Gardés tout seuls pendant l’écoute (toute la file en wifi, les 2 suivants en données mobiles) : la musique continue si le serveur coupe. Une nouvelle file prend leur place.</p>`;
  return s;
}

// ---------- Boutique de skins (appli Android) : l'appli est gratuite, certains skins s'achètent une fois ----------
export async function afficherBoutique(grille, { appliquer, toast }) {
  let zone = document.getElementById('boutique-skins');
  if (!zone) { zone = document.createElement('section'); zone.id = 'boutique-skins'; zone.className = 'boutique'; grille.after(zone); }
  const r = await appel('boutique');
  const produits = r?.produits || [];
  if (!produits.length) {
    zone.innerHTML = `<h2>Boutique</h2><p class="discret boutique-vide">De nouveaux skins arrivent bientôt ici.</p>`;
    return;
  }
  zone.innerHTML = `<h2>Boutique</h2><p class="discret petit">L’appli reste gratuite : chaque skin s’achète une fois et reste à ton compte Google
    (il revient si tu réinstalles l’appli).${r.disponible ? '' : ' Google Play n’est pas joignable pour l’instant.'}</p><div class="grille-skins boutique-grille"></div>`;
  const g = zone.querySelector('.boutique-grille');
  g.replaceChildren(...produits.map((p) => {
    const b = document.createElement('button');
    b.className = 'carte-skin carte-boutique' + (p.possede ? ' possede' : '');
    b.innerHTML = `${p.apercu ? `<img src="boutique/${encodeURIComponent(p.id)}/${echap(encodeURI(p.apercu))}" alt="">` : ''}<b></b><small></small>
      <span class="prix">${p.possede ? 'Installé' : echap(p.prix || '—')}</span>${p.nouveau && !p.possede ? '<span class="badge-nouveau">Nouveau</span>' : ''}`;
    b.querySelector('b').textContent = p.nom;
    b.querySelector('small').textContent = p.description || '';
    b.onclick = async () => {
      if (p.possede) { appliquer(p.id); return; }
      if (!r.disponible) { toast('Google Play n’est pas joignable : réessaie avec du réseau.'); return; }
      const a = await appel('acheter', { id: p.id });
      if (a?.ok) { toast(`Merci ! « ${p.nom} » est à toi.`); appliquer(p.id); }
      else if (a?.enAttente) toast('Paiement en attente : le skin arrivera dès qu’il sera validé.');
      else if (!a?.annule) toast(a?.erreur || 'Achat non abouti.');
    };
    return b;
  }));
}
