# SonoWalk — fiche Google Play

## Identité
- **Nom de l'appli** : SonoWalk
- **Paquet** : `studio.tchangy.sonowalk`
- **Développeur** : Tchangy Studio
- **Catégorie** : Musique et audio
- **Prix** : gratuit. Des skins s'achètent à l'unité (achats intégrés, 0,99 €).
- **Public** : tout public (ni contenu généré par les utilisateurs, ni publicité, ni chat).

## Description courte (80 caractères max)
Lecteur de musique à skins rétro : ta musique, tes radios, Android Auto.

## Description complète
SonoWalk est un lecteur de musique façon baladeur des années 2000, avec des skins qu'on a envie de regarder.

**Sans compte et sans serveur**
SonoWalk lit la musique déjà présente sur ton téléphone. Les morceaux sont rangés par albums et par artistes, avec une recherche et des mix.

**Toutes les radios françaises**
Plus de mille radios en direct. Tu les retrouves par genre et tu gardes tes favorites.

**Des skins**
Rétro 99, Chrome liquide, Platine 2005, K7 avec ses bobines qui tournent, MiniDisc, Autoradio 2002, Hi-fi champagne, LCD de poche…
- Les skins livrés avec l'appli sont gratuits.
- De nouveaux skins s'ajoutent dans la boutique.

**Un vrai égaliseur**
10 bandes comme Winamp, avec préampli et préréglages (Rock, Rap / Hip-hop, Basses +, Casque…). Le spectre danse sur ta musique.

**Partout**
- Lecture en arrière-plan et sur l'écran verrouillé.
- Casques et enceintes Bluetooth.
- **Android Auto**, avec recherche vocale (« Ok Google, mets Daft Punk sur SonoWalk »).

**Avec un serveur SonoWalk à la maison (optionnel, libre et gratuit)**
Tu retrouves toute la bibliothèque familiale :
- des profils pour chacun, avec code ou dessins secrets pour les enfants ;
- les playlists, la musique hors ligne à emporter ;
- la diffusion vers la télé et les enceintes de la maison.

**Respect de la vie privée**
SonoWalk ne collecte rien, ne contient aucune publicité ni aucun traceur, et ne crée aucun compte.

## Achats intégrés
- Un produit par skin, en « produit intégré » non consommable : `skin_<id>` (exemple : `skin_neon_80`), au prix de 0,99 €.
- Les identifiants à créer sont dans `android/boutique/catalogue.json`, champ `produit`.

## Sécurité des données (formulaire Play Console)
- **L'appli collecte-t-elle ou partage-t-elle des données ?** Non.
- **Achats** : traités entièrement par Google Play. L'appli ne reçoit ni ne garde aucune donnée de paiement.
- **Musique du téléphone** (autorisation « Musique et audio ») : lue uniquement sur l'appareil, jamais envoyée.
- **Serveur SonoWalk** : adresse saisie par l'utilisateur. Les échanges vont seulement vers *son* serveur, chez lui.
- **Radios** :
  - le catalogue vient de l'annuaire libre Radio Browser ;
  - le son vient directement de chaque radio ;
  - aucune donnée personnelle n'est envoyée.
- **Chiffrement en transit** : selon le serveur de l'utilisateur (http possible sur le réseau de la maison).
- **Suppression des données** : désinstaller l'appli efface tout. Rien n'est gardé ailleurs.

## Règles de confidentialité
Texte : `android/fiche/confidentialite.md`. Il doit être en ligne à une adresse publique, par exemple une page GitHub Pages de Tchangy Studio.

## Visuels à fournir
- Icône 512 × 512 : `android/fiche/icone_512.png` (l'orbe).
- Image de présentation 1024 × 500.
- Au moins 2 captures de téléphone, conseillé 4 à 8 : bienvenue, bibliothèque, lecteur Rétro 99, K7, égaliseur, radios, boutique.
- Captures Android Auto : facultatives.

## Crédits
- Illustrations de profil créées avec Gemini (Google).
- Polices libres (SIL OFL) : Space Grotesk, Inter, Exo 2, VT323, Orbitron, Share Tech Mono.
- Catalogue des radios : Radio Browser (radio-browser.info).
