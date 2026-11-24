"""SonoWalk — serveur des profils (derrière nginx, sous /api/).

Les profils, codes et préférences sont gardés ici, pas dans le navigateur : un profil ajouté une fois
se retrouve sur tous les appareils. Chaque profil a son compte Navidrome, créé automatiquement.
"""
import json
import logging
import threading

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from . import navidrome as nd
from . import profils as pf

log = logging.getLogger("sonowalk")
app = FastAPI(title="SonoWalk", docs_url=None, redoc_url=None, openapi_url=None)
COOKIE, COOKIE_GERER = "sw_session", "sw_gerer"
_verrou_comptes = threading.Lock()


@app.on_event("startup")
def _demarrage():
    pf.initialiser()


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


# ---------------------------------------------------------------- profils et connexion
@app.get("/api/profils")
def profils_publics():
    return {"installe": pf.installe(), "profils": pf.liste()}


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
            svc = nd.creer_service(str(corps.get("nd_utilisateur") or ""), str(corps.get("nd_mot_de_passe") or ""))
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


@app.put("/api/moi/preferences")
def preferences(corps: dict = Body(...), p: dict = Depends(joueur)):
    return {"profil": pf.preferences(p["id"], corps.get("theme"), corps.get("skin"), corps.get("egaliseur"))}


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


@app.post("/api/gerer/cle-secours")
def gerer_cle_secours(a: dict = Depends(adulte_gerer)):
    return {"cle_secours": pf.nouvelle_cle_secours()}
