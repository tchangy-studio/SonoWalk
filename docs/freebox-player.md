# SonoWalk sur le Freebox Player

L'appli **SonoWalk** du Freebox Player (Révolution et Delta / Devialet) joue la musique de **ton serveur SonoWalk**
sur les enceintes du Player : bibliothèque, playlists, radios, recherche, égaliseur, skins de lecteur
(Rétro 99, Platine 2005, K7…). Elle se pilote à la télécommande ou depuis le téléphone (bouton « Diffuser »).

Il faut un serveur SonoWalk qui tourne chez toi (voir l'installation dans le [README](../README.md)).
L'appli ne contient aucune musique et n'envoie rien en dehors de ta maison.

## Installer

1. Sur le Player : **Free Store**, chercher **SonoWalk**, installer.
2. Au premier lancement, l'appli demande **l'adresse du serveur SonoWalk** sur ton réseau, par exemple
   `192.168.1.20:8090` (sans port, 8090). Touches chiffrées de la télécommande, ou flèches et OK.
   L'appli vérifie qu'un SonoWalk répond, puis garde l'adresse.
3. Choisis qui écoute (code à 4 chiffres pour les adultes, dessins pour les enfants), comme sur le téléphone.

L'adresse se change ensuite dans l'onglet du profil (tout à droite) → « Adresse du serveur SonoWalk ».

## Côté serveur

Dans `deploy/.env`, renseigne l'adresse à laquelle **le Player** joint le serveur :

```
SONOWALK_URL_LAN=http://192.168.1.20:8090
```

C'est l'adresse que le lecteur audio du Player utilise pour aller chercher la musique. Sans elle, « Diffuser »
refuse de lancer la lecture.

## La télécommande

| Touche | Effet |
|---|---|
| ▶‖ | pause / reprise |
| << >> | titre précédent / suivant |
| flèches | ouvrir les menus (File, Biblio, Radios, Chercher, Profil), se déplacer |
| OK | choisir (sur un titre : lire maintenant, lire ensuite, ajouter à la fin) |
| retour | revenir en arrière |
| P+ / P- | faire défiler les listes de 10 en 10 |
| loupe | chercher |

Après 45 s sans toucher la télécommande pendant la musique, le lecteur passe en grand au centre de l'écran ;
une flèche fait revenir les menus.

La télé est **sombre par défaut** (on ne s'éblouit pas le soir) ; les couleurs claires d'origine du skin se
reprennent dans l'onglet du profil → « Thème de la télé ».

## Cas particulier : serveur sur un autre réseau que le Player (relais)

Les applis du Player tournent dans un bac à sable qui ne joint que le réseau du Player. Si ton serveur SonoWalk
est sur un autre réseau (par exemple un routeur Wi-Fi en `10.0.0.x` derrière la Freebox en `192.168.1.x`),
l'appli ne le trouvera pas : il faut un **relais** sur le réseau de la Freebox (une petite VM de la Freebox Delta
suffit). Le lecteur audio du Player, lui, va chercher la musique directement.

- Relais : `player-freebox/outils/service.py` (Python 3, sans dépendance). Il sert les fichiers de l'appli
  (port 8765), relaie `/api/recepteur/…` et les pochettes vers le serveur (port 8766), et peut lancer l'appli
  sur le Player en mode développeur.
- Lancement : `python3 service.py --appli ~/sonowalk-player` ; service système : `outils/sonowalk-player.service`.
- Une appli servie par le relais le détecte toute seule : elle passe par lui sans demander d'adresse.

## Développer

- SDK QML de Free : mode développeur du Player (Réglages système), Qt, plugin Freebox pour QtCreator
  (voir dev.freebox.fr).
- `player-freebox/main.qml` : toute l'appli (QtQuick 2.5, JavaScript ES5 : pas de `let`, de fonctions fléchées
  ni de gabarits de texte sur le Qt du Player).
- Paquet du Free Store : `sh player-freebox/outils/paquet.sh` → `player-freebox/dist/SonoWalk-Player-<date>.tar.gz`
  (archive TAR gzip, `manifest.json` à la racine, comme « Make FreeStore Package » de QtCreator). Le script
  refuse le paquet s'il trouve une adresse de la maison dans `main.qml`.
- Polices embarquées : libres (SIL OFL 1.1), licences dans `player-freebox/polices/`.
