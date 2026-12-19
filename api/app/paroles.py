"""Paroles trouvées sur LRCLIB (lrclib.net : base libre et gratuite, sans clé), quand Navidrome n'en a pas.
Le serveur interroge LRCLIB (pas chaque téléphone) et garde la réponse en cache : /data/paroles/<empreinte>.json.
Une recherche sans résultat est retentée au bout de 30 jours."""
import hashlib
import json
import re
import os
import time
import threading
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

DOSSIER = Path(os.environ.get("SONOWALK_DATA", "/data")) / "paroles"
UA = "SonoWalk/1.0 (Tchangy Studio, https://github.com/tchangy-studio)"
RETENTER = 30 * 86400


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return " ".join(t.split())


def _appel(chemin: str, params: dict):
    url = "https://lrclib.net/api/" + chemin + "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _sans_feat(titre: str) -> str:
    """« Bad Intentions (feat. Knock-turn'al) » → « Bad Intentions »."""
    return re.sub(r"\s*[\(\[](feat\.?|ft\.?|featuring|with|avec)\s[^\)\]]*[\)\]]", "", titre, flags=re.I).strip()


def _synchro_proche(artiste: str, titres, d: int):
    """Cherche une version synchronisée de la même durée (±3 s), sinon le minutage ne collerait pas."""
    for t in titres:
        liste = [x for x in (_appel("search", {"artist_name": artiste, "track_name": t}) or []) if x.get("syncedLyrics")]
        if d:
            liste = sorted((x for x in liste if abs((x.get("duration") or 0) - d) <= 3), key=lambda x: abs((x.get("duration") or 0) - d))
        if liste:
            return liste[0]
    return None


def chercher(artiste: str, titre: str, album: str = "", duree: str = "") -> dict:
    artiste, titre = (artiste or "").strip(), (titre or "").strip()
    if not artiste or not titre:
        return {}
    if _cle_titre(artiste, titre) in _lire_refusees():      # signalées fausses par un adulte : on n'affiche plus rien
        return {"trouve": False, "refuse": True}
    cle = hashlib.sha1(f"{_norm(artiste)}|{_norm(titre)}".encode()).hexdigest()
    f = DOSSIER / f"{cle}.json"
    if f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            # une version sans minutage est re-cherchée (v2 : recherche élargie), puis chaque semaine
            sans_synchro = d.get("trouve") and not d.get("synchro") and not d.get("instrumental")
            if sans_synchro and (d.get("v", 1) < 2 or time.time() - d.get("le", 0) > 7 * 86400):
                pass
            elif d.get("trouve") or time.time() - d.get("le", 0) < RETENTER:
                return d
        except ValueError:
            pass
    try:
        d = int(float(duree)) if duree else 0
    except ValueError:
        d = 0
    rep = _appel("get", {"artist_name": artiste, "track_name": titre, "album_name": album, "duration": d or ""})
    if not rep:                                   # sans album ni durée exacte : on cherche, et on prend le plus proche
        liste = _appel("search", {"artist_name": artiste, "track_name": titre}) or []
        liste = [x for x in liste if x.get("syncedLyrics") or x.get("plainLyrics") or x.get("instrumental")]
        if d:
            liste.sort(key=lambda x: abs((x.get("duration") or 0) - d))
            liste = [x for x in liste if abs((x.get("duration") or 0) - d) <= 5] or []
        rep = liste[0] if liste else None
    if not (rep or {}).get("syncedLyrics") and not (rep or {}).get("instrumental"):
        titres = list(dict.fromkeys([titre, _sans_feat(titre)]))
        rep = _synchro_proche(artiste, titres, d) or rep
    res = {"le": time.time(), "trouve": bool(rep), "v": 2}
    if rep:
        res.update(synchro=rep.get("syncedLyrics") or "", texte=rep.get("plainLyrics") or "", instrumental=bool(rep.get("instrumental")))
    DOSSIER.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return res


# ---------------------------------------------------------------- décalage (18/12)
# Les paroles synchronisées de LRCLIB sont faites par des bénévoles : certaines sont en avance ou en retard de quelques
# secondes sur notre version du titre. Un décalage réglé dans le lecteur (boutons − / +) est gardé ici, par titre,
# pour tout le monde. Positif : les paroles arrivent plus tard.
_DECALAGES = DOSSIER / "decalages.json"
_verrou_decalages = threading.Lock()


def _cle_titre(artiste: str, titre: str) -> str:
    return hashlib.sha1(f"{_norm(artiste)}|{_norm(titre)}".encode()).hexdigest()


def _lire_decalages() -> dict:
    try:
        return json.loads(_DECALAGES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def decalage(artiste: str, titre: str) -> float:
    return float(_lire_decalages().get(_cle_titre(artiste, titre), 0))


def regler_decalage(artiste: str, titre: str, valeur: float) -> float:
    if not (artiste or "").strip() or not (titre or "").strip():
        raise ValueError("Titre inconnu.")
    v = round(max(-30.0, min(30.0, float(valeur))), 1)
    with _verrou_decalages:
        d = _lire_decalages()
        cle = _cle_titre(artiste, titre)
        if v:
            d[cle] = v
        else:
            d.pop(cle, None)
        DOSSIER.mkdir(parents=True, exist_ok=True)
        tmp = _DECALAGES.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(_DECALAGES)
    return v


# ---------------------------------------------------------------- paroles fausses (19/12)
# LRCLIB est rempli par des bénévoles : parfois les paroles d'une autre chanson sont rangées sous un titre
# (Quench — Dreams avait celles de « Bye Bye Love »). Un adulte les signale dans le lecteur : on ne les affiche plus,
# pour tout le monde, et on n'interroge plus LRCLIB pour ce titre. Réversible (fausses = False).
_REFUSEES = DOSSIER / "refusees.json"


def _lire_refusees() -> dict:
    try:
        return json.loads(_REFUSEES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def signaler_fausses(artiste: str, titre: str, fausses: bool = True) -> bool:
    if not (artiste or "").strip() or not (titre or "").strip():
        raise ValueError("Titre inconnu.")
    with _verrou_decalages:
        d = _lire_refusees()
        cle = _cle_titre(artiste, titre)
        if fausses:
            d[cle] = {"artiste": artiste.strip()[:200], "titre": titre.strip()[:200], "le": int(time.time())}
        else:
            d.pop(cle, None)
        DOSSIER.mkdir(parents=True, exist_ok=True)
        tmp = _REFUSEES.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_REFUSEES)
    return bool(fausses)
