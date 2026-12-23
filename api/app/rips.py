"""Rangement des CD rippés par SonoWalk Rip (service « sonowalk-rips »).

SonoWalk Rip (Windows) dépose chaque album dans `Musique/_À trier/Rips CD/Artiste/Album`. Toutes les 2 minutes,
ce service range les albums dont l'écriture est finie :

1. il cherche le même album dans la bibliothèque (via Navidrome : artiste + titre d'album, et au moins la moitié des
   titres retrouvés) ;
2. s'il le trouve, l'ancienne version est remplacée : ses fichiers partent dans la corbeille
   (`Médiathèque/_à_supprimer/Musique (remplacés par un rip)/…`, rien n'est effacé), le FLAC prend sa place ;
   sinon l'album est rangé dans `Musique/Artiste/Album` ;
3. Navidrome rescanne, puis, pour chaque profil, les playlists et les titres favoris (étoiles) qui pointaient vers
   l'ancienne version sont reportés sur le FLAC (ordre des playlists conservé) ;
4. l'album sort de l'onglet « À upgrader ».

Un CD entièrement muet n'est pas rangé : il part dans `_à_supprimer/CD muets` et SonoWalk Rip l'affiche (23/12).

Les écoutes (compteurs) des titres remplacés ne peuvent pas être reportées : Navidrome ne permet pas de les écrire.
Journal : /data/rips.log. Lancement : `python -m app.rips` (voir deploy/docker-compose.yml).
"""
import json
import logging
import os
import re
import shutil
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

from . import identifier as ident
from . import navidrome as nd
from . import profils as pf

MUSIQUE = Path(os.environ.get("SONOWALK_MUSIQUE", "/musique"))         # = /music de Navidrome, en écriture
CORBEILLE = Path(os.environ.get("SONOWALK_CORBEILLE", "/corbeille")) / "Musique (remplacés par un rip)"
RAPPORT = Path(os.environ.get("SONOWALK_RAPPORT", "/rapport/rapport-qualite.json"))
ARRIVEE = MUSIQUE / "_À trier" / "Rips CD"
STABLE_S = 180
AUDIO = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".wav", ".ape", ".wv", ".alac", ".aiff", ".aif"}

log = logging.getLogger("rips")


# ---------------------------------------------------------------- Subsonic
def _sub(compte: dict, methode: str, params: list[tuple] | dict | None = None, timeout: int = 60) -> dict:
    j = nd.jeton_subsonic(compte["mot_de_passe"])
    p = [("u", compte["utilisateur"]), ("t", j["t"]), ("s", j["s"]), ("v", "1.16.1"), ("c", "sonowalk-rips"), ("f", "json")]
    p += list(params.items()) if isinstance(params, dict) else list(params or [])
    with urllib.request.urlopen(f"{nd.ND}/rest/{methode}?{urllib.parse.urlencode(p)}", timeout=timeout) as r:
        rep = json.loads(r.read())["subsonic-response"]
    if rep.get("status") != "ok":
        raise nd.ErreurNavidrome(f"{methode} : {rep.get('error')}")
    return rep


def _comptes() -> list[tuple[str, dict]]:
    res = []
    for p in pf.liste(complete=True):
        c = pf.compte(p["id"])
        if c:
            res.append((p.get("nom", p["id"]), c))
    return res


def _service() -> dict:
    return json.loads(pf.reglage("navidrome_service") or "{}")


def _chemin(titre: dict) -> str:
    """Chemin relatif au dossier musique (Navidrome donne les vrais chemins : /music/…)."""
    c = titre.get("path", "")
    for prefixe in ("/music/", "music/"):
        if c.startswith(prefixe):
            return c[len(prefixe):]
    return c


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[\(\[][^\)\]]*(remaster|edition|deluxe|version|\d{4})[^\)\]]*[\)\]]", " ", s)
    s = re.sub(r"\b(the|les|le|la)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def _titres_album(compte: dict, album: str) -> list[dict]:
    res, decalage = [], 0
    while True:
        rep = _sub(compte, "search3", {"query": album, "songCount": 500, "songOffset": decalage, "albumCount": 0, "artistCount": 0})
        page = rep.get("searchResult3", {}).get("song", [])
        res += page
        decalage += len(page)
        if len(page) < 500 or decalage > 3000:
            return res


def _scanner(svc: dict) -> None:
    _sub(svc, "startScan")
    time.sleep(5)
    for _ in range(240):
        if not _sub(svc, "getScanStatus").get("scanStatus", {}).get("scanning"):
            return
        time.sleep(5)


# ---------------------------------------------------------------- étiquettes du rip
def _etiquettes(fichier: Path) -> dict:
    try:
        import mutagen
        m = mutagen.File(fichier, easy=True) or {}
        g = lambda k: (m.get(k) or [""])[0]
        num = lambda v: int(re.match(r"\d+", v).group()) if re.match(r"\d+", v or "") else 0
        return {"titre": g("title"), "album": g("album"), "artiste": g("albumartist") or g("artist"),
                "piste": num(g("tracknumber")), "disque": num(g("discnumber")) or 1}
    except Exception:
        return {"titre": fichier.stem, "album": "", "artiste": "", "piste": 0, "disque": 1}


def _propre_dossier(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', " ", unicodedata.normalize("NFC", s or "")).strip(" .")
    return re.sub(r"\s+", " ", s)[:120]


def _regrouper_vrac() -> list[str]:
    """Fichiers posés « en vrac » (19/12/2026) : un titre acheté déposé directement dans Rips CD, ou un dossier
    d'un seul niveau (« sia/ »). Le service n'attend que Artiste/Album/… : ces fichiers restaient là pour toujours.
    On les range d'abord dans Artiste/Album d'après leurs étiquettes (artiste de l'album, album), une fois stables ;
    la boucle normale s'en occupe ensuite. Sans artiste ni album dans les étiquettes, on n'y touche pas."""
    if not ARRIVEE.is_dir():
        return []
    vrac = [f for f in ARRIVEE.iterdir() if f.is_file() and f.suffix.lower() in AUDIO]
    for d in ARRIVEE.iterdir():
        if d.is_dir():
            vrac += [f for f in d.iterdir() if f.is_file() and f.suffix.lower() in AUDIO]
    faits = []
    for f in vrac:
        try:
            if time.time() - f.stat().st_mtime < STABLE_S:
                continue
            import mutagen
            m = mutagen.File(f, easy=True) or {}
            g = lambda k: ((m.get(k) or [""])[0] or "").strip()
            artiste, album = _propre_dossier(g("albumartist") or g("artist")), _propre_dossier(g("album"))
            if not artiste or not album:
                continue
            dest = ARRIVEE / artiste / album
            dest.mkdir(parents=True, exist_ok=True)
            cible = dest / f.name
            if cible.exists():
                continue
            f.rename(cible)
            faits.append(f"{f.relative_to(ARRIVEE)} -> {cible.relative_to(ARRIVEE)}")
        except Exception as e:  # noqa: BLE001 — fichier illisible : on le laisse, on réessaiera
            log.warning("vrac : %s (%s)", f, e)
    for d in [x for x in ARRIVEE.iterdir() if x.is_dir()]:
        try:
            if not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass
    for x in faits:
        log.info("vrac rangé : %s", x)
    return faits


def _albums_prets() -> list[Path]:
    if not ARRIVEE.is_dir():
        return []
    _regrouper_vrac()
    prets = []
    for artiste in ARRIVEE.iterdir():
        if not artiste.is_dir():
            continue
        for album in artiste.iterdir():
            if not album.is_dir():
                continue
            fichiers = [f for f in album.rglob("*") if f.is_file()]
            if not any(f.suffix.lower() == ".flac" for f in fichiers):
                continue
            if any(f.name.endswith(".partiel") for f in fichiers):
                continue
            # le journal .log est écrit en fin de rip : dès qu'il est là, 30 s de calme suffisent (07/12)
            fini = any(f.suffix.lower() == ".log" for f in fichiers)
            if time.time() - max(f.stat().st_mtime for f in fichiers) < (30 if fini else STABLE_S):
                continue
            prets.append(album)
    return prets


# ---------------------------------------------------------------- rangement d'un album
def _deplacer(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))


def _libre(p: Path) -> Path:
    if not p.exists():
        return p
    for i in range(2, 100):
        q = p.with_name(f"{p.name} ({i})")
        if not q.exists():
            return q
    return p.with_name(f"{p.name} ({int(time.time())})")


def _est_muet(flacs: list[Path]) -> bool:
    """Toutes les pistes sont du silence numérique : le lecteur a « lu » le disque sans erreur mais n'a rendu que des
    zéros (CD du 22/12). Un FLAC de silence pèse ~200 octets par seconde ; la musique la plus calme, plus de 10 000."""
    import mutagen
    if not flacs:
        return False
    for f in flacs:
        try:
            m = mutagen.File(f)
            octets = f.stat().st_size - sum(len(i.data) for i in getattr(m, "pictures", []))
            if m.info.length <= 0 or octets / m.info.length >= 2000:
                return False
        except Exception:  # noqa: BLE001 — illisible : ce n'est pas à ce contrôle de trancher
            return False
    return True


def ranger(album_dir: Path) -> str:
    muets = sorted(album_dir.rglob("*.flac"))
    if _est_muet(muets):
        _deplacer(album_dir, _libre(CORBEILLE.parent / "CD muets" / f"{album_dir.parent.name} - {album_dir.name}"))
        _nettoyer(album_dir.parent)
        return (f"« CD muet, pas rangé » : aucun son sur les {len(muets)} pistes. Essuie le disque et repasse-le ; "
                "s'il ressort muet, il est abîmé ou protégé contre la copie.")
    if ident.est_inconnu(album_dir):   # rip sans titres : rattrapage par la table des matières
        album_dir = ident.identifier(album_dir)
    ident.pochette(album_dir)
    flacs = sorted(album_dir.rglob("*.flac"))
    try:   # album reconnu (par SonoWalk Rip ou ici) : son coffret servira à reconnaître le disque suivant
        import mutagen
        mbid = ((mutagen.File(flacs[0], easy=True) or {}).get("musicbrainz_albumid") or [""])[0]
        if re.fullmatch(r"[0-9a-f-]{36}", mbid):
            ident.retenir(mbid)
    except Exception:  # noqa: BLE001
        pass
    neufs = {f: _etiquettes(f) for f in flacs}
    e0 = next(iter(neufs.values()))
    album, artiste = e0["album"] or album_dir.name, e0["artiste"] or album_dir.parent.name
    comptes = _comptes()
    if not comptes:
        raise RuntimeError("aucun profil avec compte Navidrome")
    _, c0 = comptes[0]

    # 1. l'ancienne version dans la bibliothèque
    candidats = [t for t in _titres_album(c0, album)
                 if not _chemin(t).startswith("_À trier/Rips CD/")
                 and _norm(t.get("album")) == _norm(album)
                 and _norm(artiste) in (_norm(t.get("artist")), _norm(t.get("albumArtist") or t.get("displayAlbumArtist") or ""))]
    # titres neufs ↔ anciens : titre, sinon (disque, piste) si le début du titre concorde
    anciens_par_cle = {}
    for t in candidats:
        anciens_par_cle.setdefault(("dp", int(t.get("discNumber") or 1), int(t.get("track") or 0)), t)
        anciens_par_cle.setdefault(("t", _norm(t.get("title"))), t)
    couples = []   # (fichier neuf, ancien titre Navidrome)
    for f, e in neufs.items():
        t = anciens_par_cle.get(("t", _norm(e["titre"])))
        if t is None and e["piste"]:
            t = anciens_par_cle.get(("dp", e["disque"], e["piste"]))
            if t is not None and _norm(t.get("title"))[:6] != _norm(e["titre"])[:6]:
                t = None   # même numéro de piste mais pas le même titre : on ne s'y fie pas
        if t is not None:
            couples.append((f, t))
    remplace = candidats and len(couples) >= max(1, len(flacs) // 2)

    disques_neufs = {e["disque"] for e in neufs.values()}
    if not remplace and candidats and not couples and disques_neufs.isdisjoint({int(t.get("discNumber") or 1) for t in candidats}):
        # un autre disque du même album (CD 2 d'un coffret) : il rejoint le dossier du disque déjà là (18/12)
        dossier = max({os.path.dirname(_chemin(t)) for t in candidats},
                      key=lambda d: sum(os.path.dirname(_chemin(t)) == d for t in candidats))
        cible = MUSIQUE / dossier
        if not any((cible / f.relative_to(album_dir)).exists() for f in album_dir.rglob("*")
                   if f.is_file() and f.suffix.lower() in AUDIO):
            for f in list(album_dir.rglob("*")):
                if not f.is_file():
                    continue
                dst = cible / f.relative_to(album_dir)
                if dst.exists():      # pochette déjà là (celle du disque 1) : on garde la sienne
                    _deplacer(f, CORBEILLE / time.strftime("%Y%m%d-%H%M") / dossier / f.name)
                else:
                    _deplacer(f, dst)
            shutil.rmtree(album_dir, ignore_errors=True)
            _nettoyer(album_dir.parent)
            _scanner(_service())
            return f"disque {sorted(disques_neufs)} ajouté à {dossier} ({len(flacs)} titres)"
    if not remplace:
        cible = _libre(MUSIQUE / album_dir.parent.name / album_dir.name)
        _deplacer(album_dir, cible)
        _nettoyer(album_dir.parent)
        _scanner(_service())
        return f"nouvel album rangé dans {cible.relative_to(MUSIQUE)} ({len(flacs)} titres)"

    # 2. avant de toucher aux fichiers : playlists et étoiles de chaque profil qui contiennent l'ancienne version
    anciens_ids = {t["id"] for t in candidats}
    sauvegarde = []
    for nom, c in comptes:
        listes = []
        for pl in _sub(c, "getPlaylists").get("playlists", {}).get("playlist", []):
            if pl.get("owner") != c["utilisateur"]:
                continue
            entrees = [e["id"] for e in _sub(c, "getPlaylist", {"id": pl["id"]}).get("playlist", {}).get("entry", [])]
            if anciens_ids & set(entrees):
                listes.append({"id": pl["id"], "nom": pl.get("name"), "titres": entrees})
        etoiles = {s["id"] for s in _sub(c, "getStarred2").get("starred2", {}).get("song", []) if s["id"] in anciens_ids}
        sauvegarde.append((nom, c, listes, etoiles))

    # 3. les anciens fichiers partent à la corbeille, le FLAC prend leur place
    dossiers_anciens = {os.path.dirname(_chemin(t)) for t in candidats}
    dossier_cible = max(dossiers_anciens, key=lambda d: sum(os.path.dirname(_chemin(t)) == d for t in candidats))
    horodatage = time.strftime("%Y%m%d-%H%M")
    for d in dossiers_anciens:
        src = MUSIQUE / d
        if not src.is_dir():
            continue
        for f in list(src.iterdir()):
            if f.is_file() and f.suffix.lower() in AUDIO and any(_chemin(t) == f"{d}/{f.name}" for t in candidats):
                _deplacer(f, CORBEILLE / horodatage / d / f.name)
    cible = MUSIQUE / dossier_cible
    cible.mkdir(parents=True, exist_ok=True)
    for f in list(album_dir.rglob("*")):
        if f.is_file():
            dst = cible / f.relative_to(album_dir)
            if dst.exists():      # pochette, journal… de l'ancienne version : à la corbeille aussi
                _deplacer(dst, CORBEILLE / horodatage / dossier_cible / dst.name)
            _deplacer(f, dst)
    shutil.rmtree(album_dir, ignore_errors=True)
    _nettoyer(album_dir.parent)

    # 4. rescan, puis report des playlists et des étoiles sur les nouveaux titres
    _scanner(_service())
    nouveaux = {_chemin(t): t for t in _titres_album(c0, album) if os.path.dirname(_chemin(t)).startswith(dossier_cible)}
    correspondance = {}
    for f, ancien in couples:
        rel = str((cible / f.relative_to(album_dir)).relative_to(MUSIQUE))
        if rel in nouveaux:
            correspondance[ancien["id"]] = nouveaux[rel]["id"]
    reportes = 0
    for nom, c, listes, etoiles in sauvegarde:
        for pl in listes:
            ids = [correspondance.get(i, i) for i in pl["titres"]]
            _sub(c, "createPlaylist", [("playlistId", pl["id"])] + [("songId", i) for i in ids])
            reportes += 1
        for i in etoiles:
            if i in correspondance:
                _sub(c, "star", {"id": correspondance[i]})
    _sortir_du_rapport(dossiers_anciens)
    return (f"« {artiste} — {album} » remplacé par le FLAC dans {dossier_cible} : {len(correspondance)}/{len(flacs)} titres "
            f"reliés, {reportes} playlist(s) mises à jour, ancienne version dans la corbeille ({horodatage})")


def _nettoyer(dossier: Path) -> None:
    """Retire les dossiers d'artiste vides sous « Rips CD »."""
    try:
        if dossier != ARRIVEE and dossier.is_dir() and not any(dossier.iterdir()):
            dossier.rmdir()
    except OSError:
        pass


def _sortir_du_rapport(dossiers: set[str]) -> None:
    try:
        r = json.loads(RAPPORT.read_text(encoding="utf-8"))
        avant = len(r.get("albums", []))
        r["albums"] = [a for a in r.get("albums", []) if a.get("dossier") not in dossiers]
        if len(r["albums"]) != avant:
            tmp = RAPPORT.with_suffix(".tmp")
            tmp.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
            tmp.replace(RAPPORT)
    except Exception:
        log.exception("rapport qualité")


ETAT = Path(os.environ.get("SONOWALK_DATA", "/data")) / "rips_etat.json"


def noter_etat(dossier: str, message: str) -> None:
    """Résultat du rangement, par nom du dossier du rip (« CD du … » ou l'album) : l'appli SonoWalk Rip le lit
    (/api/rips/etat) pour mettre son historique à jour quand un CD « Inconnu » a été reconnu ensuite (07/12)."""
    m = re.search(r"«\s*(.+?)\s*»", message)
    if m:
        titre = m.group(1)
    else:
        m = re.search(r"rangé dans (.+?)/([^/]+?) \(\d+ titres\)", message)
        titre = f"{m.group(1).split('/')[-1]} — {m.group(2)}" if m else dossier
    try:
        etat = json.loads(ETAT.read_text()) if ETAT.exists() else {}
    except ValueError:
        etat = {}
    etat[dossier] = {"titre": titre, "message": message, "le": int(time.time())}
    etat = dict(sorted(etat.items(), key=lambda kv: kv[1].get("le", 0))[-200:])
    tmp = ETAT.with_suffix(".tmp")
    tmp.write_text(json.dumps(etat, ensure_ascii=False, indent=1))
    tmp.replace(ETAT)


def boucle() -> None:
    logging.basicConfig(filename=os.environ.get("SONOWALK_RIPS_LOG", "/data/rips.log"), level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%d/%m %H:%M:%S")
    log.info("service démarré, surveille %s", ARRIVEE)
    echecs = {}
    while True:
        for album in _albums_prets():
            if echecs.get(str(album), 0) >= 3:
                continue
            try:
                resultat = ranger(album)
                log.info("%s", resultat)
                noter_etat(album.name, resultat)
            except Exception as e:
                echecs[str(album)] = echecs.get(str(album), 0) + 1
                log.exception("échec pour %s (%s)", album, e)
        time.sleep(30)


if __name__ == "__main__":
    boucle()
