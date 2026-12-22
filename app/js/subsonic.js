// Client minimal de l'API Subsonic (Navidrome et tout serveur compatible).
// Authentification par jeton : t = md5(motdepasse + sel), s = sel.
// Le mot de passe n'est jamais stocké : seuls le jeton et le sel le sont.

const CLIENT = 'sonowalk';
const VERSION_API = '1.16.1';

export function creerJeton(motDePasse) {
  const sel = Array.from(crypto.getRandomValues(new Uint8Array(8)))
    .map((o) => o.toString(16).padStart(2, '0')).join('');
  return { t: md5(motDePasse + sel), s: sel };
}

const ILLISIBLES = ['wma', 'ape', 'wv', 'mpc', 'ra', 'aiff', 'aif', 'dsf', 'dff', 'tta'];
export const lisible = (suffixe) => !ILLISIBLES.includes(String(suffixe || '').toLowerCase());

// Fichiers sans étiquette : Navidrome les donne avec « [Unknown Artist] » et le nom du fichier comme titre.
// Pour l'affichage, on reprend l'artiste du dossier (« MC Solaar/Cinquième As/… ») et on retire le numéro de piste
// collé au titre (« 05 - I'll Never Tell », « track 07 - ks choice - virgin state of mind »). Les fichiers ne changent pas.
const ARTISTE_INCONNU = /^\s*(\[?unknown artist\]?)?\s*$/i;
const PAS_UN_ARTISTE = /^(compilations?|divers|various artists|soundtracks?|bandes originales|_.*)$/i;
export function soigner(t) {
  if (!t || typeof t.title !== 'string') return t;
  const inconnu = ARTISTE_INCONNU.test(t.artist || '');
  let { artist, title } = t;
  const m = title.match(/^track \d+ - (.+?) - (.+)$/i);
  if (m) { title = m[2].trim(); if (inconnu) artist = m[1].trim(); }
  else if (inconnu && /^[^-]{2,40}-\d{1,2}-\S/.test(title)) {            // « janet jackson-02-you aint right »
    const [, a, reste] = title.match(/^([^-]+)-\d{1,2}-(.+)$/);
    artist = a.trim(); title = reste.replace(/[-_]+/g, ' ').trim();
  } else if (inconnu) {
    const p = String(t.path || '').replace(/^\/music\//, '').split('/');
    if (p.length >= 3 && !PAS_UN_ARTISTE.test(p[0])) artist = p[0];
  }
  // étiquette décalée : artiste « track 12 », titre « alison krauss - that kind of love »
  if (/^(track|cd|piste)\s*\d+$/i.test(String(artist || '').trim()) && title.includes(' - ')) {
    const i = title.indexOf(' - ');
    artist = title.slice(0, i).trim(); title = title.slice(i + 3).trim();
  }
  if (!t.track) title = title.replace(/^\d{1,2}\s*-\s+(?=\S)/, '');
  return artist === t.artist && title === t.title ? t : { ...t, artist, title };
}
const soignerTous = (l) => (l || []).map(soigner);

export class Subsonic {
  constructor({ serveur, utilisateur, t, s }) {
    this.serveur = serveur.replace(/\/+$/, '');
    this.auth = { u: utilisateur, t, s, v: VERSION_API, c: CLIENT, f: 'json' };
  }

  url(methode, params = {}) {
    const q = new URLSearchParams({ ...this.auth, ...params });
    return `${this.serveur}/rest/${methode}?${q}`;
  }

  async appel(methode, params = {}) {
    const rep = await fetch(this.url(methode, params));
    if (!rep.ok) throw new Error(`Serveur injoignable (${rep.status})`);
    const corps = (await rep.json())['subsonic-response'];
    if (!corps || corps.status !== 'ok') {
      throw new Error(corps?.error?.message || 'Réponse invalide du serveur');
    }
    return corps;
  }

  ping() { return this.appel('ping'); }

  async albums(type = 'newest', taille = 60, decalage = 0) {
    const r = await this.appel('getAlbumList2', { type, size: taille, offset: decalage });
    return r.albumList2?.album || [];
  }

  async album(id) {
    const r = await this.appel('getAlbum', { id });
    if (r.album?.song) r.album.song = soignerTous(r.album.song);
    return r.album;
  }

  async aleatoire(taille = 30) {
    const r = await this.appel('getRandomSongs', { size: taille });
    return soignerTous(r.randomSongs?.song);
  }

  async recherche(texte) {
    const r = await this.appel('search3', { query: texte, albumCount: 30, songCount: 150, artistCount: 10 });
    const s = r.searchResult3 || {};
    if (s.song) s.song = soignerTous(s.song);
    return s;
  }

  async titre(id) {
    const r = await this.appel('getSong', { id });
    return soigner(r.song);
  }

  // titres favoris (étoilés) du profil : le cœur dans la voiture et sur la notification de l'appli Android
  async titresFavoris() {
    const r = await this.appel('getStarred2');
    return soignerTous(r.starred2?.song);
  }

  // titres proches (Navidrome s'appuie sur Last.fm s'il est configuré ; sinon la liste peut être vide)
  async similaires(id, n = 50) {
    const r = await this.appel('getSimilarSongs2', { id, count: n }).catch(() => null);
    return soignerTous(r?.similarSongs2?.song);
  }

  async parGenre(genre, n = 200) {
    const r = await this.appel('getSongsByGenre', { genre, count: n });
    return soignerTous(r.songsByGenre?.song);
  }

  async titresArtiste(artisteId) {
    const r = await this.appel('getArtist', { id: artisteId });
    const albums = (r.artist?.album || []).slice(0, 8);
    const detail = await Promise.all(albums.map((a) => this.album(a.id).catch(() => null)));
    return detail.filter(Boolean).flatMap((a) => a.song || []);
  }

  async playlists() {
    const r = await this.appel('getPlaylists');
    return r.playlists?.playlist || [];
  }

  async playlist(id) {
    const r = await this.appel('getPlaylist', { id });
    const p = r.playlist || {};
    p.entry = soignerTous(p.entry || []);
    return p;
  }

  async creerPlaylist(nom, idsTitres) {
    const q = new URLSearchParams({ ...this.auth, name: nom });
    idsTitres.forEach((id) => q.append('songId', id));
    const rep = await fetch(`${this.serveur}/rest/createPlaylist?${q}`);
    return (await rep.json())['subsonic-response'];
  }

  // remplace les titres d'une playlist existante (createPlaylist avec playlistId, API Subsonic 1.14+)
  async majPlaylist(id, idsTitres) {
    const q = new URLSearchParams({ ...this.auth, playlistId: id });
    idsTitres.forEach((t) => q.append('songId', t));
    const rep = await fetch(`${this.serveur}/rest/createPlaylist?${q}`);
    const r = (await rep.json())['subsonic-response'];
    if (r?.status !== 'ok') throw new Error(r?.error?.message || 'refusé par le serveur');
    return r;
  }

  async partager(id, description = '') {
    const r = await this.appel('createShare', { id, description });
    return r.shares?.share?.[0]?.url;
  }

  scrobbler(id) { return this.appel('scrobble', { id, submission: true }).catch(() => {}); }

  pochette(id, taille = 400) { return id ? this.url('getCoverArt', { id, size: taille }) : ''; }

  // Formats que les navigateurs ne lisent pas (WMA…) : Navidrome les convertit en MP3 à la volée
  flux(id, suffixe = '') {
    return lisible(suffixe) ? this.url('stream', { id }) : this.url('stream', { id, format: 'mp3', maxBitRate: 320 });
  }
}

// --- MD5 (domaine public, d'après l'algorithme RFC 1321) -------------------
function md5(texte) {
  const octets = new TextEncoder().encode(texte);
  const n = (((octets.length + 8) >>> 6) + 1) * 16;
  const m = new Array(n).fill(0);
  for (let i = 0; i < octets.length; i++) m[i >> 2] |= octets[i] << ((i % 4) * 8);
  m[octets.length >> 2] |= 0x80 << ((octets.length % 4) * 8);
  m[n - 2] = octets.length * 8;
  const S = [7, 12, 17, 22, 5, 9, 14, 20, 4, 11, 16, 23, 6, 10, 15, 21];
  const K = Array.from({ length: 64 }, (_, i) => Math.floor(Math.abs(Math.sin(i + 1)) * 2 ** 32) | 0);
  let [a0, b0, c0, d0] = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476];
  const rotl = (x, c) => (x << c) | (x >>> (32 - c));
  for (let bloc = 0; bloc < n; bloc += 16) {
    let [a, b, c, d] = [a0, b0, c0, d0];
    for (let i = 0; i < 64; i++) {
      let f, g;
      if (i < 16) { f = (b & c) | (~b & d); g = i; }
      else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) % 16; }
      else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) % 16; }
      else { f = c ^ (b | ~d); g = (7 * i) % 16; }
      const tmp = d; d = c; c = b;
      b = (b + rotl((a + f + K[i] + m[bloc + g]) | 0, S[(i >> 4) * 4 + (i % 4)])) | 0;
      a = tmp;
    }
    a0 = (a0 + a) | 0; b0 = (b0 + b) | 0; c0 = (c0 + c) | 0; d0 = (d0 + d) | 0;
  }
  return [a0, b0, c0, d0].map((x) => Array.from({ length: 4 }, (_, i) =>
    ((x >>> (i * 8)) & 0xff).toString(16).padStart(2, '0')).join('')).join('');
}

export { md5 };
