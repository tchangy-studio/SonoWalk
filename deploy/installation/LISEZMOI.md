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

### Navidrome 0.66.0 (24/12/2026) : à faire à la main sur une installation d'avant

Le bouton **Mettre à jour** ne change que SonoWalk, pas Navidrome (le moteur de musique, livré à côté). Les versions
0.65 et 0.66 de Navidrome corrigent plusieurs failles de sécurité. Dans le dossier de l'installation (`~/sonowalk`) :

```sh
docker compose stop navidrome
docker compose cp navidrome:/data ./navidrome-sauvegarde        # copie de sécurité
sed -i 's|deluan/navidrome:0.64.2|deluan/navidrome:0.66.0|' docker-compose.yml
docker compose up -d navidrome
```

Sous Windows ou sur un NAS : remplacer `0.64.2` par `0.66.0` dans `docker-compose.yml` avec un éditeur de texte.
Navidrome convertit sa base au premier démarrage : pour revenir en arrière, il faut remettre la copie de sécurité.
