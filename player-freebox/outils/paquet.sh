#!/bin/sh
# Fabrique le paquet du Free Store pour l'appli SonoWalk du Freebox Player (même format que
# « Outils > Freebox SDK > Make FreeStore Package » du plugin QtCreator : une archive TAR compressée en gzip,
# manifest.json à la racine). Les fichiers d'essai (essais.qml, sons) ne sont pas livrés.
# Usage : sh player-freebox/outils/paquet.sh   →   player-freebox/dist/SonoWalk-Player-<date>.tar.gz
set -e
ICI=$(cd "$(dirname "$0")/.." && pwd)
DIST="$ICI/dist"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DIST" "$TMP/polices"
cp "$ICI/main.qml" "$TMP/"
cp "$ICI/manifest.store.json" "$TMP/manifest.json"
cp "$ICI"/polices/*.ttf "$ICI"/polices/OFL-*.txt "$ICI"/polices/LISEZMOI.txt "$TMP/polices/"
cp "$ICI/../LICENSE.md" "$TMP/LICENSE"
# contrôle : l'appli publiée ne doit contenir aucune adresse de la maison
if grep -n "192\.168\.1\.9\|10\.0\.0\." "$TMP/main.qml"; then echo "Adresse de la maison trouvée dans main.qml : paquet refusé"; exit 1; fi
python3 -c "import json,sys; m=json.load(open(sys.argv[1])); assert list(m['entryPoints'])==['main'], 'un seul point d entrée'" "$TMP/manifest.json"
NOM="SonoWalk-Player-$(date +%Y%m%d).tar.gz"
chmod 755 "$TMP" "$TMP/polices"
(cd "$TMP" && tar --owner=0 --group=0 --sort=name -czf "$DIST/$NOM" manifest.json main.qml LICENSE polices)
echo "$DIST/$NOM"
tar -tzvf "$DIST/$NOM"
