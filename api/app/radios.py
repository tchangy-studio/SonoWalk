"""SonoWalk — radios en direct.

Le catalogue vient de Radio Browser (annuaire libre et communautaire, radio-browser.info) : on en prend les radios
du pays choisi (France par défaut) et on en garde une copie dans /data/radios.json, rafraîchie une fois par semaine.
Si l'annuaire ne répond pas, la copie continue de servir : l'écoute elle-même ne dépend que de la radio.

Le son passe par ce serveur (/api/radios/flux/<id>) : la page est en https alors que beaucoup de radios sont en http,
et l'égaliseur du navigateur a besoin d'un flux de la même adresse que la page.
Les logos sont pris une fois chez la radio puis gardés dans /data/radios-logos : le téléphone ne va les chercher que chez nous.
Les favoris sont gardés par profil.
"""
import json
import logging
import os
import re
import threading
import time
import unicodedata
import urllib.request

from . import profils as pf

log = logging.getLogger("sonowalk.radios")
FICHIER = pf.DATA / "radios.json"
LOGOS = pf.DATA / "radios-logos"
VERSION = 2      # forme de la copie : un changement force un nouveau téléchargement du catalogue
PAYS = os.environ.get("SONOWALK_RADIOS_PAYS", "FR")
ANNUAIRES = ["https://de1.api.radio-browser.info", "https://de2.api.radio-browser.info", "https://fi1.api.radio-browser.info"]
AGE_MAX = 7 * 86400
AGENT = "SonoWalk/1.0 (lecteur de musique maison)"
_verrou = threading.Lock()
_cache = {"le": 0, "stations": [], "par_id": {}}
_en_cours = False


def _cle(nom: str) -> str:
    n = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", n)


def _telecharger() -> list[dict]:
    """Toutes les radios du pays dont le flux a répondu au dernier contrôle de l'annuaire."""
    for base in ANNUAIRES:
        try:
            brut, debut = [], 0
            while True:
                url = (f"{base}/json/stations/bycountrycodeexact/{PAYS}?hidebroken=true&order=clickcount&reverse=true"
                       f"&limit=1000&offset={debut}")
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=30) as r:
                    page = json.load(r)
                brut += page
                if len(page) < 1000 or debut > 20000:
                    break
                debut += 1000
            return brut
        except Exception as e:  # noqa: BLE001 — on essaie l'annuaire suivant
            log.warning("annuaire %s : %s", base, e)
    raise RuntimeError("aucun annuaire de radios ne répond")


def _trier(brut: list[dict]) -> list[dict]:
    """Une ligne par radio : à nom égal, on garde le flux direct le plus écouté (les flux HLS en dernier recours)."""
    gardees: dict[str, dict] = {}
    for x in brut:
        nom = " ".join((x.get("name") or "").split())[:60]
        url = (x.get("url_resolved") or x.get("url") or "").strip()
        if not nom or not url.startswith(("http://", "https://")) or not x.get("lastcheckok"):
            continue
        codec = (x.get("codec") or "").upper()
        if "H.264" in codec:          # télé, pas radio
            continue
        s = {"id": x["stationuuid"], "nom": nom, "url": url, "hls": bool(x.get("hls")),
             "codec": "" if codec == "UNKNOWN" else codec, "debit": int(x.get("bitrate") or 0),
             "genre": ", ".join(t.strip() for t in (x.get("tags") or "").split(",") if t.strip())[:60],
             "logo": x.get("favicon") if (x.get("favicon") or "").startswith(("http://", "https://")) else "",
             "clics": int(x.get("clickcount") or 0)}
        cle = _cle(nom)
        deja = gardees.get(cle)
        if not deja or (deja["hls"], -deja["clics"], -deja["debit"]) > (s["hls"], -s["clics"], -s["debit"]):
            gardees[cle] = s
    return sorted(gardees.values(), key=lambda s: -s["clics"])


def _poser(stations: list[dict], le: float) -> None:
    with _verrou:
        _cache.update(le=le, stations=stations, par_id={s["id"]: s for s in stations})


def rafraichir() -> int:
    stations = _trier(_telecharger())
    if len(stations) < 20:
        raise RuntimeError(f"catalogue trop court ({len(stations)} radios), on garde l'ancien")
    le = time.time()
    FICHIER.write_text(json.dumps({"le": le, "pays": PAYS, "version": VERSION, "stations": stations}, ensure_ascii=False), encoding="utf-8")
    _poser(stations, le)
    log.info("catalogue des radios : %d stations (%s)", len(stations), PAYS)
    return len(stations)


def _rafraichir_au_calme() -> None:
    global _en_cours
    if _en_cours:
        return
    _en_cours = True

    def tache():
        global _en_cours
        try:
            rafraichir()
        except Exception as e:  # noqa: BLE001
            log.warning("catalogue des radios non rafraîchi : %s", e)
            with _verrou:
                _cache["le"] = max(_cache["le"], time.time() - AGE_MAX + 3600)   # nouvel essai dans une heure
        finally:
            _en_cours = False
    threading.Thread(target=tache, daemon=True).start()


def initialiser() -> None:
    with pf._cx() as c:
        c.execute("CREATE TABLE IF NOT EXISTS radios_favoris (profil TEXT NOT NULL, station TEXT NOT NULL, le REAL NOT NULL,"
                  " PRIMARY KEY (profil, station))")
    try:
        d = json.loads(FICHIER.read_text(encoding="utf-8"))
        if d.get("pays") == PAYS:
            _poser(d["stations"], d["le"] if d.get("version") == VERSION else 0)
    except Exception:  # noqa: BLE001 — pas encore de copie
        pass
    if time.time() - _cache["le"] > AGE_MAX:
        _rafraichir_au_calme()


def catalogue() -> dict:
    if time.time() - _cache["le"] > AGE_MAX:
        _rafraichir_au_calme()
    pub = [{k: s[k] for k in ("id", "nom", "codec", "debit", "genre", "hls")} | {"logo": bool(s["logo"])} | ({"url": s["url"]} if s["hls"] else {})
           for s in _cache["stations"]]
    return {"stations": pub, "le": _cache["le"], "pays": PAYS, "en_cours": _en_cours}


def station(sid: str) -> dict | None:
    return _cache["par_id"].get(sid)


def favoris(profil: str) -> list[str]:
    with pf._cx() as c:
        return [r["station"] for r in c.execute("SELECT station FROM radios_favoris WHERE profil = ? ORDER BY le", (profil,))]


def favori(profil: str, sid: str, garde: bool) -> None:
    with pf._cx() as c:
        if garde:
            c.execute("INSERT OR IGNORE INTO radios_favoris (profil, station, le) VALUES (?, ?, ?)", (profil, sid, time.time()))
        else:
            c.execute("DELETE FROM radios_favoris WHERE profil = ? AND station = ?", (profil, sid))


def ouvrir_flux(sid: str):
    """Ouvre le flux de la radio ; rend (réponse, type de contenu). À fermer par l'appelant."""
    s = station(sid)
    if not s or s["hls"]:
        return None, ""
    r = urllib.request.urlopen(urllib.request.Request(s["url"], headers={"User-Agent": AGENT}), timeout=12)
    t = r.headers.get("Content-Type") or ""
    if not t.startswith("audio/") and t != "application/ogg":
        t = {"MP3": "audio/mpeg", "AAC": "audio/aac", "AAC+": "audio/aac", "OGG": "audio/ogg", "FLAC": "audio/flac"}.get(s["codec"], "audio/mpeg")
    return r, t


def morceaux(r):
    try:
        while True:
            bloc = r.read(8192)
            if not bloc:
                return
            yield bloc
    finally:
        r.close()


TYPES_LOGO = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif", "image/svg+xml": "svg",
              "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico"}


def logo(sid: str):
    """Chemin et type du logo gardé chez nous (pris chez la radio la première fois) ; None s'il n'y en a pas."""
    s = station(sid)
    if not s or not s["logo"] or not re.fullmatch(r"[0-9a-f-]{36}", sid):
        return None
    LOGOS.mkdir(exist_ok=True)
    for f in LOGOS.glob(sid + ".*"):
        if f.suffix == ".rien":
            if time.time() - f.stat().st_mtime < 7 * 86400:
                return None            # logo introuvable : on ne réessaie pas avant une semaine
            f.unlink()
            break
        return f, next(t for t, e in TYPES_LOGO.items() if "." + e == f.suffix)
    try:
        with urllib.request.urlopen(urllib.request.Request(s["logo"], headers={"User-Agent": AGENT}), timeout=8) as r:
            t = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            donnees = r.read(400_001)
        if t not in TYPES_LOGO or not donnees or len(donnees) > 400_000:
            raise ValueError(f"type {t or 'inconnu'}, {len(donnees)} octets")
        f = LOGOS / f"{sid}.{TYPES_LOGO[t]}"
        f.write_bytes(donnees)
        return f, t
    except Exception as e:  # noqa: BLE001
        log.info("logo de %s introuvable : %s", s["nom"], e)
        (LOGOS / f"{sid}.rien").touch()
        return None


# Étiquettes brutes des radios (anglais, français, fautes : « génaraliste ») → un seul genre lisible, en français.
# Même table que app/js/radios.js (03/12/2026).
_GENRES = [
    (r"g[eé]n[eéa]rali|generalist", "Généraliste"), (r"news|info|actualit", "Info"), (r"talk|d[eé]bat|debate", "Débats"), (r"sport", "Sport"),
    (r"kids|enfant|children", "Enfants"), (r"humour|comedy|rire", "Humour"), (r"jazz", "Jazz"),
    (r"classical|classique|^classics?$|, classics?\b|\bclassic\b(?! rock| hits)", "Classique"),
    (r"hip.?hop|\brap\b|urban|rnb|r&b", "Rap & RnB"), (r"metal|rock", "Rock"), (r"electro|dance|house|techno|edm|trance", "Électro"),
    (r"reggae|\bdub\b", "Reggae"), (r"oldies|80|90|70|nostalgi|2000|gold|crooner", "Nostalgie"), (r"chill|lounge|ambient|lofi", "Chill"),
    (r"funk|soul|disco|groove|blues", "Soul & Funk"), (r"world|afro|latino|africa|outre-mer", "Musiques du monde"),
    (r"chanson|vari[eé]t|french|fran[cç]ais", "Chanson française"), (r"pop|hits|top ?40", "Hits"),
    (r"culture|drama|science|features", "Culture"), (r"christian|gospel|catholi|chr[eé]tien", "Chrétienne"), (r"local", "Locale"),
]


def genre_lisible(g: str | None) -> str:
    t = (g or "").lower()
    for motif, nom in _GENRES:
        if re.search(motif, t):
            return nom
    return ""


def infos(s: dict) -> str:
    """« Info · AAC 128 kbps » : le genre lisible puis le format, pour les listes (télé)."""
    fmt = " ".join(x for x in [(s.get("codec") or "").upper(), f"{s['debit']} kbps" if s.get("debit") else ""] if x)
    return " · ".join(x for x in [genre_lisible(s.get("genre")), fmt] if x)
