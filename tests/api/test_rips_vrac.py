"""Rips CD : fichiers posés en vrac (titre acheté, dossier d'un seul niveau) regroupés en Artiste/Album d'après
leurs étiquettes, puis vus comme un album prêt. Sans réseau (ffmpeg fabrique les FLAC)."""
import os, subprocess, sys, tempfile, time
from pathlib import Path

racine = Path(tempfile.mkdtemp())
os.environ["SONOWALK_MUSIQUE"] = str(racine)
os.environ["SONOWALK_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, "/srv")
from app import rips   # noqa: E402

arr = racine / "_À trier" / "Rips CD"
arr.mkdir(parents=True)
(arr / "sia").mkdir()


def flac(chemin, **tags):
    md = sum((["-metadata", f"{k}={v}"] for k, v in tags.items()), [])
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "1", *md, str(chemin)], check=True)
    vieux = time.time() - 600
    os.utime(chemin, (vieux, vieux))


flac(arr / "01-01 APT.flac", artist="ROSÉ", album_artist="ROSÉ", album="APT.", title="APT.")
flac(arr / "sia" / "01-03 Snowman.flac", artist="Sia", album_artist="Sia", album="Everyday Is Christmas", title="Snowman")
flac(arr / "sans tags.flac")
flac(arr / "recent.flac", artist="X", album="Y")
os.utime(arr / "recent.flac", None)                       # en cours de copie : on attend
(arr / "Daft Punk" / "Discovery").mkdir(parents=True)
flac(arr / "Daft Punk" / "Discovery" / "01 One More Time.flac", artist="Daft Punk", album="Discovery", title="One More Time")

faits = rips._regrouper_vrac()
assert (arr / "ROSÉ" / "APT" / "01-01 APT.flac").exists(), faits   # point final retiré (nom de dossier sûr partout)
assert (arr / "Sia" / "Everyday Is Christmas" / "01-03 Snowman.flac").exists(), faits
assert not (arr / "sia").exists(), "dossier vide retiré"
assert (arr / "sans tags.flac").exists() and (arr / "recent.flac").exists(), "sans étiquettes ou récent : pas touché"
assert (arr / "Daft Punk" / "Discovery" / "01 One More Time.flac").exists(), "un album déjà bien rangé ne bouge pas"
assert len(faits) == 2, faits
prets = {str(p.relative_to(arr)) for p in rips._albums_prets()}
assert {"ROSÉ/APT", "Sia/Everyday Is Christmas", "Daft Punk/Discovery"} <= prets, prets
print("rips en vrac : OK")
