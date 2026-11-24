# SonoWalk pour Android

Lecteur de musique natif, **autonome** : il lit la musique du téléphone sans aucun serveur.
Un serveur est optionnel : SonoWalk (profils de la maison), Navidrome ou tout serveur Subsonic.

- **Android Auto** : SonoWalk apparaît comme source de musique (onglets Ce téléphone / Serveur, recherche,
  « Ok Google, mets … sur SonoWalk »). Google impose son affichage dans la voiture ; la pochette, elle,
  est habillée au style du skin choisi (Rétro 99, Platine 2005, Chrome liquide).
- Lecture en arrière-plan, écran verrouillé, casques et montres (Media3).

## Compiler

JDK 17 et SDK Android (plateforme 35), puis :

```
cd android && ./gradlew assembleRelease
```

La signature est lue dans `android/signature.properties` (hors dépôt : `fichier`, `motdepasse`, `alias`).
Garder précieusement la clé : sans elle, une nouvelle version ne peut pas remplacer l'ancienne sur le téléphone.

## Installer une appli hors Play Store dans Android Auto

Android Auto masque les applis installées hors Play Store tant qu'on n'a pas activé, dans Android Auto :
paramètres → toucher 10 fois « Version » (mode développeur) → menu ⋮ → Paramètres pour les développeurs →
**Sources inconnues**.
