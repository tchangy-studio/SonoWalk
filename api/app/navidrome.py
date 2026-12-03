"""Petit client de l'API d'administration de Navidrome (celle de son interface web, pas l'API Subsonic).

SonoWalk travaille avec un compte de service administrateur qu'il crée lui-même à l'installation, à partir
du compte administrateur de la maison (dont le mot de passe n'est pas gardé). Il s'en sert pour créer un
compte Navidrome par profil, avec un mot de passe aléatoire.
"""
import hashlib
import json
import os
import re
import secrets
import unicodedata
import urllib.error
import urllib.request

ND = os.environ.get("SONOWALK_NAVIDROME", "http://navidrome:4533").rstrip("/")


class ErreurNavidrome(Exception):
    pass


class AdminRequis(ErreurNavidrome):
    """Navidrome a déjà un administrateur : il faut ses identifiants une fois (installation à côté d'un Navidrome existant)."""


def _appel(methode: str, chemin: str, corps: dict | None = None, jeton: str | None = None):
    entetes = {"Content-Type": "application/json"}
    if jeton:
        entetes["x-nd-authorization"] = f"Bearer {jeton}"
    req = urllib.request.Request(ND + chemin, method=methode, headers=entetes,
                                 data=json.dumps(corps).encode() if corps is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            brut = r.read().decode() or "{}"
            return json.loads(brut)
    except urllib.error.HTTPError as e:
        texte = e.read().decode("utf-8", "replace")[:200]
        if e.code == 401:
            raise ErreurNavidrome("Identifiant ou mot de passe Navidrome refusé.") from e
        raise ErreurNavidrome(f"Navidrome a répondu {e.code} : {texte}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErreurNavidrome("Navidrome ne répond pas.") from e


def connexion(utilisateur: str, mot_de_passe: str) -> str:
    rep = _appel("POST", "/auth/login", {"username": utilisateur, "password": mot_de_passe})
    if not rep.get("isAdmin"):
        raise ErreurNavidrome("Ce compte Navidrome n'est pas administrateur.")
    return rep["token"]


def _identifiant(nom: str) -> str:
    base = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:20] or "profil"
    return f"sw-{base}-{secrets.token_hex(2)}"


def creer_utilisateur(jeton: str, nom_affiche: str, admin: bool = False, identifiant: str | None = None) -> dict:
    utilisateur = identifiant or _identifiant(nom_affiche)
    mot_de_passe = secrets.token_urlsafe(24)
    rep = _appel("POST", "/api/user", {"userName": utilisateur, "name": nom_affiche, "password": mot_de_passe,
                                       "isAdmin": admin}, jeton)
    return {"id": rep.get("id"), "utilisateur": utilisateur, "mot_de_passe": mot_de_passe}


def creer_service(admin_utilisateur: str, admin_mot_de_passe: str) -> dict:
    """Crée le compte de service de SonoWalk à partir du compte administrateur de la maison."""
    jeton = connexion(admin_utilisateur, admin_mot_de_passe)
    return creer_utilisateur(jeton, "SonoWalk (service)", admin=True, identifiant=f"sonowalk-service-{secrets.token_hex(2)}")


def premier_admin() -> dict:
    """Navidrome tout neuf (aucun compte) : SonoWalk crée lui-même son administrateur, avec un mot de passe aléatoire
    gardé par SonoWalk (commande « navidrome-admin » de app.outils pour le retrouver). Personne n'a rien à taper."""
    mot_de_passe = secrets.token_urlsafe(18)
    try:
        rep = _appel("POST", "/auth/createAdmin", {"username": "admin", "password": mot_de_passe})
    except ErreurNavidrome as e:
        if "ne répond pas" in str(e):
            raise
        raise AdminRequis("Navidrome a déjà un administrateur : indique son identifiant et son mot de passe (une seule fois).") from e
    if not rep.get("token"):
        raise AdminRequis("Navidrome a déjà un administrateur : indique son identifiant et son mot de passe (une seule fois).")
    return {"utilisateur": "admin", "mot_de_passe": mot_de_passe, "jeton": rep["token"]}


def jeton_subsonic(mot_de_passe: str) -> dict:
    sel = secrets.token_hex(6)
    return {"t": hashlib.md5((mot_de_passe + sel).encode()).hexdigest(), "s": sel}
