# Créer un skin

Un skin est un dossier dans `skins/` :

```
skins/mon-skin/
├── skin.json     # obligatoire : description du skin
├── skin.css      # facultatif : styles du skin
└── apercu.png    # facultatif : capture 390 × 300 affichée dans le choix des skins
```

Puis ajoute l'identifiant du dossier dans `skins/index.json`.

## skin.json

```json
{
  "id": "mon-skin",
  "nom": "Mon skin",
  "description": "Une phrase qui donne envie.",
  "auteur": "Ton pseudo",
  "version": "1.0.0",
  "polices": ["https://fonts.googleapis.com/css2?family=Orbitron&display=swap"],
  "css": "skin.css",
  "apercu": "apercu.png"
}
```

`id` doit être identique au nom du dossier (minuscules, chiffres, tirets).

## skin.css

Toutes les règles commencent par `.lecteur[data-skin="mon-skin"]` : un skin ne
touche qu'au lecteur, jamais au reste de l'appli.

Le plus simple est de changer les variables :

| Variable | Rôle |
|---|---|
| `--l-fond`, `--l-rayon` | fond (couleur ou dégradé) et arrondi du boîtier |
| `--l-bord-clair`, `--l-bord-sombre` | bordures en relief |
| `--l-titre`, `--l-police-titre` | barres de titre |
| `--lcd-fond`, `--lcd-texte`, `--lcd-police`, `--lcd-lueur`, `--lcd-rayon` | écran |
| `--spectre-bas`, `--spectre-milieu`, `--spectre-haut` | couleurs du spectre |
| `--b-fond`, `--b-texte`, `--b-rayon`, `--b-bord`, `--b-principal` | boutons |
| `--file-fond`, `--file-texte`, `--file-actif-fond`, `--file-actif-texte` | file d'attente |

Pour aller plus loin, cible les éléments : `.lecteur-titre`, `.lcd`, `.lcd-temps`,
`.lcd-defile`, `.spectre`, `.progression`, `.commandes`, `.commandes .principal`,
`.volume`, `.file`. La classe `.en-lecture` est ajoutée au lecteur pendant la lecture.

Voir `skins/chrome-liquide/` pour un exemple complet (formes asymétriques,
reflet animé, orbe lumineux).

## Règles

- Uniquement des créations originales : pas de logo, de police ni d'image
  reprise d'un autre logiciel ou d'une marque.
- Respecte `prefers-reduced-motion` pour les animations.
- Toute contribution est soumise au [CLA](../CLA.md).
