#!/bin/sh
# SonoWalk — installation en une commande, sur Linux, Raspberry Pi ou un NAS en SSH (Docker requis).
#   curl -fsSL https://raw.githubusercontent.com/tchangy-studio/SonoWalk/main/deploy/installation/installer.sh | sh
# ou, avec le dossier de la musique directement :
#   curl -fsSL …/installer.sh | sh -s -- /chemin/vers/la/musique
# Rien n'est envoyé ailleurs : tout tourne chez toi. Pour désinstaller : cd ~/sonowalk && docker compose down
set -eu
SOURCE="${SONOWALK_SOURCE:-https://raw.githubusercontent.com/tchangy-studio/SonoWalk/main/deploy/installation}"
DOSSIER="${SONOWALK_DOSSIER:-$HOME/sonowalk}"
PORT="${SONOWALK_PORT:-8090}"

dire() { printf '\n\033[1;33m♪ %s\033[0m\n' "$*"; }
stop() { printf '\n\033[1;31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

dire "Installation de SonoWalk"
command -v docker >/dev/null 2>&1 || stop "Docker n'est pas installé. Installe-le d'abord (https://docs.docker.com/engine/install/), puis relance cette commande."
if docker compose version >/dev/null 2>&1; then COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then COMPOSE="docker-compose"
else stop "Il manque « docker compose » (paquet docker-compose-plugin)."; fi
docker info >/dev/null 2>&1 || stop "Docker ne répond pas : lance-le, ou ajoute ton utilisateur au groupe docker (sudo usermod -aG docker \$USER, puis reconnecte-toi)."

MUSIQUE="${1:-}"
while [ -z "$MUSIQUE" ] || [ ! -d "$MUSIQUE" ]; do
  [ -n "$MUSIQUE" ] && echo "Ce dossier n'existe pas : $MUSIQUE"
  printf 'Dossier de ta musique (ex. /mnt/nas/Musique) : '
  read -r MUSIQUE < /dev/tty || stop "Aucun dossier donné."
done
MUSIQUE=$(cd "$MUSIQUE" && pwd)

mkdir -p "$DOSSIER"
cd "$DOSSIER"
if [ -f "$(dirname "$0")/docker-compose.yml" ] && [ "$(dirname "$0")" != "." ] 2>/dev/null; then
  cp "$(dirname "$0")/docker-compose.yml" docker-compose.yml
elif command -v curl >/dev/null 2>&1; then curl -fsSL "$SOURCE/docker-compose.yml" -o docker-compose.yml
else wget -qO docker-compose.yml "$SOURCE/docker-compose.yml"; fi

IP=$(hostname -I 2>/dev/null | awk '{print $1}')
[ -n "$IP" ] || IP=$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')
[ -n "$IP" ] || IP=localhost
{
  echo "MUSIQUE_DIR=$MUSIQUE"
  echo "SONOWALK_PORT=$PORT"
  echo "SONOWALK_URL_LAN=http://$IP:$PORT"
  [ -n "${SONOWALK_IMAGES:-}" ] && echo "SONOWALK_IMAGES=$SONOWALK_IMAGES"
  [ -n "${SONOWALK_VERSION:-}" ] && echo "SONOWALK_VERSION=$SONOWALK_VERSION"
} > .env

dire "Téléchargement et démarrage (une à deux minutes la première fois)…"
$COMPOSE pull -q
$COMPOSE up -d

i=0
until curl -fs "http://127.0.0.1:$PORT/api/profils" >/dev/null 2>&1 || wget -qO- "http://127.0.0.1:$PORT/api/profils" >/dev/null 2>&1; do
  i=$((i + 1)); [ $i -gt 60 ] && stop "SonoWalk ne répond pas. Regarde : cd $DOSSIER && $COMPOSE logs"
  sleep 2
done

dire "SonoWalk est prêt !"
echo "  • Sur le téléphone : appli SonoWalk → « Mon serveur SonoWalk » → « Chercher sur le réseau »"
echo "  • Ou dans un navigateur : http://$IP:$PORT"
echo "  La musique de $MUSIQUE est lue en quelques minutes (puis toutes les 15 min)."
echo "  Dossier de l'installation : $DOSSIER (mise à jour : $COMPOSE pull && $COMPOSE up -d)"
