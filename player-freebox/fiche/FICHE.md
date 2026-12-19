# Fiche Free Store — SonoWalk (à recopier dans la console Free Factory)

## Identité
- **Nom** : SonoWalk
- **Identifiant** : `studio.tchangy.sonowalk`
- **Éditeur** : Tchangy Studio
- **Catégorie** : Musique
- **Prix** : gratuit
- **Licence** : PolyForm Noncommercial 1.0.0 (code source : dépôt SonoWalk de Tchangy Studio)

## Description courte
Ta musique sur les enceintes du Player, depuis ton serveur SonoWalk.

## Description longue
SonoWalk joue la musique de ton serveur SonoWalk sur les enceintes du Freebox Player.

- Toute ta bibliothèque : artistes, albums, playlists, recherche.
- Les radios en direct, avec tes favorites.
- Un profil par personne (code pour les adultes, dessins pour les enfants), avec sa file d'attente et son skin.
- Des skins de lecteur rétro : Rétro 99, Platine 2005, K7, Autoradio 2002, MiniDisc…
- L'égaliseur de ton profil appliqué à la musique.
- Pilotage à la télécommande, ou depuis le téléphone avec le bouton « Diffuser » de SonoWalk.
- Écran sombre par défaut ; pendant la musique, le lecteur passe en grand au centre de l'écran.

**Il faut un serveur SonoWalk chez toi** (logiciel libre, à installer sur un NAS ou un petit serveur).
Au premier lancement, l'appli demande son adresse sur ton réseau. Elle ne contient aucune musique et n'envoie
rien en dehors de ta maison.

## Captures (1920 × 1080, dossier `fiche/`)
1. `1_adresse.png` — premier lancement : adresse du serveur
2. `2_qui_ecoute.png` — choix du profil
3. `3_bibliotheque.png` — lecteur Platine 2005 (sombre) et un album
4. `4_recherche.png` — recherche au clavier de la télécommande
5. `5_lecture_en_cours.png` — lecteur en grand pendant la musique (skin K7)
6. `6_skin_retro.png` — skin Rétro 99 et file d'attente

Captures faites avec des données d'exemple (profils et titres fictifs, pas de pochettes).

## Pour l'équipe de validation de Free
- L'appli a besoin d'un serveur SonoWalk sur le réseau local (comme une appli Jellyfin ou Plex a besoin de son serveur).
- Sans serveur, elle reste sur l'écran d'adresse et explique quoi faire ; « Annuler » n'y fait rien tant
  qu'aucune adresse n'a été validée.
- Réseau : seulement le réseau local (`net_lan`), vers l'adresse saisie.
- Aucune donnée personnelle collectée, aucun compte en ligne.

## Envoi (par Tchangy Studio)
1. Créer le compte développeur sur Free Factory (particulier).
2. Téléverser `player-freebox/dist/SonoWalk-Player-<date>.tar.gz`.
3. Recopier cette fiche, ajouter l'icône et les captures.
4. Commencer par une version de test sur sa propre Freebox, puis demander la publication.
