"""Pochettes manquantes : quand un album n'a ni image dans ses fichiers ni cover.jpg, on la cherche
chez Deezer, iTunes puis MusicBrainz (API publiques, sans clé), et on la garde en cache sur le serveur.

Les vieux fichiers ont souvent des étiquettes abîmées (« title », « Single », une date, « Umbrella CD-01 »,
« Dj Abdel - Total RNB - 07 » comme artiste…). On cherche donc en plusieurs passes, de la plus sûre à la plus large :
  1. l'album, nettoyé de ses suffixes (CD-01, CDS, Advance, [UK], OST…), avec l'artiste nettoyé lui aussi ;
  2. l'album seul quand l'artiste est générique (bande originale, compilation…) ou que la passe 1 n'a rien donné ;
  3. le titre du morceau avec son artiste : c'est la pochette du single ou de l'album d'origine.

Rien n'est écrit dans la bibliothèque musicale (elle peut être en lecture seule).
Le cache garde aussi les échecs quelques jours, pour ne pas redemander sans arrêt.
"""
import difflib
import hashlib
import json
import os
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

DOSSIER = Path(os.environ.get("SONOWALK_DATA", "/data")) / "pochettes"
ECHEC_JOURS = 7
VERSION = "4"                 # change quand la recherche s'améliore : les anciens échecs sont alors retentés
AGENT = "SonoWalk/1.0 (lecteur de musique maison)"
_verrou = threading.Lock()
_dernier_appel = {}
ALBUMS_VIDES = {"", "unknown", "unknown album", "sans titre", "title", "no title", "untitled", "kein titel", "titre inconnu", "tous",
                "non specifie", "varios", "unreleased", "single", "album", "divers", "radio", "inconnu", "titres sans album"}
ARTISTES_VIDES = {"", "unknown", "inconnu", "artiste inconnu", "no artist", "various artists", "various", "varios", "artistes divers", "divers",
                  "compilation", "bande originale", "soundtrack", "original soundtrack", "original score", "ost", "va", "radio en direct"}
SUFFIXES = r"\b(deluxe|edition|remaster(ed)?|version|bonus|cd ?\d+|disc ?\d+|cds|cdm|promo( only)?|advance|retail|vinyl|maxi|single|ost|sndtrck|" \
           r"soundtrack|12 inch|clean|uk|ecd|ep)\b"


def _plat(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower().replace("_", " ")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _norm(t: str) -> str:
    """Titre d'album réduit à l'essentiel : sans parenthèses, sans suffixes d'édition."""
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower().replace("_", " ")
    t = re.sub(r"\(.*?(\)|$)|\[.*?(\]|$)", " ", t)                # (remastered), [deluxe], parenthèse coupée par l'étiquette
    t = re.sub(SUFFIXES, " ", re.sub(r"[^a-z0-9]+", " ", t))
    return re.sub(r" +", " ", t).strip()


def _artiste(a: str) -> str:
    """Premier artiste, sans le reste : « Dj Abdel - Total RNB - 07 » -> « Dj Abdel », « R. Kelly and Jay-Z » -> « R. Kelly »."""
    a = re.split(r" - | feat\.? | featuring | ft\.? | f/| vs\.? | and | & |,|;", (a or "").strip(), maxsplit=1, flags=re.I)[0].strip()
    return "" if _plat(a) in ARTISTES_VIDES else a


def _album_vide(album: str) -> bool:
    n = _norm(album)
    return n in ALBUMS_VIDES or bool(re.fullmatch(r"\d{4} \d{2} \d{2}( \d+)?", _plat(album))) or len(n) < 2


def _proche(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    # l'un contient l'autre : seulement s'il en couvre l'essentiel. « Best of » (Téléphone) n'est pas « Best Of Camping »
    # (vu le 29/11 : la compilation avait pris la pochette du best of de Téléphone).
    if (a in b or b in a) and min(len(a), len(b)) >= 4 and min(len(a), len(b)) >= 0.7 * max(len(a), len(b)):
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def _meme_artiste(trouve: str, voulu: str) -> bool:
    if not voulu:
        return True
    t, v = _plat(trouve), _plat(voulu)
    return bool(t) and (t == v or t.replace(" ", "") == v.replace(" ", "") or difflib.SequenceMatcher(None, t, v).ratio() >= 0.8
                        or (min(len(t), len(v)) >= 4 and (t in v or v in t)))


def _get(url: str, timeout: float = 6, pause: float = 0.25, qui: str = "") -> bytes:
    # politesse : un rythme par service (MusicBrainz : une requête par seconde au plus)
    with _verrou:
        attente = pause - (time.time() - _dernier_appel.get(qui, 0))
        if attente > 0:
            time.sleep(attente)
        _dernier_appel[qui] = time.time()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=timeout) as r:
        return r.read()


def _json(url: str, **k) -> dict:
    return json.loads(_get(url, **k))


def _q(t: str) -> str:
    return urllib.parse.quote(t)


# ---------------------------------------------------------------- par album
def _contient(titres: list, voulu: str) -> bool:
    """Le titre voulu figure-t-il dans la liste des morceaux de l'album trouvé ?"""
    return any(_proche(t, voulu) >= 0.8 for t in titres)


def _deezer_album(artiste: str, album: str, seuil: float, verif: str = "") -> str | None:
    """`verif` : un morceau de notre album, qui doit figurer dans l'album trouvé (compilations, bandes originales :
    deux albums de même titre, comme les BO de 2000 et de 2019, ne se distinguent que par leurs morceaux)."""
    essais = [f'artist:"{artiste}" album:"{_norm(album)}"', f"{artiste} {_norm(album)}"] if artiste else [f'album:"{_norm(album)}"']
    for q in essais:
        for d in _json(f"https://api.deezer.com/search/album?q={_q(q)}&limit=15", qui="deezer").get("data") or []:
            if _proche(d.get("title", ""), album) >= seuil and _meme_artiste((d.get("artist") or {}).get("name", ""), artiste):
                if verif:
                    pistes = _json(f"https://api.deezer.com/album/{d.get('id')}/tracks?limit=100", qui="deezer").get("data") or []
                    if not _contient([p.get("title", "") for p in pistes], verif):
                        continue
                return d.get("cover_xl") or d.get("cover_big")
    return None


def _itunes_album(artiste: str, album: str, seuil: float, verif: str = "") -> str | None:
    for d in _json(f"https://itunes.apple.com/search?term={_q(f'{artiste} {_norm(album)}'.strip())}&entity=album&limit=15&country=FR",
                   qui="itunes", pause=3.2).get("results") or []:
        if _proche(d.get("collectionName", ""), album) >= seuil and _meme_artiste(d.get("artistName", ""), artiste):
            if verif:
                pistes = _json(f"https://itunes.apple.com/lookup?id={d.get('collectionId')}&entity=song&country=FR",
                               qui="itunes", pause=3.2).get("results") or []
                if not _contient([p.get("trackName", "") for p in pistes if p.get("wrapperType") == "track"], verif):
                    continue
            u = d.get("artworkUrl100")
            return u.replace("100x100bb", "600x600bb") if u else None
    return None


def _musicbrainz_album(artiste: str, album: str, seuil: float) -> str | None:
    q = f'releasegroup:"{_norm(album)}"' + (f' AND artist:"{artiste}"' if artiste else "")
    groupes = _json(f"https://musicbrainz.org/ws/2/release-group?query={_q(q)}&limit=8&fmt=json", qui="mb", pause=1.1).get("release-groups") or []
    for g in groupes:
        nom = " ".join(c.get("name", "") for c in g.get("artist-credit") or [] if isinstance(c, dict))
        if _proche(g.get("title", ""), album) >= seuil and _meme_artiste(nom, artiste):
            url = f"https://coverartarchive.org/release-group/{g['id']}/front-500"
            try:
                if len(_get(url, timeout=10, qui="caa")) > 1000:      # 404 quand l'archive n'a pas d'image
                    return url
            except Exception:  # noqa: BLE001
                continue
    return None


# ---------------------------------------------------------------- par titre
def _deezer_titre(artiste: str, titre: str) -> str | None:
    q = 'artist:"%s" track:"%s"' % (artiste, _norm(titre))
    for d in _json(f"https://api.deezer.com/search/track?q={_q(q)}&limit=10", qui="deezer").get("data") or []:
        if _proche(d.get("title", ""), titre) >= 0.8 and _meme_artiste((d.get("artist") or {}).get("name", ""), artiste):
            a = d.get("album") or {}
            return a.get("cover_xl") or a.get("cover_big")
    return None


def _itunes_titre(artiste: str, titre: str) -> str | None:
    for d in _json(f"https://itunes.apple.com/search?term={_q(f'{artiste} {_norm(titre)}')}&entity=song&limit=10&country=FR",
                   qui="itunes", pause=3.2).get("results") or []:
        if _proche(d.get("trackName", ""), titre) >= 0.8 and _meme_artiste(d.get("artistName", ""), artiste):
            u = d.get("artworkUrl100")
            return u.replace("100x100bb", "600x600bb") if u else None
    return None


def _trouver(artiste: str, album: str, titre: str) -> str | None:
    passes = []
    if not _album_vide(album):
        if artiste:
            passes += [lambda: _deezer_album(artiste, album, 0.75), lambda: _itunes_album(artiste, album, 0.75),
                       lambda: _musicbrainz_album(artiste, album, 0.75)]
        # album seul : réservé aux compilations et bandes originales (pas d'artiste propre), titre presque identique,
        # et un de nos morceaux doit figurer dans l'album trouvé. Un album d'artiste n'y passe plus : « The Saga
        # Continues » de Puff Daddy (rangé « P. Diddy » chez Deezer) tombait sur l'album du Wu-Tang de même titre.
        if not artiste and titre and len(_norm(album)) >= 6:
            passes += [lambda: _deezer_album("", album, 0.9, verif=titre), lambda: _itunes_album("", album, 0.9, verif=titre)]
    if artiste and titre and len(_norm(titre)) >= 2:
        passes += [lambda: _deezer_titre(artiste, titre), lambda: _itunes_titre(artiste, titre)]
    for p in passes:
        try:
            url = p()
        except Exception:  # noqa: BLE001 — service muet ou limite atteinte : on passe au suivant
            url = None
        if url:
            return url
    return None


def chercher(artiste: str, album: str, titre: str = "") -> Path | None:
    """Renvoie le chemin de l'image en cache (trouvée maintenant ou avant), ou None."""
    brut_artiste, album, titre = (artiste or "").strip(), (album or "").strip(), (titre or "").strip()
    artiste = _artiste(brut_artiste)
    if _plat(brut_artiste) == "radio en direct":
        return None
    vide = _album_vide(album)
    if vide and not (artiste and titre):
        return None
    DOSSIER.mkdir(parents=True, exist_ok=True)
    # un album sans vrai nom (« title », « Single »…) : la pochette est celle du morceau, pas celle de « l'album »
    base = f"t|{_plat(artiste)}|{_norm(titre)}" if vide else f"{_plat(artiste)}|{_norm(album)}"
    cle = hashlib.sha1(base.encode()).hexdigest()
    image, echec = DOSSIER / f"{cle}.jpg", DOSSIER / f"{cle}.rien"
    if image.exists():
        return image
    if echec.exists() and time.time() - echec.stat().st_mtime < ECHEC_JOURS * 86400:
        try:
            deja = json.loads(echec.read_text())
        except ValueError:
            deja = {}
        # échec d'une ancienne version, ou échec sans titre alors qu'on en a un maintenant : on retente
        if deja.get("v") == VERSION and (deja.get("titre") or not titre):
            return None
    url = _trouver(artiste, album, titre)
    if url:
        try:
            donnees = _get(url, timeout=10, qui="image", pause=0)
            if len(donnees) > 1000:
                tmp = image.with_suffix(".tmp")
                tmp.write_bytes(donnees)
                tmp.replace(image)
                echec.unlink(missing_ok=True)
                return image
        except Exception:  # noqa: BLE001
            pass
    echec.write_text(json.dumps({"artiste": brut_artiste, "album": album, "titre": titre, "v": VERSION, "le": int(time.time())}))
    return None


def chercher_album(artiste: str, album: str, premier: dict | None) -> Path | None:
    """Carte ou page d'un album sans image (19/12/2026). On réessaie avec son premier morceau :
    - album d'artiste : pochette de l'album de ce morceau (comme avant) ;
    - compilation (« Various Artists ») : on ne prend JAMAIS la pochette du morceau (Maxi Dance 1 affichait le single
      d'Ice MC) ; on cherche l'album par son nom seul, et il doit contenir ce morceau."""
    chemin = chercher(artiste, album)
    if chemin or not premier:
        return chemin
    if not _artiste(artiste):
        return chercher("", album, premier.get("title") or "")
    return chercher(premier.get("artist") or artiste, album, premier.get("title") or "")


def prechauffer(lister_albums, premier_titre=None) -> None:
    """Cherche en tâche de fond les pochettes de tous les albums qui n'en ont pas (une fois par jour)."""
    def boucle():
        time.sleep(60)
        while True:
            try:
                for a in lister_albums():
                    if not a.get("coverArt"):
                        if chercher(a.get("artist", ""), a.get("name", "")):
                            continue
                        if premier_titre:      # rien par l'album : on réessaie avec le premier morceau
                            t = premier_titre(a.get("id", ""))
                            if t:
                                chercher(t.get("artist") or a.get("artist", ""), a.get("name", ""), t.get("title", ""))
            except Exception:  # noqa: BLE001
                pass
            time.sleep(86400)
    threading.Thread(target=boucle, daemon=True, name="pochettes").start()


# ---------------------------------------------------------------- photos des artistes
def artiste(nom: str) -> Path | None:
    """Photo de l'artiste (Deezer), gardée en cache comme les pochettes ; None si Deezer n'en a pas."""
    nom = _artiste(nom)
    if not nom:
        return None
    dossier = DOSSIER.parent / "artistes2"      # « 2 » : photos reprises avec la règle du nom identique
    dossier.mkdir(parents=True, exist_ok=True)
    cle = hashlib.sha1(_plat(nom).replace(" ", "").encode()).hexdigest()
    image, echec = dossier / f"{cle}.jpg", dossier / f"{cle}.rien"
    if image.exists():
        return image
    if echec.exists() and time.time() - echec.stat().st_mtime < 30 * 86400:
        return None
    try:
        for d in _json(f"https://api.deezer.com/search/artist?q={_q(nom)}&limit=5", qui="deezer").get("data") or []:
            url = d.get("picture_big") or ""
            # même artiste, et pas l'image grise que Deezer met quand il n'a pas de photo
            pareil = _plat(d.get("name", "")).replace(" ", "") == _plat(nom).replace(" ", "")
            if pareil and url and "/artist//" not in url:
                donnees = _get(url, timeout=10, qui="image", pause=0)
                if len(donnees) > 1000:
                    tmp = image.with_suffix(".tmp")
                    tmp.write_bytes(donnees)
                    tmp.replace(image)
                    return image
            if pareil:
                break
    except Exception:  # noqa: BLE001 — Deezer muet : on réessaiera
        return None
    echec.write_text(nom)
    return None


# ---------------------------------------------------------------- choisir la pochette (18/12)
# Plusieurs propositions (Deezer, iTunes, MusicBrainz), sans seuil : c'est un adulte qui choisit la bonne. Le choix
# remplace l'image gardée en cache pour cet album (servie par /api/pochette), pour tout le monde. Rien n'est écrit
# dans la bibliothèque.
_propositions: dict[str, str] = {}          # identifiant -> adresse de l'image (pour le serveur relais)
CHOISIES = DOSSIER / "choisies.json"


def _cle_album(artiste: str, album: str) -> str:
    artiste = _artiste((artiste or "").strip())
    return hashlib.sha1(f"{_plat(artiste)}|{_norm(album)}".encode()).hexdigest()


def propositions(artiste: str, album: str) -> list[dict]:
    artiste, album = (artiste or "").strip(), (album or "").strip()
    trouve: list[dict] = []
    def ajouter(url, source, nom, qui, note):
        if url and all(p["url"] != url for p in trouve):
            trouve.append({"url": url, "source": source, "nom": nom, "artiste": qui, "note": note})
    try:
        for q in ([f'artist:"{_artiste(artiste)}" album:"{_norm(album)}"'] if artiste else []) + [f"{_artiste(artiste)} {_norm(album)}".strip()]:
            for d in (_json(f"https://api.deezer.com/search/album?q={_q(q)}&limit=8", qui="deezer").get("data") or [])[:8]:
                ajouter(d.get("cover_xl") or d.get("cover_big"), "Deezer", d.get("title", ""), (d.get("artist") or {}).get("name", ""),
                        _proche(d.get("title", ""), album))
    except Exception:  # noqa: BLE001
        pass
    try:
        for d in (_json(f"https://itunes.apple.com/search?term={_q(f'{artiste} {_norm(album)}'.strip())}&entity=album&limit=8&country=FR",
                        qui="itunes", pause=3.2).get("results") or [])[:8]:
            u = d.get("artworkUrl100")
            ajouter(u.replace("100x100bb", "600x600bb") if u else None, "iTunes", d.get("collectionName", ""), d.get("artistName", ""),
                    _proche(d.get("collectionName", ""), album))
    except Exception:  # noqa: BLE001
        pass
    try:
        q = f'releasegroup:"{_norm(album)}"' + (f' AND artist:"{_artiste(artiste)}"' if artiste else "")
        for g in (_json(f"https://musicbrainz.org/ws/2/release-group?query={_q(q)}&limit=4&fmt=json", qui="mb", pause=1.1).get("release-groups") or [])[:4]:
            nom = " ".join(c.get("name", "") for c in g.get("artist-credit") or [] if isinstance(c, dict))
            ajouter(f"https://coverartarchive.org/release-group/{g['id']}/front-500", "MusicBrainz", g.get("title", ""), nom,
                    _proche(g.get("title", ""), album))
    except Exception:  # noqa: BLE001
        pass
    trouve.sort(key=lambda p: -p["note"])
    res = []
    for p in trouve[:15]:
        ident = hashlib.sha1(p["url"].encode()).hexdigest()[:20]
        _propositions[ident] = p["url"]
        res.append({"id": ident, "source": p["source"], "nom": p["nom"], "artiste": p["artiste"]})
    return res


def image_proposee(ident: str) -> bytes | None:
    """Image d'une proposition, passée par le serveur (le téléphone ne contacte ni Deezer ni Apple), gardée 30 jours."""
    url = _propositions.get(ident)
    f = DOSSIER / "propositions" / f"{ident}.jpg"
    if f.exists():
        return f.read_bytes()
    if not url:
        return None
    try:
        donnees = _get(url, timeout=12, qui="image", pause=0)
    except Exception:  # noqa: BLE001
        return None
    if len(donnees) < 1000:
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(donnees)
    return donnees


def choisies() -> dict:
    try:
        return json.loads(CHOISIES.read_text())
    except (OSError, ValueError):
        return {}


def choisir(album_id: str, artiste: str, album: str, ident: str) -> float:
    donnees = image_proposee(ident)
    if not donnees:
        raise ValueError("Cette image n'est plus disponible : relance la recherche.")
    image = DOSSIER / f"{_cle_album(artiste, album)}.jpg"
    tmp = image.with_suffix(".tmp")
    tmp.write_bytes(donnees)
    tmp.replace(image)
    (DOSSIER / f"{_cle_album(artiste, album)}.rien").unlink(missing_ok=True)
    with _verrou:
        c = choisies()
        le = time.time()
        c[str(album_id)[:80]] = le
        CHOISIES.write_text(json.dumps(c))
    return le
