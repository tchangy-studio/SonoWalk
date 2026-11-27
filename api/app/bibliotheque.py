"""SonoWalk — titres sans nom d'album rangés dans un vrai dossier d'album.

Navidrome ne regarde que les étiquettes : un fichier sans étiquette posé dans « Compilations/Buffy - The Ultimate Soundtrack »
se retrouve dans « [Unknown Album] ». Ici on relève ces titres dossier par dossier, pour que l'appli les montre dans
l'album de leur dossier (voir app/js/regroupe.js). Rien n'est modifié, ni les fichiers ni Navidrome.
"""
import collections
import json
import posixpath
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

from . import navidrome as nd
from . import profils as pf

_verrou = threading.Lock()
_cache = {"le": 0.0, "dossiers": [], "artistes": {}}
DUREE = 300
SANS_NOM = {"", "unknown album", "unknown", "title", "no title", "untitled", "kein titel", "titre inconnu", "tous", "non specifie",
            "single", "singles", "unreleased", "varios", "sans titre", "inconnu"}
# dossiers qui ne sont pas des albums : vrac, singles, gravures datées
PAS_UN_ALBUM = re.compile(r"^(singles?|divers|vrac|inconnu|unknown.*|a trier|_.*|\d{4} \d{2} \d{2}.*|no title.*|title|untitled|autres?|misc)$")
GARDES = ("id", "title", "artist", "album", "albumId", "duration", "suffix", "bitRate", "samplingRate", "coverArt", "track", "discNumber",
          "year", "genre", "size", "contentType", "artistId")


def _plat(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9_]+", " ", t).strip()


def _sans_nom(album: str) -> bool:
    return _plat((album or "").replace("_", " ")) in SANS_NOM


PAS_UN_ARTISTE = re.compile(r"^(compilations?|divers|various artists|soundtracks?|bandes originales|_.*)$")


def _inconnu(artiste: str) -> bool:
    return _plat(artiste or "") in ("", "unknown artist")


def _artiste_du_dossier(chemin: str) -> str:
    """« MC Solaar/Cinquième As/05 - x.mp3 » -> « MC Solaar » ; rien pour les compilations et le vrac."""
    p = chemin.split("/")
    return p[0] if len(p) >= 3 and not PAS_UN_ARTISTE.match(_plat(p[0])) else ""


def _soigner(t: dict, chemin: str) -> dict:
    """Même nettoyage que dans l'appli (js/subsonic.js) : artiste du dossier, numéro de piste retiré du titre."""
    t = dict(t)
    titre = t.get("title") or ""
    m = re.match(r"^track \d+ - (.+?) - (.+)$", titre, re.I)
    if m:
        titre = m.group(2).strip()
        if _inconnu(t.get("artist")):
            t["artist"] = m.group(1).strip()
    elif _inconnu(t.get("artist")) and _artiste_du_dossier(chemin):
        t["artist"] = _artiste_du_dossier(chemin)
    if re.fullmatch(r"(track|cd|piste)\s*\d+", (t.get("artist") or "").strip(), re.I) and " - " in titre:
        t["artist"], titre = (x.strip() for x in titre.split(" - ", 1))
    if not t.get("track"):
        titre = re.sub(r"^\d{1,2}\s*-\s+(?=\S)", "", titre)
    t["title"] = titre
    return t


def _tous_les_titres(compte: dict) -> list[dict]:
    j = nd.jeton_subsonic(compte["mot_de_passe"])
    tout, decalage = [], 0
    while True:
        q = urllib.parse.urlencode({"u": compte["utilisateur"], "t": j["t"], "s": j["s"], "v": "1.16.1", "c": "sonowalk-biblio", "f": "json",
                                    "query": "", "songCount": 500, "songOffset": decalage, "albumCount": 0, "artistCount": 0})
        with urllib.request.urlopen(f"{nd.ND}/rest/search3?{q}", timeout=30) as r:
            page = json.loads(r.read())["subsonic-response"].get("searchResult3", {}).get("song", [])
        tout += page
        decalage += len(page)
        if len(page) < 500 or decalage > 200000:
            return tout


def dossiers(profil_id: str) -> list[dict]:
    """Dossiers d'album qui contiennent des titres sans nom d'album : [{dossier, nom, artiste, albums, titres}]."""
    return tout(profil_id)["dossiers"]


def tout(profil_id: str) -> dict:
    """Les dossiers ci-dessus, et l'artiste (pris du dossier) des albums que Navidrome donne sans artiste."""
    with _verrou:
        if time.time() - _cache["le"] < DUREE:
            return _cache
        compte = pf.compte(profil_id)
        if not compte:
            return {"dossiers": [], "artistes": {}}
        par_dossier = collections.defaultdict(list)
        par_album = collections.defaultdict(set)      # album sans artiste -> artistes de dossier de ses titres
        for t in _tous_les_titres(compte):
            chemin = (t.get("path") or "").removeprefix("/music/")
            t["_chemin"] = chemin
            if _inconnu(t.get("displayAlbumArtist") or t.get("artist")) and t.get("albumId"):
                par_album[t["albumId"]].add(_artiste_du_dossier(chemin))
            if "/" in chemin:
                par_dossier[posixpath.dirname(chemin)].append(t)
        res = []
        for d, titres in par_dossier.items():
            sans = [t for t in titres if _sans_nom(t.get("album", ""))]
            if not sans:
                continue
            parties = d.split("/")
            if len(parties) < 2 or PAS_UN_ALBUM.match(_plat(parties[-1])):
                continue                                   # « Artiste/Singles », « _À trier », un dossier d'artiste…
            avec = [t for t in titres if not _sans_nom(t.get("album", ""))]
            if len(sans) < 2 and not avec:
                continue                                   # un titre seul dans son dossier : rien à regrouper
            noms = collections.Counter(t["album"] for t in avec)
            compil = _plat(parties[-2]) in ("compilations", "compilation", "divers", "various artists", "soundtrack", "bandes originales")
            res.append({
                "dossier": d,
                "nom": noms.most_common(1)[0][0] if noms else re.sub(r"\s*[\(\[]\d{4}[\)\]]\s*$", "", parties[-1]).strip(),
                "artiste": "Artistes divers" if compil else parties[-2],
                "albums": sorted({t["albumId"] for t in avec if t.get("albumId")}),
                "titres": [_soigner({k: t[k] for k in GARDES if k in t}, t["_chemin"]) for t in sans],
            })
        res.sort(key=lambda x: x["nom"].lower())
        artistes = {a: next(iter(noms)) for a, noms in par_album.items() if len(noms) == 1 and "" not in noms}
        _cache.update(le=time.time(), dossiers=res, artistes=artistes)
        return _cache
