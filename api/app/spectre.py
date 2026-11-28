"""SonoWalk — vrai spectre pour les appareils qui ne voient pas le son qu'ils jouent (Freebox Player).

Le lecteur du Player ne donne pas accès au signal : son appli ne peut pas dessiner un spectre mesuré. Le serveur, lui,
a le fichier : il l'analyse une fois (niveaux de 24 bandes, 10 fois par seconde) et donne cette « partition » à l'appli,
qui la déroule en suivant la position de lecture. Le résultat est gardé dans /data/spectres : un titre n'est analysé
qu'une fois.

Format : une suite de chiffres 0-9, 24 par image, dans l'ordre du temps (environ 45 Ko pour 3 minutes).
"""
import hashlib
import logging
import secrets
import subprocess
import threading
import time

from . import profils as pf

log = logging.getLogger("sonowalk.spectre")
DOSSIER = pf.DATA / "spectres"
IPS, FREQ, TAILLE, BANDES = 10, 32000, 2048, 24
DUREE_MAX = 30 * 60                     # au-delà (mix d'une heure…), on garde le spectre animé de l'appli
_cles: dict[str, dict] = {}             # clé donnée à l'appli -> {"fichier", "le"}
_en_cours: set[str] = set()
_verrou = threading.Lock()


def analyser(source: str) -> str:
    """Décode le titre en mono et rend sa partition de spectre (chiffres 0-9, 24 par image)."""
    import numpy as np
    p = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-t", str(DUREE_MAX), "-i", source, "-vn", "-map", "0:a:0",
                        "-ac", "1", "-ar", str(FREQ), "-f", "s16le", "pipe:1"], capture_output=True, timeout=180)
    x = np.frombuffer(p.stdout[:len(p.stdout) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
    pas = FREQ // IPS
    n = (len(x) - TAILLE) // pas + 1
    if n <= 0:
        return ""
    freqs = np.fft.rfftfreq(TAILLE, 1 / FREQ)
    bords = np.geomspace(45, 15000, BANDES + 1)
    masques = []
    for lo, hi in zip(bords[:-1], bords[1:]):
        m = (freqs >= lo) & (freqs < hi)
        if not m.any():
            m = np.zeros_like(m)
            m[np.argmin(np.abs(freqs - (lo * hi) ** 0.5))] = True      # bande plus étroite qu'un pas de fréquence : le plus proche
        masques.append(m)
    centres = (bords[:-1] * bords[1:]) ** 0.5
    pente = 3.0 * np.clip(np.log2(centres / 100.0), 0, None)             # +3 dB par octave : les aigus se voient comme sur un vrai afficheur
    fenetre = np.hanning(TAILLE).astype(np.float32)
    blocs = []
    for debut in range(0, n, 400):                                       # par paquets, pour ne pas tout garder en mémoire
        i = np.arange(TAILLE)[None, :] + pas * np.arange(debut, min(n, debut + 400))[:, None]
        spec = np.abs(np.fft.rfft(x[i] * fenetre, axis=1))
        niveaux = np.stack([spec[:, m].max(axis=1) for m in masques], axis=1)
        blocs.append(20 * np.log10(niveaux / (TAILLE / 4) + 1e-9) + pente[None, :])
    db = np.concatenate(blocs)
    # échelle propre au titre : les passages forts (98e centile) montent en haut de l'afficheur, 30 dB plus bas il est vide.
    # Un morceau calme occupe ainsi toute la hauteur, comme un morceau fort.
    haut = float(np.percentile(db, 98))
    chiffres = np.clip(np.rint((db - (haut - 30.0)) / 30.0 * 9), 0, 9).astype(np.uint8) + 48
    return chiffres.tobytes().decode("ascii")


def demander(titre_id: str, source: str) -> str:
    """Rend une clé que l'appli présentera pour avoir la partition ; lance l'analyse si elle n'est pas déjà faite."""
    if not titre_id or not source:
        return ""
    DOSSIER.mkdir(parents=True, exist_ok=True)
    fichier = DOSSIER / (hashlib.sha1(str(titre_id).encode()).hexdigest() + ".v2.txt")      # v2 : échelle propre au titre
    cle = secrets.token_urlsafe(12)
    with _verrou:
        vieux = time.time() - 6 * 3600
        for k in [k for k, v in _cles.items() if v["le"] < vieux]:
            del _cles[k]
        _cles[cle] = {"fichier": fichier, "le": time.time()}
        lancer = not fichier.exists() and str(fichier) not in _en_cours
        if lancer:
            _en_cours.add(str(fichier))
    if lancer:
        def tache():
            d = time.time()
            try:
                partition = analyser(source)
                tmp = fichier.with_suffix(".tmp")
                tmp.write_text(partition, encoding="ascii")
                tmp.replace(fichier)
                log.info("spectre : titre analysé en %.1f s (%d images)", time.time() - d, len(partition) // BANDES)
            except Exception as e:  # noqa: BLE001 — l'appli garde alors son spectre animé
                log.warning("spectre : analyse impossible (%s)", e)
                fichier.write_text("", encoding="ascii")
            finally:
                _en_cours.discard(str(fichier))
        threading.Thread(target=tache, daemon=True).start()
    return cle


def lire(cle: str):
    """None si la clé est inconnue, "" si l'analyse n'est pas finie, sinon {ips, bandes, niveaux}."""
    c = _cles.get(cle)
    if not c:
        return None
    if not c["fichier"].exists():
        return ""
    return {"ips": IPS, "bandes": BANDES, "niveaux": c["fichier"].read_text(encoding="ascii")}
