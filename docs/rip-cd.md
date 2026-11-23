# Ripper un CD vers la bibliothèque

Objectif : un FLAC vérifié, bien étiqueté, rangé automatiquement à côté du reste.

## 1. Ripper (PC Windows avec lecteur CD)

**Exact Audio Copy** (gratuit) ou **dBpoweramp** (payant, plus simple).

Réglages conseillés pour Exact Audio Copy :

1. Assistant de configuration au premier lancement : laisse-le détecter le lecteur
   (décalage de lecture, cache).
2. Format de sortie : **FLAC**, compression 8.
3. Métadonnées : MusicBrainz ou GD3.
4. Mode de copie : **sécurisé**, avec AccurateRip activé.
5. Dossier de sortie : le partage NAS `musique-a-importer`
   (par exemple `\\NAS\medias\musique-a-importer`).

## 2. Ranger avec beets

Sur le serveur Docker :

```sh
cd deploy
docker compose --profile outils run --rm beets beet import /downloads
```

beets retrouve l'album sur MusicBrainz, corrige les tags, ajoute la pochette et
range l'album dans la bibliothèque. Si l'album existait déjà en moins bonne
qualité, réponds **R** (remove) pour remplacer l'ancienne version.

## 3. C'est tout

Navidrome scanne la bibliothèque toutes les 15 minutes : l'album apparaît dans
SonoWalk, et sort de la liste « À upgrader » à la prochaine analyse.
