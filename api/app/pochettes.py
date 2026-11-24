"""Pochettes manquantes : quand un album n'a ni image dans ses fichiers ni cover.jpg, on la cherche
chez Deezer puis iTunes (API publiques, sans clé), et on la garde en cache sur le serveur.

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
_verrou = threading.Lock()
_dernier_appel = [0.0]
IGNORES = {"", "unknown", "[unknown album]", "unknown album", "sans titre", "various artists", "artistes divers", "compilation"}


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)                        # (remastered), [deluxe]…
    t = re.sub(r"\b(deluxe|edition|remaster(ed)?|version|bonus|cd ?\d|disc ?\d)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _proche(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 0.95
    return difflib.SequenceMatcher(None, a, b).ratio()


def _get(url: str, timeout: float = 6):
    # politesse : au plus ~4 requêtes par seconde vers les services externes
    with _verrou:
        attente = 0.25 - (time.time() - _dernier_appel[0])
        if attente > 0:
            time.sleep(attente)
        _dernier_appel[0] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": "SonoWalk/1.0 (lecteur de musique maison)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _deezer(artiste: str, album: str) -> str | None:
    q = urllib.parse.quote(f'artist:"{artiste}" album:"{album}"')
    for donnees in (json.loads(_get(f"https://api.deezer.com/search/album?q={q}&limit=10")).get("data") or [],
                    json.loads(_get(f"https://api.deezer.com/search/album?q={urllib.parse.quote(f'{artiste} {album}')}&limit=10")).get("data") or []):
        for d in donnees:
            if _proche(d.get("title", ""), album) >= 0.75 and (not artiste or _proche((d.get("artist") or {}).get("name", ""), artiste) >= 0.75):
                return d.get("cover_xl") or d.get("cover_big")
    return None


def _itunes(artiste: str, album: str) -> str | None:
    q = urllib.parse.quote(f"{artiste} {album}")
    for d in json.loads(_get(f"https://itunes.apple.com/search?term={q}&entity=album&limit=10&country=FR")).get("results") or []:
        if _proche(d.get("collectionName", ""), album) >= 0.75 and (not artiste or _proche(d.get("artistName", ""), artiste) >= 0.75):
            u = d.get("artworkUrl100")
            return u.replace("100x100bb", "600x600bb") if u else None
    return None


def chercher(artiste: str, album: str) -> Path | None:
    """Renvoie le chemin de l'image en cache (trouvée maintenant ou avant), ou None."""
    artiste, album = (artiste or "").strip(), (album or "").strip()
    if _norm(album) in IGNORES or not _norm(album):
        return None
    DOSSIER.mkdir(parents=True, exist_ok=True)
    cle = hashlib.sha1(f"{_norm(artiste)}|{_norm(album)}".encode()).hexdigest()
    image, echec = DOSSIER / f"{cle}.jpg", DOSSIER / f"{cle}.rien"
    if image.exists():
        return image
    if echec.exists() and time.time() - echec.stat().st_mtime < ECHEC_JOURS * 86400:
        return None
    url = None
    for source in (_deezer, _itunes):
        try:
            url = source(artiste if _norm(artiste) not in IGNORES else "", album)
        except Exception:
            url = None
        if url:
            break
    if url:
        try:
            donnees = _get(url, timeout=10)
            if len(donnees) > 1000:
                tmp = image.with_suffix(".tmp")
                tmp.write_bytes(donnees)
                tmp.replace(image)
                return image
        except Exception:
            pass
    echec.write_text(json.dumps({"artiste": artiste, "album": album, "le": int(time.time())}))
    return None


def prechauffer(lister_albums) -> None:
    """Cherche en tâche de fond les pochettes de tous les albums qui n'en ont pas (une fois par jour)."""
    def boucle():
        time.sleep(60)
        while True:
            try:
                for a in lister_albums():
                    if not a.get("coverArt"):
                        chercher(a.get("artist", ""), a.get("name", ""))
            except Exception:
                pass
            time.sleep(86400)
    threading.Thread(target=boucle, daemon=True, name="pochettes").start()
