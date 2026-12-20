"""SonoWalk — égaliseur appliqué par le serveur, pour la diffusion vers un appareil.

Sur le téléphone, l'égaliseur travaille dans le navigateur. Quand on diffuse, l'appareil (Freebox Player…) va chercher
la musique lui-même : le navigateur n'est plus dans la chaîne. Ici le serveur applique donc les mêmes réglages
(préampli + 10 bandes, voir app/js/egaliseur.js) avec ffmpeg, et sert le résultat en MP3 320 kbit/s.

Le flux est envoyé au rythme de la lecture (pas d'avance de plusieurs minutes chez l'appareil) et ses filtres portent
un nom : quand le réglage change en cours de titre, on donne les nouvelles valeurs à ffmpeg sans couper le flux
(`regler`). Le changement s'entend après les quelques secondes que l'appareil a déjà en mémoire.

Chaque flux égalisé a une adresse à jeton (/api/diffusion/egalise/<jeton>.mp3) : l'appareil n'a pas de session.

Pour le Freebox Player, le son part dans une vidéo (`video=True`, adresse en .ts) : une image noire de 64 × 36 à
2 images par seconde, plus le son. Le Player se met en veille pendant un son seul, pas pendant une vidéo (28/11/2026).
Coût mesuré : nul (3,3 s pour préparer un titre de 4 min, avec ou sans image), 18 % de données en plus.
"""
import secrets
import os
import subprocess
import threading
import time

BANDES = [60, 170, 310, 600, 1000, 3000, 6000, 12000, 14000, 16000]
AVANCE = 12         # secondes de musique envoyées d'avance au départ d'un flux (voir ouvrir). 3 s : le flux se coupait
                    # 28/11 midi : 12 s, accord de Tchangy Studio (le nom de l égaliseur affiché suit le son) : le son du Player se figeait
                    # au moindre ralentissement (deux coupures le 28/11 entre 10 h 33 et 10 h 43) ; 5 s : compromis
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


def _valeurs(eq) -> tuple[float, list[float]]:
    """(préampli, 10 gains) en dB, bornés ; tout à zéro si l'égaliseur est éteint."""
    borne = lambda v: max(-12.0, min(12.0, float(v or 0)))
    if not utile(eq):
        return 0.0, [0.0] * 10
    gains = [borne(g) for g in list(eq.get("gains") or [])[:10]]
    return borne(eq.get("preampli")), gains + [0.0] * (10 - len(gains))


# Karaoké (18/12), même calcul que la page (karaoke.js) et l'appli (Egaliseur.kt) : différence gauche − droite au-dessus de
# 120 Hz (la voix, au centre, disparaît), centre gardé seulement dans les basses (basse, grosse caisse)
KARAOKE = ("aformat=channel_layouts=stereo,asplit=2[kc][kb];"
           "[kc]pan=stereo|c0=0.7*c0-0.7*c1|c1=0.7*c0-0.7*c1,highpass=f=120[kcote];"
           "[kb]pan=stereo|c0=0.35*c0+0.35*c1|c1=0.35*c0+0.35*c1,lowpass=f=120,lowpass=f=120[kbas];"
           "[kcote][kbas]amix=inputs=2:normalize=0")


def borne_vitesse(v) -> float:
    """1 = normal ; slowed 0,85 et nightcore 1,25 (app.js) ; bornée entre 0,5 et 2."""
    try:
        v = float(v or 1)
    except (TypeError, ValueError):
        return 1.0
    return 1.0 if abs(v - 1) < 0.01 else max(0.5, min(2.0, v))


def chaine(eq, karaoke: bool = False, vitesse: float = 1.0) -> str:
    """Filtres ffmpeg équivalents à ceux du navigateur : étagère basse à 60 Hz, 8 cloches (Q 1,4), étagère haute à 16 kHz.
    Les dix bandes sont toujours là, même à 0 dB, et nommées (@pre, @b0…@b9) pour pouvoir être réglées en cours de route."""
    pre, gains = _valeurs(eq)
    # 19/12 : tout passe d'abord en 48 kHz. Un fichier à 32 kHz (vieux MP3) a sa fréquence limite à 16 kHz, pile sur
    # l'étagère haute : le filtre devenait instable, le son enflait sans fin et le limiteur l'écrasait (le son « baissait »
    # tout seul, System Of A Down — Deer Dance). L'appli Android borne déjà les bandes à 0,45 × la fréquence du fichier.
    f = ["aresample=48000", f"volume@pre={pre:.1f}dB"]
    for i, (hz, g) in enumerate(zip(BANDES, gains)):
        if i == 0:
            f.append(f"lowshelf@b{i}=f={hz}:g={g:.1f}:t=q:w=0.7")
        elif i == len(BANDES) - 1:
            f.append(f"highshelf@b{i}=f={hz}:g={g:.1f}:t=q:w=0.7")
        else:
            f.append(f"equalizer@b{i}=f={hz}:t=q:w=1.4:g={g:.1f}")
    v = borne_vitesse(vitesse)
    if v != 1.0:
        # 20/12 : slowed / nightcore, comme dans le navigateur et l'appli : vitesse et hauteur changent ensemble
        # (on « relit » les échantillons plus vite ou plus lentement, puis on revient en 48 kHz)
        f.append(f"asetrate={round(48000 * v)},aresample=48000")
    f.append("alimiter=limit=0.95")          # des bandes poussées ne doivent pas faire saturer
    return (KARAOKE + "," if karaoke else "") + ",".join(f)


def preparer(source: str, eq: dict, debut: float = 0, video: bool = False, karaoke: bool = False, vitesse: float = 1.0) -> str:
    jeton = secrets.token_urlsafe(18)
    with _verrou:
        vieux = time.time() - 6 * 3600
        for k in [k for k, v in _flux.items() if v["le"] < vieux]:
            del _flux[k]
        _flux[jeton] = {"source": source, "eq": eq, "debut": max(0.0, float(debut or 0)), "le": time.time(), "proc": None,
                        "video": bool(video), "karaoke": bool(karaoke), "vitesse": borne_vitesse(vitesse)}
    return jeton


def _direct(source: str) -> str:
    """Musique de Navidrome lue en direct, pas à travers nginx : lu au rythme de la lecture (-readrate 1), le flux passé
    par nginx s'arrêtait net au bout de 4 min environ (« Stream ends prematurely », essai du 28/11 : 252 s sur 325) ;
    le Player croyait le titre fini et le serveur le relançait — un silence à chaque titre long."""
    lan = os.environ.get("SONOWALK_URL_LAN", "").rstrip("/")
    nd = os.environ.get("SONOWALK_NAVIDROME", "").rstrip("/")
    if lan and nd and source.startswith(lan + "/rest/"):
        return nd + source[len(lan):]
    return source


def ouvrir(jeton: str):
    with _verrou:
        f = _flux.get(jeton)
    if not f:
        return None
    # -readrate 1 : au rythme de la lecture, avec 3 s d'avance au départ. Cette avance est aussi le délai avant d'entendre
    # un réglage d'égaliseur changé à chaud (mesuré le 28/11 : le serveur n'a rien d'autre en réserve, vidéo ou pas).
    # Le temps de démarrage réel du Player est noté au journal (« Player : son parti … ») pour régler ce chiffre.
    cmd = ["ffmpeg", "-loglevel", "error", "-readrate", f"{f.get('vitesse') or 1:g}", "-readrate_initial_burst", str(AVANCE)]
    if f["debut"] > 0.5:
        cmd += ["-ss", f"{f['debut']:.2f}"]
    cmd += ["-i", _direct(f["source"])]
    if f.get("video"):
        # -shortest seul laissait filer l'image noire (non freinée par -readrate) jusqu'à ~19 s après la fin du son :
        # chaque titre se prolongeait d'un silence avant le suivant (vu le 29/11, mesuré : 20 s de son -> 38,5 s de flux).
        # « -fflags +shortest -max_interleave_delta 100M » coupe au ras du son (20,5 s).
        cmd += ["-f", "lavfi", "-i", "color=c=black:s=64x36:r=2", "-map", "1:v", "-map", "0:a:0", "-shortest", "-fflags", "+shortest", "-max_interleave_delta", "100M",
                "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage", "-g", "4", "-pix_fmt", "yuv420p",
                "-af", chaine(f["eq"], f.get("karaoke"), f.get("vitesse") or 1), "-c:a", "libmp3lame", "-b:a", "320k", "-f", "mpegts", "pipe:1"]
    else:
        cmd += ["-vn", "-map", "0:a:0", "-af", chaine(f["eq"], f.get("karaoke"), f.get("vitesse") or 1), "-c:a", "libmp3lame", "-b:a", "320k", "-f", "mp3", "pipe:1"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    f["proc"] = proc
    return proc


def vivant(jeton: str) -> bool:
    f = _flux.get(jeton or "")
    return bool(f and f["proc"] is not None and f["proc"].poll() is None)


def regler(jeton: str, eq) -> bool:
    """Donne le nouveau réglage au flux en cours, sans le couper. Faux si ce flux n'est plus là."""
    f = _flux.get(jeton or "")
    if not vivant(jeton):
        return False
    f["eq"] = eq
    pre, gains = _valeurs(eq)
    ordres = [f"cvolume@pre -1 volume {pre:.1f}dB\n"]
    ordres += [f"c{'lowshelf' if i == 0 else 'highshelf' if i == 9 else 'equalizer'}@b{i} -1 gain {g:.1f}\n" for i, g in enumerate(gains)]

    def envoyer():
        try:
            for o in ordres:      # ffmpeg lit ses ordres un par un, entre deux tours de travail
                f["proc"].stdin.write(o.encode())
                f["proc"].stdin.flush()
                time.sleep(0.15)
        except (OSError, ValueError):
            pass                  # flux terminé entre-temps
    threading.Thread(target=envoyer, daemon=True).start()
    return True


def morceaux(proc):
    # mouchard du 28/11 (son du Player figé quelques secondes puis reparti) : qui bloque ?
    #  - lecture longue : ffmpeg n'a rien à donner (fichier du NAS lent à lire, disque en veille…) ;
    #  - envoi long : l'appareil ne prend plus rien (Player occupé, wifi).
    import logging, time as _t
    _log = logging.getLogger("sonowalk.diffusion")
    try:
        while True:
            t0 = _t.monotonic()
            bloc = proc.stdout.read(8192)
            t1 = _t.monotonic()
            if t1 - t0 > 1.5:
                _log.info("flux : ffmpeg n'a rien donné pendant %.1f s (lecture du fichier ?)", t1 - t0)
            if not bloc:
                return
            yield bloc
            t2 = _t.monotonic()
            if t2 - t1 > 1.5:
                _log.info("flux : l'appareil n'a rien pris pendant %.1f s (Player ou réseau)", t2 - t1)
    finally:
        proc.kill()
        proc.wait()
