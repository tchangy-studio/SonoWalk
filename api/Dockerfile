FROM python:3.12-slim
# ffmpeg : égaliseur appliqué par le serveur pendant la diffusion (app/egalise.py)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi==0.168.1 uvicorn==0.57.0 argon2-cffi==23.1.0 pychromecast==14.1.1 "numpy>=2,<3" mutagen==1.47.0 cryptography==51.0.1 pyopenssl==26.5.1 webauthn==2.5.2
# traduction des paroles en local (app/traduction.py), même moteur que news.home
RUN pip install --no-cache-dir ctranslate2==4.9.1 sentencepiece==0.2.3
# modèle EN→FR d'Argos Translate 1.9 (65 Mo), embarqué dans l'image : rien à installer à côté, aucun autre serveur
RUN python - <<'EOF'
import hashlib, io, urllib.request, zipfile
URL = "https://argos-net.com/v1/translate-en_fr-1_9.argosmodel"
SHA = "3a65ed83364f4e7b06e30f9dd823db1934899ed3ce839e63f46dc7b09dc797b4"
data = urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "SonoWalk/1.0"}), timeout=600).read()
assert hashlib.sha256(data).hexdigest() == SHA, "modèle de traduction : empreinte inattendue"
z = zipfile.ZipFile(io.BytesIO(data))
for n in z.namelist():
    r = n.split("/", 1)[1] if "/" in n else ""
    if r in ("model/config.json", "model/model.bin", "model/shared_vocabulary.json", "sentencepiece.model", "metadata.json", "README.md"):
        p = "/srv/modele-en-fr/" + r
        import os; os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(z.read(n))
EOF
ENV SONOWALK_MODELE_TRAD=/srv/modele-en-fr
WORKDIR /srv
COPY app /srv/app
ENV SONOWALK_DATA=/data RETRO_DATA=/data
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${SONOWALK_API_PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
