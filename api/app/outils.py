"""Commandes serveur. Code adulte oublié (dernier recours, sans téléphone ni clé de secours) :

    docker exec -it sonowalk-api python -m app.outils reset-code "<prénom>" <code à 4 chiffres>

Le code donné est provisoire : l'adulte en choisira un nouveau à sa prochaine connexion.
"""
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
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
