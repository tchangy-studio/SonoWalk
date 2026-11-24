"""« À upgrader » : le rapport qualité de la bibliothèque, enrichi pour décider quoi remplacer en premier.

- chaque dossier d'album du rapport est relié à son album Navidrome (pour l'ouvrir, sa pochette) ;
- nombre d'écoutes : la somme des écoutes de tous les profils (chaque profil a son compte Navidrome) ;
- statut choisi par un adulte : « J'ai le CD », « À acheter », « Ça me va » (sorti de la liste).
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

RAPPORT = Path(os.environ.get("SONOWALK_RAPPORT", "/rapport/rapport-qualite.json"))
STATUTS = ("cd", "acheter", "ok")
A_UPGRADER = ("perte_basse", "faux_sans_perte")
_cache = {"le": 0.0, "cle": None, "liste": []}
_verrou = threading.Lock()


def _titres_de(nd_url: str, compte: dict, jeton: dict) -> list[dict]:
    res, decalage = [], 0
    while True:
        q = urllib.parse.urlencode({"u": compte["utilisateur"], "t": jeton["t"], "s": jeton["s"], "v": "1.16.1",
                                    "c": "sonowalk-upgrade", "f": "json", "query": "", "songCount": 500,
                                    "songOffset": decalage, "albumCount": 0, "artistCount": 0})
        with urllib.request.urlopen(f"{nd_url}/rest/search3?{q}", timeout=60) as r:
            page = json.loads(r.read())["subsonic-response"].get("searchResult3", {}).get("song", [])
        res += page
        decalage += len(page)
        if len(page) < 500:
            return res


def liste(comptes: list[tuple[dict, dict]], nd_url: str, statuts: dict) -> list[dict]:
    """comptes : [(compte, jeton)] des profils ; renvoie les albums à upgrader, enrichis."""
    if not RAPPORT.exists():
        return []
    cle = RAPPORT.stat().st_mtime
    with _verrou:
        if _cache["cle"] != cle or time.time() - _cache["le"] > 600:
            rapport = json.loads(RAPPORT.read_text(encoding="utf-8"))
            albums_nd, ecoutes = {}, {}
            for i, (compte, jeton) in enumerate(comptes):
                for t in _titres_de(nd_url, compte, jeton):
                    chemin = t.get("path", "")
                    for prefixe in ("/music/", "music/"):
                        if chemin.startswith(prefixe):
                            chemin = chemin[len(prefixe):]
                    dossier = os.path.dirname(chemin)
                    if i == 0 and dossier and dossier not in albums_nd:
                        albums_nd[dossier] = {"albumId": t.get("albumId"), "coverArt": t.get("coverArt"),
                                              "album": t.get("album"), "artiste": t.get("artist")}
                    ecoutes[dossier] = ecoutes.get(dossier, 0) + int(t.get("playCount") or 0)
            res = []
            for a in rapport.get("albums", []):
                if a.get("categorie") not in A_UPGRADER:
                    continue
                d = a.get("dossier", "")
                res.append({"dossier": d, "categorie": a["categorie"], "raisons": a.get("raisons", []),
                            "debit": a.get("pire_debit_kbps"), "ecoutes": ecoutes.get(d, 0), **albums_nd.get(d, {})})
            _cache.update(le=time.time(), cle=cle, liste=res)
        base = _cache["liste"]
    return [{**a, "statut": statuts.get(a["dossier"])} for a in base]
