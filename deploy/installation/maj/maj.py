"""SonoWalk — mise à jour en un clic de l'installation neuve (images toutes prêtes), comme celle de RéviXP.

Ce petit service tourne à côté de SonoWalk : SonoWalk ne peut pas se remplacer lui-même (il s'arrêterait au milieu).
Il ne fait que deux choses :
- regarder, toutes les 6 heures, s'il existe une version plus récente (tags vX.Y.Z du dépôt GitHub) ;
- sur demande d'un adulte (écran « Gérer »), télécharger les images de cette version et redémarrer SonoWalk.
  Si la nouvelle version ne répond pas, il remet celle d'avant tout seul.
Puis, une fois remplacé lui-même par la nouvelle version, il met à jour Navidrome si cette version de SonoWalk en demande
un plus récent (NAVIDROME ci-dessous) : copie de la base, changement de version, contrôle, retour arrière si besoin (0.3.8).

Sécurité :
- il pilote Docker (socket monté) mais n'a aucun port ouvert sur la maison : seul sonowalk-api le joint, sur le réseau
  interne de Docker, avec le secret partagé (/data/maj_secret, créé par sonowalk-api, lu ici en lecture seule) ;
- il n'installe qu'une version dont le tag est **signé** par une clé de `signataires`, figée dans cette image (même clé
  que RéviXP). Même avec le compte GitHub piraté, un tag non signé est refusé. MAJ_SIGNATURE=non coupe ce contrôle
  (copie modifiée de l'appli, qui n'a pas la clé de l'auteur).
"""
import hmac
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEPOT_GITHUB = os.environ.get("MAJ_DEPOT", "tchangy-studio/SonoWalk")
DOSSIER = os.environ.get("MAJ_DOSSIER", "/installation")          # dossier de l'installation (docker-compose.yml + .env)
SECRET_FICHIER = os.environ.get("MAJ_SECRET", "/data/maj_secret")
SANTE = os.environ.get("MAJ_SANTE", "http://sonowalk/api/profils")   # la page complète, à travers le serveur web
SIGNATAIRES = os.environ.get("SIGNATAIRES", "/signataires")
SERVICES = ["sonowalk-api", "sonowalk"]                             # la mise à jour de ce service-ci vient en dernier
INTERVALLE = 6 * 3600
NAVIDROME = "0.66.0"                                                # le même que dans docker-compose.yml (vérifié par les tests)
PING_NAVIDROME = os.environ.get("MAJ_PING_NAVIDROME", "http://navidrome:4533/ping")
LIGNE_NAVIDROME = re.compile(r"^(\s*image:\s*[\"']?(?:docker\.io/)?deluan/navidrome:)(\d+\.\d+\.\d+)([\"']?\s*(?:#.*)?)$", re.M)
UA = {"User-Agent": "SonoWalk-maj (Tchangy Studio)", "Accept": "application/vnd.github+json"}

ETAT = {"en_cours": False, "etape": None, "journal": [], "resultat": None, "fin": None, "navidrome": None}
CACHE = {"t": 0.0, "res": None}
VERROU = threading.Lock()


# ---------------------------------------------------------------- versions
def num(v: str) -> tuple:
    v = (v or "").strip().lstrip("v")
    if not re.fullmatch(r"\d+(\.\d+){0,3}", v):
        return ()
    return tuple(int(x) for x in v.split("."))


def lire_env() -> dict:
    d = {}
    try:
        for l in open(os.path.join(DOSSIER, ".env"), encoding="utf-8"):
            if "=" in l and not l.lstrip().startswith("#"):
                k, v = l.rstrip("\n").split("=", 1)
                d[k.strip()] = v
    except OSError:
        pass
    return d


def ecrire_version(v: str) -> None:
    """SONOWALK_VERSION dans .env (le reste du fichier ne bouge pas)."""
    chemin = os.path.join(DOSSIER, ".env")
    try:
        lignes = open(chemin, encoding="utf-8").read().splitlines()
    except OSError:
        lignes = []
    lignes = [l for l in lignes if not l.startswith("SONOWALK_VERSION=")] + [f"SONOWALK_VERSION={v}"]
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:
        f.write("\n".join(lignes) + "\n")
    os.replace(chemin + ".tmp", chemin)


def version_installee() -> str:
    v = lire_env().get("SONOWALK_VERSION", "").strip()
    if num(v):
        return v
    # « latest » : la version est écrite dans l'image elle-même (étiquette posée par GitHub Actions)
    code, s = sh("docker", "inspect", "-f", '{{ index .Config.Labels "org.opencontainers.image.version" }}', "sonowalk-sonowalk-api-1")
    return s.strip() if code == 0 and num(s.strip()) else "0.0.0"


# ---------------------------------------------------------------- GitHub
def _json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read())


def derniere_version() -> dict | None:
    """Le tag vX.Y.Z le plus récent : {version, sha (objet tag), message}."""
    tags = _json(f"https://api.github.com/repos/{DEPOT_GITHUB}/tags?per_page=100")
    meilleurs = sorted((t for t in tags if num(t.get("name", ""))), key=lambda t: num(t["name"]), reverse=True)
    if not meilleurs:
        return None
    nom = meilleurs[0]["name"]
    ref = _json(f"https://api.github.com/repos/{DEPOT_GITHUB}/git/ref/tags/{nom}")
    obj = ref.get("object") or {}
    res = {"version": nom.lstrip("v"), "tag": nom, "sha": obj.get("sha"), "type": obj.get("type"), "message": ""}
    if obj.get("type") == "tag":
        t = _json(f"https://api.github.com/repos/{DEPOT_GITHUB}/git/tags/{obj['sha']}")
        res["message"] = (t.get("message") or "").split("-----BEGIN")[0].strip()
        v = t.get("verification") or {}
        res["payload"], res["signature"] = v.get("payload") or "", v.get("signature") or ""
    return res


def signature_ok(payload: str, signature: str, signataires: str = None) -> tuple[bool, str]:
    """Vérifie la signature SSH d'un tag git (payload = l'objet tag sans sa signature) avec les clés figées."""
    signataires = signataires or SIGNATAIRES
    if os.environ.get("MAJ_SIGNATURE", "oui").strip().lower() == "non":
        return True, "contrôle de signature coupé (MAJ_SIGNATURE=non)"
    if not payload or "BEGIN SSH SIGNATURE" not in (signature or ""):
        return False, "version non signée"
    if not os.path.exists(signataires):
        return False, "aucune clé de signature connue"
    with tempfile.NamedTemporaryFile("w", suffix=".sig", delete=False) as f:
        f.write(signature)
        sig = f.name
    try:
        for ligne in open(signataires, encoding="utf-8"):
            if not ligne.strip() or ligne.startswith("#"):
                continue
            ident = ligne.split()[0]
            p = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", signataires, "-I", ident, "-n", "git", "-s", sig],
                               input=payload.encode(), capture_output=True, timeout=20)
            if p.returncode == 0:
                return True, f"signée par {ident}"
        return False, "signature inconnue"
    finally:
        os.unlink(sig)


def verifier(force: bool = False) -> dict:
    with VERROU:
        if not force and CACHE["res"] and time.time() - CACHE["t"] < INTERVALLE:
            return CACHE["res"]
    installee = version_installee()
    res = {"installee": installee, "disponible": None, "nouvelle": False, "message": "", "signee": None, "erreur": None, "le": int(time.time())}
    try:
        d = derniere_version()
        if d:
            ok, detail = signature_ok(d.get("payload", ""), d.get("signature", ""))
            res.update(disponible=d["version"], message=d["message"], signee=ok, signature=detail,
                       nouvelle=ok and num(d["version"]) > num(installee))
    except Exception as e:  # noqa: BLE001 — GitHub injoignable : on réessaiera
        res["erreur"] = f"{type(e).__name__}: {e}"[:200]
    with VERROU:
        CACHE.update(t=time.time(), res=res)
    return res


# ---------------------------------------------------------------- mise à jour
def sh(*cmd, timeout=900):
    try:
        p = subprocess.run(cmd, cwd=DOSSIER, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except Exception as e:  # noqa: BLE001
        return 1, str(e)


def compose(*args, timeout=900):
    return sh("docker", "compose", "--project-directory", DOSSIER, *args, timeout=timeout)


def dossier_hote() -> str | None:
    """Le vrai dossier de l'installation sur la machine (ici il s'appelle /installation). Docker résout « . » du
    docker-compose.yml depuis le dossier donné : sans le vrai chemin, ce service serait recréé avec un dossier vide."""
    code, s = sh("docker", "inspect", "-f", '{{range .Mounts}}{{if eq .Destination "/installation"}}{{.Source}}{{end}}{{end}}', socket.gethostname())
    chemin = s.strip() if code == 0 else ""
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", chemin)                   # Docker Desktop sous Windows
    if m:
        chemin = f"/run/desktop/mnt/host/{m.group(1).lower()}/" + m.group(2).replace("\\", "/")
    return chemin if chemin.startswith("/") and chemin != "/installation" else None


def relais(*args, image: str, attendre: bool = True) -> tuple[int, str]:
    """« docker compose … » lancé depuis un conteneur à part, avec le vrai chemin de l'installation. Il survit au
    remplacement de ce service (lancé d'ici, compose mourait avec lui et le laissait arrêté : corrigé en 0.3.8)."""
    hote = dossier_hote()
    if not hote:
        return 1, "dossier de l'installation introuvable"
    return sh("docker", "run", "--rm", *([] if attendre else ["-d"]), "-v", "/var/run/docker.sock:/var/run/docker.sock",
              "-v", f"{hote}:{hote}", "-w", hote, "--entrypoint", "docker", image, "compose", "--project-directory", hote, *args)


def mon_image() -> str:
    code, s = sh("docker", "inspect", "-f", "{{.Config.Image}}", socket.gethostname())
    return s.strip() if code == 0 else ""


def noter(t: str) -> None:
    ETAT["journal"].append(f"{time.strftime('%H:%M:%S')} {t}")
    ETAT["etape"] = t


def repond(essais: int = 45) -> bool:
    for _ in range(essais):
        try:
            with urllib.request.urlopen(SANTE, timeout=5) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2)
    return False


def mettre_a_jour(cible: str) -> None:
    avant = version_installee()
    try:
        noter(f"Téléchargement de SonoWalk {cible}…")
        ecrire_version(cible)
        code, s = compose("pull", "-q", *SERVICES)
        if code:
            raise RuntimeError(f"téléchargement impossible : {s[-300:]}")
        noter("Redémarrage…")
        code, s = compose("up", "-d", "--no-deps", *SERVICES)
        if code:
            raise RuntimeError(f"redémarrage impossible : {s[-300:]}")
        noter("Vérification…")
        if not repond():
            raise RuntimeError("la nouvelle version ne répond pas")
        ETAT["resultat"] = {"ok": True, "version": cible, "avant": avant}
        noter(f"SonoWalk {cible} installé.")
    except Exception as e:  # noqa: BLE001
        noter(f"Échec : {e}. Retour à la version {avant}…")
        ecrire_version(avant)
        compose("up", "-d", "--no-deps", *SERVICES)
        ETAT["resultat"] = {"ok": False, "erreur": str(e)[:300], "version": avant}
        noter(f"Version {avant} remise." if repond(20) else "Attention : SonoWalk ne répond plus, voir « docker compose logs ».")
    finally:
        ETAT.update(en_cours=False, fin=int(time.time()))
        with VERROU:
            CACHE["t"] = 0
    if ETAT["resultat"] and ETAT["resultat"].get("ok"):
        # ce service-ci en dernier : docker le remplace, ce processus s'arrête ici
        noter("Mise à jour du service de mise à jour…")
        compose("pull", "-q", "sonowalk-maj")
        code, s = relais("up", "-d", "--no-deps", "sonowalk-maj", image=mon_image(), attendre=False)
        if code:
            print("remplacement du service impossible :", s[-300:], flush=True)


# ---------------------------------------------------------------- Navidrome (0.3.8)
def fichier_compose() -> str | None:
    for nom in ("docker-compose.yml", "docker-compose.yaml", "compose.yaml", "compose.yml"):
        if os.path.isfile(os.path.join(DOSSIER, nom)):
            return os.path.join(DOSSIER, nom)
    return None


def navidrome_ecrit(texte: str) -> str | None:
    """Version de Navidrome écrite dans le docker-compose.yml. None : autre image, « latest »… réglé par l'utilisateur."""
    m = LIGNE_NAVIDROME.findall(texte)
    return m[0][1] if len(m) == 1 else None


def reecrire(chemin: str, texte: str) -> None:
    """Sur place (pas de fichier remplacé) : le propriétaire et les droits ne bougent pas."""
    with open(chemin, "r+", encoding="utf-8", newline="") as f:
        f.seek(0)
        f.write(texte)
        f.truncate()


def conteneur(service: str) -> str:
    code, projet = sh("docker", "inspect", "-f", '{{ index .Config.Labels "com.docker.compose.project" }}', socket.gethostname())
    code, s = sh("docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={projet.strip()}",
                 "--filter", f"label=com.docker.compose.service={service}")
    return s.split()[0] if code == 0 and s.split() else ""


def donnees_navidrome(cid: str) -> str:
    """Le volume (ou le dossier) monté sur /data."""
    code, s = sh("docker", "inspect", "-f", '{{range .Mounts}}{{if eq .Destination "/data"}}{{if .Name}}{{.Name}}{{else}}{{.Source}}{{end}}{{end}}{{end}}', cid)
    return s.strip() if code == 0 else ""


def copier(de: str, vers: str, image: str) -> tuple[int, str]:
    """La base et les réglages, sans le cache (pochettes, conversions : il se refait tout seul)."""
    return sh("docker", "run", "--rm", "--network", "none", "-v", f"{de}:/de:ro", "-v", f"{vers}:/vers", "--entrypoint", "sh", image, "-c",
              "set -e; rm -f /vers/navidrome.db*; cd /de; for f in * .[!.]*; do [ -e \"$f\" ] || continue; [ \"$f\" = cache ] || cp -a \"$f\" /vers/; done; "
              "test -s /vers/navidrome.db; sync")


def navidrome_repond(essais: int = 150) -> bool:
    for _ in range(essais):                                         # la conversion de la base peut prendre du temps
        try:
            with urllib.request.urlopen(PING_NAVIDROME, timeout=5) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2)
    return False


def navidrome_a_faire() -> tuple[str, str, str] | None:
    """(fichier, texte, version écrite) s'il faut mettre Navidrome à jour. Un essai raté n'est pas recommencé en boucle."""
    f = fichier_compose()
    if not f:
        return None
    texte = open(f, encoding="utf-8", newline="").read()
    v = navidrome_ecrit(texte)
    ETAT["navidrome"] = {"installe": v, "voulu": NAVIDROME, "ok": bool(v) and num(v) >= num(NAVIDROME)}
    if not v or num(v) >= num(NAVIDROME):
        return None
    if os.path.exists(os.path.join(DOSSIER, f".navidrome-{NAVIDROME}-echec")):
        ETAT["navidrome"]["erreur"] = "mise à jour de Navidrome déjà ratée : voir le mode d'emploi pour la faire à la main"
        return None
    return f, texte, v


def mettre_navidrome_a_jour() -> bool | None:
    a = navidrome_a_faire()
    if not a:
        return None
    fichier, texte, avant = a
    with VERROU:
        if ETAT["en_cours"]:
            return None
        ETAT.update(en_cours=True, journal=[], resultat=None, fin=None)
    image, moi = f"deluan/navidrome:{NAVIDROME}", mon_image()
    cid, arrete, copie = conteneur("navidrome"), False, ""
    try:
        if not cid or not dossier_hote():
            raise RuntimeError("installation non reconnue")
        noter(f"Téléchargement de Navidrome {NAVIDROME}…")
        code, s = sh("docker", "pull", "-q", image)
        if code:
            ETAT["navidrome"]["erreur"] = "téléchargement impossible, nouvel essai plus tard"
            noter(f"Navidrome : téléchargement impossible ({s[-200:]})")
            return False                                            # rien n'a bougé : on réessaiera
        donnees = donnees_navidrome(cid)
        if not donnees:
            raise RuntimeError("données de Navidrome introuvables")
        noter("Copie de sécurité de Navidrome…")
        arrete = True
        sh("docker", "stop", "-t", "30", cid)
        copie = f"sonowalk-navidrome-sauvegarde-{avant}"
        code, s = copier(donnees, copie, moi)
        if code:
            copie = ""
            raise RuntimeError(f"copie de sécurité impossible : {s[-200:]}")
        shutil.copyfile(fichier, fichier + f".avant-navidrome-{NAVIDROME}")
        reecrire(fichier, LIGNE_NAVIDROME.sub(lambda m: m.group(1) + NAVIDROME + m.group(3), texte))
        noter(f"Démarrage de Navidrome {NAVIDROME}…")
        code, s = relais("up", "-d", "--no-deps", "navidrome", image=moi)
        if code:
            raise RuntimeError(f"démarrage impossible : {s[-300:]}")
        if not navidrome_repond():
            raise RuntimeError("le nouveau Navidrome ne répond pas")
        sh("docker", "restart", "-t", "5", conteneur("sonowalk"))      # le serveur web garde l'adresse de l'ancien conteneur
        if not repond():
            raise RuntimeError("SonoWalk ne répond plus avec le nouveau Navidrome")
        ETAT["navidrome"].update(installe=NAVIDROME, ok=True, sauvegarde=copie)
        ETAT["resultat"] = {"ok": True, "version": version_installee(), "navidrome": NAVIDROME, "avant": avant}
        noter(f"Navidrome {NAVIDROME} installé (l'ancienne base est gardée dans le volume {copie}).")
        return True
    except Exception as e:  # noqa: BLE001
        noter(f"Navidrome : échec ({e}). Retour à la version {avant}…")
        if arrete:
            reecrire(fichier, texte)
            c = conteneur("navidrome")
            if c:
                sh("docker", "stop", "-t", "30", c)
            if copie:                                               # la base a pu être convertie : on remet la copie
                copier(copie, donnees_navidrome(c or cid) or donnees, moi)
            relais("up", "-d", "--no-deps", "navidrome", image=moi)
            navidrome_repond(60)
            sh("docker", "restart", "-t", "5", conteneur("sonowalk"))
        try:
            open(os.path.join(DOSSIER, f".navidrome-{NAVIDROME}-echec"), "w", encoding="utf-8").write(f"{e}\n")
        except OSError:
            pass
        ETAT["navidrome"].update(ok=False, erreur=str(e)[:300])
        ETAT["resultat"] = {"ok": False, "erreur": f"Navidrome : {e}"[:300], "version": version_installee()}
        noter(f"Navidrome {avant} remis." if repond(30) else "Attention : SonoWalk ne répond plus, voir « docker compose logs ».")
        return False
    finally:
        ETAT.update(en_cours=False, fin=int(time.time()))


def veille() -> None:
    """Au démarrage de ce service (donc juste après une mise à jour), puis toutes les 6 heures."""
    verifier(force=True)
    time.sleep(5)
    while True:
        try:
            mettre_navidrome_a_jour()
        except Exception as e:  # noqa: BLE001
            print("navidrome :", e, flush=True)
        time.sleep(INTERVALLE)


# ---------------------------------------------------------------- HTTP (réseau interne Docker seulement)
def secret() -> str:
    try:
        return open(SECRET_FICHIER, encoding="utf-8").read().strip()
    except OSError:
        return ""


class Gestion(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _rep(self, code: int, corps: dict):
        b = json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _autorise(self) -> bool:
        s = secret()
        return bool(s) and hmac.compare_digest(self.headers.get("X-Secret", ""), s)

    def do_GET(self):
        if not self._autorise():
            return self._rep(403, {"erreur": "refusé"})
        if self.path.startswith("/etat"):
            return self._rep(200, {**verifier("force" in self.path), "maj": ETAT})
        self._rep(404, {})

    def do_POST(self):
        if not self._autorise():
            return self._rep(403, {"erreur": "refusé"})
        if self.path != "/lancer":
            return self._rep(404, {})
        v = verifier(force=True)
        if not v.get("nouvelle"):
            return self._rep(409, {"erreur": "aucune nouvelle version signée", **v})
        with VERROU:
            if ETAT["en_cours"]:
                return self._rep(409, {"erreur": "mise à jour déjà en cours"})
            ETAT.update(en_cours=True, journal=[], resultat=None, fin=None)
        threading.Thread(target=mettre_a_jour, args=(v["disponible"],), daemon=True).start()
        self._rep(202, {"lance": v["disponible"]})


def main():
    signal.signal(signal.SIGTERM, lambda *a: os._exit(0))              # arrêt immédiat (sinon Docker attend 10 s)
    threading.Thread(target=veille, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("MAJ_PORT", "8097"))), Gestion).serve_forever()


if __name__ == "__main__":
    main()
