"""SonoWalk — skins de la boutique (achetés dans l'appli Android), partagés avec toute la famille du serveur.

L'appli Android envoie les skins achetés avec le compte Google du parent quand un profil adulte s'y connecte.
Sur le serveur, ils sont rangés chiffrés (AES-GCM, une clé par skin) et servis seulement aux profils connectés
de la maison : pas de fichier en clair sur le disque, pas d'adresse publique. Le CSS est compacté et porte une
empreinte de la commande. Le navigateur, lui, reçoit forcément le skin déchiffré pour l'afficher.
Licence des skins de la boutique : tous droits réservés (Tchangy Studio).
"""
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import profils as pf

DOSSIER = Path(os.environ.get("SONOWALK_DATA", "/data")) / "boutique"
ID_VALIDE = re.compile(r"(?!imp-)[a-z0-9][a-z0-9-]{0,29}")


def initialiser() -> None:
    with pf._cx() as c:
        c.execute("CREATE TABLE IF NOT EXISTS boutique_skins (id TEXT PRIMARY KEY, cle BLOB NOT NULL, fiche TEXT NOT NULL,"
                  " empreinte TEXT NOT NULL, recu_le REAL NOT NULL, par TEXT)")


def _ligne(sid: str):
    with pf._cx() as c:
        return c.execute("SELECT cle, fiche, empreinte FROM boutique_skins WHERE id = ?", (sid,)).fetchone()


def liste() -> list[dict]:
    with pf._cx() as c:
        lignes = c.execute("SELECT id, fiche FROM boutique_skins ORDER BY recu_le").fetchall()
    return [{**json.loads(f), "id": i, "base": f"/api/skins/boutique/{i}/", "boutique": True} for i, f in lignes]


def ids() -> list[str]:
    with pf._cx() as c:
        return [r[0] for r in c.execute("SELECT id FROM boutique_skins").fetchall()]


def compacter(css: str, sid: str, empreinte: str) -> str:
    """CSS sans commentaires ni espaces superflus, plus une empreinte discrète de la commande."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"\s+", " ", css)
    css = re.sub(r"\s*([{};:,>])\s*", r"\1", css).replace(";}", "}")
    return css.strip() + f'.lecteur[data-skin="{sid}"]{{--sw-e:"{empreinte}"}}'


def recevoir(sid: str, fiche: dict, fichiers: dict[str, bytes], css_nom: str, css: str, commande: str, par: str) -> None:
    empreinte = hashlib.sha256(f"sonowalk|{commande}|{sid}".encode()).hexdigest()[:16]
    ancienne = _ligne(sid)
    cle = ancienne[0] if ancienne else AESGCM.generate_key(bit_length=256)
    aead = AESGCM(cle)
    d = DOSSIER / sid
    d.mkdir(parents=True, exist_ok=True)
    for f in d.iterdir():
        f.unlink()
    contenus = {**{k: v for k, v in fichiers.items() if k not in (css_nom, "skin.json")}, "skin.css": compacter(css, sid, empreinte).encode()}
    for rel, data in contenus.items():
        nonce = secrets.token_bytes(12)
        nom = hashlib.sha256(rel.encode()).hexdigest()[:24] + ".enc"     # le nom du fichier ne dit rien non plus
        (d / nom).write_bytes(nonce + aead.encrypt(nonce, data, f"{sid}/{rel}".encode()))
    fiche = {**fiche, "css": "skin.css", "fichiers": sorted(contenus)}
    with pf._cx() as c:
        c.execute("INSERT OR REPLACE INTO boutique_skins (id, cle, fiche, empreinte, recu_le, par) VALUES (?, ?, ?, ?, ?, ?)",
                  (sid, cle, json.dumps(fiche, ensure_ascii=False), empreinte, time.time(), par))


def fichier(sid: str, rel: str) -> bytes | None:
    ligne = _ligne(sid)
    if not ligne or rel not in json.loads(ligne[1]).get("fichiers", []):
        return None
    f = DOSSIER / sid / (hashlib.sha256(rel.encode()).hexdigest()[:24] + ".enc")
    if not f.is_file():
        return None
    brut = f.read_bytes()
    return AESGCM(ligne[0]).decrypt(brut[:12], brut[12:], f"{sid}/{rel}".encode())
