"""SonoWalk — serveur des profils (derrière nginx, sous /api/).

Les profils, codes et préférences sont gardés ici, pas dans le navigateur : un profil ajouté une fois
se retrouve sur tous les appareils. Chaque profil a son compte Navidrome, créé automatiquement.
"""
import ipaddress
import json
import os
import secrets
import pathlib
import re
import urllib.parse
import urllib.request
import logging
import threading

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from . import diffusion as df
from . import pochettes as po
from . import paroles as pa
from . import manquants as mq
from . import traduction as tr
from . import upgrade as up
from . import navidrome as nd
from . import profils as pf
from . import passkeys as pk
from . import radios as ra
from . import bibliotheque as bi
from . import egalise as eg
from . import spectre as sp
from . import import_playlists as ip
from . import ecoutes as ec

log = logging.getLogger("sonowalk")
# nos messages d'information (reprises de diffusion, égaliseur, radios) vont dans le journal du conteneur
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s : %(message)s", datefmt="%H:%M:%S")
app = FastAPI(title="SonoWalk", docs_url=None, redoc_url=None, openapi_url=None)
COOKIE, COOKIE_GERER = "sw_session", "sw_gerer"
_verrou_comptes = threading.Lock()
_recherches_photos = threading.BoundedSemaphore(6)
_CGNAT = ipaddress.ip_network("100.64.0.0/10")      # Tailscale et consorts


def _ip_locale(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip.strip())
    except ValueError:
        return False
    a = getattr(a, "ipv4_mapped", None) or a
    return a.is_private or a.is_loopback or a.is_link_local or (a.version == 4 and a in _CGNAT)


def _client_local(request: Request) -> bool:
    """Requête venue du réseau de la maison ? L'appelant direct doit être local ; derrière nginx (local), on regarde aussi
    la dernière adresse ajoutée à X-Forwarded-For (celle que nginx a vue, pas une valeur posée par le client)."""
    pair = request.client.host if request.client else ""
    if not _ip_locale(pair):
        return False
    chaine = [x for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    return not chaine or _ip_locale(chaine[-1])


@app.middleware("http")
async def _reseau_local_seulement(request: Request, suite):
    # audit sécurité du 03/12 : l'appli de la télé et l'installation d'un serveur neuf ne s'utilisent que depuis la maison,
    # même si le serveur est publié sur Internet
    chemin = request.url.path
    if (chemin.startswith("/api/recepteur/") or chemin == "/api/installation") and not _client_local(request):
        return JSONResponse({"detail": "Réservé au réseau de la maison."}, status_code=403)
    return await suite(request)


@app.on_event("startup")
async def _demarrage():
    # 28/11 : avec 40 fils (réglage par défaut), la liste des artistes du téléphone (une photo cherchée sur Internet par
    # artiste) prenait tous les fils ; le flux du Player, servi lui aussi par des fils, s'est arrêté net (« Media error »).
    import anyio
    anyio.to_thread.current_default_thread_limiter().total_tokens = 200
    pf.initialiser()
    ec.initialiser()
    mq.initialiser()
    ra.initialiser()
    _secret_maj()


# ---------------------------------------------------------------- outils
def _poser_cookie(rep: Response, nom: str, jeton: str, duree: int) -> None:
    rep.set_cookie(nom, jeton, max_age=duree, httponly=True, samesite="lax", path="/")


def joueur(request: Request) -> dict:
    p = pf.session(request.cookies.get(COOKIE))
    if not p:
        raise HTTPException(401, "Choisis d'abord ton profil.")
    return p


def adulte_gerer(request: Request) -> dict:
    p = pf.session(request.cookies.get(COOKIE_GERER), gerer=True)
    if not p:
        raise HTTPException(401, "Code d'un adulte nécessaire pour gérer.")
    return p


def _erreur(e: Exception):
    if isinstance(e, pf.ErreurCode):
        return JSONResponse({"detail": str(e), "attente": e.attente}, status_code=403)
    if isinstance(e, PermissionError):
        return JSONResponse({"detail": str(e)}, status_code=409)
    if isinstance(e, nd.AdminRequis):
        return JSONResponse({"detail": str(e), "admin_requis": True}, status_code=428)
    if isinstance(e, nd.ErreurNavidrome):
        return JSONResponse({"detail": str(e)}, status_code=502)
    return JSONResponse({"detail": str(e)}, status_code=400)


def _service() -> dict:
    brut = pf.reglage("navidrome_service")
    if not brut:
        raise nd.ErreurNavidrome("Le compte de service Navidrome n'est pas configuré (installation incomplète).")
    return json.loads(brut)


def _creer_comptes_manquants() -> list[str]:
    """Crée un compte Navidrome pour chaque profil qui n'en a pas encore. Renvoie les erreurs éventuelles."""
    erreurs = []
    with _verrou_comptes:
        manquants = pf.sans_compte()
        if not manquants:
            return erreurs
        svc = _service()
        jeton = nd.connexion(svc["utilisateur"], svc["mot_de_passe"])
        for p in manquants:
            try:
                c = nd.creer_utilisateur(jeton, p["nom"])
                pf.lier_compte(p["id"], c["id"], c["utilisateur"], c["mot_de_passe"])
            except nd.ErreurNavidrome as e:
                erreurs.append(f"{p['nom']} : {e}")
    return erreurs


def _subsonic(pid: str) -> dict:
    c = pf.compte(pid)
    if not c:
        _creer_comptes_manquants()
        c = pf.compte(pid)
    if not c:
        raise nd.ErreurNavidrome("Ce profil n'a pas encore de compte Navidrome.")
    return {"utilisateur": c["utilisateur"], **nd.jeton_subsonic(c["mot_de_passe"])}


# ---------------------------------------------------------------- mise à jour en un clic (installation neuve, 19/12/2026)
# Le service sonowalk-maj (deploy/installation) fait le travail ; on lui parle avec un secret partagé dans /data.
MAJ_URL = os.environ.get("SONOWALK_MAJ", "").rstrip("/")


def _secret_maj() -> str:
    if not MAJ_URL:
        return ""
    import secrets as _s
    f = pf.DATA / "maj_secret"
    if not f.exists():
        f.write_text(_s.token_urlsafe(32))
    return f.read_text().strip()


def _maj(methode: str, chemin: str) -> tuple[int, dict]:
    req = urllib.request.Request(f"{MAJ_URL}{chemin}", method=methode, data=b"" if methode == "POST" else None,
                                 headers={"X-Secret": _secret_maj()})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


@app.get("/api/gerer/maj")
def gerer_maj(forcer: int = 0, p: dict = Depends(adulte_gerer)):
    """Y a-t-il une version plus récente ? (installation neuve seulement ; à la maison, SonoWalk est construit sur place)"""
    if not MAJ_URL:
        return {"geree": False}
    try:
        code, d = _maj("GET", "/etat?force" if forcer else "/etat")
    except Exception as e:  # noqa: BLE001
        return {"geree": True, "erreur": f"service de mise à jour injoignable ({type(e).__name__})"}
    return {"geree": True, **d} if code == 200 else {"geree": True, "erreur": d.get("erreur") or f"erreur {code}"}


@app.post("/api/gerer/maj")
def gerer_maj_lancer(p: dict = Depends(adulte_gerer)):
    if not MAJ_URL:
        raise HTTPException(404, "Mise à jour en un clic non disponible sur cette installation.")
    code, d = _maj("POST", "/lancer")
    if code != 202:
        raise HTTPException(409, d.get("erreur") or "Mise à jour impossible.")
    return d


# ---------------------------------------------------------------- profils et connexion
@app.get("/api/profils")
def profils_publics():
    avec = pk.profils_avec_cle()
    liste = pf.liste()
    for p in liste:
        p["empreinte"] = p["type"] == "parent" and p["id"] in avec
    return {"installe": pf.installe(), "profils": liste}


@app.post("/api/installation")
def installation(response: Response, corps: dict = Body(...)):
    """Premier adulte + compte de service Navidrome (créé avec le compte admin de la maison, qui n'est pas gardé)."""
    if pf.installe():
        return _erreur(PermissionError("SonoWalk est déjà installé."))
    try:
        pf._pin_valide(corps.get("pin"))
        if not str(corps.get("nom") or "").strip():
            raise ValueError("Indique un prénom.")
        if not pf.reglage("navidrome_service"):
            if corps.get("nd_utilisateur"):          # Navidrome déjà là, avec son administrateur
                svc = nd.creer_service(str(corps.get("nd_utilisateur") or ""), str(corps.get("nd_mot_de_passe") or ""))
            else:                                    # installation neuve : SonoWalk crée l'administrateur lui-même
                adm = nd.premier_admin()
                pf.definir_reglage("navidrome_admin", json.dumps({"utilisateur": adm["utilisateur"], "mot_de_passe": adm["mot_de_passe"]}))
                svc = nd.creer_utilisateur(adm["jeton"], "SonoWalk (service)", admin=True, identifiant=f"sonowalk-service-{secrets.token_hex(2)}")
            pf.definir_reglage("navidrome_service", json.dumps(svc))
        profil, cle, jeton = pf.installer(corps.get("nom"), corps.get("pin"), corps.get("couleur"))
        erreurs = _creer_comptes_manquants()
    except (ValueError, PermissionError, nd.ErreurNavidrome) as e:
        return _erreur(e)
    _poser_cookie(response, COOKIE_GERER, jeton, pf.DUREE_GERER)
    return {"profil": profil, "cle_secours": cle, "erreurs": erreurs}


@app.post("/api/connexion")
def connexion(response: Response, corps: dict = Body(...)):
    try:
        profil, jeton = pf.connecter(str(corps.get("profil")), corps.get("pin"), corps.get("code_image"))
        sub = _subsonic(profil["id"])
    except (pf.ErreurCode, ValueError, nd.ErreurNavidrome) as e:
        return _erreur(e)
    _poser_cookie(response, COOKIE, jeton, pf.DUREE_SESSION)
    return {"profil": profil, "subsonic": sub}


@app.get("/api/moi")
def moi(p: dict = Depends(joueur)):
    try:
        return {"profil": p, "subsonic": _subsonic(p["id"])}
    except nd.ErreurNavidrome as e:
        return _erreur(e)


@app.post("/api/deconnexion")
def deconnexion(request: Request, response: Response):
    pf.fermer_session(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/moi/reprise")
def reprise_lire(p: dict = Depends(joueur)):
    """Où en est la lecture de ce profil, sur son dernier appareil (pour « reprendre ici »)."""
    return JSONResponse(pf.reprise(p["id"]), headers={"Cache-Control": "no-store"})


@app.put("/api/moi/reprise")
def reprise_garder(corps: dict = Body(...), p: dict = Depends(joueur)):
    try:
        return pf.garder_reprise(p["id"], corps)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/moi/preferences")
def preferences(corps: dict = Body(...), p: dict = Depends(joueur)):
    profil = pf.preferences(p["id"], corps.get("theme"), corps.get("skin"), corps.get("egaliseur"))
    if corps.get("egaliseur") is not None:
        _reprendre_diffusion(profil)
        df.egaliseur_change(p["id"], profil.get("egaliseur"))      # appliqué aussi à la diffusion en cours
    if corps.get("skin"):
        s = df._sessions.get(p["id"])
        if s and hasattr(s.pilote, "changer_skin"):
            try:
                s.pilote.changer_skin(profil.get("skin") or "retro-99")     # la télé suit le skin du téléphone
                s.cible["skin"] = profil.get("skin") or "retro-99"
            except Exception:  # noqa: BLE001
                log.exception("skin vers l'appareil")
    return {"profil": profil}


# ---------------------------------------------------------------- skins importés (fichier .zip SonoWalk, 28/11)
# Un .zip avec skin.json + skin.css (+ images, polices) : rangé dans /data/skins/<id>, visible par tous les profils.
# Le CSS ne doit toucher qu'au lecteur : chaque règle est préfixée par .lecteur[data-skin="<id>"] si elle ne l'est pas,
# pas d'@import ni d'adresse extérieure (le skin s'affiche aussi hors de la maison, sans rien charger d'ailleurs).
import io as _io
import os
import time
import zipfile as _zip
from pathlib import Path as _Path
_SKINS_IMPORTES = _Path(os.environ.get("SONOWALK_DATA", "/data")) / "skins"
_TYPES_SKIN = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
               ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf", ".css": "text/css",
               ".json": "application/json", ".bmp": "image/bmp", ".txt": "text/plain", ".cur": "application/octet-stream"}


def _css_decode(css: str) -> str:
    """Le CSS tel que le navigateur le lira : échappements (\\68ttps, \\@import…) décodés, pour que le contrôle ne soit pas contourné."""
    def hexa(m):
        n = int(m.group(1), 16)
        return chr(n) if 0 < n <= 0x10FFFF else "\ufffd"
    css = re.sub(r"\\([0-9a-fA-F]{1,6})[ \t\r\n\f]?", hexa, css)
    return re.sub(r"\\(.)", r"\1", css, flags=re.S)


def _css_skin_sur(css: str, sid: str, ancien: str) -> str:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    lu = _css_decode(css)      # images intégrées (data:image/…, SVG compris) : autorisées, on ne contrôle pas leur contenu
    lu = re.sub(r"url\(\s*\"\s*data:image/[^\"]*\"\s*\)", "url(data:image)", lu, flags=re.I)
    lu = re.sub(r"url\(\s*'\s*data:image/[^']*'\s*\)", "url(data:image)", lu, flags=re.I)
    lu = re.sub(r"url\(\s*data:image/[^)]*\)", "url(data:image)", lu, flags=re.I)
    if re.search(r"@import|expression\s*\(|javascript:|behavior\s*:|-moz-binding", lu, re.I):
        raise ValueError("Le CSS du skin contient @import ou du script : refusé.")
    if re.search(r"https?:|(^|[\s(\'\",])//|data:(?!image)", lu, re.I):
        raise ValueError("Le CSS du skin va chercher des fichiers ailleurs : tout doit être dans le .zip.")
    if ancien:
        css = css.replace(f'data-skin="{ancien}"', f'data-skin="{sid}"').replace(f"data-skin='{ancien}'", f'data-skin="{sid}"')
    cible = f'.lecteur[data-skin="{sid}"]'
    sortie, i = [], 0
    # préfixe chaque sélecteur hors @font-face / @keyframes / @media (dont on préfixe l'intérieur)
    def prefixer(bloc: str) -> str:
        res, pos = [], 0
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", bloc):
            sels, corps = m.group(1).strip(), m.group(2)
            if sels.startswith("@font-face") or re.fullmatch(r"(from|to|\d+%)(\s*,\s*(from|to|\d+%))*", sels):
                res.append(f"{sels}{{{corps}}}")
                continue
            liste = []
            for sel in sels.split(","):
                sel = sel.strip()
                if not sel:
                    continue
                if f'data-skin="{sid}"' in sel:
                    liste.append(sel)
                elif sel.startswith(".lecteur"):
                    liste.append(cible + sel[len(".lecteur"):])
                else:
                    liste.append(f"{cible} {sel}")
            res.append(f"{', '.join(liste)}{{{corps}}}")
        return "\n".join(res)
    pos = 0
    for m in re.finditer(r"@(media|supports|keyframes|-webkit-keyframes)[^{]*\{((?:[^{}]*\{[^{}]*\})*[^{}]*)\}", css):
        sortie.append(prefixer(css[pos:m.start()]))
        tete = css[m.start():css.index("{", m.start())]
        interieur = m.group(2) if m.group(1).endswith("keyframes") else prefixer(m.group(2))
        sortie.append(f"{tete}{{{interieur}}}")
        pos = m.end()
    sortie.append(prefixer(css[pos:]))
    return "\n".join(x for x in sortie if x.strip())


@app.post("/api/skins/importer")
async def skins_importer(request: Request, p: dict = Depends(joueur)):
    brut = await request.body()
    if len(brut) > 8 * 1024 * 1024:
        raise HTTPException(413, "Fichier trop gros (8 Mo au plus).")
    try:
        z = _zip.ZipFile(_io.BytesIO(brut))
    except _zip.BadZipFile:
        raise HTTPException(400, "Ce n'est pas un fichier .zip.")
    noms = [n for n in z.namelist() if not n.endswith("/")]
    racine = ""
    jsons = [n for n in noms if n.rsplit("/", 1)[-1] == "skin.json"]
    if not jsons:
        if any(n.lower().endswith("main.bmp") for n in noms):
            raise HTTPException(400, "C'est un skin Winamp (.wsz) : son import arrive bientôt.")
        raise HTTPException(400, "skin.json introuvable dans le .zip.")
    racine = jsons[0][: -len("skin.json")]
    try:
        info = json.loads(z.read(jsons[0]).decode("utf-8"))
    except ValueError:
        raise HTTPException(400, "skin.json illisible.")
    ancien = str(info.get("id") or "")
    base = re.sub(r"[^a-z0-9-]+", "-", (ancien or str(info.get("nom") or "skin")).lower()).strip("-")[:30] or "skin"
    sid = f"imp-{base}"
    dossier = _SKINS_IMPORTES / sid
    if dossier.exists() and json.loads((dossier / "skin.json").read_text()).get("importe_par") not in (p["id"], None) and p.get("type") != "parent":
        raise HTTPException(409, "Un skin de ce nom existe déjà (importé par quelqu'un d'autre).")
    fichiers = {}
    for n in noms:
        if not n.startswith(racine):
            continue
        rel = n[len(racine):]
        if ".." in rel or rel.startswith("/") or _Path(rel).suffix.lower() not in _TYPES_SKIN:
            continue
        if not re.fullmatch(r"[\w .()/-]{1,120}", rel):     # pas de guillemets ni de balises dans un nom de fichier
            continue
        fichiers[rel] = z.read(n)
    css_nom = str(info.get("css") or "skin.css")
    try:
        css = _css_skin_sur(fichiers.get(css_nom, b"").decode("utf-8", "replace"), sid, ancien)
    except ValueError as e:
        raise HTTPException(400, str(e))
    import shutil
    if dossier.exists():
        shutil.rmtree(dossier)
    dossier.mkdir(parents=True)
    for rel, data in fichiers.items():
        if rel in ("skin.json", css_nom):
            continue
        f = dossier / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    (dossier / "skin.css").write_text(css, encoding="utf-8")
    polices = [u for u in (info.get("polices") or []) if isinstance(u, str) and u.startswith("https://fonts.googleapis.com/")]
    fiche = {"id": sid, "nom": str(info.get("nom") or base)[:40], "description": str(info.get("description") or "Skin importé")[:200],
             "auteur": str(info.get("auteur") or "")[:60], "version": str(info.get("version") or "1"), "polices": polices,
             "css": "skin.css", "apercu": info.get("apercu") if info.get("apercu") in fichiers else None,
             "importe_par": p["id"], "importe_le": time.strftime("%Y-%m-%d %H:%M")}
    (dossier / "skin.json").write_text(json.dumps(fiche, ensure_ascii=False), encoding="utf-8")
    log.info("skin importé : %s par %s", sid, p["nom"])
    return {"skin": {**fiche, "base": f"/api/skins/{sid}/"}}


@app.get("/api/skins/importes")
def skins_importes(p: dict = Depends(joueur)):
    liste = bq.liste()          # skins de la boutique apportés par l'appli Android d'un parent : pour toute la famille
    if _SKINS_IMPORTES.exists():
        for d in sorted(_SKINS_IMPORTES.iterdir()):
            try:
                f = json.loads((d / "skin.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            liste.append({**f, "base": f"/api/skins/{d.name}/"})
    return {"skins": liste}


# ---------------------------------------------------------------- skins de la boutique (03/12)
# Achetés dans l'appli Android avec le compte Google du parent ; l'appli les apporte ici quand un profil adulte s'y
# connecte. Rangés chiffrés (une clé par skin) et servis seulement aux profils connectés. Voir app/boutique.py.
from . import boutique as bq
bq.initialiser()


@app.get("/api/skins/boutique")
def skins_boutique(p: dict = Depends(joueur)):
    return {"ids": bq.ids()}


@app.post("/api/skins/boutique")
def skins_boutique_recevoir(corps: dict = Body(...), p: dict = Depends(joueur)):
    import base64
    if p.get("type") != "parent":
        raise HTTPException(403, "Seul un profil adulte apporte les skins achetés.")
    sid = str(corps.get("id") or "")
    if not bq.ID_VALIDE.fullmatch(sid):
        raise HTTPException(400, "Identifiant de skin invalide.")
    fichiers, total = {}, 0
    for rel, b64 in (corps.get("fichiers") or {}).items():
        rel = str(rel)
        if ".." in rel or rel.startswith("/") or _Path(rel).suffix.lower() not in _TYPES_SKIN or not re.fullmatch(r"[\w .()/-]{1,120}", rel):
            continue
        try:
            data = base64.b64decode(str(b64), validate=True)
        except ValueError:
            raise HTTPException(400, "Fichier du skin illisible.")
        total += len(data)
        if total > 8 * 1024 * 1024:
            raise HTTPException(413, "Skin trop gros (8 Mo au plus).")
        fichiers[rel] = data
    try:
        info = json.loads(fichiers.get("skin.json", b"{}").decode("utf-8"))
    except ValueError:
        raise HTTPException(400, "skin.json illisible.")
    css_nom = str(info.get("css") or "skin.css")
    try:
        css = _css_skin_sur(fichiers.get(css_nom, b"").decode("utf-8", "replace"), sid, str(info.get("id") or sid))
    except ValueError as e:
        raise HTTPException(400, str(e))
    polices = [u for u in (info.get("polices") or []) if isinstance(u, str) and u.startswith("https://fonts.googleapis.com/")]
    fiche = {"nom": str(info.get("nom") or sid)[:40], "description": str(info.get("description") or "")[:200],
             "auteur": "Tchangy Studio", "version": str(info.get("version") or "1"), "polices": polices,
             "apercu": info.get("apercu") if info.get("apercu") in fichiers else None}
    bq.recevoir(sid, fiche, fichiers, css_nom, css, str(corps.get("commande") or ""), p["id"])
    log.info("skin de la boutique reçu : %s (apporté par %s)", sid, p["nom"])
    return {"ok": True, "id": sid}


@app.get("/api/skins/boutique/{sid}/{chemin:path}")
def skin_boutique_fichier(sid: str, chemin: str, p: dict = Depends(joueur)):
    data = bq.fichier(sid, chemin) if bq.ID_VALIDE.fullmatch(sid) and ".." not in chemin else None
    if data is None:
        raise HTTPException(404, "Inconnu.")
    return Response(data, media_type=_TYPES_SKIN.get(_Path(chemin).suffix.lower(), "application/octet-stream"),
                    headers={"Cache-Control": "private, max-age=3600"})


@app.get("/api/skins/{sid}/{chemin:path}")
def skin_fichier(sid: str, chemin: str):
    if not re.fullmatch(r"imp-[a-z0-9-]+", sid) or ".." in chemin:
        raise HTTPException(404, "Inconnu.")
    f = _SKINS_IMPORTES / sid / chemin
    if not f.is_file() or f.suffix.lower() not in _TYPES_SKIN:
        raise HTTPException(404, "Inconnu.")
    return FileResponse(f, media_type=_TYPES_SKIN[f.suffix.lower()], headers={"Cache-Control": "max-age=3600"})


@app.delete("/api/skins/{sid}")
def skin_supprimer(sid: str, p: dict = Depends(joueur)):
    d = _SKINS_IMPORTES / sid
    if not re.fullmatch(r"imp-[a-z0-9-]+", sid) or not d.is_dir():
        raise HTTPException(404, "Inconnu.")
    f = json.loads((d / "skin.json").read_text(encoding="utf-8"))
    if f.get("importe_par") != p["id"] and p.get("type") != "parent":
        raise HTTPException(403, "Seul celui qui l'a importé (ou un adulte) peut le retirer.")
    import shutil
    shutil.rmtree(d)
    return {"ok": True}


# ---------------------------------------------------------------- skin perso (« Créer mon skin », 28/11)
_DEFAUT_PERSO = {"nom": "Mon skin", "fond1": "#3A3F8C", "fond2": "#1E2150", "ecran": "#0B0E24", "texte": "#7CF2FF",
                 "boutons": "#D9DCF5", "texteBoutons": "#1E2150", "accent": "#FF5FA2", "rayon": 14, "ronds": True,
                 "lueur": True, "police": "orbitron"}
_POLICES_PERSO = ("vt323", "orbitron", "sharetech", "exo2")


def _skin_perso(pid: str) -> dict:
    try:
        d = json.loads(pf.reglage(f"skin_perso:{pid}") or "{}")
    except ValueError:
        d = {}
    return {**_DEFAUT_PERSO, **d}


def _skin_perso_valide(c: dict) -> dict:
    d = dict(_DEFAUT_PERSO)
    for k in ("fond1", "fond2", "ecran", "texte", "boutons", "texteBoutons", "accent"):
        v = str(c.get(k) or "")
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
            d[k] = v.upper()
    d["nom"] = str(c.get("nom") or d["nom"]).strip()[:30] or "Mon skin"
    try:
        d["rayon"] = max(0, min(30, int(c.get("rayon", d["rayon"]))))
    except (TypeError, ValueError):
        pass
    d["ronds"], d["lueur"] = bool(c.get("ronds", d["ronds"])), bool(c.get("lueur", d["lueur"]))
    if c.get("police") in _POLICES_PERSO:
        d["police"] = c["police"]
    return d


@app.get("/api/moi/skin-perso")
def skin_perso(p: dict = Depends(joueur)):
    return {"skin": _skin_perso(p["id"]), "enregistre": pf.reglage(f"skin_perso:{p['id']}") is not None}


@app.put("/api/moi/skin-perso")
def skin_perso_enregistrer(corps: dict = Body(...), p: dict = Depends(joueur)):
    d = _skin_perso_valide(corps)
    pf.definir_reglage(f"skin_perso:{p['id']}", json.dumps(d))
    s = df._sessions.get(p["id"])            # la télé suit tout de suite si ce skin est déjà le sien
    if s and hasattr(s.pilote, "changer_skin") and (p.get("skin") == "perso" or corps.get("appliquer")):
        try:
            s.pilote.changer_skin("perso")
        except Exception:  # noqa: BLE001
            log.exception("skin perso vers l'appareil")
    return {"skin": d}


@app.post("/api/pin/changer")
def changer_pin(corps: dict = Body(...)):
    try:
        return {"profil": pf.changer_pin(str(corps.get("profil")), corps.get("ancien"), corps.get("nouveau"))}
    except (pf.ErreurCode, ValueError) as e:
        return _erreur(e)


@app.post("/api/pin/secours")
def pin_secours(corps: dict = Body(...)):
    try:
        return {"profil": pf.pin_par_cle_secours(str(corps.get("profil")), corps.get("cle"), corps.get("nouveau"))}
    except (pf.ErreurCode, ValueError) as e:
        return _erreur(e)


# ---------------------------------------------------------------- empreinte (passkeys, https://sonowalk.home)
def _adulte(p: dict = Depends(joueur)) -> dict:
    if p["type"] != "parent":
        raise HTTPException(403, "Réservé aux adultes.")
    return p


@app.get("/api/passkeys")
def passkeys_liste(p: dict = Depends(_adulte)):
    return {"nom": p["nom"], "cles": pk.de_profil(p["id"])}


@app.post("/api/passkeys/options-enregistrement")
def passkeys_options_enregistrement(corps: dict = Body(default={}), p: dict = Depends(_adulte)):
    # audit du 18/12 : sans le code, un profil adulte resté ouvert (tablette, téléphone prêté) suffisait pour inscrire
    # l'empreinte d'un autre appareil, qui ouvrait ensuite « Gérer » pour toujours
    try:
        pf.verifier_pin(p["id"], corps.get("code"))
    except pf.ErreurCode as e:
        return _erreur(e)
    return pk.options_enregistrement(p)


@app.post("/api/passkeys/enregistrer")
def passkeys_enregistrer(corps: dict = Body(...), p: dict = Depends(_adulte)):
    try:
        pf.verifier_pin(p["id"], corps.get("code"))
    except pf.ErreurCode as e:
        return _erreur(e)
    try:
        return pk.enregistrer(p, corps.get("reponse") or {}, str(corps.get("appareil") or ""))
    except pk.ErreurCle as e:
        return JSONResponse({"detail": str(e)}, status_code=400)


@app.delete("/api/passkeys/{cid}")
def passkeys_supprimer(cid: str, corps: dict = Body(default={}), p: dict = Depends(_adulte)):
    try:
        pf.verifier_pin(p["id"], corps.get("code"))
    except pf.ErreurCode as e:
        return _erreur(e)
    return {"retirees": pk.supprimer(p["id"], cid)}


@app.post("/api/passkeys/options-connexion")
def passkeys_options_connexion(corps: dict = Body(...)):
    try:
        return pk.options_connexion(corps.get("profil") or None)
    except pk.ErreurCle as e:
        return JSONResponse({"detail": str(e)}, status_code=400)


@app.post("/api/passkeys/connexion")
def passkeys_connexion(response: Response, corps: dict = Body(...)):
    """Profil (gerer=false) ou Gérer (gerer=true) ouvert par l'empreinte d'un adulte."""
    gerer = bool(corps.get("gerer"))
    try:
        pid = pk.verifier_connexion(corps.get("profil") or None, corps.get("reponse") or {})
        profil, jeton = pf.connecter_reconnu(pid, gerer=gerer)
        if gerer:
            _poser_cookie(response, COOKIE_GERER, jeton, pf.DUREE_GERER)
            return {"profil": profil}
        sub = _subsonic(profil["id"])
    except pk.ErreurCle as e:
        return JSONResponse({"detail": str(e)}, status_code=400)
    except (pf.ErreurCode, ValueError, nd.ErreurNavidrome) as e:
        return _erreur(e)
    _poser_cookie(response, COOKIE, jeton, pf.DUREE_SESSION)
    return {"profil": profil, "subsonic": sub}


# ---------------------------------------------------------------- rips (appli Windows SonoWalk Rip)
@app.get("/api/rips/etat")
def rips_etat(request: Request):
    """Résultat des derniers rangements de rips, par nom de dossier (voir rips.noter_etat). Lu par SonoWalk Rip, qui n'a
    pas de session : réservé au réseau de la maison (audit du 18/12 : la liste des CD rippés était lisible de partout)."""
    if not _client_local(request):
        raise HTTPException(403, "Réservé au réseau de la maison.")
    f = pathlib.Path(os.environ.get("SONOWALK_DATA", "/data")) / "rips_etat.json"
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- Gérer
@app.post("/api/gerer/ouvrir")
def gerer_ouvrir(response: Response, corps: dict = Body(...)):
    try:
        profil, jeton = pf.ouvrir_gerer(corps.get("pin"))
    except (pf.ErreurCode, ValueError) as e:
        return _erreur(e)
    _poser_cookie(response, COOKIE_GERER, jeton, pf.DUREE_GERER)
    return {"profil": profil}


@app.post("/api/gerer/fermer")
def gerer_fermer(request: Request, response: Response):
    pf.fermer_session(request.cookies.get(COOKIE_GERER))
    response.delete_cookie(COOKIE_GERER, path="/")
    return {"ok": True}


@app.get("/api/gerer/profils")
def gerer_profils(a: dict = Depends(adulte_gerer)):
    return {"profils": pf.liste(complete=True), "adulte": a}


@app.put("/api/gerer/profils")
def gerer_enregistrer(liste: list = Body(...), a: dict = Depends(adulte_gerer)):
    """Les comptes Navidrome des profils supprimés sont gardés (leurs playlists ne sont pas perdues)."""
    try:
        res = pf.enregistrer_liste(liste)
    except ValueError as e:
        return _erreur(e)
    try:
        erreurs = _creer_comptes_manquants()
    except nd.ErreurNavidrome as e:
        erreurs = [str(e)]
    return {"profils": res, "erreurs": erreurs}


@app.post("/api/gerer/pin-provisoire")
def gerer_pin_provisoire(corps: dict = Body(...), a: dict = Depends(adulte_gerer)):
    try:
        pf.definir_pin_provisoire(str(corps.get("profil")), corps.get("pin"))
    except ValueError as e:
        return _erreur(e)
    return {"ok": True}


# ---------------------------------------------------------------- diffusion vers les appareils de la maison
def _reglages_ha() -> dict:
    try:
        return json.loads(pf.reglage("home_assistant") or "{}")
    except ValueError:
        return {}


def _urls(pid: str, format_mp3: bool):
    sub = _subsonic(pid)
    base = f"{df.URL_LAN}/rest/%s?u={urllib.parse.quote(sub['utilisateur'])}&t={sub['t']}&s={sub['s']}&v=1.16.1&c=sonowalk-diffusion"
    flux = lambda t: (base % "stream") + f"&id={t['id']}" + ("&format=mp3&maxBitRate=320" if format_mp3 else "")
    def pochette(t):
        if t.get("radio"):
            return f"{df.URL_LAN}/api/recepteur/radio-logo/{t.get('station') or ''}"
        sans_nom = str(t.get("album") or "").strip().lower().strip("[]") == "unknown album"
        if t.get("coverArt") and not (sans_nom and not str(t["coverArt"]).startswith("mf-")) and _album_de(t["coverArt"]) not in _sans_image() and _album_de(t["coverArt"]) not in po.choisies():
            return (base % "getCoverArt") + f"&id={t['coverArt']}&size=600"
        # pas d'image chez Navidrome (ou celle, fausse, du fourre-tout « [Unknown Album] ») : celle trouvée par le serveur
        q = {"artiste": t.get("artist") or "", "album": "" if sans_nom else (t.get("album") or ""), "titre": t.get("title") or ""}
        return f"{df.URL_LAN}/api/recepteur/pochette?{urllib.parse.urlencode(q)}"
    return flux, pochette


# ---------------------------------------------------------------- albums sans pochette (18/12)
# Navidrome 0.64 donne un identifiant de pochette à tous les albums, même sans image (il sert alors son disque par défaut) :
# la page ne passait donc jamais à la pochette trouvée par le serveur. On repère une fois par jour les albums dont l'image
# est celle par défaut ; la page, l'appli et la diffusion prennent pour eux la pochette du serveur. Aucun fichier touché.
_SANS_IMAGE = pathlib.Path(os.environ.get("SONOWALK_DATA", "/data")) / "albums-sans-pochette.json"
_verrou_sans_image = threading.Lock()


def _album_de(cover_art) -> str:
    m = re.match(r"^(?:al|dc)-([^_:]+)", str(cover_art or ""))
    return m.group(1) if m else ""


def _scanner_sans_image() -> None:
    if not _verrou_sans_image.acquire(blocking=False):
        return
    try:
        import hashlib
        import time as _t
        sub = None
        for p in pf.liste():
            try:
                sub = _subsonic(p["id"])
                break
            except Exception:  # noqa: BLE001
                continue
        if not sub:
            return
        base = f"{nd.ND}/rest/%s?u={urllib.parse.quote(sub['utilisateur'])}&t={sub['t']}&s={sub['s']}&v=1.16.1&c=sonowalk-pochettes"

        def image(ca):
            with urllib.request.urlopen((base % "getCoverArt") + "&" + urllib.parse.urlencode({"id": ca, "size": 60}), timeout=30) as r:
                return hashlib.sha1(r.read()).hexdigest()
        defaut = image("al-sans-image-sonowalk")
        ids, debut = [], 0
        while True:
            with urllib.request.urlopen((base % "getAlbumList2") + f"&f=json&type=alphabeticalByName&size=500&offset={debut}", timeout=60) as r:
                albums = json.load(r)["subsonic-response"].get("albumList2", {}).get("album", [])
            for a in albums:
                try:
                    if not a.get("coverArt") or image(a["coverArt"]) == defaut:   # sans identifiant : ses titres ont un dc-… vide
                        ids.append(a["id"])
                except Exception:  # noqa: BLE001
                    pass
            debut += 500
            if len(albums) < 500:
                break
        tmp = _SANS_IMAGE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"le": _t.time(), "albums": ids}))
        tmp.replace(_SANS_IMAGE)
        log.info("albums sans pochette chez Navidrome : %d", len(ids))
    except Exception:  # noqa: BLE001
        log.exception("recherche des albums sans pochette")
    finally:
        _verrou_sans_image.release()


def _sans_image() -> set:
    import time as _t
    try:
        d = json.loads(_SANS_IMAGE.read_text())
    except (OSError, ValueError):
        d = {}
    if _t.time() - d.get("le", 0) > 86400:
        threading.Thread(target=_scanner_sans_image, daemon=True).start()
    return set(d.get("albums") or [])


@app.get("/api/pochettes/sans-image")
def pochettes_sans_image(p: dict = Depends(joueur)):
    return JSONResponse({"albums": sorted(_sans_image()), "choisies": po.choisies()}, headers={"Cache-Control": "no-cache"})


@app.get("/api/pochettes/propositions")
def pochettes_propositions(artiste: str = "", album: str = "", p: dict = Depends(joueur)):
    """Plusieurs pochettes possibles pour un album : un adulte choisit la bonne."""
    if p.get("type") != "parent":
        raise HTTPException(403, "Seul un adulte peut changer une pochette.")
    if not album.strip():
        raise HTTPException(400, "Album inconnu.")
    return {"propositions": po.propositions(artiste, album)}


@app.get("/api/pochettes/proposition/{ident}")
def pochettes_proposition(ident: str, p: dict = Depends(joueur)):
    d = po.image_proposee(ident)
    if not d:
        raise HTTPException(404, "Image introuvable.")
    return Response(d, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.post("/api/pochettes/choisir")
def pochettes_choisir(corps: dict = Body(...), p: dict = Depends(joueur)):
    if p.get("type") != "parent":
        raise HTTPException(403, "Seul un adulte peut changer une pochette.")
    try:
        le = po.choisir(str(corps.get("albumId") or ""), str(corps.get("artiste") or ""), str(corps.get("album") or ""), str(corps.get("id") or ""))
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"le": le}


# ---------------------------------------------------------------- pochettes manquantes (Deezer / iTunes, en cache)
@app.get("/api/paroles/decalage")
def paroles_decalage(artiste: str = "", titre: str = "", p: dict = Depends(joueur)):
    return JSONResponse({"decalage": pa.decalage(artiste, titre)}, headers={"Cache-Control": "no-store"})


@app.put("/api/paroles/decalage")
def paroles_decalage_regler(corps: dict = Body(...), p: dict = Depends(joueur)):
    """Paroles en avance ou en retard sur ce titre : réglé une fois dans le lecteur, gardé pour tout le monde."""
    try:
        return {"decalage": pa.regler_decalage(str(corps.get("artiste") or ""), str(corps.get("titre") or ""), corps.get("decalage") or 0)}
    except (TypeError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.put("/api/paroles/fausses")
def paroles_fausses(corps: dict = Body(...), p: dict = Depends(joueur)):
    """Paroles d'une autre chanson : un adulte les masque pour ce titre, pour tout le monde (fausses=false pour annuler)."""
    if p.get("type") != "parent":
        raise HTTPException(403, "Seul un adulte peut signaler des paroles.")
    try:
        return {"fausses": pa.signaler_fausses(str(corps.get("artiste") or ""), str(corps.get("titre") or ""), corps.get("fausses", True) is not False)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/paroles")
def paroles(artiste: str = "", titre: str = "", album: str = "", duree: str = "", p: dict = Depends(joueur)):
    """Paroles LRCLIB (en cache sur le serveur) quand Navidrome n'en a pas : voir paroles.py."""
    try:
        res = pa.chercher(artiste, titre, album, duree)
        # seules les paroles synchronisées sont définitives ; les autres peuvent être remplacées par une meilleure version
        return JSONResponse(res, headers={"Cache-Control": "private, max-age=86400" if res.get("synchro") else "no-store"})
    except Exception as e:  # noqa: BLE001 — LRCLIB injoignable : pas de paroles, pas d'erreur à l'écran
        logging.getLogger("sonowalk").info("paroles : %s", e)
        return JSONResponse({}, status_code=503)


@app.get("/api/trad/registre")
def trad_registre():
    """Modèles de traduction disponibles (publics : modèles libres de Firefox Translations). La traduction se fait sur l'appareil."""
    return JSONResponse(tr.registre(), headers={"Cache-Control": "no-cache"})


@app.get("/api/trad/{paire}/{nom}")
def trad_fichier(paire: str, nom: str):
    f = tr.fichier(paire, nom)
    if not f:
        raise HTTPException(404, "Modèle inconnu.")
    return FileResponse(f, media_type="application/octet-stream", headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/api/pochette")
def pochette(artiste: str = "", album: str = "", titre: str = "", id: str = "", p: dict = Depends(joueur)):
    if not titre and id:                         # carte ou page d'album : son premier morceau aide (pas pour une compilation)
        chemin = po.chercher_album(artiste, album, _premier_titre(id, p["id"]) if not po.chercher(artiste, album) else None)
    else:
        chemin = po.chercher(artiste, album, titre)
    if not chemin:
        return Response(status_code=404, headers={"Cache-Control": "max-age=86400"})
    return FileResponse(chemin, media_type="image/jpeg", headers={"Cache-Control": "max-age=2592000"})


@app.get("/api/artiste/image")
def artiste_image(nom: str = "", p: dict = Depends(joueur)):
    with _recherches_photos:          # pas plus de 6 recherches de photo à la fois : le reste attend son tour
        chemin = po.artiste(nom)
    if not chemin:
        return Response(status_code=404, headers={"Cache-Control": "max-age=86400"})
    return FileResponse(chemin, media_type="image/jpeg", headers={"Cache-Control": "max-age=2592000"})


def _tous_les_albums() -> list[dict]:
    """Liste des albums de Navidrome, vue par le compte d'un profil."""
    for prof in pf.liste():
        c = pf.compte(prof["id"])
        if not c:
            continue
        j = nd.jeton_subsonic(c["mot_de_passe"])
        res, decalage = [], 0
        while True:
            q = urllib.parse.urlencode({"u": c["utilisateur"], "t": j["t"], "s": j["s"], "v": "1.16.1", "c": "sonowalk-pochettes",
                                        "f": "json", "type": "alphabeticalByName", "size": 500, "offset": decalage})
            with urllib.request.urlopen(f"{nd.ND}/rest/getAlbumList2?{q}", timeout=30) as r:
                page = json.loads(r.read())["subsonic-response"].get("albumList2", {}).get("album", [])
            res += page
            decalage += len(page)
            if len(page) < 500:
                return res
    return []


def _premier_titre(album_id: str, profil_id: str | None = None) -> dict | None:
    """Premier morceau d'un album de Navidrome (pour retrouver une pochette par le titre)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", album_id or ""):
        return None
    for pid in ([profil_id] if profil_id else [x["id"] for x in pf.liste()]):
        c = pf.compte(pid)
        if not c:
            continue
        j = nd.jeton_subsonic(c["mot_de_passe"])
        q = urllib.parse.urlencode({"u": c["utilisateur"], "t": j["t"], "s": j["s"], "v": "1.16.1", "c": "sonowalk-pochettes", "f": "json", "id": album_id})
        try:
            with urllib.request.urlopen(f"{nd.ND}/rest/getAlbum?{q}", timeout=15) as r:
                titres = json.loads(r.read())["subsonic-response"].get("album", {}).get("song") or []
            return titres[0] if titres else None
        except Exception:  # noqa: BLE001
            return None
    return None


po.prechauffer(_tous_les_albums, _premier_titre)


# ---------------------------------------------------------------- « À upgrader »
def _statuts_upgrade() -> dict:
    try:
        return json.loads(pf.reglage("upgrade_statuts") or "{}")
    except ValueError:
        return {}


@app.get("/api/upgrade")
def upgrade_liste(p: dict = Depends(joueur)):
    comptes = []
    for prof in pf.liste():
        c = pf.compte(prof["id"])
        if c:
            comptes.append(({"utilisateur": c["utilisateur"]}, nd.jeton_subsonic(c["mot_de_passe"])))
    try:
        return {"albums": up.liste(comptes, nd.ND, _statuts_upgrade()), "peut_modifier": p.get("type") == "parent"}
    except Exception as e:
        log.exception("upgrade")
        return JSONResponse({"detail": f"Liste indisponible ({e})."}, status_code=502)


@app.put("/api/upgrade/statut")
def upgrade_statut(corps: dict = Body(...), p: dict = Depends(joueur)):
    if p.get("type") != "parent":
        return JSONResponse({"detail": "Réservé aux adultes."}, status_code=403)
    dossier, statut = str(corps.get("dossier") or ""), corps.get("statut")
    if not dossier or (statut is not None and statut not in up.STATUTS):
        return JSONResponse({"detail": "Statut inconnu."}, status_code=400)
    s = _statuts_upgrade()
    if statut:
        s[dossier] = statut
    else:
        s.pop(dossier, None)
    pf.definir_reglage("upgrade_statuts", json.dumps(s, ensure_ascii=False))
    return {"dossier": dossier, "statut": statut}


# ---------------------------------------------------------------- bibliothèque
@app.get("/api/bibliotheque/dossiers")
def bibliotheque_dossiers(p: dict = Depends(joueur)):
    """Titres sans nom d'album rangés dans un dossier d'album : l'appli les montre dans cet album."""
    try:
        d = bi.tout(p["id"])
        return {"dossiers": d["dossiers"], "artistes": d["artistes"]}
    except Exception as e:  # noqa: BLE001 — sans cette liste, l'appli regroupe seulement par nom
        log.warning("dossiers de la bibliothèque : %s", e)
        return {"dossiers": [], "artistes": {}}


# ---------------------------------------------------------------- radios
@app.get("/api/radios")
def radios(p: dict = Depends(joueur)):
    return ra.catalogue() | {"favoris": ra.favoris(p["id"])}


@app.put("/api/radios/favori")
def radio_favori(corps: dict = Body(...), p: dict = Depends(joueur)):
    sid = str(corps.get("id") or "")
    if not ra.station(sid):
        raise HTTPException(404, "Radio inconnue.")
    ra.favori(p["id"], sid, bool(corps.get("garde")))
    return {"ok": True}


@app.get("/api/radios/logo/{sid}")
def radio_logo(sid: str, p: dict = Depends(joueur)):
    trouve = ra.logo(sid)
    if not trouve:
        raise HTTPException(404, "Pas de logo.")
    # un SVG venu d'ailleurs ne doit rien pouvoir exécuter s'il est ouvert seul
    return FileResponse(trouve[0], media_type=trouve[1],
                        headers={"Cache-Control": "private, max-age=604800", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"})


@app.get("/api/radios/flux/{sid}")
def radio_flux(sid: str, p: dict = Depends(joueur)):
    try:
        r, type_contenu = ra.ouvrir_flux(sid)
    except Exception as e:  # noqa: BLE001 — radio injoignable
        log.warning("radio %s : %s", sid, e)
        raise HTTPException(502, "Cette radio ne répond pas.")
    if r is None:
        raise HTTPException(404, "Radio inconnue.")
    return StreamingResponse(ra.morceaux(r), media_type=type_contenu,
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/diffusion/appareils")
def diffusion_appareils(forcer: bool = False, p: dict = Depends(joueur)):
    ha, erreur_ha = [], ""
    if _reglages_ha().get("jeton"):
        try:
            ha = df.lecteurs_ha(_reglages_ha())
        except df.ErreurDiffusion as e:
            erreur_ha = str(e)
    return {"home_assistant": ha, "ha_configure": bool(_reglages_ha().get("jeton")), "erreur_ha": erreur_ha,
            "autour": df.recepteurs() + df.autour(forcer), "en_cours": df.etat(p["id"])}


@app.post("/api/diffusion/lancer")
def diffusion_lancer(corps: dict = Body(...), p: dict = Depends(joueur)):
    cible = corps.get("cible") or {}
    file = [t for t in (corps.get("file") or []) if isinstance(t, dict) and t.get("id")][:500]
    try:
        flux, pochette = _urls(p["id"], format_mp3=cible.get("type") == "dlna")
        cible["karaoke"] = bool(corps.get("karaoke"))
        cible["vitesse"] = corps.get("vitesse") or 1
        if cible.get("type") == "cast":
            cible["egaliseur"] = p.get("egaliseur")
        if cible.get("type") == "recepteur":
            cible["skin"] = p.get("skin") or "retro-99"
            cible["egaliseur"] = p.get("egaliseur")
            cible["profil"] = _profil_tele(p)
        return df.lancer(p["id"], cible, file, int(corps.get("index") or 0), float(corps.get("position") or 0),
                         _reglages_ha(), flux, pochette)
    except (df.ErreurDiffusion, nd.ErreurNavidrome) as e:
        return JSONResponse({"detail": str(e)}, status_code=502)
    except Exception as e:     # appareil qui ne répond pas comme prévu
        log.exception("diffusion")
        return JSONResponse({"detail": f"L'appareil n'a pas accepté la musique ({e})."}, status_code=502)


def _reprendre_diffusion(p: dict) -> None:
    """Après un redémarrage du serveur : retrouve la diffusion de ce profil vers une appli SonoWalk encore ouverte."""
    try:
        if p["id"] not in df._sessions:
            flux, pochette = _urls(p["id"], format_mp3=False)
            df.reprendre(p["id"], flux, pochette, p.get("skin") or "", p.get("egaliseur"), _reglages_ha(), _profil_tele(p))
    except Exception:  # noqa: BLE001
        log.exception("reprise de diffusion")


@app.get("/api/diffusion/etat")
def diffusion_etat(p: dict = Depends(joueur)):
    _reprendre_diffusion(p)
    return {"en_cours": df.etat(p["id"])}


@app.get("/api/diffusion/file")
def diffusion_file(p: dict = Depends(joueur)):
    """La file telle que le serveur la joue (modifiée depuis la télé, par exemple) : le téléphone la reprend."""
    s = df._sessions.get(p["id"])
    if not s:
        raise HTTPException(404, "Aucune diffusion en cours.")
    return {"file": s.file, "index": s.index, "file_v": s.file_v}


@app.post("/api/diffusion/commande")
def diffusion_commande(corps: dict = Body(...), p: dict = Depends(joueur)):
    _reprendre_diffusion(p)
    try:
        return {"en_cours": df.commande(p["id"], str(corps.get("action")), corps.get("valeur"))}
    except df.ErreurDiffusion as e:
        return JSONResponse({"detail": str(e)}, status_code=409)
    except Exception as e:
        log.exception("commande")
        return JSONResponse({"detail": f"L'appareil ne répond pas ({e})."}, status_code=502)


# Récepteurs : l'appli SonoWalk d'un appareil (Freebox Player) vient chercher ses ordres et rend compte.
# Pas de session : l'appareil n'a pas de profil, et ces deux adresses ne donnent accès à aucune musique par elles-mêmes
# (les adresses des titres ne sont envoyées qu'au récepteur qu'un profil a choisi dans « Diffuser »).
@app.get("/api/diffusion/egalise/{jeton}")
def diffusion_egalise(jeton: str):
    """Flux d'un titre passé par l'égaliseur du profil (l'appareil n'a pas de session : le jeton fait foi)."""
    proc = eg.ouvrir(jeton.split(".")[0])
    if proc is None:
        raise HTTPException(404, "Flux inconnu.")
    sorte = "video/mp2t" if jeton.endswith(".ts") else "audio/mpeg"
    return StreamingResponse(eg.morceaux(proc), media_type=sorte, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/recepteur/pochette")
def recepteur_pochette(artiste: str = "", album: str = "", titre: str = ""):
    """Pochette trouvée par le serveur (Deezer, iTunes…) pour un titre sans image dans Navidrome, servie à l'appli du
    Player. Pas de session (l'appareil n'en a pas) : on ne sert que des pochettes, jamais de musique."""
    chemin = po.chercher(artiste, album, titre)
    if not chemin:
        return Response(status_code=404, headers={"Cache-Control": "max-age=3600"})
    return FileResponse(chemin, media_type="image/jpeg", headers={"Cache-Control": "max-age=2592000"})


@app.get("/api/recepteur/attente")
def recepteur_attente(id: str, nom: str = "Récepteur SonoWalk"):
    return {"commandes": df.recepteur_attente(id[:40], nom[:60])}


@app.get("/api/recepteur/spectre/{cle}")
def recepteur_spectre(cle: str):
    """Partition du spectre du titre en cours, pour l'appli d'un appareil (202 tant que l'analyse n'est pas finie)."""
    d = sp.lire(cle)
    if d is None:
        raise HTTPException(404, "Clé inconnue.")
    if d == "":
        return JSONResponse({"pret": False}, status_code=202)
    return d


@app.get("/api/recepteur/lanceur")
def recepteur_lanceur(id: str, nom: str = "Récepteur SonoWalk"):
    return df.lanceur_attente(id[:40], nom[:60])


@app.post("/api/recepteur/etat")
def recepteur_etat(corps: dict = Body(...)):
    rid = str(corps.get("id") or "")[:40]
    df.recepteur_etat(rid, corps)
    # serveur redémarré pendant que l'appareil jouait : on reprend la diffusion sans attendre que le téléphone se manifeste
    pid = df.orpheline(rid)
    if pid:
        profil = next((x for x in pf.liste() if x["id"] == pid), None)
        if profil:
            _reprendre_diffusion(profil)
    return {"ok": True}


# ---------------------------------------------------------------- appli de la télé : parcourir et choisir (28/11/2026)
# Tout passe sous /api/recepteur/ (le relais de la Freebox ne laisse rien passer d'autre). Pas de cookie dans l'appli :
# la session du profil voyage dans le paramètre « s ». Elle est donnée par le serveur quand un profil diffuse vers la
# télé, ou après le code saisi à la télécommande (écran « qui écoute ? »).
_sessions_tele: dict[str, str] = {}


def _profil_tele(p: dict) -> dict:
    s = _sessions_tele.get(p["id"])
    if not s or not pf.session(s, gerer=pf.TELE):
        s = _sessions_tele[p["id"]] = pf.session_tele(p["id"])
    return {"id": p["id"], "nom": p["nom"], "couleur": p.get("couleur") or "", "s": s}


def _tele(s: str) -> dict:
    p = pf.session(s, gerer=pf.TELE)
    if not p:
        raise HTTPException(401, "Choisis d'abord ton profil.")
    return p


def _sub(pid: str, methode: str, **params) -> dict:
    sub = _subsonic(pid)
    q = urllib.parse.urlencode({"u": sub["utilisateur"], "t": sub["t"], "s": sub["s"], "v": "1.16.1", "c": "sonowalk-tele", "f": "json", **params}, doseq=True)
    with urllib.request.urlopen(f"{nd.ND}/rest/{methode}?{q}", timeout=20) as r:
        d = json.loads(r.read())["subsonic-response"]
    if d.get("status") != "ok":
        raise nd.ErreurNavidrome((d.get("error") or {}).get("message") or "Navidrome a refusé.")
    return d


def _image(pid: str, cover: str | None, taille: int = 160) -> str:
    if not cover:
        return ""
    sub = _subsonic(pid)
    return (f"{df.URL_LAN}/rest/getCoverArt?u={urllib.parse.quote(sub['utilisateur'])}&t={sub['t']}&s={sub['s']}"
            f"&v=1.16.1&c=sonowalk-tele&id={urllib.parse.quote(str(cover))}&size={taille}")


def _album_tele(pid: str, a: dict) -> dict:
    return {"id": a.get("id"), "nom": a.get("name") or a.get("album") or "", "artiste": a.get("artist") or "",
            "annee": a.get("year") or "", "n": a.get("songCount") or 0, "image": _image(pid, a.get("coverArt"))}


_CHAMPS_TITRE = ("id", "title", "artist", "album", "albumId", "duration", "coverArt", "track", "discNumber", "suffix")


def _titre_tele(t: dict) -> dict:
    return {k: t.get(k) for k in _CHAMPS_TITRE if t.get(k) is not None}


@app.get("/api/recepteur/profils")
def tele_profils():
    return {"profils": [{"id": x["id"], "nom": x["nom"], "couleur": x.get("couleur") or "", "type": x["type"],
                         "code": "chiffres" if x["type"] == "parent" else ("images" if x.get("a_code_image") else "aucun"),
                         "avatar": _avatar_tele(x.get("avatar"))}
                        for x in pf.liste() if x.get("actif")]}


# Avatars sur la télé (03/12) : les illustrations en PNG (le Player ne lit pas forcément le WebP), servies par le relais
_AVATARS_DIR = pathlib.Path("/rapport/avatars")
_DEGRADES_TELE = ["#FF8A3D", "#4FB3FF", "#7FD1B9", "#F2C14E", "#B8E05A", "#FF8FB1", "#6366F1", "#F43F5E"]


def _avatar_tele(a: str | None) -> dict:
    a = a or ""
    if a.startswith("i:") and re.fullmatch(r"(perso|animal|musique)-\d\d", a[2:]):
        return {"image": f"/api/recepteur/avatar/{a[2:]}"}
    if a.startswith("d:") and a[2:].isdigit() and int(a[2:]) < len(_DEGRADES_TELE):
        return {"fond": _DEGRADES_TELE[int(a[2:])]}
    return {}


@app.get("/api/recepteur/avatar/{nom}")
def tele_avatar(nom: str):
    if not re.fullmatch(r"(perso|animal|musique)-\d\d", nom) or not (_AVATARS_DIR / f"{nom}.png").exists():
        raise HTTPException(404, "Pas d'avatar.")
    return FileResponse(_AVATARS_DIR / f"{nom}.png", media_type="image/png", headers={"Cache-Control": "max-age=604800"})


@app.post("/api/recepteur/connexion")
def tele_connexion(corps: dict = Body(...)):
    try:
        profil, _ = pf.connecter(str(corps.get("profil")), corps.get("pin"), corps.get("code_image"))
        _subsonic(profil["id"])
    except (pf.ErreurCode, ValueError, nd.ErreurNavidrome) as e:
        return _erreur(e)
    log.info("télé : profil %s choisi à la télécommande", profil["nom"])
    return {"profil": _profil_tele(profil), "skin": profil.get("skin") or "retro-99"}


@app.get("/api/recepteur/biblio/artistes")
def tele_artistes(s: str):
    p = _tele(s)
    d = _sub(p["id"], "getArtists")
    res = []
    for index in (d.get("artists") or {}).get("index") or []:
        for a in index.get("artist") or []:
            res.append({"id": a.get("id"), "nom": a.get("name") or "", "n": a.get("albumCount") or 0})
    return {"artistes": res}


@app.get("/api/recepteur/biblio/artiste")
def tele_artiste(s: str, id: str):
    p = _tele(s)
    a = _sub(p["id"], "getArtist", id=id).get("artist") or {}
    albums = a.get("album") or []
    # tous les titres de l'artiste sous ses albums (demande de Tchangy Studio, 28/11) : albums lus en parallèle, dans l'ordre
    from concurrent.futures import ThreadPoolExecutor
    def chansons(x):
        try:
            return (_sub(p["id"], "getAlbum", id=x["id"]).get("album") or {}).get("song") or []
        except Exception:  # noqa: BLE001
            return []
    with ThreadPoolExecutor(max_workers=6) as ex:
        listes = list(ex.map(chansons, albums[:40]))
    titres = []
    for x, songs in zip(albums, listes):
        for t in songs:
            d = _titre_tele(t)
            d["image"] = _image(p["id"], t.get("coverArt") or x.get("coverArt"), 120)
            titres.append(d)
    return {"nom": a.get("name") or "", "albums": [_album_tele(p["id"], x) for x in albums], "titres": titres[:400]}


@app.get("/api/recepteur/biblio/albums")
def tele_albums(s: str, debut: int = 0, n: int = 500):
    p = _tele(s)
    d = _sub(p["id"], "getAlbumList2", type="alphabeticalByName", size=max(1, min(500, n)), offset=max(0, debut))
    return {"albums": [_album_tele(p["id"], x) for x in (d.get("albumList2") or {}).get("album") or []]}


@app.get("/api/recepteur/biblio/playlists")
def tele_playlists(s: str):
    p = _tele(s)
    liste = (_sub(p["id"], "getPlaylists").get("playlists") or {}).get("playlist") or []
    liste.sort(key=lambda x: str(x.get("changed") or x.get("created") or ""), reverse=True)
    return {"playlists": [{"id": x.get("id"), "nom": x.get("name") or "", "n": x.get("songCount") or 0,
                           "image": _image(p["id"], x.get("coverArt"))} for x in liste]}


@app.get("/api/recepteur/biblio/playlist")
def tele_playlist(s: str, id: str):
    p = _tele(s)
    x = _sub(p["id"], "getPlaylist", id=id).get("playlist") or {}
    titres = []
    for t in x.get("entry") or []:
        d = _titre_tele(t)
        d["image"] = _image(p["id"], t.get("coverArt"), 120)
        titres.append(d)
    return {"nom": x.get("name") or "", "titres": titres}


@app.get("/api/recepteur/biblio/album")
def tele_album(s: str, id: str):
    p = _tele(s)
    a = _sub(p["id"], "getAlbum", id=id).get("album") or {}
    return {**_album_tele(p["id"], a), "titres": [_titre_tele(t) for t in a.get("song") or []]}


@app.get("/api/recepteur/recherche")
def tele_recherche(s: str, q: str):
    p = _tele(s)
    q = q.strip()[:60]
    if len(q) < 2:
        return {"artistes": [], "albums": [], "titres": [], "radios": []}
    r = _sub(p["id"], "search3", query=q, artistCount=8, albumCount=12, songCount=30).get("searchResult3") or {}
    mots = q.lower().split()
    radios_ = [x for x in ra.catalogue()["stations"] if all(m in x["nom"].lower() for m in mots)][:10]
    return {"artistes": [{"id": a.get("id"), "nom": a.get("name") or "", "n": a.get("albumCount") or 0} for a in r.get("artist") or []],
            "albums": [_album_tele(p["id"], a) for a in r.get("album") or []],
            "titres": [_titre_tele(t) | {"image": _image(p["id"], t.get("coverArt"), 120)} for t in r.get("song") or []],
            "radios": [{"id": x["id"], "nom": x["nom"], "genre": ra.infos(x)} for x in radios_]}


# ---------------------------------------------------------------- écoutes et bilan de l'année (18/12)
def _completer_ecoutes() -> None:
    """Infos des titres écoutés (titre, artiste, album…), prises à Navidrome juste après l'écoute."""
    for l in ec.sans_infos():
        try:
            s = _sub(l["profil_id"], "getSong", id=l["titre_id"]).get("song") or {}
            if s:
                ec.completer(l["id"], s)
        except Exception:  # noqa: BLE001 — titre disparu : on réessaiera, il restera hors du bilan
            pass


@app.api_route("/api/relais/scrobble", methods=["GET", "POST"])
async def relais_scrobble(request: Request):
    """nginx envoie ici /rest/scrobble : on transmet tel quel à Navidrome et, si Navidrome dit « ok », on note l'écoute."""
    import asyncio
    corps = await request.body()
    requete = request.url.query
    entetes = {"Content-Type": request.headers.get("content-type", "application/x-www-form-urlencoded")} if corps else {}
    xff = request.headers.get("x-forwarded-for")
    if xff:
        entetes["X-Forwarded-For"] = xff

    def transmettre():
        req = urllib.request.Request(f"{nd.ND}/rest/scrobble?{requete}", data=corps or None, headers=entetes,
                                     method=request.method)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.headers.get("Content-Type", "application/json"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", "text/plain"), e.read()
    statut, type_, contenu = await asyncio.to_thread(transmettre)
    try:
        champs = urllib.parse.parse_qs(requete) | (urllib.parse.parse_qs(corps.decode()) if corps else {})
        texte = contenu[:400].decode("utf-8", "ignore")
        ok = statut == 200 and ('"status":"ok"' in texte.replace(" ", "") or 'status="ok"' in texte)
        if ok and (champs.get("submission") or ["true"])[0].lower() != "false":
            pid = ec.profil_du_compte((champs.get("u") or [""])[0])
            if pid:
                ids, temps = champs.get("id") or [], champs.get("time") or []
                for i, tid in enumerate(ids):
                    le = int(temps[i]) / 1000 if i < len(temps) and temps[i].isdigit() else time.time()
                    ec.enregistrer(pid, tid, le)
                threading.Thread(target=_completer_ecoutes, daemon=True).start()
    except Exception as e:  # noqa: BLE001 — le journal ne doit jamais bloquer l'écoute
        log.warning("journal des écoutes : %s", e)
    return Response(content=contenu, status_code=statut, media_type=type_)


# ---------------------------------------------------------------- Jam familial (18/12)
# Pendant qu'un profil diffuse (Freebox Player, Chromecast…), les autres profils de la maison ajoutent leurs titres
# à sa file depuis leur téléphone. Le son ne bouge pas ; le téléphone qui diffuse reprend la file (file_v).
@app.get("/api/jam")
def jam_liste(p: dict = Depends(joueur)):
    noms = {x["id"]: x["nom"] for x in pf.liste()}
    jams = []
    for pid, s in list(df._sessions.items()):
        if pid == p["id"] or not s.actif or not s.file:
            continue
        t = s.file[s.index] if 0 <= s.index < len(s.file) else {}
        jams.append({"proprio": pid, "nom": noms.get(pid, ""), "cible": (s.cible or {}).get("nom") or "",
                     "titre": t.get("title") or "", "artiste": t.get("artist") or "", "etat": s.dernier.get("etat"),
                     "reste": max(0, len(s.file) - s.index - 1)})
    return {"jams": jams}


@app.post("/api/jam/ajouter")
def jam_ajouter(corps: dict = Body(...), p: dict = Depends(joueur)):
    """Titres de la bibliothèque seulement : chaque identifiant est revérifié dans Navidrome (aucune adresse ni radio
    ne peut être glissée dans la file d'un autre)."""
    s = df._sessions.get(str(corps.get("proprio") or ""))
    if not s or not s.actif or s.profil_id == p["id"]:
        raise HTTPException(404, "Ce Jam est terminé.")
    ids = [str(i) for i in (corps.get("titres") or []) if isinstance(i, (str, int))][:50]
    titres = []
    for i in ids:
        try:
            x = _sub(p["id"], "getSong", id=i).get("song") or {}
        except Exception:  # noqa: BLE001
            continue
        if x.get("id"):
            titres.append({"id": x["id"], "title": x.get("title"), "artist": x.get("artist"), "album": x.get("album"),
                           "coverArt": x.get("coverArt"), "duration": x.get("duration"), "par": p["nom"]})
    if not titres:
        raise HTTPException(400, "Aucun titre à ajouter.")
    s.ajouter(titres, ensuite=bool(corps.get("ensuite")))
    return {"ajoutes": len(titres), "total": len(s.file)}


@app.get("/api/moi/bilan")
def mon_bilan(annee: int | None = None, p: dict = Depends(joueur)):
    disponibles = ec.annees(p["id"])
    a = annee or (disponibles[0] if disponibles else time.localtime().tm_year)
    return {"profil": p["nom"], "annees": disponibles, **ec.bilan(p["id"], int(a))}


# ---------------------------------------------------------------- import de playlists (18/12)
@app.get("/api/playlists/import/sources")
def import_sources(p: dict = Depends(joueur)):
    return {"fichiers": ["m3u", "m3u8", "xspf", "csv", "txt"], "deezer": True, "youtube": True, "spotify": ip.spotify_configure()}


@app.post("/api/playlists/importer")
def import_playlist(corps: dict = Body(...), p: dict = Depends(joueur)):
    """{texte, fichier} ou {lien}, + {nom} facultatif. Crée la playlist du profil avec les titres retrouvés pour de bon
    dans la bibliothèque ; les autres sont rendus dans « absents » (rien n'est téléchargé)."""
    from concurrent.futures import ThreadPoolExecutor
    try:
        if str(corps.get("lien") or "").strip():
            nom_source, titres = ip.lire_lien(str(corps["lien"]))
        elif str(corps.get("texte") or "").strip():
            nom_source = re.sub(r"\.[a-z0-9]{2,5}$", "", str(corps.get("fichier") or "").strip(), flags=re.I) or "Playlist importée"
            titres = ip.lire_fichier(str(corps["texte"]), str(corps.get("fichier") or ""))
        else:
            raise ip.ErreurImport("Donne un fichier ou un lien.")
    except ip.ErreurImport as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        log.warning("import de playlist : %s", e)
        raise HTTPException(502, "Le service de la playlist ne répond pas, réessaie plus tard.")
    titres = titres[:ip.MAX_TITRES]
    if not titres:
        raise HTTPException(400, "Aucun titre trouvé dans ce fichier.")
    nom = (str(corps.get("nom") or "").strip() or nom_source)[:120]

    def chercher(q):
        r = _sub(p["id"], "search3", query=q[:80], songCount=15, albumCount=0, artistCount=0).get("searchResult3") or {}
        return r.get("song") or []

    def un(t):
        try:
            return ip.trouver(t, chercher)
        except Exception:
            return None
    with ThreadPoolExecutor(6) as ex:
        trouves = list(ex.map(un, titres))
    ids = [c["id"] for c in trouves if c]
    absents, avant = [], 0                            # chaque absent garde sa place : nombre de vrais titres avant lui
    for t, c in zip(titres, trouves):
        if c:
            avant += 1
        else:
            absents.append((avant, t))
    # 19/12 : la playlist est créée même si tout manque ; les absents y apparaissent en rouge, à leur place
    d = _sub(p["id"], "createPlaylist", name=nom, songId=ids[:100])
    pl = (d.get("playlist") or {}).get("id")
    if not pl:                                        # vieux serveurs : createPlaylist ne rend rien
        l = _sub(p["id"], "getPlaylists").get("playlists", {}).get("playlist") or []
        pl = next((x["id"] for x in sorted(l, key=lambda x: str(x.get("created") or ""), reverse=True) if x.get("name") == nom), None)
    for i in range(100, len(ids), 100):
        _sub(p["id"], "updatePlaylist", playlistId=pl, songIdToAdd=ids[i:i + 100])
    if pl and absents:
        mq.ajouter(pl, p["id"], absents)
    return {"nom": nom, "playlist": pl, "total": len(titres), "trouves": len(ids),
            "absents": [{"artiste": t["artiste"], "titre": t["titre"], "album": t["album"]} for _, t in absents]}


def _sub_post(pid: str, methode: str, **params) -> dict:
    """Comme _sub, mais en POST : pour réécrire une longue playlist (des centaines d'identifiants ne tiennent pas dans une URL)."""
    sub = _subsonic(pid)
    corps = urllib.parse.urlencode({"u": sub["utilisateur"], "t": sub["t"], "s": sub["s"], "v": "1.16.1", "c": "sonowalk", "f": "json",
                                    **params}, doseq=True).encode()
    req = urllib.request.Request(f"{nd.ND}/rest/{methode}", data=corps, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())["subsonic-response"]
    if d.get("status") != "ok":
        raise nd.ErreurNavidrome((d.get("error") or {}).get("message") or "Navidrome a refusé.")
    return d


@app.get("/api/playlists/{pl}/manquants")
def playlist_manquants(pl: str, verifier: int = 1, p: dict = Depends(joueur)):
    """Titres importés absents de la bibliothèque, à leur place. Avec verifier=1, ceux qui sont arrivés depuis
    (achetés, rippés) entrent dans la playlist : « resolus » dit combien."""
    if not mq.lister(pl, p["id"]):
        return {"manquants": [], "resolus": 0}
    resolus = 0
    if verifier:
        try:
            ids = [e["id"] for e in (_sub(p["id"], "getPlaylist", id=pl).get("playlist") or {}).get("entry") or []]
        except nd.ErreurNavidrome:                    # playlist supprimée ailleurs : ses absents partent avec elle
            mq.oublier_playlist(pl, p["id"])
            return {"manquants": [], "resolus": 0}

        def chercher(q):
            r = _sub(p["id"], "search3", query=q[:80], songCount=15, albumCount=0, artistCount=0).get("searchResult3") or {}
            return r.get("song") or []
        resolus = mq.reessayer(pl, p["id"], ids, chercher, lambda nouveaux: _sub_post(p["id"], "createPlaylist", playlistId=pl, songId=nouveaux))
    return {"manquants": [{k: m[k] for k in ("id", "apres", "artiste", "titre", "album")} for m in mq.lister(pl, p["id"])], "resolus": resolus}


@app.delete("/api/playlists/manquants/{mid}")
def playlist_manquant_retirer(mid: int, p: dict = Depends(joueur)):
    if not mq.retirer(mid, p["id"]):
        raise HTTPException(404, "Titre introuvable.")
    return {"ok": True}


@app.delete("/api/playlists/{pl}/manquants")
def playlist_manquants_oublier(pl: str, p: dict = Depends(joueur)):
    return {"retires": mq.oublier_playlist(pl, p["id"])}


@app.get("/api/recepteur/radios")
def tele_radios(s: str):
    p = _tele(s)
    cat = ra.catalogue()["stations"]
    fav = set(ra.favoris(p["id"]))
    ligne = lambda x: {"id": x["id"], "nom": x["nom"], "genre": ra.infos(x), "logo": bool(x.get("logo"))}
    return {"favoris": [ligne(x) for x in cat if x["id"] in fav], "stations": [ligne(x) for x in cat]}


@app.get("/api/recepteur/radio-logo/{sid}")
def tele_radio_logo(sid: str):
    trouve = ra.logo(sid)
    if not trouve or trouve[1] == "image/svg+xml":       # le Player ne sait pas forcément afficher un SVG
        raise HTTPException(404, "Pas de logo.")
    return FileResponse(trouve[0], media_type=trouve[1], headers={"Cache-Control": "max-age=604800"})


def _cible_tele(rid: str, p: dict) -> dict:
    r = df._recepteurs.get(rid) or {}
    return {"type": "recepteur", "id": rid, "nom": r.get("nom") or rid, "skin": p.get("skin") or "retro-99",
            "egaliseur": p.get("egaliseur"), "profil": _profil_tele(p)}


@app.post("/api/recepteur/jouer")
def tele_jouer(corps: dict = Body(...)):
    """Choisi sur la télé : une file de titres (un album, un résultat de recherche) à partir du rang donné."""
    p = _tele(str(corps.get("s") or ""))
    rid = str(corps.get("id") or "")[:40]
    file = [_titre_tele(t) for t in (corps.get("file") or []) if isinstance(t, dict) and t.get("id")][:500]
    try:
        flux, pochette = _urls(p["id"], format_mp3=False)
        r = df.lancer(p["id"], _cible_tele(rid, p), file, int(corps.get("index") or 0), 0, _reglages_ha(), flux, pochette)
    except (df.ErreurDiffusion, nd.ErreurNavidrome) as e:
        return JSONResponse({"detail": str(e)}, status_code=502)
    log.info("télé : %s lance %d titre(s)", p["nom"], len(file))
    return {"en_cours": r}


@app.post("/api/recepteur/radio")
def tele_radio(corps: dict = Body(...)):
    p = _tele(str(corps.get("s") or ""))
    rid = str(corps.get("id") or "")[:40]
    st = ra.station(str(corps.get("station") or ""))
    if not st:
        raise HTTPException(404, "Radio inconnue.")
    t = {"id": f"radio:{st['id']}", "radio": True, "station": st["id"], "url": st["url"], "title": st["nom"],
         "artist": "Radio en direct", "album": ra.infos(st) or "Radio", "duration": 0}
    try:
        flux, pochette = _urls(p["id"], format_mp3=False)
        r = df.lancer(p["id"], _cible_tele(rid, p), [t], 0, 0, _reglages_ha(), flux, pochette)
    except (df.ErreurDiffusion, nd.ErreurNavidrome) as e:
        return JSONResponse({"detail": str(e)}, status_code=502)
    log.info("télé : %s écoute la radio %s", p["nom"], st["nom"])
    return {"en_cours": r}


@app.get("/api/recepteur/qui")
def tele_qui(id: str = ""):
    """Qui diffuse vers cette télé ? Pour qu'elle se mette sur ce profil sans le demander."""
    for pid, s in list(df._sessions.items()):
        if s.actif and (s.cible or {}).get("id") == id:
            p = next((x for x in pf.liste() if x["id"] == pid), None)
            if p:
                return {"profil": _profil_tele(p)}
    return {"profil": None}


@app.post("/api/recepteur/ajouter")
def tele_ajouter(corps: dict = Body(...)):
    """Titres ajoutés à la file depuis la télé, sans couper ce qui joue. Rien ne joue pour ce profil : on lance."""
    p = _tele(str(corps.get("s") or ""))
    rid = str(corps.get("id") or "")[:40]
    titres = [_titre_tele(t) for t in (corps.get("titres") or []) if isinstance(t, dict) and t.get("id")][:500]
    if not titres:
        raise HTTPException(400, "Rien à ajouter.")
    try:
        if p["id"] in df._sessions:
            r = df.commande(p["id"], "ajouter", {"titres": titres, "ensuite": bool(corps.get("ensuite")),
                                                 "jouer": bool(corps.get("jouer"))})
            log.info("télé : %s ajoute %d titre(s) à la file", p["nom"], len(titres))
            return {"en_cours": r, "ajoute": True}
        flux, pochette = _urls(p["id"], format_mp3=False)
        r = df.lancer(p["id"], _cible_tele(rid, p), titres, 0, 0, _reglages_ha(), flux, pochette)
    except (df.ErreurDiffusion, nd.ErreurNavidrome) as e:
        return JSONResponse({"detail": str(e)}, status_code=502)
    return {"en_cours": r, "ajoute": False}


@app.post("/api/recepteur/commande")
def tele_commande(corps: dict = Body(...)):
    """Titre de la file choisi sur la télé (action « index ») : même effet que sur le téléphone."""
    p = _tele(str(corps.get("s") or ""))
    try:
        return {"en_cours": df.commande(p["id"], str(corps.get("action")), corps.get("valeur"))}
    except df.ErreurDiffusion as e:
        return JSONResponse({"detail": str(e)}, status_code=409)


@app.get("/api/gerer/diffusion")
def gerer_diffusion(a: dict = Depends(adulte_gerer)):
    r = _reglages_ha()
    return {"url": r.get("url", ""), "jeton_enregistre": bool(r.get("jeton"))}


@app.put("/api/gerer/diffusion")
def gerer_diffusion_enregistrer(corps: dict = Body(...), a: dict = Depends(adulte_gerer)):
    r = _reglages_ha()
    if "url" in corps:
        r["url"] = str(corps.get("url") or "").strip().rstrip("/")
    if corps.get("jeton"):
        r["jeton"] = str(corps["jeton"]).strip()
    if corps.get("effacer"):
        r = {}
    pf.definir_reglage("home_assistant", json.dumps(r))
    try:
        n = len(df.lecteurs_ha(r)) if r.get("jeton") else 0
        return {"url": r.get("url", ""), "jeton_enregistre": bool(r.get("jeton")), "lecteurs": n}
    except df.ErreurDiffusion as e:
        return JSONResponse({"detail": str(e)}, status_code=502)


@app.post("/api/gerer/cle-secours")
def gerer_cle_secours(a: dict = Depends(adulte_gerer)):
    return {"cle_secours": pf.nouvelle_cle_secours()}
