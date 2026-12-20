"""Slowed / Nightcore pendant une diffusion (20/12/2026) : c'est le serveur (ffmpeg) qui change vitesse et hauteur.
Un son de 440 Hz pendant 20 s doit ressortir à 550 Hz en 16 s (nightcore x1,25) et à 374 Hz en 23,5 s (slowed x0,85)."""
import json, subprocess, sys
sys.path.insert(0, "/srv")
from app import egalise as eg

assert eg.borne_vitesse(1) == 1.0 and eg.borne_vitesse(None) == 1.0 and eg.borne_vitesse("x") == 1.0
assert eg.borne_vitesse(1.25) == 1.25 and eg.borne_vitesse(9) == 2.0 and eg.borne_vitesse(0.1) == 0.5
assert "asetrate" not in eg.chaine(None) and "asetrate=60000" in eg.chaine(None, vitesse=1.25)
assert "asetrate=40800" in eg.chaine(None, karaoke=True, vitesse=0.85)


def mesurer(v):
    sortie = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:r=44100:d=20", "-af", eg.chaine(None, vitesse=v),
         "-ac", "1", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    duree = len(sortie) / (48000 * 2 * 1)       # mono 16 bits 48 kHz
    # fréquence : passages par zéro sur 2 s au milieu
    import array
    a = array.array("h", sortie)
    milieu = len(a) // 2
    z = sum(1 for i in range(milieu, milieu + 96000) if (a[i - 1] < 0) != (a[i] < 0))
    return duree, z / 2 / 2


for v, d_att, f_att in ((1.25, 16.0, 550), (0.85, 20 / 0.85, 374)):
    d, f = mesurer(v)
    assert abs(d - d_att) < 0.3, f"x{v} : durée {d:.2f} s au lieu de {d_att:.2f}"
    assert abs(f - f_att) < 6, f"x{v} : {f:.0f} Hz au lieu de {f_att}"
    print(f"x{v} : {d:.1f} s, {f:.0f} Hz")

# le flux est lu au rythme de la sortie (sinon en nightcore ffmpeg manque de son)
j = eg.preparer("http://exemple/x.flac", None, 0, vitesse=1.25)
assert eg._flux[j]["vitesse"] == 1.25
print("slowed / nightcore en diffusion : OK")
