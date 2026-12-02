# SonoWalk Rip (Windows)

Petite appli près de l'horloge : un CD audio inséré est rippé en FLAC (cyanrip : MusicBrainz, pochette,
AccurateRip), déposé dans le dossier musique choisi (NAS, `Musique\_À trier\Rips CD\Artiste\Album`), puis éjecté.
SonoWalk le voit au scan suivant de Navidrome.

- Construire : `sh windows/construire.sh` (serveur, conteneur SDK .NET jetable) → `app/telecharger/SonoWalk-Rip.exe`,
  téléchargeable sur https://sonowalk.home/telecharger/SonoWalk-Rip.exe
- Plusieurs éditions MusicBrainz → la première ; CD inconnu → rippé quand même (album « CD du <date> », artiste « Inconnu »).
- Décalage du lecteur cherché une fois (`cyanrip -f`) sur un CD connu d'AccurateRip.
- cyanrip est sous LGPL (https://github.com/cyanreg/cyanrip) ; il n'est pas dans le dépôt, il est téléchargé à la construction.
