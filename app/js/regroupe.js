// SonoWalk — regroupement des albums à l'affichage.
// Navidrome range par étiquettes : un disque dont chaque piste a un « artiste » différent devient autant d'albums,
// et les titres sans nom d'album font un « [Unknown Album] » par artiste. Ici on les rassemble pour l'écran,
// sans rien changer aux fichiers ni à Navidrome :
//   - tous les titres sans vrai nom d'album (« [Unknown Album] », « title », « Single »…) -> une seule tuile « Titres sans album » ;
//   - les albums de même nom -> un seul, quand c'est visiblement le même disque : même artiste une fois nettoyé
//     (« Kyo » / « KYO », « Dj Abdel - Total RNB - 07 » -> « Dj Abdel »), ou l'un des artistes est générique
//     (compilation, bande originale, artiste inconnu), ou le nom est une date de gravure (« 2008-05-16 1904 ») ;
//   - un titre sans étiquette posé dans un dossier d'album (liste donnée par le serveur) rejoint l'album de ce dossier ;
//   - deux vrais artistes différents restent séparés (les « Greatest Hits » de Madonna et de The Cure).

export const plat = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
const SANS_NOM = new Set(['', 'unknown album', 'unknown', 'title', 'no title', 'untitled', 'kein titel', 'titre inconnu', 'tous', 'non specifie',
  'single', 'singles', 'unreleased', 'varios', 'sans titre', 'inconnu']);
const GENERIQUES = new Set(['', 'unknown artist', 'unknown', 'inconnu', 'artiste inconnu', 'no artist', 'various artists', 'various', 'varios',
  'artistes divers', 'divers', 'compilation', 'bande originale', 'soundtrack', 'original soundtrack', 'original score', 'ost', 'va']);
const DATE = /^\d{4} \d{2} \d{2}( \d+)?$/;

export const premierArtiste = (a) => String(a || '').split(/ - | feat\.? | featuring | ft\.? | f\/| vs\.? | and | & |,|;/i)[0].trim().replace(/[\s-]+$/, '');
export const cleArtiste = (a) => plat(premierArtiste(a)).replace(/ /g, '');
export const estGenerique = (a) => GENERIQUES.has(plat(premierArtiste(a)));

function fusion(albums, nom) {
  if (albums.length === 1) return albums[0];
  const tete = albums.slice().sort((x, y) => (y.songCount || 0) - (x.songCount || 0))[0];
  const artistes = [...new Set(albums.map((a) => premierArtiste(a.artist)).filter((a) => !GENERIQUES.has(plat(a))))];
  const memes = new Set(artistes.map((a) => plat(a).replace(/ /g, ''))).size <= 1;
  return {
    ...tete,
    id: `g:${tete.id}`,
    name: nom || tete.name,
    artist: memes && artistes.length ? artistes[0] : 'Artistes divers',
    songCount: albums.reduce((n, a) => n + (a.songCount || 0), 0),
    ids: albums.map((a) => a.id),
    coverArt: (albums.find((a) => a.coverArt) || tete).coverArt,
  };
}

export function regrouper(albums, dossiers = [], { alpha = false } = {}) {
  const ordre = [];             // clés, dans l'ordre de première apparition (le tri demandé est conservé)
  const paquets = new Map();
  const sansAlbum = [];
  const poser = (cle, a) => { if (!paquets.has(cle)) { paquets.set(cle, []); ordre.push(cle); } paquets.get(cle).push(a); };
  const parNom = new Map();
  for (const a of albums) {
    const n = plat(String(a.name || '').replace(/\[|\]/g, ''));
    if (SANS_NOM.has(n)) { sansAlbum.push(a); continue; }
    if (!parNom.has(n)) parNom.set(n, []);
    parNom.get(n).push(a);
  }
  for (const a of albums) {
    const n = plat(String(a.name || '').replace(/\[|\]/g, ''));
    if (SANS_NOM.has(n)) continue;
    const memeNom = parNom.get(n);
    if (memeNom.length === 1) { poser(`u:${a.id}`, a); continue; }
    if (DATE.test(n)) { poser(`n:${n}`, a); continue; }                       // une gravure : un seul disque
    const vrais = new Set(memeNom.filter((x) => !GENERIQUES.has(plat(premierArtiste(x.artist)))).map((x) => cleArtiste(x.artist)));
    if (vrais.size <= 1) poser(`n:${n}`, a);                                  // un seul vrai artiste (les autres sont génériques)
    else poser(`n:${n}|${cleArtiste(a.artist)}`, a);                          // vrais artistes différents : chacun le sien
  }
  const liste = ordre.map((c) => fusion(paquets.get(c)));
  // titres sans étiquette rangés dans un dossier d'album : ils quittent « Titres sans album » pour l'album de leur dossier
  const pris = new Map();       // album « inconnu » de Navidrome -> nombre de ses titres repris ailleurs
  const exclus = new Set();     // titres repris ailleurs
  const nouveaux = [];
  for (const d of dossiers) {
    for (const t of d.titres) { exclus.add(t.id); pris.set(t.albumId, (pris.get(t.albumId) || 0) + 1); }
    const i = liste.findIndex((a) => (a.ids || [a.id]).some((id) => d.albums.includes(id)));
    if (i >= 0) {
      const a = liste[i];
      liste[i] = { ...a, id: a.ids ? a.id : `g:${a.id}`, ids: a.ids || [a.id], extra: (a.extra || []).concat(d.titres),
        songCount: (a.songCount || 0) + d.titres.length };
    } else {
      nouveaux.push({ id: `g:d:${d.dossier}`, name: d.nom, artist: d.artiste, ids: [], extra: d.titres, songCount: d.titres.length, coverArt: null });
    }
  }
  if (alpha) {
    liste.push(...nouveaux);
    liste.sort((x, y) => String(x.name).localeCompare(String(y.name), 'fr', { sensitivity: 'base' }));
  } else liste.push(...nouveaux);      // Récents / plus écoutés : ces regroupements n'ont pas de date, ils passent après (07/12)
  const reste = sansAlbum.filter((a) => (pris.get(a.id) || 0) < (a.songCount || 1));      // albums « inconnus » pas entièrement repris
  sansAlbum.length = 0;
  sansAlbum.push(...reste);
  if (sansAlbum.length) {
    const artistes = new Set(sansAlbum.map((a) => cleArtiste(a.artist)));
    const titres = sansAlbum.reduce((n, a) => n + (a.songCount || 0) - (pris.get(a.id) || 0), 0);
    liste[alpha ? 'unshift' : 'push']({      // A → Z : en tête ; Récents : à la fin, les nouveaux rips d'abord (07/12)
      // un identifiant par contenu : la tuile d'un artiste ne doit pas être confondue avec celle d'un autre
      id: artistes.size > 1 ? `g:sans-album:${sansAlbum.length}` : `g:sans-album:${sansAlbum[0].id}`, name: 'Titres sans album', sansAlbum: true, ids: sansAlbum.map((a) => a.id), songCount: titres, exclus,
      artist: artistes.size > 1 ? `${titres} titres · ${artistes.size} artistes` : (sansAlbum[0].artist || ''),
      coverArt: null,
    });
  }
  return liste;
}
