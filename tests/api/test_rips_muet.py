"""Rip muet (que des zéros) : pas rangé dans la bibliothèque, mis de côté et signalé. Un vrai son, même très faible,
ou une seule piste sonore, n'est jamais pris pour un CD muet."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

racine, corbeille, data = (Path(tempfile.mkdtemp()) for _ in range(3))
os.environ.update(SONOWALK_MUSIQUE=str(racine), SONOWALK_CORBEILLE=str(corbeille), SONOWALK_DATA=str(data))
sys.path.insert(0, "/srv")
from app import rips   # noqa: E402

cd = racine / "_À trier" / "Rips CD" / "Inconnu" / "CD du test"
cd.mkdir(parents=True)


def flac(chemin, source):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", source, "-t", "60", "-ac", "2", "-sample_fmt", "s16", str(chemin)], check=True)


flac(cd / "01.flac", "anullsrc=r=44100:cl=stereo")
flac(cd / "02.flac", "anullsrc=r=44100:cl=stereo")
flac(racine / "faible.flac", "anoisesrc=r=44100:c=pink:a=0.002")
assert rips._est_muet(sorted(cd.glob("*.flac")))
assert not rips._est_muet([racine / "faible.flac"]), "son très faible"
assert not rips._est_muet([cd / "01.flac", racine / "faible.flac"]), "une piste sonore suffit"
assert not rips._est_muet([])
m = rips.ranger(cd)
assert "muet" in m and "2 pistes" in m, m
assert not cd.exists() and (corbeille / "CD muets" / "Inconnu - CD du test" / "01.flac").exists()
rips.noter_etat("CD du test", m)
assert json.loads((data / "rips_etat.json").read_text())["CD du test"]["titre"] == "CD muet, pas rangé"
print("rip muet : OK")
