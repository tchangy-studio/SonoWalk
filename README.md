<p align="center"><img src="app/icone.svg" width="128" alt=""></p>

# SonoWalk

**Ta musique du NAS, dans un lecteur qui a du style.**
Profils pour toute la famille, mixes générés depuis ta bibliothèque, partage de
playlists… et des skins comme à la grande époque.

Un projet [Tchangy Studio](https://github.com/tchangy-studio).

## Ce que ça fait

- **Profils** : chacun choisit son profil au lancement, et garde ses playlists,
  son thème (clair ou sombre) et son skin.
- **Bibliothèque** : grille de pochettes, recherche, tri (récents, A → Z, les plus
  écoutés, favoris).
- **Mixes du jour** : redécouvertes au hasard, tes classiques, derniers ajouts.
- **Lecteur à skins** : *Rétro 99* (le skin de base, fibre nostalgique garantie)
  et *Chrome liquide*. Crée et partage les tiens : voir [docs/skins.md](docs/skins.md).
- **Playlists et partage** : enregistre la file d'attente en playlist, partage un
  album par lien.
- **À upgrader** : analyse la qualité de la bibliothèque (MP3 basse qualité,
  faux FLAC) et liste les albums à remplacer.
- **CD** : guide pour ripper en FLAC vérifié et ranger automatiquement
  ([docs/rip-cd.md](docs/rip-cd.md)).

## Comment c'est fait

```
 Téléphone / PC ──► SonoWalk (nginx) ──/rest──► Navidrome ──► musique du NAS
                    appli web + skins            API Subsonic       ▲
                                                                     │
                     analyse_qualite.py ── rapport « À upgrader »    │
                     beets ── range et étiquette les CD rippés ──────┘
```

- **Navidrome** sert la musique via l'API Subsonic. SonoWalk n'utilise que cette
  API standard : n'importe quel serveur compatible Subsonic fait l'affaire.
- **SonoWalk** est une appli web installable (PWA), sans dépendance : HTML, CSS et
  JavaScript simples.
- **beets** range et étiquette les nouveaux albums.

## Installation

Prérequis : Docker, et la musique du NAS montée sur la machine.

```sh
git clone https://github.com/tchangy-studio/SonoWalk.git
cd SonoWalk/deploy
cp .env.example .env        # renseigne le dossier musique
docker compose up -d
```

1. Ouvre `http://<serveur>:4533` et crée le compte administrateur Navidrome,
   puis un compte par membre de la famille.
2. Ouvre `http://<serveur>:8090` : c'est SonoWalk. Ajoute un profil par personne.
3. Sur téléphone, « Ajouter à l'écran d'accueil » pour l'avoir comme une appli.

## Analyse de la qualité

```sh
pip install -r tools/qualite/requirements.txt
python3 tools/qualite/analyse_qualite.py /chemin/musique --spectre \
        --json app/rapport-qualite.json --csv a-upgrader.csv
```

Le rapport apparaît dans l'onglet **À upgrader**. `--spectre` détecte les faux
FLAC (MP3 convertis) en mesurant la coupure des aigus ; c'est plus lent.

## Contribuer

Les skins et les idées sont les bienvenus ! Lis [CONTRIBUTING.md](CONTRIBUTING.md).
Toute contribution est soumise à l'[accord de contribution](CLA.md) : tu cèdes
tes droits sur ce que tu envoies à Tchangy Studio.

## Soutenir

Fait en binôme avec Claude, sur le temps libre d'un papa de 4 enfants.
Si SonoWalk te plaît, un café est toujours apprécié :
[ko-fi.com/tchangystudio](https://ko-fi.com/tchangystudio) ☕

## Licence

[MIT](LICENSE) © 2026 Tchangy Studio
