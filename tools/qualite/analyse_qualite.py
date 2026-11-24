#!/usr/bin/env python3
"""Analyse la qualité d'une bibliothèque musicale et liste les albums à upgrader.

Pour chaque fichier : format, débit, fréquence d'échantillonnage. Avec --spectre,
les fichiers sans perte (FLAC, ALAC, WAV…) sont aussi analysés pour repérer les
« faux FLAC » : des MP3 convertis en FLAC, reconnaissables à leur coupure nette
des aigus (vers 16 kHz pour un MP3 128k, 19 kHz pour un 320k).

Exemples :
    python3 analyse_qualite.py /mnt/nas/medias/musique
    python3 analyse_qualite.py /mnt/nas/medias/musique --spectre --json rapport.json

Dépendances : mutagen, numpy ; ffmpeg dans le PATH (pour --spectre).
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

try:
    import mutagen
except ImportError:  # pragma: no cover
    sys.exit("Il manque mutagen : pip install mutagen numpy")

EXT_AUDIO = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".aif",
             ".aiff", ".ape", ".wv", ".wma", ".alac"}
EXT_SANS_PERTE = {".flac", ".wav", ".aif", ".aiff", ".ape", ".wv", ".alac"}

# Catégories, de la meilleure à la pire
SANS_PERTE = "sans_perte"          # FLAC & co, spectre complet (ou non vérifié)
A_VERIFIER = "a_verifier"          # sans perte mais coupure vers 19-20 kHz
PERTE_HAUTE = "perte_haute"        # MP3/AAC/Ogg >= 256 kbps
PERTE_BASSE = "perte_basse"        # MP3/AAC/Ogg < 256 kbps
FAUX_SANS_PERTE = "faux_sans_perte"  # sans perte mais coupure < 19 kHz
ILLISIBLE = "illisible"

RANG = {SANS_PERTE: 0, A_VERIFIER: 1, PERTE_HAUTE: 2, PERTE_BASSE: 3,
        FAUX_SANS_PERTE: 4, ILLISIBLE: 5}
LIBELLES = {
    SANS_PERTE: "Sans perte",
    A_VERIFIER: "Sans perte, à vérifier",
    PERTE_HAUTE: "Avec perte ≥ 256 kbps",
    PERTE_BASSE: "Avec perte < 256 kbps",
    FAUX_SANS_PERTE: "Faux sans perte",
    ILLISIBLE: "Illisible",
}
A_UPGRADER = {PERTE_BASSE, FAUX_SANS_PERTE}

SEUIL_FAUX_HZ = 19000
SEUIL_DOUTE_HZ = 20500


@dataclass
class Fichier:
    chemin: str
    format: str
    debit_kbps: int | None = None
    frequence_hz: int | None = None
    bits: int | None = None
    coupure_hz: int | None = None
    categorie: str = ILLISIBLE
    note: str = ""


@dataclass
class Album:
    dossier: str
    categorie: str
    nb_fichiers: int
    pire_debit_kbps: int | None
    coupure_min_hz: int | None
    raisons: list[str] = field(default_factory=list)


def lire_infos(chemin: Path) -> Fichier:
    ext = chemin.suffix.lower()
    f = Fichier(chemin=str(chemin), format=ext.lstrip("."))
    try:
        audio = mutagen.File(chemin)
    except Exception as exc:  # fichier corrompu
        f.note = f"lecture impossible : {exc}"
        return f
    if audio is None or audio.info is None:
        f.note = "format non reconnu"
        return f
    info = audio.info
    debit = getattr(info, "bitrate", None)
    f.debit_kbps = round(debit / 1000) if debit else None
    f.frequence_hz = getattr(info, "sample_rate", None)
    f.bits = getattr(info, "bits_per_sample", None)

    sans_perte = ext in EXT_SANS_PERTE
    if ext == ".m4a" and type(info).__name__ == "MP4Info":
        sans_perte = getattr(info, "codec", "").startswith("alac")
        f.format = "alac" if sans_perte else "aac"
    if sans_perte:
        f.categorie = SANS_PERTE
    elif f.debit_kbps is None:
        f.categorie = PERTE_BASSE
        f.note = "débit inconnu"
    else:
        f.categorie = PERTE_HAUTE if f.debit_kbps >= 256 else PERTE_BASSE
    if ext == ".wma":   # format obsolète, illisible par les navigateurs : à remplacer quel que soit le débit
        f.categorie = PERTE_BASSE
        f.note = "WMA (format obsolète)"
    return f


def mesurer_coupure(chemin: Path, duree_s: float = 30.0) -> int | None:
    """Fréquence (Hz) au-delà de laquelle il n'y a plus de contenu audible.

    Décode un extrait du milieu du morceau, calcule le spectre moyen et
    cherche la plus haute fréquence encore à moins de 45 dB du niveau
    de référence (médiane de la bande 1-8 kHz).
    """
    import numpy as np

    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg introuvable dans le PATH")
    try:
        duree_totale = float(mutagen.File(chemin).info.length)
    except Exception:
        duree_totale = 0.0
    debut = max(0.0, duree_totale / 2 - duree_s / 2)
    taux = 44100
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{debut:.2f}", "-t", f"{duree_s:.2f}",
           "-i", str(chemin), "-ac", "1", "-ar", str(taux), "-f", "f32le", "-"]
    brut = subprocess.run(cmd, capture_output=True, check=False).stdout
    signal = np.frombuffer(brut, dtype=np.float32)
    n = 4096
    if signal.size < n * 4:
        return None
    nb = signal.size // n
    trames = signal[: nb * n].reshape(nb, n) * np.hanning(n)
    puissance = np.mean(np.abs(np.fft.rfft(trames, axis=1)) ** 2, axis=0)
    db = 10 * np.log10(puissance + 1e-20)
    freqs = np.fft.rfftfreq(n, 1 / taux)
    # lissage sur ~100 Hz
    noyau = np.ones(9) / 9
    db = np.convolve(db, noyau, mode="same")
    ref = np.median(db[(freqs >= 1000) & (freqs <= 8000)])
    au_dessus = np.where((db > ref - 45) & (freqs > 1000))[0]
    if au_dessus.size == 0:
        return None
    return int(freqs[au_dessus[-1]])


def classer_spectre(f: Fichier) -> None:
    if f.coupure_hz is None:
        return
    if f.coupure_hz < SEUIL_FAUX_HZ:
        f.categorie = FAUX_SANS_PERTE
        f.note = f"aigus coupés à {f.coupure_hz} Hz : probablement un MP3 converti"
    elif f.coupure_hz < SEUIL_DOUTE_HZ:
        f.categorie = A_VERIFIER
        f.note = f"aigus coupés à {f.coupure_hz} Hz : MP3 320 converti ou master doux"


def analyser(racine: Path, spectre: bool = False, journal=None) -> list[Fichier]:
    fichiers = sorted(p for p in racine.rglob("*")
                      if p.is_file() and p.suffix.lower() in EXT_AUDIO)
    resultats = []
    for i, chemin in enumerate(fichiers, 1):
        f = lire_infos(chemin)
        if spectre and f.categorie == SANS_PERTE:
            try:
                f.coupure_hz = mesurer_coupure(chemin)
                classer_spectre(f)
            except RuntimeError as exc:
                f.note = str(exc)
        resultats.append(f)
        if journal and i % 50 == 0:
            print(f"  {i}/{len(fichiers)} fichiers…", file=journal)
    return resultats


def regrouper_albums(fichiers: list[Fichier], racine: Path) -> list[Album]:
    par_dossier: dict[str, list[Fichier]] = {}
    for f in fichiers:
        dossier = str(Path(f.chemin).parent.relative_to(racine))
        par_dossier.setdefault(dossier, []).append(f)
    albums = []
    for dossier, liste in sorted(par_dossier.items()):
        pire = max(liste, key=lambda f: RANG[f.categorie])
        debits = [f.debit_kbps for f in liste if f.debit_kbps and f.categorie in (PERTE_HAUTE, PERTE_BASSE)]
        coupures = [f.coupure_hz for f in liste if f.coupure_hz]
        raisons = sorted({LIBELLES[f.categorie] for f in liste if f.categorie in A_UPGRADER})
        albums.append(Album(dossier=dossier, categorie=pire.categorie, nb_fichiers=len(liste),
                            pire_debit_kbps=min(debits) if debits else None,
                            coupure_min_hz=min(coupures) if coupures else None,
                            raisons=raisons))
    return albums


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Analyse la qualité d'une bibliothèque musicale.")
    p.add_argument("dossier", type=Path, help="racine de la bibliothèque")
    p.add_argument("--spectre", action="store_true",
                   help="analyse le spectre des fichiers sans perte (repère les faux FLAC, plus lent)")
    p.add_argument("--json", type=Path, help="écrit le rapport complet en JSON")
    p.add_argument("--csv", type=Path, help="écrit la liste des albums à upgrader en CSV")
    args = p.parse_args(argv)

    if not args.dossier.is_dir():
        p.error(f"{args.dossier} n'est pas un dossier")
    fichiers = analyser(args.dossier, args.spectre, journal=sys.stderr)
    albums = regrouper_albums(fichiers, args.dossier)
    a_upgrader = [a for a in albums if a.categorie in A_UPGRADER]

    compte = Counter(a.categorie for a in albums)
    print(f"{len(fichiers)} fichiers, {len(albums)} albums")
    for cat in sorted(compte, key=RANG.get):
        print(f"  {LIBELLES[cat]:<26} {compte[cat]:>5} albums")
    print(f"\n{len(a_upgrader)} albums à upgrader :")
    for a in a_upgrader:
        print(f"  - {a.dossier}  ({', '.join(a.raisons)})")

    if args.json:
        rapport = {
            "racine": str(args.dossier),
            "spectre_analyse": args.spectre,
            "resume": {cat: compte.get(cat, 0) for cat in RANG},
            "albums": [asdict(a) for a in albums],
            "fichiers": [asdict(f) for f in fichiers],
        }
        args.json.write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["dossier", "categorie", "raisons", "pire_debit_kbps", "coupure_min_hz", "nb_fichiers"])
            for a in a_upgrader:
                w.writerow([a.dossier, LIBELLES[a.categorie], ", ".join(a.raisons),
                            a.pire_debit_kbps or "", a.coupure_min_hz or "", a.nb_fichiers])
    return 0


if __name__ == "__main__":
    sys.exit(main())
