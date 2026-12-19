"""Égaliseur du serveur (diffusion) : stable quelle que soit la fréquence du fichier (19/12/2026).
Un fichier à 32 kHz faisait diverger l'étagère haute à 16 kHz : le son montait sans fin, le limiteur écrasait tout."""
import re, subprocess, sys
sys.path.insert(0, "/srv")
from app import egalise as eg

eq = {"preampli": -5, "gains": [6, 4, 1, 0, 0, -3, -4, 0, 0, 3]}
for taux in (22050, 32000, 44100, 48000):
    r = subprocess.run(["ffmpeg", "-v", "verbose", "-nostats", "-f", "lavfi", "-i", f"anoisesrc=r={taux}:a=0.2:d=60:c=pink",
                        "-af", eg.chaine(eq).replace(",alimiter=limit=0.95", "") + ",ebur128=framelog=verbose", "-f", "null", "-"],
                       capture_output=True, text=True)
    s = [float(m.group(1)) for m in re.finditer(r"S:\s*(-?\d+\.\d)", r.stderr)]
    assert s, r.stderr[-400:]
    milieu, fin = s[len(s) // 4], s[-1]
    assert fin < -5, f"{taux} Hz : le son explose ({fin} LUFS)"
    assert abs(fin - milieu) < 3, f"{taux} Hz : le volume dérive ({milieu} -> {fin} LUFS)"
    print(f"{taux} Hz : stable ({fin:.1f} LUFS)")
assert eg.chaine(eq).startswith("aresample=48000,")
print("égaliseur du serveur : OK")
