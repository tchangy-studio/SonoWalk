"""SonoWalk — égaliseur appliqué par le serveur, pour la diffusion vers un appareil.

Sur le téléphone, l'égaliseur travaille dans le navigateur. Quand on diffuse, l'appareil (Freebox Player…) va chercher
la musique lui-même : le navigateur n'est plus dans la chaîne. Ici le serveur applique donc les mêmes réglages
(préampli + 10 bandes, voir app/js/egaliseur.js) avec ffmpeg, et sert le résultat en MP3 320 kbit/s.

Chaque flux égalisé a une adresse à jeton (/api/diffusion/egalise/<jeton>.mp3) : l'appareil n'a pas de session.
"""
import secrets
import subprocess
import threading
import time

BANDES = [60, 170, 310, 600, 1000, 3000, 6000, 12000, 14000, 16000]
_flux: dict[str, dict] = {}
_verrou = threading.Lock()


def utile(eq) -> bool:
    """Vrai si le réglage change vraiment le son (égaliseur allumé et pas tout à zéro)."""
    if not isinstance(eq, dict) or eq.get("actif") is False:
        return False
    try:
        return abs(float(eq.get("preampli") or 0)) > 0.1 or any(abs(float(g)) > 0.1 for g in eq.get("gains") or [])
    except (TypeError, ValueError):
        return False


def chaine(eq: dict) -> str:
    """Filtres ffmpeg équivalents à ceux du navigateur : étagère basse à 60 Hz, 8 cloches (Q 1,4), étagère haute à 16 kHz."""
    borne = lambda v: max(-12.0, min(12.0, float(v or 0)))
    f = []
    pre = borne(eq.get("preampli"))
    if abs(pre) > 0.1:
        f.append(f"volume={pre:.1f}dB")
    gains = list(eq.get("gains") or [])[:10]
    for i, (hz, g) in enumerate(zip(BANDES, gains)):
        g = borne(g)
        if abs(g) <= 0.1:
            continue
        if i == 0:
            f.append(f"lowshelf=f={hz}:g={g:.1f}:t=q:w=0.7")
        elif i == len(BANDES) - 1:
            f.append(f"highshelf=f={hz}:g={g:.1f}:t=q:w=0.7")
        else:
            f.append(f"equalizer=f={hz}:t=q:w=1.4:g={g:.1f}")
    f.append("alimiter=limit=0.95")          # des bandes poussées ne doivent pas faire saturer
    return ",".join(f)


def preparer(source: str, eq: dict, debut: float = 0) -> str:
    jeton = secrets.token_urlsafe(18)
    with _verrou:
        vieux = time.time() - 6 * 3600
        for k in [k for k, v in _flux.items() if v["le"] < vieux]:
            del _flux[k]
        _flux[jeton] = {"source": source, "af": chaine(eq), "debut": max(0.0, float(debut or 0)), "le": time.time()}
    return jeton


def ouvrir(jeton: str):
    with _verrou:
        f = _flux.get(jeton)
    if not f:
        return None
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error"]
    if f["debut"] > 0.5:
        cmd += ["-ss", f"{f['debut']:.2f}"]
    cmd += ["-i", f["source"], "-vn", "-map", "0:a:0", "-af", f["af"], "-c:a", "libmp3lame", "-b:a", "320k", "-f", "mp3", "pipe:1"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def morceaux(proc):
    try:
        while True:
            bloc = proc.stdout.read(16384)
            if not bloc:
                return
            yield bloc
    finally:
        proc.kill()
        proc.wait()
