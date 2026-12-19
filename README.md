<p align="center"><img src="app/icone.svg" width="128" alt=""></p>

# SonoWalk

[![Licence](https://img.shields.io/badge/licence-PolyForm%20Noncommercial-blue)](LICENSE.md)

**Ta musique du NAS, dans un lecteur qui a du style.**
Profils pour toute la famille, mixes générés depuis ta bibliothèque, partage de
playlists… et des skins comme à la grande époque.

Un projet [Tchangy Studio](https://github.com/tchangy-studio).

## Ce que ça fait

- **Profils** : chacun choisit son profil au lancement (code pour les adultes, code
  image pour les enfants) et retrouve partout ses playlists, son thème et son skin.
  Les comptes Navidrome sont créés automatiquement.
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
- **Paroles** : synchronisées (la ligne chantée s'allume, et le mot exact quand le fichier
  le permet), depuis tes fichiers .lrc ou [LRCLIB](https://lrclib.net). Traduction en français
  à la demande, faite sur l'appareil, même hors ligne (anglais, espagnol, italien, allemand, portugais).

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

**Nouvelle installation, sans rien configurer** (NAS, PC Windows, Raspberry Pi) : voir [deploy/installation](deploy/installation/LISEZMOI.md) — l’appli Android guide pas à pas.

Installation « maison » (celle de Tchangy Studio) — prérequis : Docker, et la musique du NAS montée sur la machine.

```sh
git clone https://github.com/tchangy-studio/SonoWalk.git
cd SonoWalk/deploy
cp .env.example .env        # renseigne le dossier musique
docker compose up -d
```

1. Ouvre `http://<serveur>:4533` et crée le compte administrateur Navidrome.
2. Ouvre `http://<serveur>:8090` : c'est SonoWalk. À la première visite, il demande ton prénom,
   le compte administrateur Navidrome (une seule fois : il sert à créer le compte de service de
   SonoWalk et n'est pas gardé), puis ton code à 4 chiffres, et affiche une clé de secours à noter.
3. Dans **Gérer**, ajoute un profil par personne : SonoWalk crée tout seul son compte Navidrome.
   Les enfants peuvent avoir un code image (3 dessins) ou aucun code.
4. Sur téléphone, « Ajouter à l'écran d'accueil » pour l'avoir comme une appli.

Les profils, leurs codes, leur thème et leur skin sont gardés sur le serveur (`sonowalk-api`) :
ajoutés une fois, ils sont là sur tous les appareils.

## Sécurité et vie privée

SonoWalk est fait pour le réseau de la maison.
- **Rien n'est envoyé à Tchangy Studio** : pas de compte, pas de statistiques, pas de traceur.
- **Ce que le serveur demande à Internet** : les pochettes et photos d'artistes manquantes (Deezer, iTunes, MusicBrainz,
  Cover Art Archive, avec le nom de l'artiste et de l'album), la liste des radios (Radio Browser), les paroles des chansons (lrclib.net, avec
  l'artiste et le titre) et, pour la version web, les polices de caractères (Google Fonts). La traduction des paroles
  se fait sur l'appareil : rien n'est envoyé pour elle.
- **Réservé au réseau de la maison**, même si le serveur est publié sur Internet : la première installation et l'appli
  de la télé (`/api/recepteur/`). La session de la télé n'ouvre que ces routes-là.
- **Publier le serveur sur Internet** (pour l'écouter dehors) : seulement en **https**, derrière un reverse proxy
  (Caddy, Nginx Proxy Manager, Tailscale…). Sans ça, la liste des profils (les prénoms, enfants compris) est visible
  de tous, et les codes passent en clair. Ne publie jamais le port de Navidrome (4533).
- Fais l'installation (premier adulte et son code) **avant** de publier le serveur.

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

Tu veux apparaître dans les remerciements de l'appli (menu du profil → « À propos et soutiens ») ?
Écris « SonoWalk » dans ton message Ko-fi. Ton nom n'apparaît que dans SonoWalk, pas dans les autres
applis Tchangy Studio, et il est retiré sur simple demande.

## Licence

[PolyForm Noncommercial 1.0.0](LICENSE.md) © 2026 Tchangy Studio : SonoWalk est libre pour un usage **non commercial** :
chacun peut l'installer chez soi, le modifier et le partager gratuitement. Le vendre, ou l'utiliser dans un produit ou un
service payant, demande l'accord de Tchangy Studio.

Traduction : moteur et modèles [Firefox Translations](https://github.com/mozilla/firefox-translations-models)
(Mozilla, projet Bergamot), sous licence [MPL 2.0](https://mozilla.org/MPL/2.0/), dans `app/vendor/bergamot`.

## Diffuser

Le bouton **DIFFUSER** (sous la file d'attente) envoie la musique vers un appareil de la maison ;
le téléphone devient une télécommande (lecture, pause, suivant, volume, position) et peut se verrouiller :
c'est le serveur qui enchaîne les titres. « Revenir ici » ramène la musique sur le téléphone, au même endroit.

- **Home Assistant** : les lecteurs connus de HA qui savent lire un média. Un adulte relie HA dans
  Gérer → *Diffusion — Home Assistant* (adresse + jeton d'accès longue durée, gardés sur le serveur).
- **Autour de toi** : Chromecast (mDNS) et appareils DLNA/UPnP (SSDP) trouvés sur le réseau.

Pour la découverte, `sonowalk-api` tourne sur le réseau de l'hôte (`SONOWALK_API_PORT`, 8095 par défaut)
et `SONOWALK_URL_LAN` doit donner l'adresse HTTP du serveur vue par les appareils (ex. `http://192.168.1.20:8090`).
Le partage de lien d'écoute est dans le menu « ⋯ ».

### Freebox Player

Une appli SonoWalk pour le Freebox Player (Révolution, Delta / Devialet) joue ta musique sur ses enceintes, à la télécommande ou depuis « Diffuser » : voir [docs/freebox-player.md](docs/freebox-player.md).

## Hors ligne

SonoWalk s'installe sur le téléphone (« Ajouter à l'écran d'accueil ») et s'ouvre sans réseau.

- Sur un album, **↓ Hors ligne** garde ses morceaux sur le téléphone ; le menu **⋯** du lecteur garde la file d'attente.
- L'onglet **Hors ligne** montre la place utilisée, la qualité des téléchargements (MP3 192, MP3 320 ou original) et permet de retirer.
- La place maximale de chaque profil se règle dans **Gérer** (aucune, 500 Mo … 32 Go ; par défaut 4 Go adulte, 1 Go enfant).
- Sans réseau, la bibliothèque ne montre que la musique gardée ; les écoutes et les playlists créées attendent le retour du réseau.
- Sans réseau, seuls les profils déjà ouverts sur ce téléphone peuvent être rouverts (les codes ne peuvent pas être vérifiés).
- Même avec le réseau, un morceau gardé est lu depuis le téléphone (pas de données utilisées).

## Appli Android

Dossier `android/` : lecteur natif autonome (musique du téléphone, serveur optionnel), Android Auto. Voir `android/README.md`.
Sur le serveur de la maison, l'APK est servi à `/android/sonowalk.apk`.
