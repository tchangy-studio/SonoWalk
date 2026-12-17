"""Paroles trouvées sur LRCLIB (lrclib.net : base libre et gratuite, sans clé), quand Navidrome n'en a pas.
Le serveur interroge LRCLIB (pas chaque téléphone) et garde la réponse en cache : /data/paroles/<empreinte>.json.
Une recherche sans résultat est retentée au bout de 30 jours."""
import hashlib
import json
import os
import time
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


def chercher(artiste: str, titre: str, album: str = "", duree: str = "") -> dict:
    artiste, titre = (artiste or "").strip(), (titre or "").strip()
    if not artiste or not titre:
        return {}
    cle = hashlib.sha1(f"{_norm(artiste)}|{_norm(titre)}".encode()).hexdigest()
    f = DOSSIER / f"{cle}.json"
    if f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if d.get("trouve") or time.time() - d.get("le", 0) < RETENTER:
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
    res = {"le": time.time(), "trouve": bool(rep)}
    if rep:
        res.update(synchro=rep.get("syncedLyrics") or "", texte=rep.get("plainLyrics") or "", instrumental=bool(rep.get("instrumental")))
    DOSSIER.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return res
