"""Empreinte (ou visage) du téléphone pour les profils adultes : passkeys WebAuthn (repris de TchangyFlix).

L'empreinte ne quitte jamais le téléphone : à l'inscription il donne une clé publique ; à chaque connexion il signe un
défi après avoir vérifié le doigt. SonoWalk ne garde que les clés publiques (/data/passkeys.json).
Les passkeys n'existent qu'en HTTPS (https://sonowalk.home par défaut, SONOWALK_RP_ID pour un autre nom).
Le code à 4 chiffres reste valable partout (télé, téléphone non inscrit). L'appli Android, elle, utilise
l'empreinte d'Android (le code est gardé chiffré dans le téléphone) : voir Empreinte.kt.
"""
import json
import os
import threading
import time
from pathlib import Path

from webauthn import (generate_authentication_options, generate_registration_options, options_to_json,
                      verify_authentication_response, verify_registration_response)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (AuthenticatorAttachment, AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                      ResidentKeyRequirement, UserVerificationRequirement)

FICHIER = Path(os.environ.get("SONOWALK_DATA", "/data")) / "passkeys.json"
RP_ID = os.environ.get("SONOWALK_RP_ID", "sonowalk.home")
ORIGINES = [o.strip() for o in os.environ.get("SONOWALK_ORIGINES", f"https://{RP_ID}").split(",") if o.strip()]
DUREE_DEFI = 300
_verrou = threading.Lock()
_defis: dict = {}


class ErreurCle(Exception):
    pass


def _lire() -> list:
    try:
        return json.loads(FICHIER.read_text())
    except (OSError, ValueError):
        return []


def _ecrire(liste: list) -> None:
    FICHIER.write_text(json.dumps(liste, ensure_ascii=False, indent=1))
    os.chmod(FICHIER, 0o600)


def _defi(cle: str, valeur: bytes = None) -> bytes:
    now = time.time()
    for k in [k for k, (_, exp) in _defis.items() if exp < now]:
        _defis.pop(k, None)
    if valeur is not None:
        _defis[cle] = (valeur, now + DUREE_DEFI)
        return valeur
    v = _defis.pop(cle, None)
    if not v:
        raise ErreurCle("Demande expirée : recommence.")
    return v[0]


def profils_avec_cle() -> set:
    return {c["profil"] for c in _lire()}


def de_profil(pid: str) -> list:
    return [{"id": c["id"][:12], "appareil": c.get("appareil", ""), "cree": c.get("cree"), "dernier": c.get("dernier")}
            for c in _lire() if c["profil"] == pid]


def options_enregistrement(profil: dict) -> dict:
    deja = [c for c in _lire() if c["profil"] == profil["id"]]
    opts = generate_registration_options(
        rp_id=RP_ID, rp_name="SonoWalk", user_id=profil["id"].encode(), user_name=profil["nom"],
        user_display_name=profil["nom"],
        authenticator_selection=AuthenticatorSelectionCriteria(authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                                                               resident_key=ResidentKeyRequirement.PREFERRED,
                                                               user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(c["id"])) for c in deja])
    _defi("inscription:" + profil["id"], opts.challenge)
    return json.loads(options_to_json(opts))


def enregistrer(profil: dict, reponse: dict, appareil: str = "") -> dict:
    defi = _defi("inscription:" + profil["id"])
    try:
        v = verify_registration_response(credential=reponse, expected_challenge=defi, expected_rp_id=RP_ID,
                                         expected_origin=ORIGINES, require_user_verification=True)
    except Exception as e:
        raise ErreurCle(f"Inscription refusée ({e}).")
    with _verrou:
        liste = [c for c in _lire() if c["id"] != bytes_to_base64url(v.credential_id)]
        liste.append({"id": bytes_to_base64url(v.credential_id), "cle": bytes_to_base64url(v.credential_public_key),
                      "compteur": v.sign_count, "profil": profil["id"], "appareil": (appareil or "Téléphone")[:40],
                      "cree": int(time.time()), "dernier": None})
        _ecrire(liste)
    return {"ok": True}


def options_connexion(pid) -> dict:
    """pid fourni : seulement les clés de ce profil. Sans pid (ouvrir Gérer) : le téléphone propose ses clés."""
    autorisees = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(c["id"])) for c in _lire() if pid and c["profil"] == pid]
    if pid and not autorisees:
        raise ErreurCle("Pas d'empreinte enregistrée pour ce profil.")
    opts = generate_authentication_options(rp_id=RP_ID, allow_credentials=autorisees,
                                           user_verification=UserVerificationRequirement.REQUIRED)
    _defi("connexion:" + (pid or "*"), opts.challenge)
    return json.loads(options_to_json(opts))


def verifier_connexion(pid, reponse: dict) -> str:
    """Rend l'identifiant du profil reconnu."""
    defi = _defi("connexion:" + (pid or "*"))
    cid = str(reponse.get("id") or "")
    with _verrou:
        liste = _lire()
        cred = next((c for c in liste if c["id"] == cid and (not pid or c["profil"] == pid)), None)
        if not cred:
            raise ErreurCle("Empreinte inconnue sur ce téléphone : utilise ton code.")
        try:
            v = verify_authentication_response(credential=reponse, expected_challenge=defi, expected_rp_id=RP_ID,
                                               expected_origin=ORIGINES, credential_public_key=base64url_to_bytes(cred["cle"]),
                                               credential_current_sign_count=cred.get("compteur", 0),
                                               require_user_verification=True)
        except Exception as e:
            raise ErreurCle(f"Empreinte refusée ({e}).")
        cred["compteur"] = v.new_sign_count
        cred["dernier"] = int(time.time())
        _ecrire(liste)
        return cred["profil"]


def supprimer(pid: str, debut_id: str) -> int:
    with _verrou:
        liste = _lire()
        reste = [c for c in liste if not (c["profil"] == pid and c["id"].startswith(debut_id))]
        _ecrire(reste)
        return len(liste) - len(reste)


def oublier_profils(gardes: set) -> None:
    with _verrou:
        liste = _lire()
        if any(c["profil"] not in gardes for c in liste):
            _ecrire([c for c in liste if c["profil"] in gardes])
