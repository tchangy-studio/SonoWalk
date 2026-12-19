#!/bin/sh
# Construit et publie les images de l'installation neuve (PC, NAS : amd64 ; Raspberry Pi : arm64).
# Normalement inutile : GitHub publie les images tout seul à chaque tag (.github/workflows/images.yml). À la main : docker login ghcr.io, puis
#   sh deploy/installation/publier-images.sh 0.3.0
set -eu
VERSION="${1:?version, ex. 0.3.0}"
REGISTRE="${SONOWALK_IMAGES:-ghcr.io/tchangy-studio}"
docker buildx inspect sonowalk >/dev/null 2>&1 || docker buildx create --name sonowalk --use
for img in api web; do
  docker buildx build --platform linux/amd64,linux/arm64 -f "deploy/installation/Dockerfile.$img" \
    -t "$REGISTRE/sonowalk-$img:$VERSION" -t "$REGISTRE/sonowalk-$img:latest" --push .
done
echo "Publié : $REGISTRE/sonowalk-api et sonowalk-web $VERSION"
