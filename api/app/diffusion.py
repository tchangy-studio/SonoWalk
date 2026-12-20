"""Diffusion : envoyer la file d'attente d'un profil vers un appareil de la maison.

Deux familles d'appareils, comme dans l'appli :
- « Home Assistant » : les lecteurs connus de HA qui savent lire un média (Chromecast, enceintes, télés…),
  pilotés par l'API de HA (adresse + jeton saisis dans Gérer) ;
- « Autour de toi » : ce qu'on trouve sur le réseau sans HA — Chromecast (mDNS) et renderers DLNA/UPnP (SSDP).

C'est le serveur qui envoie la musique et enchaîne les titres : le téléphone ne sert que de télécommande
et peut se verrouiller. Les appareils reçoivent l'adresse HTTP du flux sur le réseau local (pas le HTTPS
avec le certificat maison, que les enceintes ne connaissent pas).
"""
import json
import logging
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from . import profils as pf
from . import egalise as eg
from . import spectre as sp
log = logging.getLogger("sonowalk.diffusion")
URL_LAN = os.environ.get("SONOWALK_URL_LAN", "").rstrip("/")   # ex. http://192.168.1.20:8090
SUPPORT_PLAY_MEDIA = 512


class ErreurDiffusion(Exception):
    pass


# ---------------------------------------------------------------- découverte « autour de toi »
_cache = {"autour": [], "le": 0}
_verrou = threading.Lock()


def _ssdp_renderers(delai: float = 2.5) -> list[dict]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.settimeout(delai)
    s.sendto(('M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\n'
              'ST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n').encode(), ("239.255.255.250", 1900))
    lieux = set()
    try:
        while True:
            d, _ = s.recvfrom(4096)
            m = re.search(r"^location:\s*(\S+)", d.decode(errors="ignore"), re.I | re.M)
            if m:
                lieux.add(m.group(1))
    except socket.timeout:
        pass
    finally:
        s.close()
    res = []
    for lieu in lieux:
        try:
            with urllib.request.urlopen(lieu, timeout=3) as r:
                racine = ET.fromstring(r.read())
        except (urllib.error.URLError, ET.ParseError, TimeoutError, OSError):
            continue
        ns = {"d": "urn:schemas-upnp-org:device-1-0"}
        dev = racine.find(".//d:device", ns)
        if dev is None:
            continue
        nom = dev.findtext("d:friendlyName", "Appareil DLNA", ns)
        ctrl = None
        for srv in dev.iter("{urn:schemas-upnp-org:device-1-0}service"):
            if "AVTransport" in (srv.findtext("d:serviceType", "", ns) or ""):
                ctrl = urllib.parse.urljoin(lieu, srv.findtext("d:controlURL", "", ns))
        rendu = None
        for srv in dev.iter("{urn:schemas-upnp-org:device-1-0}service"):
            if "RenderingControl" in (srv.findtext("d:serviceType", "", ns) or ""):
                rendu = urllib.parse.urljoin(lieu, srv.findtext("d:controlURL", "", ns))
        if ctrl and "freebox" not in nom.lower():      # lecteur réseau du Freebox Player : écran noir, voir IGNORES_HA
            res.append({"type": "dlna", "id": ctrl, "nom": nom, "detail": "DLNA / UPnP", "rendu": rendu})
    return res


def _chromecasts(delai: float = 4) -> list[dict]:
    try:
        import pychromecast
    except ImportError:
        return []
    try:
        services, navigateur = pychromecast.discovery.discover_chromecasts(timeout=delai)
        pychromecast.discovery.stop_discovery(navigateur)
    except Exception as e:      # réseau sans multicast, etc.
        log.warning("découverte Chromecast impossible : %s", e)
        return []
    return [{"type": "cast", "id": str(s.uuid), "nom": s.friendly_name, "detail": s.model_name or "Chromecast",
             "hote": s.host, "port": s.port} for s in services]


_vus: dict = {}   # Chromecast déjà vus : id -> (fiche, quand)


def autour(forcer: bool = False) -> list[dict]:
    with _verrou:
        if forcer or time.time() - _cache["le"] > 60:
            # 18/12 : un Chromecast en veille ne répond pas toujours à la recherche (4 s) ; ceux vus dans les 15 dernières
            # minutes restent proposés (la connexion se fait ensuite directement à leur adresse)
            trouves = _chromecasts(6) + _ssdp_renderers()
            maintenant = time.time()
            for a in trouves:
                if a["type"] == "cast":
                    _vus[a["id"]] = (a, maintenant)
            ids = {a["id"] for a in trouves}
            trouves += [a for i, (a, le) in list(_vus.items()) if i not in ids and maintenant - le < 900]
            _cache["autour"] = sorted(trouves, key=lambda a: a["nom"].casefold())
            _cache["le"] = time.time()
        return [{k: v for k, v in a.items() if k in ("type", "id", "nom", "detail")} for a in _cache["autour"]]


def _trouver_autour(id_: str) -> dict:
    for a in _cache["autour"]:
        if a["id"] == id_:
            return a
    autour(forcer=True)
    for a in _cache["autour"]:
        if a["id"] == id_:
            return a
    raise ErreurDiffusion("Appareil introuvable sur le réseau.")


# ---------------------------------------------------------------- Home Assistant
def _ha(reglages: dict, methode: str, chemin: str, corps=None):
    url, jeton = reglages.get("url", "").rstrip("/"), reglages.get("jeton", "")
    if not url or not jeton:
        raise ErreurDiffusion("Home Assistant n'est pas configuré (Gérer → Diffusion).")
    req = urllib.request.Request(url + chemin, method=methode,
                                 headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
                                 data=json.dumps(corps).encode() if corps is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raise ErreurDiffusion("Jeton Home Assistant refusé." if e.code == 401 else f"Home Assistant a répondu {e.code}.") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErreurDiffusion("Home Assistant ne répond pas.") from e


# Le lecteur réseau du Freebox Player accepte la musique puis reste sur un écran noir : on ne le propose pas
# (sur le Player, c'est l'appli SonoWalk qui joue, voir les récepteurs plus bas).
IGNORES_HA = re.compile(r"^media_player\.(aarlo_|.*camera|.*cam_|freebox_player)", re.I)


def lecteurs_ha(reglages: dict) -> list[dict]:
    res = []
    for e in _ha(reglages, "GET", "/api/states") or []:
        eid = e.get("entity_id", "")
        att = e.get("attributes") or {}
        if not eid.startswith("media_player.") or IGNORES_HA.match(eid):
            continue
        if not int(att.get("supported_features") or 0) & SUPPORT_PLAY_MEDIA:
            continue
        # Lecteurs injoignables (anciennes sessions Jellyfin, appareils débranchés) : on ne les montre pas
        if e.get("state") in ("unavailable", "unknown"):
            continue
        res.append({"type": "ha", "id": eid, "nom": att.get("friendly_name") or eid,
                    "detail": {"unavailable": "indisponible", "off": "éteint", "idle": "prêt", "playing": "en lecture",
                               "paused": "en pause", "on": "allumé"}.get(e.get("state"), e.get("state")),
                    "dispo": e.get("state") not in ("unavailable", "unknown")})
    return sorted(res, key=lambda a: (not a["dispo"], a["nom"].casefold()))


# ---------------------------------------------------------------- pilotes
class Pilote:
    def charger(self, url: str, titre: dict, pochette: str): ...
    def lecture(self): ...
    def pause(self): ...
    def stop(self): ...
    def volume(self, v: float): ...
    def aller(self, secondes: float): ...
    def etat(self) -> dict: return {}
    def fermer(self): ...


class PiloteHA(Pilote):
    def __init__(self, reglages, entite):
        self.r, self.e = reglages, entite

    def _service(self, service, **donnees):
        _ha(self.r, "POST", f"/api/services/media_player/{service}", {"entity_id": self.e, **donnees})

    def charger(self, url, t, pochette):
        self._service("play_media", media_content_id=url, media_content_type="music",
                      extra={"title": t.get("title"), "thumb": pochette,
                             "metadata": {"metadataType": 3, "title": t.get("title"), "artist": t.get("artist"),
                                          "albumName": t.get("album"), "images": [{"url": pochette}] if pochette else []}})

    def lecture(self): self._service("media_play")
    def pause(self): self._service("media_pause")
    def stop(self): self._service("media_stop")
    def volume(self, v): self._service("volume_set", volume_level=max(0.0, min(1.0, v)))
    def aller(self, s): self._service("media_seek", seek_position=s)

    def etat(self):
        e = _ha(self.r, "GET", f"/api/states/{self.e}") or {}
        a = e.get("attributes") or {}
        pos = a.get("media_position")
        if pos is not None and e.get("state") == "playing" and a.get("media_position_updated_at"):
            try:
                from datetime import datetime, timezone
                maj = datetime.fromisoformat(a["media_position_updated_at"])
                pos += (datetime.now(timezone.utc) - maj).total_seconds()
            except ValueError:
                pass
        return {"etat": {"playing": "lecture", "paused": "pause"}.get(e.get("state"), "arret"),
                "position": pos, "duree": a.get("media_duration"), "volume": a.get("volume_level")}


class PiloteCast(Pilote):
    def __init__(self, info):
        import uuid
        import pychromecast
        # 18/12 : connexion directe à l'adresse vue dans la liste des appareils (la nouvelle recherche réseau de 5 s ratait
        # souvent un Chromecast en veille : « Chromecast injoignable », il fallait réessayer) ; la recherche reste en secours
        self.nav = None
        self.cc = None
        if info.get("hote"):
            try:
                self.cc = pychromecast.get_chromecast_from_host(
                    (info["hote"], int(info.get("port") or 8009), uuid.UUID(info["id"]), info.get("detail"), info.get("nom")),
                    tries=3, retry_wait=1, timeout=10)
                self.cc.wait(timeout=15)
            except Exception as e:
                log.info("Chromecast %s : connexion directe impossible (%s), recherche sur le réseau", info.get("nom"), e)
                self.cc = None
        if self.cc is None:
            casts, self.nav = pychromecast.get_listed_chromecasts(uuids=[uuid.UUID(info["id"])], discovery_timeout=10)
            if not casts:
                raise ErreurDiffusion("Chromecast injoignable : vérifie qu'il est allumé et sur le même réseau.")
            self.cc = casts[0]
            self.cc.wait(timeout=15)
        self.mc = self.cc.media_controller

    eq = None
    karaoke = False
    vitesse = 1.0       # slowed / nightcore (20/12), fait par le serveur
    jeton = ""
    debut = 0.0
    url = ""
    titre: dict = {}
    pochette = ""

    @property
    def par_serveur(self) -> bool:
        return eg.utile(self.eq) or self.karaoke or self.vitesse != 1.0

    def charger(self, url, t, pochette, debut=0):
        # 18/12 : la Chromecast n'avait ni égaliseur ni karaoké (le titre partait tel quel) : quand il en faut, le son passe
        # par ffmpeg sur le serveur, comme pour l'appli de la télé ; `debut` = où reprendre dans le titre
        self.url, self.titre, self.pochette = url, t, pochette
        if self.par_serveur and not t.get("radio"):
            self.jeton = eg.preparer(url, self.eq if eg.utile(self.eq) else None, debut, karaoke=self.karaoke, vitesse=self.vitesse)
            self.debut = float(debut or 0)
            url = f"{URL_LAN}/api/diffusion/egalise/{self.jeton}.mp3"
        else:
            self.jeton, self.debut = "", 0.0
        self.mc.play_media(url, "audio/mpeg", title=t.get("title"), thumb=pochette or None,
                           metadata={"metadataType": 3, "title": t.get("title"), "artist": t.get("artist"),
                                     "albumName": t.get("album"), "images": [{"url": pochette}] if pochette else []})
        self.mc.block_until_active(timeout=20)     # un Chromecast en veille met parfois plus de 10 s à lancer le lecteur

    def lecture(self): self.mc.play()
    def pause(self): self.mc.pause()
    def stop(self): self.mc.stop()
    def volume(self, v): self.cc.set_volume(max(0.0, min(1.0, v)))
    def aller(self, s):
        if self.jeton:              # flux du serveur : il ne se rembobine pas, on le redonne à partir de là
            self.charger(self.url, self.titre, self.pochette, debut=s)
        else:
            self.mc.seek(s)

    def _ici(self) -> float:
        st = self.mc.status
        if not self.jeton:
            return float(st.adjusted_current_time or 0)
        return self.debut + float(st.adjusted_current_time or 0) * self._v()   # temps du flux -> temps du titre

    def _v(self) -> float:
        return self.vitesse if self.jeton and not self.titre.get("radio") else 1.0

    def changer_vitesse(self, v):
        self.vitesse = eg.borne_vitesse(v)
        if self.url and not self.titre.get("radio"):
            self.charger(self.url, self.titre, self.pochette, debut=self._ici())

    def changer_egaliseur(self, eq):
        avant = eg.chaine(self.eq) if eg.utile(self.eq) else ""
        self.eq = eq
        apres = eg.chaine(eq) if eg.utile(eq) else ""
        if not self.url or avant == apres or self.titre.get("radio"):
            return
        if self.jeton and eg.regler(self.jeton, eq):     # à chaud, sans couper
            return
        self.charger(self.url, self.titre, self.pochette, debut=self._ici())

    def changer_karaoke(self, actif: bool):
        self.karaoke = bool(actif)
        if self.url and not self.titre.get("radio"):
            self.charger(self.url, self.titre, self.pochette, debut=self._ici())

    def etat(self):
        st = self.mc.status
        etat = {"PLAYING": "lecture", "BUFFERING": "lecture", "PAUSED": "pause"}.get(st.player_state, "arret")
        return {"etat": etat, "position": self._ici(),
                "duree": st.duration if not self.jeton else (self.titre.get("duration") or st.duration),
                "volume": self.cc.status.volume_level if self.cc.status else None,
                "fini": st.player_state == "IDLE" and st.idle_reason == "FINISHED"}

    def fermer(self):
        try:
            self.cc.disconnect(timeout=3)
            if self.nav is not None:
                import pychromecast
                pychromecast.discovery.stop_discovery(self.nav)
        except Exception:
            pass


class PiloteDLNA(Pilote):
    AVT = "urn:schemas-upnp-org:service:AVTransport:1"
    RC = "urn:schemas-upnp-org:service:RenderingControl:1"

    def __init__(self, info):
        self.ctrl, self.rendu = info["id"], info.get("rendu")

    def _soap(self, url, service, action, args: dict):
        corps = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in args.items())
        env = (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
               f's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
               f'<u:{action} xmlns:u="{service}">{corps}</u:{action}></s:Body></s:Envelope>').encode()
        req = urllib.request.Request(url, data=env, method="POST", headers={
            "Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{service}#{action}"'})
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                return r.read().decode(errors="ignore")
        except (urllib.error.URLError, TimeoutError) as e:
            raise ErreurDiffusion(f"L'appareil DLNA a refusé {action}.") from e

    def charger(self, url, t, pochette):
        didl = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" '
                'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item id="1" parentID="0" restricted="1">'
                f'<dc:title>{escape(t.get("title") or "")}</dc:title><upnp:artist>{escape(t.get("artist") or "")}</upnp:artist>'
                f'<upnp:album>{escape(t.get("album") or "")}</upnp:album>'
                + (f'<upnp:albumArtURI>{escape(pochette)}</upnp:albumArtURI>' if pochette else "")
                + '<upnp:class>object.item.audioItem.musicTrack</upnp:class>'
                f'<res protocolInfo="http-get:*:audio/mpeg:*">{escape(url)}</res></item></DIDL-Lite>')
        self._soap(self.ctrl, self.AVT, "SetAVTransportURI", {"InstanceID": 0, "CurrentURI": url, "CurrentURIMetaData": didl})
        self.lecture()

    def lecture(self): self._soap(self.ctrl, self.AVT, "Play", {"InstanceID": 0, "Speed": 1})
    def pause(self): self._soap(self.ctrl, self.AVT, "Pause", {"InstanceID": 0})
    def stop(self): self._soap(self.ctrl, self.AVT, "Stop", {"InstanceID": 0})

    def volume(self, v):
        if self.rendu:
            self._soap(self.rendu, self.RC, "SetVolume", {"InstanceID": 0, "Channel": "Master", "DesiredVolume": int(v * 100)})

    def aller(self, s):
        h, m, sec = int(s // 3600), int(s % 3600 // 60), int(s % 60)
        self._soap(self.ctrl, self.AVT, "Seek", {"InstanceID": 0, "Unit": "REL_TIME", "Target": f"{h}:{m:02d}:{sec:02d}"})

    def etat(self):
        info = self._soap(self.ctrl, self.AVT, "GetTransportInfo", {"InstanceID": 0})
        pos = self._soap(self.ctrl, self.AVT, "GetPositionInfo", {"InstanceID": 0})
        t = re.search(r"<CurrentTransportState>(\w+)<", info)
        hms = lambda x: sum(int(p) * f for p, f in zip(x.split(".")[0].split(":"), (3600, 60, 1))) if x and ":" in x else None
        rel = re.search(r"<RelTime>([^<]*)<", pos)
        dur = re.search(r"<TrackDuration>([^<]*)<", pos)
        etat = {"PLAYING": "lecture", "TRANSITIONING": "lecture", "PAUSED_PLAYBACK": "pause"}.get(t.group(1) if t else "", "arret")
        return {"etat": etat, "position": hms(rel.group(1)) if rel else None, "duree": hms(dur.group(1)) if dur else None}


# ---------------------------------------------------------------- récepteurs SonoWalk
# Un récepteur est une appli SonoWalk ouverte sur un appareil qui n'a ni Chromecast ni DLNA utilisable (le Freebox
# Player Devialet). Elle vient chercher ses ordres ici par une attente longue, et rend compte de ce qu'elle joue.
_recepteurs: dict[str, dict] = {}
_verrou_r = threading.Lock()


def _recepteur(id_: str, nom: str = "") -> dict:
    with _verrou_r:
        r = _recepteurs.setdefault(id_, {"nom": nom or id_, "commandes": [], "etat": {}, "evt": threading.Event(), "vu": 0.0, "n": 0})
        if nom:
            r["nom"] = nom
        return r


def recepteur_attente(id_: str, nom: str, delai: float = 20.0) -> list:
    """Rend les ordres en attente pour ce récepteur ; s'il n'y en a pas, patiente jusqu'à `delai` secondes."""
    r = _recepteur(id_, nom)
    fin = time.time() + delai
    while True:
        r["vu"] = time.time()
        with _verrou_r:
            if r["commandes"]:
                c, r["commandes"] = r["commandes"], []
                r["evt"].clear()
                return c
        reste = fin - time.time()
        if reste <= 0:
            return []
        r["evt"].wait(min(reste, 5.0))


def recepteur_etat(id_: str, etat: dict) -> None:
    r = _recepteur(id_)
    r["vu"] = time.time()
    n_appli, d = int(etat.get("n") or 0), r.get("dernier_lire")
    if 0 < n_appli < r["n"] and d and d.get("n") == r["n"] and time.time() - r.get("dernier_lire_le", 0) > 8:
        # l'appli joue encore un ancien titre 8 s après l'ordre : l'ordre s'est perdu (attente coupée en route, vu le 28/11)
        log.info("récepteur : ordre « lire » n°%d non reçu par l'appli, renvoyé", r["n"])
        r["dernier_lire_le"] = time.time()
        with _verrou_r:
            r["commandes"].append(d)
        r["evt"].set()
    if int(etat.get("n") or 0) == 0 and r["n"] > 0 and r["etat"].get("etat") in ("lecture", "pause") and time.time() - r.get("charge_le", 0) > 12:
        # l'appli vient d'être relancée sur l'appareil (elle repart de zéro) alors qu'on la croyait en train de jouer
        r["etat"] = {"etat": "arret", "n": r["n"], "appli_relancee": True}
        return
    if r["n"] == 0 and int(etat.get("n") or 0) > 0:
        r["n"] = int(etat["n"])               # serveur redémarré pendant que l'appli jouait : on se recale sur elle
    if int(etat.get("n") or 0) == r["n"]:      # un compte rendu du titre précédent ne compte plus
        r["etat"] = etat
        r["etat_le"] = time.time()            # pour estimer la position entre deux comptes rendus (toutes les 2 s)
        position, debut = float(etat.get("position") or 0), float(r.get("depart_debut") or 0)
        if r.get("depart_attendu") and etat.get("etat") == "lecture" and debut < position < debut + 30:
            # mesure : combien de temps le Player attend avant de jouer (sa réserve), à ±2 s (comptes rendus toutes les 2 s)
            log.info("Player : son parti %.1f s après l'ordre (position %.1f s)", time.time() - r["depart_attendu"], float(etat.get("position") or 0))
            r["depart_attendu"] = 0
    touche = etat.get("touche")
    if touche in ("suivant", "precedent"):     # télécommande de l'appareil : même effet que les boutons du téléphone
        for pid, s in list(_sessions.items()):
            if s.cible.get("type") == "recepteur" and s.cible.get("id") == id_:
                threading.Thread(target=commande, args=(pid, touche), daemon=True).start()


# Lanceurs : un petit service posé à côté de l'appareil (voir player-freebox/outils/service.py) garde une ligne ouverte ici.
# Tant qu'il est là, l'appareil reste proposé dans « Diffuser » même si son appli est fermée : on la fait lancer à la demande.
_lanceurs: dict[str, dict] = {}


def lanceur_attente(id_: str, nom: str, delai: float = 20.0) -> dict:
    with _verrou_r:
        l = _lanceurs.setdefault(id_, {"nom": nom or id_, "evt": threading.Event(), "vu": 0.0, "demande": False})
        l["nom"] = nom or l["nom"]
    fin = time.time() + delai
    while True:
        l["vu"] = time.time()
        if l["demande"]:
            l["demande"] = False
            l["evt"].clear()
            return {"lancer": True}
        reste = fin - time.time()
        if reste <= 0:
            return {"lancer": False}
        l["evt"].wait(min(reste, 5.0))


def _ouvert(id_: str) -> bool:
    r = _recepteurs.get(id_)
    return bool(r) and time.time() - r["vu"] < 30


def _reveiller(id_: str, patience: float = 25.0) -> bool:
    """Fait lancer l'appli de l'appareil par son lanceur et attend qu'elle se présente."""
    l = _lanceurs.get(id_)
    if not l or time.time() - l["vu"] > 60:
        return False
    l["demande"] = True
    l["evt"].set()
    fin = time.time() + patience
    while time.time() < fin:
        if _ouvert(id_):
            return True
        time.sleep(0.5)
    return False


def recepteurs() -> list[dict]:
    maintenant = time.time()
    res = [{"type": "recepteur", "id": i, "nom": r["nom"], "detail": "Appli SonoWalk"}
           for i, r in _recepteurs.items() if maintenant - r["vu"] < 30]
    vus = {x["id"] for x in res}
    res += [{"type": "recepteur", "id": i, "nom": l["nom"], "detail": "Appli SonoWalk · se lance toute seule"}
            for i, l in _lanceurs.items() if i not in vus and maintenant - l["vu"] < 60]
    return res


class PiloteRecepteur(Pilote):
    def __init__(self, id_):
        if not _ouvert(id_) and not _reveiller(id_):
            raise ErreurDiffusion("L'appli SonoWalk n'a pas pu s'ouvrir sur cet appareil (est-il allumé ?).")
        r = _recepteurs[id_]
        self.r, self.url, self.repli = r, "", False
        self.eq = None              # égaliseur du profil qui diffuse : appliqué par le serveur (egalise.py)
        self.karaoke = False        # voix retirée par le serveur (egalise.py)
        self.vitesse = 1.0          # slowed / nightcore (20/12), par le serveur ; l'appli compte le temps du titre avec
        self.derniere = 0.0         # dernière position connue dans le titre, pour reprendre au même endroit
        self.jeton = ""             # flux égalisé en cours (vide si la musique part telle quelle)
        self.skin = ""              # skin du profil qui diffuse : l'appli s'habille pareil
        self.contexte = ([], 0)     # (file d'attente, rang du titre en cours), donné par la session
        self.profil = None          # profil qui diffuse, avec une session pour l'appli de la télé : elle peut alors parcourir

    def _envoyer(self, **c):
        with _verrou_r:
            self.r["commandes"].append(c)
        self.r["evt"].set()

    def charger(self, url, t, pochette, repli=False, debut=0):
        self.url, self.repli, self.titre, self.pochette = url, repli, t, pochette
        self.derniere = float(debut or 0)
        egalise = eg.utile(self.eq)
        # le son passe toujours par ffmpeg sur le serveur, égaliseur ou pas, et part dans une vidéo noire minuscule :
        # le Player ne se met pas en veille pendant une vidéo. `debut` = où reprendre dans le titre.
        v = 1.0 if t.get("radio") else self.vitesse
        self.jeton = eg.preparer(url, self.eq if egalise else None, debut, video=True, karaoke=self.karaoke and not t.get("radio"), vitesse=v)
        adresse = f"{URL_LAN}/api/diffusion/egalise/{self.jeton}.ts"
        self.r["n"] += 1
        self.r["charge_le"] = time.time()      # un compte rendu « au repos » parti juste avant ne doit pas faire croire à une relance
        self.r["depart_attendu"], self.r["depart_debut"] = time.time(), float(debut or 0)
        self.r["etat"] = {"etat": "lecture", "n": self.r["n"]}
        file, index = self.contexte
        extrait = self._extrait()
        self.r["dernier_lire_le"] = time.time()
        self._envoyer_lire(action="lire", n=self.r["n"], url=adresse, debut=debut,
                      spectre="" if t.get("radio") else sp.demander(t.get("id"), url),      # vrai spectre (spectre.py) ; pas pour une radio
                      profil=self.profil, radio=bool(t.get("radio")),
                      eq=(self.eq.get("nom") or "perso") if egalise else "",
                      titre=t.get("title") or "", artiste=t.get("artist") or "", album=t.get("album") or "",
                      pochette=pochette or "", duree=t.get("duration") or 0, vitesse=v,
                      skin=self.skin, file=extrait, rang=index + 1, total=len(file))

    def _envoyer_lire(self, **c):
        self.r["dernier_lire"] = c      # gardé : renvoyé si l'appli ne l'a pas reçu (voir recepteur_etat)
        self._envoyer(**c)

    def _extrait(self) -> list:
        """Extrait de la file d'attente montré à l'écran : 11 titres autour de celui qui joue."""
        file, index = self.contexte
        premier = max(0, min(index - 2, len(file) - 11))
        return [{"t": x.get("title") or "", "a": x.get("artist") or "", "r": premier + i + 1}
                for i, x in enumerate(file[premier:premier + 11])]

    def maj_file(self):
        """La file a changé (titre ajouté) sans changer de titre : seul l'affichage de l'appareil suit, le son continue."""
        file, index = self.contexte
        self._envoyer(action="file", file=self._extrait(), rang=index + 1, total=len(file))

    def changer_skin(self, skin: str):
        """Skin changé sur le téléphone pendant la diffusion : l'appareil change d'habit, le son continue."""
        self.skin = skin
        self._envoyer(action="skin", skin=skin)

    def lecture(self): self._envoyer(action="lecture")
    def pause(self): self._envoyer(action="pause")
    def stop(self): self._envoyer(action="stop")
    def volume(self, v): self._envoyer(action="volume", valeur=max(0.0, min(1.0, v)))
    def aller(self, s):
        if self.jeton and self.url:             # flux égalisé : pas de saut possible dedans, on le redemande à partir de là
            self.charger(self.url, self.titre, self.pochette, self.repli, debut=max(0.0, float(s or 0)))
        else:
            self._envoyer(action="aller", valeur=s)

    def changer_egaliseur(self, eq):
        """Réglage changé sur le téléphone pendant la diffusion : à chaud, sans couper le son. Le titre n'est redemandé
        (là où il en est) que si son flux n'existe plus. Essai du 28/11 : redemander le titre donnait le nouveau son en
        1 à 2 s mais coupait — refusé par Tchangy Studio (« ça doit pas couper »)."""
        avant = eg.chaine(self.eq) if eg.utile(self.eq) else ""
        self.eq = eq
        apres = eg.chaine(eq) if eg.utile(eq) else ""
        if not self.url or avant == apres:
            return
        if eg.regler(self.jeton, eq):
            # pas de coupure (exigence de Tchangy Studio, 28/11) : ffmpeg change de réglage en cours de route ; on l'entend après
            # l'avance de musique déjà envoyée au Player (3 s depuis le 28/11, voir egalise.py)
            # l'écran de la télé ne change qu'au moment où le nouveau son arrive (demande de Tchangy Studio, 28/11) : ce qu'on lit
            # est toujours ce qu'on entend. Délai = avance de musique du Player + le temps qu'ffmpeg prenne les réglages.
            nom = (eq.get("nom") or "perso") if eg.utile(eq) else ""
            jeton = self.jeton
            def afficher():
                if self.jeton == jeton:      # même titre : sinon l'ordre « lire » suivant a déjà donné le bon nom
                    self._envoyer(action="eq", nom=nom)
            minuterie = threading.Timer(eg.AVANCE + 1.5, afficher)
            minuterie.daemon = True
            minuterie.start()
            log.info("égaliseur changé à chaud pendant la diffusion")
            return
        e = self.r.get("etat") or {}
        ici = float(e.get("position") or 0) or self.derniere
        if e.get("etat") == "lecture" and e.get("position"):
            ici += max(0.0, min(5.0, time.time() - self.r.get("etat_le", time.time())))      # temps écoulé depuis le compte rendu
        log.info("égaliseur changé pendant la diffusion : titre redemandé à %.1f s", ici)
        self.charger(self.url, self.titre, self.pochette, self.repli, debut=ici)

    @property
    def par_serveur(self) -> bool:
        return eg.utile(self.eq) or self.karaoke or self.vitesse != 1.0

    def changer_vitesse(self, v):
        """Slowed / nightcore pendant la diffusion : le titre est redonné là où il en est, à la nouvelle vitesse."""
        self.vitesse = eg.borne_vitesse(v)
        if not self.url or (self.titre or {}).get("radio"):
            return
        e = self.r.get("etat") or {}
        ici = float(e.get("position") or 0) or self.derniere
        if e.get("etat") == "lecture" and e.get("position"):
            ici += max(0.0, min(5.0, time.time() - self.r.get("etat_le", time.time())))
        self.charger(self.url, self.titre, self.pochette, self.repli, debut=ici)

    def changer_karaoke(self, actif: bool):
        """Karaoké allumé ou éteint pendant la diffusion : le titre est redonné là où il en est, voix retirée ou non."""
        self.karaoke = bool(actif)
        if not self.url:
            return
        e = self.r.get("etat") or {}
        ici = float(e.get("position") or 0) or self.derniere
        if e.get("etat") == "lecture" and e.get("position"):
            ici += max(0.0, min(5.0, time.time() - self.r.get("etat_le", time.time())))
        self.charger(self.url, self.titre, self.pochette, self.repli, debut=ici)

    def etat(self):
        if time.time() - self.r["vu"] > 45:
            raise ErreurDiffusion("L'appli SonoWalk ne répond plus sur l'appareil.")
        e = self.r["etat"]
        fin = float((self.titre or {}).get("duration") or 0)
        if (e.get("appli_relancee") or e.get("erreur")) and fin > 0 and self.derniere > fin - 4:
            # reprise au-delà de la fin du titre (vu le 28/11 : 227 s sur un titre de 220 s, erreur en boucle toutes les 10 s) :
            # le titre est fini, on passe au suivant
            log.info("récepteur : reprise à %.0f s demandée sur un titre de %.0f s : titre suivant", self.derniere, fin)
            self.derniere = 0.0
            self.r["etat"] = {"etat": "arret", "n": self.r["n"], "fini": True}
            return {"etat": "arret", "position": fin, "duree": fin, "volume": e.get("volume"), "fini": True}
        if e.get("appli_relancee") and self.url:
            ici = self.derniere
            log.info("récepteur : appli relancée, titre redonné à %.0f s", ici)
            self.charger(self.url, self.titre, self.pochette, self.repli, debut=ici)
            if not self.jeton and ici > 2:      # flux direct : on saute à la position une fois le titre chargé
                t = threading.Timer(1.5, lambda: self._envoyer(action="aller", valeur=ici))
                t.daemon = True
                t.start()
            e = self.r["etat"]
        elif e.get("erreur") and self.url and self.jeton and time.time() - getattr(self, "relance", 0) > 10:
            # flux égalisé coupé (serveur redémarré, réseau) : on le redemande là où on en était, pas au début
            log.info("récepteur : %s, flux égalisé repris à %.0f s", e.get("erreur"), self.derniere)
            self.relance = time.time()
            self.charger(self.url, self.titre, self.pochette, self.repli, debut=self.derniere)
            e = self.r["etat"]
        elif e.get("erreur") and not self.repli and self.url and not self.jeton:
            # format que l'appareil ne sait pas lire tel quel : on redemande le même titre, converti en MP3
            log.info("récepteur : %s, nouvel essai en MP3", e.get("erreur"))
            self.charger(self.url, self.titre, self.pochette, repli=True)
            e = self.r["etat"]
        elif not e.get("erreur") and float(e.get("position") or 0) > 0:
            self.derniere = float(e["position"])
        return {"etat": e.get("etat") or "arret", "position": e.get("position"), "duree": e.get("duree"),
                "volume": e.get("volume"), "fini": bool(e.get("fini"))}


# ---------------------------------------------------------------- écran de veille du Freebox Player
# Le Player lance son écran de veille quand personne ne touche sa télécommande ; piloter depuis le téléphone ne compte pas.
# Pendant qu'il joue pour nous, on lui envoie donc de temps en temps une touche de télécommande sans effet (la jaune,
# que l'appli SonoWalk avale), par Home Assistant (service freebox_player.remote).
TOUCHE_VIE, PAUSE_VIE = "yellow", 170


def _signe_de_vie(reglages: dict) -> None:
    try:
        _ha(reglages, "POST", "/api/services/freebox_player/remote", {"code": TOUCHE_VIE})
    except Exception as e:  # noqa: BLE001 — confort : sans Home Assistant, l'écran de veille se déclenchera, c'est tout
        log.info("signe de vie au Player impossible : %s", e)


# ---------------------------------------------------------------- sessions de diffusion (une par profil)
class Session:
    def __init__(self, profil_id, cible, pilote, file, index, url_flux, url_pochette):
        self.profil_id, self.cible, self.pilote = profil_id, cible, pilote
        self.file, self.index = file, index
        self.file_v = 0             # change à chaque modification de la file : le téléphone reprend alors celle du serveur
        self.url_flux, self.url_pochette = url_flux, url_pochette
        self.dernier = {"etat": "arret"}
        self.a_joue = False
        self.actif = True
        self.lancement = 0.0
        self.erreur = ""
        threading.Thread(target=self._surveiller, daemon=True).start()

    def jouer(self, index: int, position: float = 0):
        self.index = max(0, min(index, len(self.file) - 1))
        t = self.file[self.index]
        url = t["url"] if t.get("radio") else self.url_flux(t)       # une radio : son adresse, telle quelle
        if hasattr(self.pilote, "contexte"):
            self.pilote.contexte = (self.file, self.index)
        # passage du téléphone à l'appareil en cours de titre : un flux égalisé peut démarrer directement au bon endroit,
        # sans jouer quelques secondes du début avant de sauter
        direct = position > 1 and bool(getattr(self.pilote, "par_serveur", False))
        if direct:
            self.pilote.charger(url, t, self.url_pochette(t), debut=position)
        else:
            self.pilote.charger(url, t, self.url_pochette(t))
        self.a_joue, self.lancement = False, time.time()
        _garder_sessions()
        if position > 1 and not direct:
            time.sleep(1.5)
            try:
                self.pilote.aller(position)
            except Exception:
                pass

    def _surveiller(self):
        """Enchaîne les titres : quand l'appareil a fini le morceau, on envoie le suivant."""
        while self.actif:
            time.sleep(2)
            try:
                e = self.pilote.etat() or {}
            except Exception as ex:
                self.erreur = str(ex)
                continue
            self.erreur = ""
            self.dernier = e
            if (e.get("etat") == "lecture" and str(self.cible.get("id", "")).startswith("freebox") and getattr(self, "ha", None)
                    and time.time() - getattr(self, "vie", 0) > PAUSE_VIE):
                self.vie = time.time()
                threading.Thread(target=_signe_de_vie, args=(self.ha,), daemon=True).start()
            if e.get("etat") == "lecture" and time.time() - getattr(self, "note", 0) > 10:
                self.note = time.time()
                _garder_sessions()
            if e.get("etat") == "lecture":
                self.a_joue = True
            fini = e.get("fini") or (self.a_joue and e.get("etat") == "arret" and time.time() - self.lancement > 8)
            if fini and self.actif:
                if self.index + 1 < len(self.file):
                    try:
                        self.jouer(self.index + 1)
                    except Exception as ex:
                        self.erreur = str(ex)
                else:
                    self.a_joue = False

    def changer_file(self, file: list, index: int) -> None:
        """Le téléphone a modifié la file (titre ajouté…) sans changer de morceau : on la reprend telle quelle,
        sans toucher au son. Le titre en cours est retrouvé par son identifiant, au cas où le rang aurait bougé."""
        file = [t for t in file if isinstance(t, dict) and t.get("id")][:500]
        if not file:
            return
        actuel = (self.file[self.index] if 0 <= self.index < len(self.file) else {}).get("id")
        if not (0 <= index < len(file) and file[index].get("id") == actuel):
            rangs = [i for i, t in enumerate(file) if t.get("id") == actuel]
            index = min(rangs, key=lambda i: abs(i - self.index)) if rangs else max(0, min(self.index, len(file) - 1))
        if [t.get("id") for t in file] != [t.get("id") for t in self.file]:
            self.file_v += 1
        self.file, self.index = file, index
        if hasattr(self.pilote, "contexte"):
            self.pilote.contexte = (self.file, self.index)
            self.pilote.maj_file()
        _garder_sessions()

    def ajouter(self, titres: list, ensuite: bool = False, jouer: bool = False) -> None:
        """Titres ajoutés depuis la télé : à la fin de la file, ou juste après le titre en cours (le son ne bouge pas),
        ou juste après et joués tout de suite (la suite de la file est gardée, comme un toucher sur le téléphone)."""
        titres = [t for t in titres if isinstance(t, dict) and t.get("id")]
        if not titres:
            return
        rang = self.index + 1 if (ensuite or jouer) else len(self.file)
        self.changer_file(self.file[:rang] + titres + self.file[rang:], self.index)
        if jouer:
            self.jouer(rang)

    def resume(self) -> dict:
        t = self.file[self.index] if self.file else {}
        return {"cible": self.cible, "index": self.index, "titre": t, "erreur": self.erreur, "total": len(self.file),
                "file_v": self.file_v,
                **{k: self.dernier.get(k) for k in ("etat", "position", "duree", "volume")}}

    def fermer(self, arreter: bool = True):
        self.actif = False
        if arreter:
            try:
                self.pilote.stop()
            except Exception:
                pass
        self.pilote.fermer()


_sessions: dict[str, Session] = {}
# Les diffusions vers une appli SonoWalk sont notées sur le disque : l'appli continue de jouer si le serveur redémarre,
# et le téléphone doit pouvoir la piloter aussitôt, sans repasser par « Diffuser ».
FICHIER_SESSIONS = pf.DATA / "diffusions.json"


def _garder_sessions() -> None:
    try:
        d = {pid: {"cible": s.cible, "file": s.file, "index": s.index, "le": time.time(), "position": float(s.dernier.get("position") or 0)}
             for pid, s in _sessions.items() if s.actif and s.cible.get("type") == "recepteur"}
        FICHIER_SESSIONS.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001 — confort seulement
        pass


def orpheline(recepteur_id: str) -> str | None:
    """Profil qui diffusait vers cet appareil avant un redémarrage du serveur et dont la diffusion n'a pas encore été reprise."""
    try:
        d = json.loads(FICHIER_SESSIONS.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    for pid, s in d.items():
        if s.get("cible", {}).get("id") == recepteur_id and pid not in _sessions and time.time() - s.get("le", 0) < 12 * 3600:
            return pid
    return None


def reprendre(profil_id: str, url_flux, url_pochette, skin: str = "", egaliseur=None, reglages_ha=None, profil=None) -> bool:
    """Retrouve la diffusion de ce profil notée avant un redémarrage, si l'appli de l'appareil est toujours ouverte."""
    if profil_id in _sessions:
        return True
    try:
        d = json.loads(FICHIER_SESSIONS.read_text(encoding="utf-8")).get(profil_id)
    except Exception:  # noqa: BLE001
        return False
    if not d or not d.get("file") or time.time() - d.get("le", 0) > 12 * 3600 or not _ouvert(d["cible"].get("id", "")):
        return False
    pilote = PiloteRecepteur(d["cible"]["id"])
    index = max(0, min(int(d["index"]), len(d["file"]) - 1))
    t = d["file"][index]
    pilote.skin, pilote.eq = skin or d["cible"].get("skin") or "", egaliseur
    pilote.profil = profil          # la télé sait qui écoute, même après un redémarrage
    pilote.contexte = (d["file"], index)
    pilote.url, pilote.titre, pilote.pochette = url_flux(t), t, url_pochette(t)
    s = Session(profil_id, d["cible"], pilote, d["file"], index, url_flux, url_pochette)
    s.a_joue, s.lancement = True, time.time()
    s.ha, s.vie = reglages_ha, time.time()
    _sessions[profil_id] = s
    if pilote.r["etat"].get("etat") not in ("lecture", "pause"):
        # l'appareil ne joue plus (flux coupé par le redémarrage, ou appli relancée) : on lui redonne le titre où il en était
        ici = float(pilote.r["etat"].get("position") or 0) or float(d.get("position") or 0)
        log.info("l'appareil ne joue plus (%s) : titre redonné à %.0f s", pilote.r["etat"].get("erreur") or "appli relancée", ici)
        s.jouer(index, ici)
    log.info("diffusion de %s reprise après redémarrage (titre %d)", profil_id, index + 1)
    return True


def lancer(profil_id: str, cible: dict, file: list, index: int, position: float, reglages_ha: dict,
           url_flux, url_pochette) -> dict:
    if not URL_LAN:
        raise ErreurDiffusion("Adresse du serveur sur le réseau local non réglée (SONOWALK_URL_LAN).")
    if not file:
        raise ErreurDiffusion("La file d'attente est vide.")
    if cible.get("type") == "ha":
        pilote = PiloteHA(reglages_ha, cible["id"])
    elif cible.get("type") == "cast":
        pilote = PiloteCast(_trouver_autour(cible["id"]))
        pilote.eq = cible.get("egaliseur")
        pilote.karaoke = bool(cible.get("karaoke"))
        pilote.vitesse = eg.borne_vitesse(cible.get("vitesse"))
    elif cible.get("type") == "dlna":
        pilote = PiloteDLNA(_trouver_autour(cible["id"]))
    elif cible.get("type") == "recepteur":
        pilote = PiloteRecepteur(cible["id"])
        pilote.skin = str(cible.get("skin") or "")
        pilote.eq = cible.get("egaliseur")
        pilote.karaoke = bool(cible.get("karaoke"))
        pilote.vitesse = eg.borne_vitesse(cible.get("vitesse"))
        pilote.profil = cible.get("profil")
    else:
        raise ErreurDiffusion("Type d'appareil inconnu.")
    ancienne = _sessions.pop(profil_id, None)
    if ancienne:
        ancienne.fermer(arreter=ancienne.cible.get("id") != cible.get("id"))
    s = Session(profil_id, cible, pilote, file, index, url_flux, url_pochette)
    s.ha, s.vie = reglages_ha, time.time()
    _sessions[profil_id] = s
    s.jouer(index, position)
    return s.resume()


_minuteries_eq: dict[str, threading.Timer] = {}


def egaliseur_change(profil_id: str, eq) -> None:
    """L'égaliseur du profil vient de changer : si ce profil diffuse vers une appli SonoWalk, on l'applique (après une
    petite attente, pour ne pas recharger le titre à chaque cran pendant qu'on déplace un curseur)."""
    s = _sessions.get(profil_id)
    if not s or not hasattr(s.pilote, "changer_egaliseur"):
        return
    ancien = _minuteries_eq.pop(profil_id, None)
    if ancien:
        ancien.cancel()

    def appliquer():
        try:
            s.pilote.changer_egaliseur(eq)
        except Exception:  # noqa: BLE001
            log.exception("égaliseur pendant la diffusion")
    t = threading.Timer(0.3, appliquer)      # le téléphone attend déjà 0,8 s après le dernier cran
    t.daemon = True
    _minuteries_eq[profil_id] = t
    t.start()


def etat(profil_id: str) -> dict | None:
    s = _sessions.get(profil_id)
    return s.resume() if s else None


def commande(profil_id: str, action: str, valeur=None) -> dict | None:
    s = _sessions.get(profil_id)
    if not s:
        raise ErreurDiffusion("Aucune diffusion en cours.")
    if action == "lecture":
        s.pilote.lecture()
    elif action == "pause":
        s.pilote.pause()
    elif action == "suivant":
        s.jouer(min(s.index + 1, len(s.file) - 1))
    elif action == "precedent":
        s.jouer(max(s.index - 1, 0))
    elif action == "index":
        s.jouer(int(valeur))
    elif action == "file":       # valeur = {"file": [...], "index": rang du titre en cours dans cette file}
        v = valeur if isinstance(valeur, dict) else {}
        s.changer_file(v.get("file") or [], int(v.get("index") or 0))
    elif action == "ajouter":    # valeur = {"titres": [...], "ensuite": bool}
        v = valeur if isinstance(valeur, dict) else {}
        s.ajouter(v.get("titres") or [], bool(v.get("ensuite")), bool(v.get("jouer")))
    elif action == "volume":
        s.pilote.volume(float(valeur))
    elif action == "aller":
        s.pilote.aller(float(valeur))
    elif action == "karaoke":
        if not hasattr(s.pilote, "changer_karaoke"):
            raise ErreurDiffusion("Le karaoké ne marche pas avec cet appareil.")
        s.pilote.changer_karaoke(bool(valeur))
    elif action == "vitesse":
        if not hasattr(s.pilote, "changer_vitesse"):
            raise ErreurDiffusion("Slowed / Nightcore : pas avec cet appareil (seulement la télé SonoWalk et le Chromecast).")
        s.pilote.changer_vitesse(valeur)
    elif action == "arreter":
        s.fermer()
        _sessions.pop(profil_id, None)
        _garder_sessions()
        return None
    else:
        raise ErreurDiffusion("Commande inconnue.")
    return s.resume()
