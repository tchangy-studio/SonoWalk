FROM python:3.12-slim
# ffmpeg : égaliseur appliqué par le serveur pendant la diffusion (app/egalise.py)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi==0.168.1 uvicorn==0.57.0 argon2-cffi==23.1.0 pychromecast==14.1.1 "numpy>=2,<3" mutagen==1.47.0 cryptography==51.0.1 pyopenssl==26.5.1 webauthn==2.5.2 ytmusicapi==1.12.4
# traduction des paroles : faite sur le téléphone (app/js/traduction.js) ; le serveur fournit les modèles,
# ceux de Firefox Translations (Mozilla, MPL-2.0), embarqués ici avec leurs empreintes vérifiées (~26 Mo par langue)
COPY app/modeles_trad.json /srv/modeles_trad.json
RUN python - <<'EOF'
import hashlib, json, os, urllib.request
r = json.load(open("/srv/modeles_trad.json"))
for paire, fichiers in r["paires"].items():
    os.makedirs(f"/srv/trad/{paire}", exist_ok=True)
    for f in fichiers.values():
        data = urllib.request.urlopen(f"{r['source']}/{paire}/{f['name']}", timeout=600).read()
        assert hashlib.sha256(data).hexdigest() == f["expectedSha256Hash"], f"empreinte inattendue : {f['name']}"
        open(f"/srv/trad/{paire}/{f['name']}", "wb").write(data)
EOF
WORKDIR /srv
COPY app /srv/app
ENV SONOWALK_DATA=/data RETRO_DATA=/data
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${SONOWALK_API_PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
