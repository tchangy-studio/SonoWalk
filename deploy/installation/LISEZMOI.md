# Installation neuve de SonoWalk

Pour qui n'a encore rien : un serveur SonoWalk complet (Navidrome compris), **sans rien compiler ni configurer**.
L'appli Android guide pas à pas (« Mon serveur SonoWalk » → « Je n'ai pas encore de serveur ») puis trouve
le serveur toute seule sur le wifi (« Chercher sur le réseau »).

| Machine | Comment |
|---|---|
| Raspberry Pi, Linux, NAS en SSH | `curl -fsSL https://raw.githubusercontent.com/tchangy-studio/SonoWalk/main/deploy/installation/installer.sh \| sh` |
| PC Windows (Docker Desktop) | dans PowerShell : `irm https://raw.githubusercontent.com/tchangy-studio/SonoWalk/main/deploy/installation/installer.ps1 \| iex` |
| NAS (UGREEN, Synology, QNAP) | « Projet » dans l'appli Docker du NAS avec [`docker-compose.yml`](docker-compose.yml) : voir [NAS.md](NAS.md) |

Première visite : le prénom et un code à 4 chiffres, c'est tout. SonoWalk crée lui-même l'administrateur de Navidrome
(retrouvable avec `docker exec -it sonowalk-sonowalk-api-1 python -m app.outils navidrome-admin`).

Différences avec l'installation « maison » (`deploy/docker-compose.yml`) : images toutes prêtes
(`sonowalk-api`, `sonowalk-web`), réseau Docker ordinaire (marche aussi sous Windows et macOS), pas de port Navidrome
ouvert. Sans le réseau de l'hôte, les Chromecast et appareils DLNA ne sont pas découverts tout seuls (ceux de
Home Assistant, eux, restent proposés).

**Avant la mise en ligne publique** : rendre le dépôt public, puis publier les images (`sh deploy/installation/publier-images.sh 0.3.0`,
amd64 + arm64 pour les Raspberry Pi). D'ici là, ces commandes ne marchent que de l'intérieur de la maison.

## Mises à jour

**En un clic** : menu du profil → **Gérer les profils** (code d'un adulte). Quand une nouvelle version existe, un bandeau
l'annonce avec un bouton **Mettre à jour**. Le service `sonowalk-maj` télécharge les images, redémarre SonoWalk, et
remet l'ancienne version toute seule si la nouvelle ne démarre pas. Il n'installe que les versions **signées** par
Tchangy Studio (`MAJ_SIGNATURE=non` dans `.env` pour une copie modifiée).

**À la main** : `docker compose pull && docker compose up -d` dans le dossier de l'installation.

### Navidrome (le moteur de musique)

Depuis la version 0.3.8, il est mis à jour avec SonoWalk : la base est copiée d'abord (volume Docker
`sonowalk-navidrome-sauvegarde-<ancienne version>`), et l'ancienne version revient toute seule si la nouvelle ne démarre pas.
Si tu as choisi toi-même une autre image de Navidrome dans `docker-compose.yml`, elle n'est pas touchée.
Après un échec, l'essai n'est pas recommencé tout seul (l'écran « Gérer » dit pourquoi). Pour réessayer : supprimer le
fichier `.navidrome-0.66.0-echec` du dossier de l'installation, puis `docker compose restart sonowalk-maj`.

### Installation faite avant la version 0.3.8 : une commande, une seule fois

Le service de mise à jour de la 0.3.4 s'arrêtait après avoir servi. Dans le dossier de l'installation (`~/sonowalk`) :

```sh
docker compose down && docker compose pull && docker compose up -d
```

La musique, les profils et les playlists sont gardés (ne pas ajouter `-v` à `down`).

SonoWalk passe à la dernière version, le bouton remarche, et Navidrome passe en 0.66.0 dans la minute qui suit
(les versions 0.65 et 0.66 corrigent plusieurs failles de sécurité).
