#!/bin/sh
# Construit « SonoWalk Rip » (rip des CD audio sous Windows) dans un conteneur jetable du SDK .NET officiel,
# et le dépose dans app/telecharger/ → https://sonowalk.home/telecharger/SonoWalk-Rip.exe
# Usage (sur le serveur, LXC 108) : sh windows/construire.sh   puis   docker rmi mcr.microsoft.com/dotnet/sdk:8.0
# cyanrip (LGPL, github.com/cyanreg/cyanrip) est téléchargé une fois dans windows/.outils/, vérifié par empreinte,
# puis intégré à l'exe.
set -e
cd "$(dirname "$0")/.."
mkdir -p app/telecharger windows/.outils windows/.nuget
CYANRIP=windows/.outils/cyanrip-win64-v0.9.3.1.exe
CYANRIP_SHA=ea9075cad63ccecedfacefb8481c13b40d3ffb124a5c8c1bad7b408660a1c08d
[ -f "$CYANRIP" ] || curl -sSL -o "$CYANRIP" https://github.com/cyanreg/cyanrip/releases/download/v0.9.3.1/cyanrip-win64.exe
echo "$CYANRIP_SHA  $CYANRIP" | sha256sum -c -
docker run --rm --network bridge --memory 1500m \
  -v "$PWD/windows:/src:ro" -v "$PWD/app/telecharger:/sortie" -v "$PWD/windows/.nuget:/root/.nuget/packages" \
  mcr.microsoft.com/dotnet/sdk:8.0 sh -c '
    mkdir /tmp/app && cp /src/*.cs /src/*.csproj /src/*.ico /src/*.html /src/*.svg /tmp/app/ && cp /src/.outils/cyanrip-win64-v0.9.3.1.exe /tmp/app/cyanrip.exe &&
    cd /tmp/app && dotnet publish -c Release -o /tmp/out -nologo -v q &&
    cp /tmp/out/SonoWalk-Rip.exe /sortie/SonoWalk-Rip.exe.tmp && mv /sortie/SonoWalk-Rip.exe.tmp /sortie/SonoWalk-Rip.exe'
ls -la app/telecharger/SonoWalk-Rip.exe
# manifeste lu par l'appli pour se mettre à jour toute seule
V=$(sed -n 's#.*<Version>\(.*\)</Version>.*#\1#p' windows/SonoWalkRip.csproj)
S=$(sha256sum app/telecharger/SonoWalk-Rip.exe | cut -d' ' -f1)
# signature de Tchangy Studio (18/12, audit) : clé privée hors du dépôt, l'appli vérifie avec la clé publique qu'elle embarque
CLE=${SONOWALK_CLE_SIGNATURE:-/root/.cles/sonowalk-rip-signature.pem}
SIG=$(openssl dgst -sha256 -sign "$CLE" app/telecharger/SonoWalk-Rip.exe | base64 -w0)
printf '{"version":"%s","sha256":"%s","signature":"%s"}\n' "$V" "$S" "$SIG" > app/telecharger/SonoWalk-Rip.json
cat app/telecharger/SonoWalk-Rip.json
