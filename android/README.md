# SonoWalk pour Android

L'appli embarque **la même page que sonowalk.home** (dossiers `app/` et `skins/` du dépôt, copiés dans l'APK à la
compilation). La partie native s'occupe de ce qu'un navigateur ne sait pas faire :

| | |
|---|---|
| **Son** | Media3 (`ServiceLecture`) : la file entière est confiée à l'appli, qui enchaîne les titres écran éteint, en Bluetooth et dans la voiture. |
| **Égaliseur** | `Egaliseur.kt` : les 10 bandes et le préampli de la page (mêmes filtres que Web Audio), plus le spectre du son réellement joué pour l'afficheur et les skins animés. |
| **Musique du téléphone** | `Locale.kt` : la bibliothèque Android présentée comme un serveur Subsonic (`tel-…`), sans aucun serveur. |
| **Radios** | `Radios.kt` : catalogue Radio Browser gardé sur le téléphone (rafraîchi chaque semaine), favoris locaux. Avec un serveur, ce sont ses radios. |
| **Serveur (facultatif)** | `Relais.kt` : la page vit sur `https://appassets.androidplatform.net`. `/api`, `/rest` et `/share` sont relayés vers le serveur choisi, avec ses cookies. Les pochettes du serveur sont gardées pour être vues hors ligne. |
| **Hors ligne** | Les morceaux sont gardés en fichiers de l'appli (plus dans IndexedDB). |
| **Polices** | Celles de Google Fonts sont dans l'APK (`android/polices`, `outils-polices.py`) : aucune requête vers Google. |
| **Android Auto** | `Bibliotheque.kt` : Ce téléphone, Serveur (profil ouvert dans l'appli), recherche vocale, boutons favori et aléatoire, albums en grille. `Facade.kt` : la pochette dans la façade du skin (un nouveau skin livré doit y avoir la sienne, le test le vérifie). |
| **Boutique de skins** | `Achats.kt` + `android/boutique/` : achats intégrés Google Play, un produit par skin. |

Le pont entre la page et l'appli :
- côté page, `app/js/natif.js`. Il est inerte dans un navigateur ; `NATIF` y vaut `false` ;
- côté appli, `Pont.kt`.

## Premier lancement
L'appli propose deux entrées :
- **La musique de ce téléphone** : aucun compte, aucun serveur ;
- **Mon serveur SonoWalk** : on tape l'adresse, par exemple `192.168.1.20:8090` ou `sonowalk.home`. L'appli essaie https, puis http sur le port 8090.

Ensuite, on passe de l'une à l'autre depuis le menu du profil (clic sur l'avatar).

## Boutique de skins
- L'appli est gratuite. Les skins actuels restent gratuits.
- Les **nouveaux** skins se vendent 0,99 € pièce.
- Pour en ajouter un :
  1. Ranger le skin dans `android/boutique/<id>/` : `skin.json`, `skin.css`, `apercu.png`. **Pas** dans `skins/`, sinon il serait gratuit.
  2. L'ajouter dans `android/boutique/catalogue.json` :
     `{"id": "<id>", "produit": "skin_<id>", "nom": "…", "description": "…", "apercu": "apercu.png", "nouveau": true}`.
  3. Dans la Play Console, créer le produit intégré `skin_<id>` à 0,99 €, puis l'activer.
- Un skin acheté apparaît dans la liste des skins comme les autres. Il revient tout seul après une réinstallation, car il reste attaché au compte Google.
- Les achats sont vérifiés sur le téléphone par Google Play. Il n'y a pas de serveur de vérification : rien n'est envoyé chez nous.

## Compiler
Il faut le JDK 17 et le SDK Android (plateforme 36, outils 36.0.0).

```
cd android && ./gradlew assembleRelease     # APK à installer à la main
cd android && ./gradlew bundleRelease       # AAB pour le Play Store
```

Essais sans téléphone : `./gradlew testReleaseUnitTest` (`SONOWALK_FACADES=<dossier>` garde les façades dessinées, pour les regarder).

La signature est lue dans `android/signature.properties`, hors dépôt (`fichier`, `motdepasse`, `alias`). Garde précieusement la clé : sans elle, une nouvelle version ne peut pas remplacer l'ancienne.
- Sur le Play Store, cette clé sert de **clé d'importation**.
- C'est Google qui signe l'appli publiée (signature d'application Play).

## Installer une appli hors Play Store dans Android Auto
Android Auto masque les applis installées hors Play Store tant que l'option n'est pas activée :
1. Dans Android Auto, ouvre les paramètres et touche 10 fois « Version » (mode développeur).
2. Menu ⋮ → Paramètres pour les développeurs → **Sources inconnues**.

## Publication sur le Play Store
Voir `android/fiche/FICHE-PLAY.md` (textes, formulaire « Sécurité des données », achats intégrés) et `android/fiche/confidentialite.md`. Les règles de confidentialité doivent être en ligne à une adresse publique.

## Crédits
Illustrations de profil créées avec Gemini (Google). Polices sous licence SIL OFL (`android/polices/`). Radios : Radio Browser.
