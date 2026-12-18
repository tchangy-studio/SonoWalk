"""Karaoké côté serveur (diffusion) : la chaîne ffmpeg retire la voix au centre et garde les côtés et la basse.
Lancé dans l'image de l'API (tests/lancer.sh), sans réseau."""
import re
import subprocess
import sys

sys.path.insert(0, "/srv")
from app import egalise as eg   # noqa: E402

def niveau(source: str, karaoke: bool) -> float:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "info", "-f", "lavfi", "-i", source, "-t", "3",
           "-af", eg.chaine(None, karaoke) + ",astats=measure_overall=RMS_level:measure_perchannel=0", "-f", "null", "-"]
    sortie = subprocess.run(cmd, capture_output=True, text=True).stderr
    m = re.findall(r"RMS level dB: (-?[\d.]+|-inf)", sortie)
    assert m, sortie[-800:]
    return float(m[-1]) if m[-1] != "-inf" else -200.0

voix = "sine=f=440:r=44100,pan=stereo|c0=c0|c1=c0"            # même son à gauche et à droite : au centre
guitare = "sine=f=2000:r=44100,pan=stereo|c0=c0|c1=0*c0"      # seulement à gauche
basse = "sine=f=80:r=44100,pan=stereo|c0=c0|c1=c0"            # au centre, dans les basses
ok = True
for nom, src, attendu in (("voix", voix, "retirée"), ("guitare", guitare, "gardée"), ("basse", basse, "gardée")):
    n, k = niveau(src, False), niveau(src, True)
    bon = (k < n - 30) if attendu == "retirée" else (k > n - 8)
    print(f"{'ok' if bon else 'ÉCHEC'} — {nom} {attendu} : {n:.1f} dB → {k:.1f} dB")
    ok &= bon
sys.exit(0 if ok else 1)
