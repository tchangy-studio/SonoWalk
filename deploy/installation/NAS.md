# SonoWalk sur un NAS (UGREEN, Synology, QNAP…)

Il faut l'appli Docker du NAS (UGREEN : **Docker** ; Synology : **Container Manager** ; QNAP : **Container Station**).

1. Crée un dossier `sonowalk` (par exemple dans `docker/`).
2. Ouvre l'appli Docker du NAS → **Projet** (UGREEN, Synology) ou **Applications** (QNAP) → **Créer**.
   - Nom : `sonowalk`
   - Dossier : celui créé à l'étape 1
   - Fichier : colle le contenu de [`docker-compose.yml`](docker-compose.yml)
3. Dans le texte collé, remplace deux choses :
   - `${MUSIQUE_DIR:?indique le dossier de la musique dans .env}` par le chemin de **ta** musique sur le NAS,
     par exemple `/volume1/Musique` (Synology) ou `/volume1/Musique` / `/home/Musique` (UGREEN : chemin visible dans Fichiers → Propriétés) ;
   - `${SONOWALK_URL_LAN:-}` par `http://<adresse du NAS>:8090`.
4. **Créer / Démarrer**. Au bout d'une minute, SonoWalk répond sur `http://<adresse du NAS>:8090`.
5. Sur le téléphone : appli SonoWalk → « Mon serveur SonoWalk » → **Chercher sur le réseau**.

Ta musique est lue sans jamais être modifiée. Mise à jour : dans le projet, **Mettre à jour les images** puis redémarrer.
Si le NAS a un accès SSH, la commande de [`installer.sh`](installer.sh) fait tout cela d'un coup.
