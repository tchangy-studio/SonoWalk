"""Import de playlists venues d'ailleurs (18/12, demande de Tchangy Studio).

Sources :
- fichiers : M3U / M3U8, XSPF, CSV (Exportify, TuneMyMusic, Soundiiz…), TXT « Artiste - Titre » ;
- lien Deezer d'une playlist publique (API publique, sans clé) ;
- lien YouTube Music / YouTube d'une playlist publique (ytmusicapi, MIT : lit seulement titres et artistes, sans clé ;
  ce n'est pas une API officielle, elle peut casser un jour) ;
- lien Spotify, seulement si une clé développeur est fournie (SONOWALK_SPOTIFY_ID / SONOWALK_SPOTIFY_SECRET).

Chaque titre est cherché dans la bibliothèque du profil (search3) ; il n'est retenu que si le titre ET l'artiste
correspondent vraiment (pas d'approximation : un doute = titre absent). Rien n'est téléchargé : les absents sont
seulement listés, à racheter ou à ripper.
"""
from __future__ import annotations

import base64
import csv
import difflib
import io
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

MAX_TITRES = 2000
MAX_OCTETS = 2_000_000
_UA = {"User-Agent": "SonoWalk (Tchangy Studio)"}


class ErreurImport(ValueError):
    pass


def _ligne(artiste="", titre="", album="", duree=0) -> dict | None:
    artiste, titre = str(artiste or "").strip(), str(titre or "").strip()
    if not titre:
        return None
    try:
        duree = int(float(duree or 0))
    except (TypeError, ValueError):
        duree = 0
    return {"artiste": artiste, "titre": titre, "album": str(album or "").strip(), "duree": max(duree, 0)}


# ------------------------------------------------------------------ lecture des fichiers
_NUMERO = re.compile(r"^\s*(?:\d{1,3}[\s.\-_]+)+")
_EXT_AUDIO = re.compile(r"\.(mp3|flac|m4a|aac|ogg|opus|wav|wma|aiff?|alac|ape|wv)$", re.I)


def _artiste_titre(texte: str) -> tuple[str, str]:
    """« Artiste - Titre » (tirets simples, demi-cadratin, cadratin)."""
    m = re.split(r"\s+[-–—]\s+", texte.strip(), maxsplit=1)
    return (m[0], m[1]) if len(m) == 2 else ("", texte.strip())


def _depuis_chemin(chemin: str) -> dict | None:
    chemin = urllib.parse.unquote(chemin.strip().replace("\\", "/"))
    if chemin.lower().startswith("file://"):
        chemin = chemin[7:]
    parts = [p for p in chemin.split("/") if p]
    if not parts:
        return None
    nom = _NUMERO.sub("", _EXT_AUDIO.sub("", parts[-1]))
    artiste, titre = _artiste_titre(nom)
    if not artiste and len(parts) >= 3:           # Musique/Artiste/Album/01 - Titre.flac
        artiste = parts[-3]
    album = parts[-2] if len(parts) >= 2 else ""
    return _ligne(artiste, titre, album)


def lire_m3u(texte: str) -> list[dict]:
    sortie, info = [], None
    for brut in texte.splitlines():
        l = brut.strip()
        if not l:
            continue
        if l.upper().startswith("#EXTINF"):
            m = re.match(r"#EXTINF\s*:\s*(-?\d+)[^,]*,(.*)$", l, re.I)
            if m:
                a, t = _artiste_titre(m.group(2))
                info = _ligne(a, t, "", m.group(1) if int(m.group(1)) > 0 else 0)
            continue
        if l.startswith("#"):
            continue
        if l.lower().startswith(("http://", "https://")):
            x = info                                # adresse web : seule la description compte
        else:
            x = info if info and info["artiste"] else (_depuis_chemin(l) or info)
        if info and x is not info and info.get("duree"):
            x["duree"] = info["duree"]
        if x:
            sortie.append(x)
        info = None
    return sortie


def lire_xspf(texte: str) -> list[dict]:
    try:
        racine = ET.fromstring(texte)
    except ET.ParseError as e:
        raise ErreurImport(f"Fichier XSPF illisible : {e}")
    sortie = []
    for piste in racine.iter():
        if not piste.tag.endswith("track"):
            continue
        champs = {c.tag.split("}")[-1]: (c.text or "") for c in piste}
        x = _ligne(champs.get("creator"), champs.get("title"), champs.get("album"), int(champs.get("duration") or 0) // 1000)
        if not x and champs.get("location"):
            x = _depuis_chemin(champs["location"])
        if x:
            sortie.append(x)
    return sortie


_COL_TITRE = ("track name", "titre", "title", "song", "song name", "track", "nom du titre", "morceau", "name", "nom")
_COL_ARTISTE = ("artist name(s)", "artist name", "artist", "artists", "artiste", "artistes", "interprete", "creator", "artist(s)")
_COL_ALBUM = ("album name", "album", "album title", "titre de l'album")
_COL_DUREE = ("duration (ms)", "duration_ms", "duration", "duree", "length")


def _colonne(entetes: list[str], noms: tuple) -> int | None:
    propres = [_sans_accents(h).strip().lower() for h in entetes]
    for n in noms:
        if n in propres:
            return propres.index(n)
    return None


def lire_csv(texte: str) -> list[dict]:
    try:
        dialecte = csv.Sniffer().sniff(texte[:4096], delimiters=",;\t|")
    except csv.Error:
        dialecte = csv.excel
    lignes = list(csv.reader(io.StringIO(texte), dialecte))
    if not lignes:
        return []
    ent = lignes[0]
    it, ia = _colonne(ent, _COL_TITRE), _colonne(ent, _COL_ARTISTE)
    ial, idu = _colonne(ent, _COL_ALBUM), _colonne(ent, _COL_DUREE)
    if it is None:
        raise ErreurImport("Colonnes introuvables : il faut au moins une colonne « titre » (ou « Track Name »).")
    duree_ms = idu is not None and "ms" in ent[idu].lower()
    sortie = []
    for l in lignes[1:]:
        if len(l) <= it:
            continue
        cel = lambda i: l[i] if i is not None and i < len(l) else ""
        artiste = re.split(r"\s*[;,]\s*|\s+&\s+|\s+feat\.?\s+", cel(ia), maxsplit=1)[0] if cel(ia) else ""
        d = cel(idu)
        if d and ":" in d:
            m, _, s = d.rpartition(":")
            d = int(m or 0) * 60 + int(float(s or 0)) if m.isdigit() else 0
        elif d:
            d = float(d) / (1000 if duree_ms else 1)
        x = _ligne(artiste, cel(it), cel(ial), d)
        if x:
            sortie.append(x)
    return sortie


def lire_txt(texte: str) -> list[dict]:
    sortie = []
    for l in texte.splitlines():
        l = _NUMERO.sub("", l.strip())
        if not l or l.startswith("#"):
            continue
        a, t = _artiste_titre(l)
        x = _ligne(a, t)
        if x:
            sortie.append(x)
    return sortie


def lire_fichier(texte: str, nom_fichier: str = "") -> list[dict]:
    if len(texte.encode("utf-8", "ignore")) > MAX_OCTETS:
        raise ErreurImport("Fichier trop gros (2 Mo au plus).")
    texte = texte.lstrip("\ufeff")
    ext = nom_fichier.lower().rsplit(".", 1)[-1] if "." in nom_fichier else ""
    debut = texte.lstrip()[:200].lower()
    if ext == "xspf" or debut.startswith("<?xml") or debut.startswith("<playlist"):
        return lire_xspf(texte)
    if ext in ("m3u", "m3u8") or debut.startswith("#extm3u") or "#extinf" in texte[:2000].lower():
        return lire_m3u(texte)
    premiere = texte.split("\n", 1)[0]
    if ext in ("csv", "tsv") or (any(s in premiere for s in (",", ";", "\t")) and _colonne(
            next(csv.reader([premiere], delimiter=max(",;\t", key=premiere.count))), _COL_TITRE) is not None):
        return lire_csv(texte)
    if any(_EXT_AUDIO.search(l.strip()) for l in texte.splitlines()[:20]):
        return lire_m3u(texte)
    return lire_txt(texte)


# ------------------------------------------------------------------ liens Deezer / Spotify
def _json(url: str, entetes: dict | None = None, donnees: bytes | None = None) -> dict:
    req = urllib.request.Request(url, data=donnees, headers={**_UA, **(entetes or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


# Liens collés par n'importe quel profil : le serveur ne doit appeler que ces sites-là (audit du 18/12 : un lien
# « http://127.0.0.1/…?link.deezer.com » faisait appeler une adresse de la maison par le serveur).
COURTS_DEEZER = {"link.deezer.com", "deezer.page.link", "dzr.page.link"}
COURTS_SPOTIFY = {"spotify.link", "spotify.app.link"}
SITES_DEEZER = {"deezer.com", "www.deezer.com"}
SITES_SPOTIFY = {"open.spotify.com"}
SITES_YOUTUBE = {"music.youtube.com", "www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be"}


def _hote(lien: str) -> str:
    """Nom du site d'un lien https, en minuscules ; '' si ce n'est pas un lien https propre (identifiants, port…)."""
    try:
        u = urllib.parse.urlsplit(lien.strip())
    except ValueError:
        return ""
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443):
        return ""
    return u.hostname.lower().rstrip(".")


class _Redirections(urllib.request.HTTPRedirectHandler):
    def __init__(self, permis: set[str]):
        super().__init__()
        self.permis = permis

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _hote(newurl) not in self.permis:
            raise ErreurImport("Ce lien court mène ailleurs que sur Deezer ou Spotify : colle le lien complet de la playlist.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _suivre(url: str, permis: set[str]) -> str:
    """Suit un lien court, seulement s'il est sur un site connu et ne redirige que vers des sites connus."""
    if _hote(url) not in permis:
        raise ErreurImport("Lien non reconnu.")
    ouvreur = urllib.request.build_opener(_Redirections(permis))
    for methode in ("HEAD", "GET"):
        try:
            with ouvreur.open(urllib.request.Request(url, headers=_UA, method=methode), timeout=15) as r:
                final = r.geturl()
                if _hote(final) not in permis:
                    raise ErreurImport("Lien non reconnu.")
                return final
        except ErreurImport:
            raise
        except Exception:  # noqa: BLE001 — certains liens courts refusent HEAD
            continue
    raise ErreurImport("Ce lien court ne répond pas : colle le lien complet de la playlist.")


def deezer(lien: str) -> tuple[str, list[dict]]:
    if _hote(lien) in COURTS_DEEZER:
        lien = _suivre(lien, COURTS_DEEZER | SITES_DEEZER)
    m = re.match(r"https://(?:www\.)?deezer\.com/(?:[a-z]{2}/)?playlist/(\d+)", lien.strip(), re.I) \
        if _hote(lien) in SITES_DEEZER else None
    if not m:
        raise ErreurImport("Lien Deezer non reconnu : il faut le lien d'une playlist (Partager → Copier le lien).")
    pid = m.group(1)
    d = _json(f"https://api.deezer.com/playlist/{pid}")
    if d.get("error"):
        raise ErreurImport("Deezer ne donne pas cette playlist : est-elle bien publique ?")
    titres, url = [], f"https://api.deezer.com/playlist/{pid}/tracks?limit=100&index=0"
    while url and len(titres) < MAX_TITRES:
        page = _json(url)
        for t in page.get("data") or []:
            x = _ligne((t.get("artist") or {}).get("name"), t.get("title"), (t.get("album") or {}).get("title"), t.get("duration"))
            if x:
                titres.append(x)
        url = page.get("next")
    return d.get("title") or "Playlist Deezer", titres


_jeton_spotify: dict = {}


def spotify_configure() -> bool:
    return bool(os.environ.get("SONOWALK_SPOTIFY_ID") and os.environ.get("SONOWALK_SPOTIFY_SECRET"))


def _spotify_jeton() -> str:
    if _jeton_spotify.get("fin", 0) > time.time() + 30:
        return _jeton_spotify["jeton"]
    ident = base64.b64encode(f"{os.environ['SONOWALK_SPOTIFY_ID']}:{os.environ['SONOWALK_SPOTIFY_SECRET']}".encode()).decode()
    d = _json("https://accounts.spotify.com/api/token", {"Authorization": f"Basic {ident}",
              "Content-Type": "application/x-www-form-urlencoded"}, b"grant_type=client_credentials")
    _jeton_spotify.update(jeton=d["access_token"], fin=time.time() + int(d.get("expires_in", 3600)))
    return _jeton_spotify["jeton"]


def spotify(lien: str) -> tuple[str, list[dict]]:
    if _hote(lien) in COURTS_SPOTIFY:
        lien = _suivre(lien, COURTS_SPOTIFY | SITES_SPOTIFY)
    m = re.match(r"https://open\.spotify\.com/(?:intl-[a-z]{2}/)?playlist/([A-Za-z0-9]+)", lien.strip(), re.I) \
        if _hote(lien) in SITES_SPOTIFY else None
    if not m:
        raise ErreurImport("Lien Spotify non reconnu : il faut le lien d'une playlist.")
    if not spotify_configure():
        raise ErreurImport("Spotify demande une clé développeur, pas configurée sur ce serveur. "
                           "Exporte la playlist en fichier CSV (exportify.app) et importe le fichier.")
    entetes = {"Authorization": f"Bearer {_spotify_jeton()}"}
    pid = m.group(1)
    try:
        d = _json(f"https://api.spotify.com/v1/playlists/{pid}?fields=name", entetes)
    except urllib.error.HTTPError:
        raise ErreurImport("Spotify refuse cette playlist (privée, ou playlist de Spotify lui-même). Exporte-la en CSV.")
    titres = []
    url = f"https://api.spotify.com/v1/playlists/{pid}/tracks?limit=100&fields=next,items(track(name,artists(name),album(name),duration_ms))"
    while url and len(titres) < MAX_TITRES:
        page = _json(url, entetes)
        for it in page.get("items") or []:
            t = it.get("track") or {}
            x = _ligne(((t.get("artists") or [{}])[0]).get("name"), t.get("name"), (t.get("album") or {}).get("name"),
                       (t.get("duration_ms") or 0) / 1000)
            if x:
                titres.append(x)
        url = page.get("next")
    return d.get("name") or "Playlist Spotify", titres


_BRUIT_YT = re.compile(r"[\(\[][^\)\]]*\b(official|officiel|officielle|video|vid[eé]o|clip|lyrics?|paroles|audio|visuali[sz]er|hd|hq|4k|"
                       r"mv|m/v)\b[^\)\]]*[\)\]]", re.I)


def _propre_yt(artiste: str, titre: str, video: bool = False) -> tuple[str, str]:
    """Titre d'une vidéo YouTube : « Artiste - Titre (Official Video) », chaîne « Artiste - Topic » ou « ArtisteVEVO ».
    video : simple vidéo (pas un titre du catalogue) ; « X - Y » y veut presque toujours dire « artiste - titre »,
    même quand la chaîne est celle de quelqu'un d'autre."""
    artiste = re.sub(r"\s*-\s*topic$", "", artiste or "", flags=re.I)
    artiste = re.sub(r"\s*vevo$", "", artiste, flags=re.I).strip()
    titre = " ".join(_BRUIT_YT.sub(" ", titre or "").split())
    a, t = _artiste_titre(titre)
    if a and t and (not artiste or (video and not _PARASITES.search(t)) or normaliser(a) == normaliser(artiste)
                    or normaliser(artiste) in normaliser(a)
                    or normaliser(a).replace(" ", "") == normaliser(artiste).replace(" ", "")):
        artiste, titre = a, t
    return artiste, titre


def youtube(lien: str) -> tuple[str, list[dict]]:
    m = re.search(r"[?&]list=([A-Za-z0-9_-]+)", lien) or re.search(r"/browse/VL([A-Za-z0-9_-]+)", lien)
    if not m:
        raise ErreurImport("Lien YouTube non reconnu : il faut le lien d'une playlist (… ?list=…).")
    pid = m.group(1)
    if pid in ("LM", "LL", "WL"):
        raise ErreurImport("Tes titres aimés et « À regarder plus tard » sont privés : crée une playlist publique "
                           "(ou non répertoriée) avec ces titres, puis colle son lien.")
    try:
        from ytmusicapi import YTMusic
    except ImportError:
        raise ErreurImport("La lecture des liens YouTube n'est pas installée sur ce serveur : exporte la playlist en fichier.")
    try:
        p = YTMusic(language="fr", location="FR").get_playlist(pid, limit=MAX_TITRES)
    except Exception:
        raise ErreurImport("YouTube ne donne pas cette playlist : est-elle publique ou non répertoriée ? "
                           "Sinon, exporte-la en fichier (TuneMyMusic).")
    titres = []
    for t in p.get("tracks") or []:
        artiste, titre = _propre_yt(((t.get("artists") or [{}])[0] or {}).get("name") or "", t.get("title") or "",
                                    video=not t.get("album"))
        x = _ligne(artiste, titre, (t.get("album") or {}).get("name") if t.get("album") else "", t.get("duration_seconds"))
        if x:
            titres.append(x)
    return p.get("title") or "Playlist YouTube", titres


def lire_lien(lien: str) -> tuple[str, list[dict]]:
    lien = lien.strip()
    hote = _hote(lien)
    if hote in SITES_DEEZER | COURTS_DEEZER:
        return deezer(lien)
    if hote in SITES_SPOTIFY | COURTS_SPOTIFY:
        return spotify(lien)
    if hote in SITES_YOUTUBE:
        return youtube(lien)
    if hote == "music.apple.com":
        raise ErreurImport("Apple Music ne se lit pas directement : exporte la playlist en fichier (TuneMyMusic → Fichier) et importe-le.")
    raise ErreurImport("Lien non reconnu : Deezer, YouTube Music ou Spotify, ou bien importe un fichier.")


# ------------------------------------------------------------------ rapprochement avec la bibliothèque
def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))


_PARASITES = re.compile(r"\b(feat|ft|featuring|remaster(ed|isee|ise)?|version|edit|mono|stereo|deluxe|bonus|explicit|"
                        r"radio|single|album|original|mix\s*original|\d{4}\s*remaster)\b", re.I)


def normaliser(s: str) -> str:
    s = _sans_accents(s).lower().replace("&", " and ").replace("’", "'")
    # (feat. X), [Remastered 2011], - Remastered 2011, - Radio Edit…
    s = re.sub(r"[\(\[]([^\)\]]*)[\)\]]", lambda m: " " if _PARASITES.search(m.group(1)) else f" {m.group(1)} ", s)
    s = re.sub(r"\s+-\s+.*$", lambda m: "" if _PARASITES.search(m.group(0)) else m.group(0), s)
    s = re.sub(r"\b(feat|ft|featuring)\b.*$", "", s)
    s = re.sub(r"^the\s+", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _ressemble(a: str, b: str) -> float:
    a, b = normaliser(a), normaliser(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _artiste_ok(source: str, candidat: dict) -> float:
    if not source:
        return 0.7                       # fichier sans artiste : on se fie au titre (et à la durée)
    noms = [candidat.get("artist") or "", candidat.get("albumArtist") or "", candidat.get("displayArtist") or ""]
    for a in candidat.get("artists") or []:
        noms.append(a.get("name") or "")
    s = normaliser(source)
    meilleur = 0.0
    for n in filter(None, noms):
        nn = normaliser(n)
        if s and nn and (s == nn or f" {s} " in f" {nn} " or f" {nn} " in f" {s} "):
            return 1.0
        meilleur = max(meilleur, _ressemble(source, n))
    return meilleur


def score(source: dict, c: dict) -> float:
    t = _ressemble(source["titre"], c.get("title") or "")
    a = _artiste_ok(source["artiste"], c)
    if t < 0.85 or a < 0.8:
        return 0.0
    s = 0.6 * t + 0.4 * a
    d1, d2 = source.get("duree") or 0, c.get("duration") or 0
    if d1 and d2:
        ecart = abs(d1 - d2)
        if ecart > 30:
            return 0.0                    # même nom, autre morceau (version live, remix…)
        s += 0.05 if ecart <= 4 else 0
    if source.get("album") and c.get("album") and _ressemble(source["album"], c["album"]) > 0.85:
        s += 0.03
    return s


def trouver(source: dict, chercher) -> dict | None:
    """chercher(requête) -> liste de titres Subsonic. Renvoie le meilleur titre, ou None si aucun n'est sûr."""
    requetes = []
    titre = normaliser(source["titre"])
    if source["artiste"]:
        requetes.append(f"{normaliser(source['artiste'])} {titre}")
    requetes.append(titre)
    vus, meilleur, s_meilleur = set(), None, 0.0
    for q in requetes:
        if not q.strip():
            continue
        for c in chercher(q) or []:
            if c.get("id") in vus:
                continue
            vus.add(c.get("id"))
            s = score(source, c)
            if s > s_meilleur:
                meilleur, s_meilleur = c, s
        if s_meilleur >= 0.95:
            break
    return meilleur if s_meilleur > 0 else None
