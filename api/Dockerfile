FROM python:3.12-slim
# ffmpeg : égaliseur appliqué par le serveur pendant la diffusion (app/egalise.py)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi==0.115.6 uvicorn==0.32.1 argon2-cffi==23.1.0 pychromecast==14.1.1 "numpy>=2,<3" mutagen==1.47.0 cryptography==44.0.2 webauthn==2.5.2
WORKDIR /srv
COPY app /srv/app
ENV SONOWALK_DATA=/data RETRO_DATA=/data
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${SONOWALK_API_PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
