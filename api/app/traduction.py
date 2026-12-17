"""Traduction des paroles : la page traduit elle-même, sur l'appareil (app/js/traduction.js, moteur Firefox
Translations en WebAssembly). Le serveur ne fait que fournir les modèles, embarqués dans l'image (Dockerfile,
empreintes vérifiées) : SonoWalk se suffit à lui-même, rien ne dépend d'un autre serveur ni ne sort de la maison."""
import json
import os
from pathlib import Path

DOSSIER = Path(os.environ.get("SONOWALK_TRAD", "/srv/trad"))
REGISTRE = Path(os.environ.get("SONOWALK_TRAD_REGISTRE", "/srv/modeles_trad.json"))


def _paires() -> dict:
    try:
        return json.loads(REGISTRE.read_text(encoding="utf-8"))["paires"]
    except (OSError, ValueError, KeyError):
        return {}


def registre() -> dict:
    """Modèles présents, au format attendu par le moteur (adresses relatives au serveur)."""
    out = {}
    for paire, fichiers in _paires().items():
        if all((DOSSIER / paire / f["name"]).is_file() for f in fichiers.values()):
            out[paire] = {k: {**f, "name": f"/api/trad/{paire}/{f['name']}"} for k, f in fichiers.items()}
    return out


def fichier(paire: str, nom: str):
    """Chemin d'un fichier de modèle, seulement s'il est dans la liste (aucun autre fichier servi)."""
    fichiers = _paires().get(paire)
    if not fichiers or nom not in {f["name"] for f in fichiers.values()}:
        return None
    p = DOSSIER / paire / nom
    return p if p.is_file() else None
