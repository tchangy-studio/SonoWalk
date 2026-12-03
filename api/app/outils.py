"""Commandes serveur. Code adulte oublié (dernier recours, sans téléphone ni clé de secours) :

    docker exec -it sonowalk-api python -m app.outils reset-code "<prénom>" <code à 4 chiffres>

Le code donné est provisoire : l'adulte en choisira un nouveau à sa prochaine connexion.

Compte administrateur de Navidrome créé par SonoWalk à l'installation (pour ouvrir l'interface de Navidrome) :

    docker exec -it sonowalk-api python -m app.outils navidrome-admin
"""
import json
import sys

from . import profils as pf


def main(args: list[str]) -> int:
    if len(args) == 3 and args[0] == "reset-code":
        pf.initialiser()
        try:
            nom = pf.reinitialiser_pin(args[1], args[2])
        except ValueError as e:
            print(f"Erreur : {e}")
            return 1
        print(f"Code provisoire posé pour {nom}. Il devra en choisir un nouveau à sa prochaine connexion.")
        return 0
    if args == ["navidrome-admin"]:
        pf.initialiser()
        a = pf.reglage("navidrome_admin")
        if not a:
            print("SonoWalk n'a pas créé l'administrateur de Navidrome (il existait déjà à l'installation).")
            return 1
        a = json.loads(a)
        print(f"Identifiant : {a['utilisateur']}\nMot de passe : {a['mot_de_passe']}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
