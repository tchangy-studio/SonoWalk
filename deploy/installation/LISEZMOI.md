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
