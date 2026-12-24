#!/bin/sh
# Tests fonctionnels de SonoWalk sur une installation neuve et jetable (Navidrome + API + site, 3 titres de test).
# Usage : tests/lancer.sh   (construit l'API du dossier courant ; nom de projet fixe « sonowalk-tests » : un seul accord garde-compose)
# Code de sortie 0 = tout passe. Détail dans tests/dernier.txt
set -u
cd "$(dirname "$0")/.."
RACINE=$PWD
P=sonowalk-tests
TMP=$(mktemp -d /tmp/sonowalk-test.XXXXXX)
export TMP RACINE
fin() { docker compose -p $P -f tests/compose.test.yml down -v --remove-orphans >/dev/null 2>&1; rm -rf "$TMP"; }
trap fin EXIT INT TERM
exec 9>/tmp/sonowalk-tests.lock; flock -n 9 || { echo "ÉCHEC : des tests SonoWalk tournent déjà"; exit 2; }
docker compose -p $P -f tests/compose.test.yml build -q >/dev/null 2>&1 || { echo "ÉCHEC : construction de l'API" | tee tests/dernier.txt; exit 2; }
API_IMAGE=$P-sonowalk-api
# 1) le JavaScript du site se lit sans erreur de syntaxe
docker run --rm -v "$RACINE/app":/a:ro node:22-alpine sh -c 'r=0; for f in /a/js/*.js /a/sw.js; do cp "$f" /tmp/x.mjs; node --check /tmp/x.mjs 2>/tmp/e || { echo "syntaxe : $f"; head -5 /tmp/e; r=1; }; done; exit $r' \
  > tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : syntaxe JavaScript"; exit 1; }
docker run --rm --network none -v "$RACINE/app":/app:ro -v "$RACINE/tests/js":/t:ro node:22-alpine node /t/langue.test.mjs \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : détection de la langue des paroles"; exit 1; }
docker run --rm --network none -v "$RACINE/app":/app:ro -v "$RACINE/tests/js":/t:ro node:22-alpine node /t/fondu.test.mjs \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : fondu enchaîné"; exit 1; }
docker run --rm --network none -v "$RACINE/app":/app:ro -v "$RACINE/tests/js":/t:ro node:22-alpine node /t/vitesse.test.mjs \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : slowed / nightcore"; exit 1; }
docker run --rm --network none -v "$RACINE/app":/app:ro -v "$RACINE/tests/js":/t:ro node:22-alpine node /t/soutiens.test.mjs \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : liste des soutiens"; exit 1; }
# 2) trois titres de test (5 s, tagués)
mkdir -p "$TMP/musique/Artiste Test/Album Test" "$TMP/navidrome" "$TMP/api"
docker run --rm -v "$TMP/musique":/m --entrypoint sh "$API_IMAGE" -c '
  n=1; for t in Premier Deuxième Troisième; do
    ffmpeg -loglevel error -f lavfi -i "sine=frequency=$((300 + n * 100)):duration=5" -c:a libmp3lame -b:a 128k \
      -metadata title="$t" -metadata artist="Artiste Test" -metadata album_artist="Artiste Test" -metadata album="Album Test" -metadata track=$n \
      "/m/Artiste Test/Album Test/0$n - $t.mp3"; n=$((n + 1)); done
  printf "[00:00.50]Première ligne\n[00:02.00]Deuxième ligne\n[00:03.50]Troisième ligne\n" > "/m/Artiste Test/Album Test/01 - Premier.lrc"' || { echo "ÉCHEC : titres de test" | tee -a tests/dernier.txt; exit 2; }
chmod -R a+rwX "$TMP"
# karaoké de la diffusion : la chaîne ffmpeg du serveur, dans l'image de l'API, sans réseau
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_karaoke_ffmpeg.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : karaoké de la diffusion (ffmpeg)"; exit 1; }
# import de playlists : lecture des fichiers et rapprochement strict, sans réseau
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_import_playlists.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : import de playlists"; exit 1; }
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_paroles_fausses.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : paroles signalées fausses"; exit 1; }
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_manquants.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : absents des playlists"; exit 1; }
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_rips_vrac.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : rips en vrac"; exit 1; }
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_rips_muet.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : rip muet"; exit 1; }
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_egalise_32k.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : égaliseur stable à toutes les fréquences"; exit 1; }
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_vitesse_diffusion.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : slowed / nightcore en diffusion"; exit 1; }
docker run --rm --network none -v "$RACINE/tests/api":/t:ro --entrypoint python ${P}-sonowalk-api /t/test_pochette_compil.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : pochettes des compilations"; exit 1; }
# mise à jour en un clic (installation neuve) : image sonowalk-maj, signature des tags
git cat-file tag v0.3.3 > "$TMP/tag-v0.3.3.txt" 2>/dev/null || true
cp tests/maj/test_maj.py deploy/installation/docker-compose.yml "$TMP/"
docker build -q -f deploy/installation/Dockerfile.maj -t sonowalk-maj-test . >/dev/null 2>>tests/dernier.txt \
  && docker run --rm --network none -v "$TMP":/t:ro --entrypoint python3 sonowalk-maj-test /t/test_maj.py \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : mise à jour en un clic"; exit 1; }
# l'image API de l'installation neuve démarre (mêmes paquets que celle de la maison)
docker build -q -f deploy/installation/Dockerfile.api -t sonowalk-api-installation-test . >/dev/null 2>>tests/dernier.txt \
  && docker run --rm --network none --entrypoint python -e SONOWALK_DATA=/tmp sonowalk-api-installation-test -c "import app.main; print('image API de l installation : démarre')" \
  >> tests/dernier.txt 2>&1 || { cat tests/dernier.txt; echo "ÉCHEC : image API de l'installation"; exit 1; }
# 3) la pile jetable, puis les tests depuis son réseau
docker compose -p $P -f tests/compose.test.yml up -d > "$TMP/up.txt" 2>&1 || { cat "$TMP/up.txt" >> tests/dernier.txt; echo "ÉCHEC : démarrage de la pile de test (garde-compose ?)" | tee -a tests/dernier.txt; exit 2; }
mkdir -p /var/cache/sonowalk-tests-pip
docker run --rm --network ${P}_default -v "$RACINE/tests":/tests:ro -v /var/cache/sonowalk-tests-pip:/root/.cache/pip \
  python:3.12-slim sh -c "pip install -q --root-user-action=ignore pytest==8.3.4 httpx==0.28.1 2>/dev/null && cd /tmp && python -m pytest -q -p no:cacheprovider /tests/fonctionnels" \
  >> tests/dernier.txt 2>&1
R=$?
# la traduction sur l'appareil : vrai moteur WebAssembly, modèles servis par la pile de test
[ $R -eq 0 ] && { docker run --rm --network ${P}_default -v "$RACINE/app":/app:ro -v "$RACINE/tests/js":/t:ro node:22-alpine node /t/traduction.test.mjs \
  >> tests/dernier.txt 2>&1 || { R=1; echo "ÉCHEC : traduction sur l'appareil" >> tests/dernier.txt; }; }
[ $R -ne 0 ] && docker compose -p $P -f tests/compose.test.yml logs --tail 15 sonowalk-api >> tests/dernier.txt 2>&1
tail -25 tests/dernier.txt
exit $R
