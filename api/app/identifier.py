"""Rattrapage des CD rippés « Inconnu » (06/12/2026).

Quand MusicBrainz ne répond pas au moment du rip (serveur « busy », réseau pas prêt après un redémarrage…) ou ne
connaît pas l'identifiant exact du disque, SonoWalk Rip range l'album en « Inconnu/CD du … » avec des titres vides.
Ici, avant le rangement, on reconstruit la table des matières du CD d'après la durée exacte de chaque FLAC (en secteurs
de 1/75 s) et on la soumet à la recherche « floue » de MusicBrainz (TOC) : si une seule édition correspond (même
nombre de pistes), les FLAC reçoivent titres, artistes, album, année et identifiants MusicBrainz, sont renommés
« 01 - Titre.flac », et le dossier passe en « Artiste/Album ». Sinon rien ne change (on réessaiera au prochain passage
seulement si MusicBrainz était injoignable).
"""
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("rips")
UA = {"User-Agent": "SonoWalk/1.0 (tchangystudio@gmail.com)"}
_dernier = 0.0


def est_inconnu(album_dir: Path) -> bool:
    return album_dir.parent.name == "Inconnu" or album_dir.name.startswith("CD du ")


def _mb(chemin: str, params: dict) -> dict:
    """Une requête par seconde au plus ; « busy » / 503 : jusqu'à 5 essais espacés."""
    global _dernier
    url = f"https://musicbrainz.org/ws/2/{chemin}?{urllib.parse.urlencode({**params, 'fmt': 'json'})}"
    for essai in range(5):
        attente = 1.1 - (time.time() - _dernier)
        if attente > 0:
            time.sleep(attente)
        _dernier = time.time()
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read())
        except Exception as e:  # noqa: BLE001
            if essai == 4:
                raise
            log.info("MusicBrainz indisponible (%s), nouvel essai", e)
            time.sleep(5 * (essai + 1))
    return {}


def _toc(flacs: list[Path]) -> str | None:
    from mutagen.flac import FLAC
    off = [150]
    for f in flacs:
        info = FLAC(f).info
        if info.sample_rate != 44100 or not info.total_samples:
            return None
        off.append(off[-1] + round(info.total_samples / 588))   # 588 échantillons par secteur CD
    return "+".join(map(str, [1, len(flacs), off[-1]] + off[:-1]))


def _par_durees(flacs: list[Path], rels: list) -> tuple[dict, dict] | None:
    from mutagen.flac import FLAC
    durees = [FLAC(f).info.length for f in flacs]
    bons = []
    for r in rels[:8]:
        try:
            rel = _mb(f"release/{r['id']}", {"inc": "recordings artist-credits"})
        except Exception:  # noqa: BLE001
            continue
        for m in rel.get("media", []):
            pistes = m.get("tracks") or []
            if len(pistes) != len(flacs) or any(not p.get("length") for p in pistes):
                continue
            ecart = max(abs(p["length"] / 1000 - d) for p, d in zip(pistes, durees))
            if ecart <= 3:
                bons.append((len(rel.get("media", [])), ecart, rel, m))
    if not bons:
        return None
    bons.sort(key=lambda x: (x[0], x[1]))
    return bons[0][2], bons[0][3]


def _propre(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s).strip(" .") or "Sans titre"


def identifier(album_dir: Path) -> Path:
    """Renvoie le dossier de l'album (renommé s'il a été identifié)."""
    flacs = sorted(album_dir.glob("*.flac"))
    try:
        toc = _toc(flacs)
    except Exception as e:  # noqa: BLE001 — FLAC illisible (rip interrompu)
        log.warning("identification impossible pour %s : %s", album_dir.name, e)
        return album_dir
    if not toc:
        return album_dir
    try:
        rels = _mb("discid/-", {"toc": toc, "inc": "artist-credits"}).get("releases", [])
    except Exception as e:  # noqa: BLE001
        log.warning("MusicBrainz injoignable pour %s : %s", album_dir.name, e)
        return album_dir
    rels = [r for r in rels if any(m.get("track-count") == len(flacs) for m in r.get("media", []))]
    if len(flacs) <= 3:
        # singles de 1 à 3 titres : la recherche floue trouve presque toujours un disque sans rapport aux durées
        # voisines (Ophélie Winter « Rien que pour lui » rangé en Ash « Starcrossed », 07/12). On laisse « Inconnu ».
        log.info("%s : %d titre(s) seulement, recherche floue trop peu fiable, album laissé tel quel", album_dir.name, len(flacs))
        return album_dir
    if not rels:
        log.info("%s : aucune édition MusicBrainz, album laissé tel quel", album_dir.name)
        return album_dir
    if len({r.get("release-group", {}).get("id") or r["title"] for r in rels}) == 1:
        rel = _mb(f"release/{rels[0]['id']}", {"inc": "recordings artist-credits"})
        media = next(m for m in rel["media"] if m.get("track-count") == len(flacs))
    else:
        # recherche floue : plusieurs disques sans rapport ont souvent la même table des matières à peu près.
        # On garde celui dont chaque piste a la bonne durée (± 3 s) ; à égalité, l'édition la plus simple (moins de disques).
        trouve = _par_durees(flacs, rels)
        if not trouve:
            log.info("%s : %d édition(s) MusicBrainz possibles, aucune ne colle aux durées, album laissé tel quel",
                     album_dir.name, len(rels))
            return album_dir
        rel, media = trouve
        log.info("%s : %d éditions possibles, retenue d'après les durées : %s — %s", album_dir.name, len(rels),
                 "".join(a["name"] + a.get("joinphrase", "") for a in rel.get("artist-credit", [])), rel["title"])
    credit = lambda ac: "".join(a["name"] + a.get("joinphrase", "") for a in ac or [])
    artiste_album = credit(rel.get("artist-credit")) or "Inconnu"
    annee = (rel.get("date") or "")[:4]
    from mutagen.flac import FLAC
    for f, piste in zip(flacs, media["tracks"]):
        m = FLAC(f)
        m["title"] = piste["title"]
        m["artist"] = credit(piste.get("artist-credit")) or artiste_album
        m["albumartist"] = artiste_album
        m["album"] = rel["title"]
        m["tracknumber"] = str(piste["position"])
        m["tracktotal"] = str(len(flacs))
        m["discnumber"] = str(media.get("position", 1))
        if annee:
            m["date"] = annee
        m["musicbrainz_albumid"] = rel["id"]
        m["musicbrainz_trackid"] = piste["recording"]["id"]
        m.save()
        f.rename(f.with_name(f"{int(piste['position']):02d} - {_propre(piste['title'])}.flac"))
    for journal in album_dir.glob("*.log"):
        journal.rename(journal.with_name(f"{_propre(rel['title'])}.log"))
    cible = album_dir.parent.parent / _propre(artiste_album) / _propre(rel["title"])
    if cible.exists():
        cible = cible.with_name(f"{cible.name} ({int(time.time())})")
    cible.parent.mkdir(parents=True, exist_ok=True)
    album_dir.rename(cible)
    try:
        album_dir.parent.rmdir()
    except OSError:
        pass
    log.info("CD « %s » identifié par sa table des matières : %s — %s", album_dir.name, artiste_album, rel["title"])
    return cible


def pochette(album_dir: Path) -> None:
    """Album reconnu par MusicBrainz sans image : pochette de la Cover Art Archive dans folder.jpg (07/12).
    Sinon la recherche de pochette du serveur devine d'après artiste + album, et se trompe parfois
    (Taxi 2 par One Shot affiché avec la pochette d'un album de Nuttea, membre du groupe)."""
    if any((album_dir / n).exists() for n in ("folder.jpg", "cover.jpg", "front.jpg")):
        return
    from mutagen.flac import FLAC
    flacs = sorted(album_dir.glob("*.flac"))
    if not flacs:
        return
    m = FLAC(flacs[0])
    mbid = (m.get("musicbrainz_albumid") or [""])[0]
    if m.pictures or not re.fullmatch(r"[0-9a-f-]{36}", mbid):
        return
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"https://coverartarchive.org/release/{mbid}/front-500", headers=UA), timeout=30)
        if r.status == 200 and r.headers.get("Content-Type", "").startswith("image/"):
            (album_dir / "folder.jpg").write_bytes(r.read())
            log.info("%s : pochette prise sur la Cover Art Archive", album_dir.name)
    except Exception as e:  # noqa: BLE001 — pas de pochette enregistrée : la recherche du serveur prendra le relais
        log.info("%s : pas de pochette sur la Cover Art Archive (%s)", album_dir.name, e)
