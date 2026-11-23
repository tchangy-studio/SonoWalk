# Contribuer à SonoWalk

Merci ! Les contributions sont les bienvenues, surtout les **skins**.

## Avant tout : l'accord de contribution

Toute contribution est soumise à l'[accord de contribution (CLA)](CLA.md) :
**tu cèdes tes droits sur ce que tu envoies à Tchangy Studio**, qui reste seul
maître du projet et de sa licence. À ta première pull request, un robot te
demande de l'accepter par un simple commentaire. Sans cette acceptation, la
pull request ne peut pas être fusionnée.

## Proposer un skin

1. Copie `skins/retro-99/` dans `skins/<ton-skin>/`.
2. Modifie `skin.json` (voir [docs/skins.md](docs/skins.md)).
3. Ajoute une capture `apercu.png` (390 × 844).
4. Ouvre une pull request.

Règles : uniquement des éléments graphiques que tu as créés toi-même. Pas de
logos, polices ou images repris d'un autre logiciel ou d'une marque.

## Proposer du code

- Une pull request = un sujet.
- Code et commentaires en français ou en anglais.
- Lance les tests avant d'envoyer : `python3 -m unittest discover -s tools/qualite`.

## Signaler un bug

Ouvre une issue avec : ce que tu as fait, ce que tu attendais, ce qui s'est
passé, ton serveur (Navidrome, version) et ton navigateur.
