"""Tests de l'analyse qualité, sur des fichiers générés avec ffmpeg."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import analyse_qualite as aq

FFMPEG = shutil.which("ffmpeg")


def generer(dest: Path, *args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(dest)], check=True)


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class TestAnalyse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        racine = Path(cls.tmp.name)
        cls.racine = racine
        bruit = ["-f", "lavfi", "-i", "anoisesrc=d=12:c=pink:r=44100:a=0.3"]
        for nom in ("Vrai FLAC", "Faux FLAC", "MP3 320", "MP3 128"):
            (racine / nom).mkdir()
        generer(racine / "Vrai FLAC" / "01.flac", *bruit, "-c:a", "flac")
        mp3 = racine / "source.mp3"
        # MP3 128k « à l'ancienne » : passe-bas à 16 kHz, comme les vieux encodeurs
        generer(mp3, *bruit, "-c:a", "libmp3lame", "-b:a", "128k", "-cutoff", "16000")
        generer(racine / "Faux FLAC" / "01.flac", "-i", str(mp3), "-c:a", "flac")
        mp3.unlink()
        generer(racine / "MP3 320" / "01.mp3", *bruit, "-c:a", "libmp3lame", "-b:a", "320k")
        generer(racine / "MP3 128" / "01.mp3", *bruit, "-c:a", "libmp3lame", "-b:a", "128k")
        cls.fichiers = aq.analyser(racine, spectre=True)
        cls.albums = {a.dossier: a for a in aq.regrouper_albums(cls.fichiers, racine)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_vrai_flac(self):
        self.assertEqual(self.albums["Vrai FLAC"].categorie, aq.SANS_PERTE)

    def test_faux_flac_detecte(self):
        self.assertEqual(self.albums["Faux FLAC"].categorie, aq.FAUX_SANS_PERTE)
        self.assertLess(self.albums["Faux FLAC"].coupure_min_hz, aq.SEUIL_FAUX_HZ)

    def test_mp3_320(self):
        self.assertEqual(self.albums["MP3 320"].categorie, aq.PERTE_HAUTE)

    def test_mp3_128_a_upgrader(self):
        self.assertEqual(self.albums["MP3 128"].categorie, aq.PERTE_BASSE)
        self.assertIn("Avec perte < 256 kbps", self.albums["MP3 128"].raisons)

    def test_cli(self):
        sortie = Path(self.tmp.name) / "rapport.csv"
        self.assertEqual(aq.main([str(self.racine), "--csv", str(sortie)]), 0)
        self.assertIn("MP3 128", sortie.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
