"""Profils, codes et sessions de SonoWalk — tout est gardé sur le serveur (data/sonowalk.db).

Chaque profil a son propre compte Navidrome, créé automatiquement par SonoWalk avec un mot de passe aléatoire
que personne n'a besoin de connaître : la page reçoit seulement un jeton Subsonic (md5(mot de passe + sel)).

- Adultes : code à 4 chiffres haché (Argon2), blocage progressif après 5 erreurs, code provisoire à remplacer
  à la première connexion, clé de secours donnée à l'installation (hachée aussi).
- Enfants : code image (3 dessins parmi 9), visible des adultes dans Gérer. Pas de procédure d'oubli.
- Sessions : un jeton aléatoire dans un cookie HttpOnly. « Gérer » demande sa propre session, courte.
Aucun prénom en dur : le premier adulte est créé par l'assistant de première installation.
"""
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

DATA = Path(os.environ.get("SONOWALK_DATA", "/data"))
BASE = DATA / "sonowalk.db"
COULEURS = ["#FF8A3D", "#F2C14E", "#7FD1B9", "#4FB3FF", "#FF8FB1", "#B8E05A", "#C9C3B8", "#A78BFA"]
DUREE_SESSION = 12 * 3600
# avatars possibles (même liste que app/js/avatar.js) : animal ou objet de musique, ou initiale sur un des 8 dégradés
_EMOJIS_AVATAR = ("🦊 🐱 🐻 🐼 🐨 🐶 🐰 🦁 🐯 🐸 🐵 🦄 🐧 🐙 🦉 🐢 "
                  "🎧 📻 🎸 🎹 🥁 🎷 🎺 🎻 💿 🎤 🎵 📼").split()
AVATARS = {"e:" + e for e in _EMOJIS_AVATAR} | {f"d:{i}" for i in range(8)} | {f"p:{i}" for i in range(12)} \
    | {f"i:{f}-{n:02d}" for f in ("perso", "animal", "musique") for n in range(1, 13)}   # i: avatars illustrés (app/avatars)
DUREE_GERER = 20 * 60
# genre de session (colonne `gerer`) : 0 = profil, 1 = Gérer, 2 = appli de la télé (routes /api/recepteur/ seulement)
TELE = 2
_ph = PasswordHasher()
_verrou = threading.Lock()


class ErreurCode(Exception):
    """Code refusé ; `attente` = secondes avant de pouvoir réessayer (0 si pas bloqué)."""

    def __init__(self, message: str, attente: int = 0):
        super().__init__(message)
        self.attente = attente


def _cx() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(BASE, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def initialiser() -> None:
    with _verrou, _cx() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS profils (
            id TEXT PRIMARY KEY, nom TEXT NOT NULL, couleur TEXT NOT NULL, type TEXT NOT NULL CHECK (type IN ('enfant','parent')),
            minutes INTEGER NOT NULL DEFAULT 30, actif INTEGER NOT NULL DEFAULT 1, ordre INTEGER NOT NULL DEFAULT 0,
            code_image TEXT, pin_hash TEXT, pin_provisoire INTEGER NOT NULL DEFAULT 0,
            favoris TEXT NOT NULL DEFAULT '[]',
            theme TEXT NOT NULL DEFAULT 'clair', skin TEXT NOT NULL DEFAULT 'retro-99',
            nd_id TEXT, nd_user TEXT, nd_pass TEXT);
        CREATE TABLE IF NOT EXISTS sessions (jeton TEXT PRIMARY KEY, profil_id TEXT NOT NULL, gerer INTEGER NOT NULL DEFAULT 0, expire INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS echecs (cle TEXT PRIMARY KEY, nombre INTEGER NOT NULL, bloque_jusqua INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS reglages (cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reprises (profil_id TEXT PRIMARY KEY, appareil TEXT NOT NULL, nom TEXT NOT NULL,
            etat TEXT NOT NULL, file TEXT NOT NULL, le REAL NOT NULL);
        """)
        colonnes = {r["name"] for r in c.execute("PRAGMA table_info(profils)").fetchall()}
        if "egaliseur" not in colonnes:   # ajouté le 24/11 : réglage de l'égaliseur par profil
            c.execute("ALTER TABLE profils ADD COLUMN egaliseur TEXT")
        if "hors_ligne_mo" not in colonnes:   # ajouté le 24/11 : place maximale de la musique hors ligne (Mo)
            c.execute("ALTER TABLE profils ADD COLUMN hors_ligne_mo INTEGER")
        if "avatar" not in colonnes:   # ajouté le 02/12 : avatar choisi dans la fiche (sinon l'initiale)
            c.execute("ALTER TABLE profils ADD COLUMN avatar TEXT")
        c.execute("DELETE FROM sessions WHERE expire < ?", (int(time.time()),))
    os.chmod(BASE, 0o600)


# ---------------------------------------------------------------- lecture
def _publique(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "nom": r["nom"], "couleur": r["couleur"], "type": r["type"], "minutes": r["minutes"],
            "actif": bool(r["actif"]), "a_code_image": bool(r["code_image"]), "pin_provisoire": bool(r["pin_provisoire"]),
            "theme": r["theme"], "skin": r["skin"],
            "egaliseur": json.loads(r["egaliseur"]) if "egaliseur" in r.keys() and r["egaliseur"] else None,
            "hors_ligne_mo": _limite_hors_ligne(r),
            "avatar": r["avatar"] if "avatar" in r.keys() else None}


LIMITES_HORS_LIGNE = (0, 500, 1000, 2000, 4000, 8000, 16000, 32000)   # 0 = pas de musique hors ligne


def _limite_hors_ligne(r: sqlite3.Row) -> int:
    v = r["hors_ligne_mo"] if "hors_ligne_mo" in r.keys() else None
    return v if v is not None else (4000 if r["type"] == "parent" else 1000)


def _complete(r: sqlite3.Row) -> dict:
    """Pour Gérer : le code image des enfants est visible des adultes (décision de la maison)."""
    return {**_publique(r), "code_image": json.loads(r["code_image"]) if r["code_image"] else None,
            "a_pin": bool(r["pin_hash"])}


def liste(complete: bool = False) -> list[dict]:
    with _cx() as c:
        rows = c.execute("SELECT * FROM profils ORDER BY ordre, rowid").fetchall()
    return [(_complete if complete else _publique)(r) for r in rows]


def installe() -> bool:
    with _cx() as c:
        return c.execute("SELECT 1 FROM profils WHERE type='parent' AND pin_hash IS NOT NULL").fetchone() is not None


def _profil(c, pid: str) -> sqlite3.Row | None:
    return c.execute("SELECT * FROM profils WHERE id=?", (pid,)).fetchone()


# ---------------------------------------------------------------- codes
def _pin_valide(pin) -> str:
    pin = str(pin or "")
    if len(pin) != 4 or not pin.isdigit():
        raise ValueError("Le code doit faire 4 chiffres.")
    return pin


def _code_image_valide(code):
    if code is None:
        return None
    if not (isinstance(code, list) and len(code) == 3 and all(isinstance(i, int) and 0 <= i <= 8 for i in code)):
        raise ValueError("Le code image doit être 3 dessins parmi 9.")
    return code


def _controle_blocage(c, cle: str) -> None:
    r = c.execute("SELECT * FROM echecs WHERE cle=?", (cle,)).fetchone()
    if r and r["bloque_jusqua"] > time.time():
        attente = int(r["bloque_jusqua"] - time.time()) + 1
        raise ErreurCode(f"Trop d'essais. Réessaie dans {attente} s.", attente)


def _echec(c, cle: str, seuil: int = 5) -> ErreurCode:
    r = c.execute("SELECT nombre FROM echecs WHERE cle=?", (cle,)).fetchone()
    n = (r["nombre"] if r else 0) + 1
    attente = min(3600, 30 * 2 ** (n - seuil)) if n >= seuil else 0
    c.execute("INSERT INTO echecs (cle, nombre, bloque_jusqua) VALUES (?,?,?) "
              "ON CONFLICT(cle) DO UPDATE SET nombre=excluded.nombre, bloque_jusqua=excluded.bloque_jusqua",
              (cle, n, int(time.time()) + attente))
    c.commit()          # l'erreur est levée juste après : sans ça, l'essai raté serait annulé avec la transaction
    if attente:
        return ErreurCode(f"Code incorrect. Trop d'essais : réessaie dans {attente} s.", attente)
    reste = seuil - n
    return ErreurCode("Code incorrect." + (f" Encore {reste} essai{'s' if reste > 1 else ''} avant un blocage." if reste <= 2 else ""))


def _reussite(c, cle: str) -> None:
    c.execute("DELETE FROM echecs WHERE cle=?", (cle,))


def _verifier_hash(h: str | None, valeur: str) -> bool:
    if not h:
        return False
    try:
        return _ph.verify(h, valeur)
    except (VerificationError, InvalidHashError):
        return False


# ---------------------------------------------------------------- sessions
def _nouvelle_session(c, pid: str, gerer: bool | int) -> str:
    jeton = secrets.token_urlsafe(32)
    c.execute("INSERT INTO sessions (jeton, profil_id, gerer, expire) VALUES (?,?,?,?)",
              (jeton, pid, int(gerer), int(time.time()) + (DUREE_GERER if int(gerer) == 1 else DUREE_SESSION)))
    return jeton


def session(jeton: str | None, gerer: bool | int = False) -> dict | None:
    if not jeton:
        return None
    with _cx() as c:
        s = c.execute("SELECT * FROM sessions WHERE jeton=? AND gerer=? AND expire>?", (jeton, int(gerer), int(time.time()))).fetchone()
        if not s:
            return None
        p = _profil(c, s["profil_id"])
        if not p or not p["actif"]:
            return None
        if int(gerer) == 1:   # la session Gérer se prolonge tant qu'on s'en sert
            c.execute("UPDATE sessions SET expire=? WHERE jeton=?", (int(time.time()) + DUREE_GERER, jeton))
        return _publique(p)


def session_tele(pid: str) -> str:
    """Session de profil pour l'appli de la télé (Freebox Player) : ouverte par le serveur quand ce profil diffuse vers
    elle, ou après le code saisi à la télécommande. Même durée qu'une session du téléphone, mais elle n'ouvre que les
    routes de la télé (/api/recepteur/) : ce n'est pas une session de profil complète (audit sécurité du 03/12)."""
    with _verrou, _cx() as c:
        return _nouvelle_session(c, pid, gerer=TELE)


def fermer_session(jeton: str | None) -> None:
    if jeton:
        with _cx() as c:
            c.execute("DELETE FROM sessions WHERE jeton=?", (jeton,))


# ---------------------------------------------------------------- installation
def installer(nom: str, pin, couleur: str | None = None) -> tuple[dict, str, str]:
    """Premier adulte + clé de secours (montrée une seule fois). Refusé si un adulte existe déjà."""
    nom = (nom or "").strip()[:30]
    if not nom:
        raise ValueError("Indique un prénom.")
    pin = _pin_valide(pin)
    cle = "-".join(secrets.token_hex(2).upper() for _ in range(4))
    with _verrou, _cx() as c:
        if c.execute("SELECT 1 FROM profils WHERE type='parent' AND pin_hash IS NOT NULL").fetchone():
            raise PermissionError("SonoWalk est déjà installé.")
        pid = "p" + secrets.token_hex(4)
        c.execute("INSERT INTO profils (id, nom, couleur, type, minutes, actif, ordre, pin_hash) VALUES (?,?,?,?,?,?,?,?)",
                  (pid, nom, couleur or COULEURS[3], "parent", 0, 1, 0, _ph.hash(pin)))
        c.execute("INSERT INTO reglages (cle, valeur) VALUES ('cle_secours', ?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
                  (_ph.hash(cle),))
        jeton = _nouvelle_session(c, pid, gerer=True)
        return _publique(_profil(c, pid)), cle, jeton


def nouvelle_cle_secours() -> str:
    cle = "-".join(secrets.token_hex(2).upper() for _ in range(4))
    with _cx() as c:
        c.execute("INSERT INTO reglages (cle, valeur) VALUES ('cle_secours', ?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
                  (_ph.hash(cle),))
    return cle


# ---------------------------------------------------------------- connexion
def connecter(pid: str, pin=None, code_image=None) -> tuple[dict, str]:
    with _verrou, _cx() as c:
        p = _profil(c, pid)
        if not p or not p["actif"]:
            raise ErreurCode("Ce profil n'est pas activé.")
        cle = "profil:" + pid
        _controle_blocage(c, cle)
        if p["type"] == "parent":
            if not _verifier_hash(p["pin_hash"], str(pin or "")):
                raise _echec(c, cle)
        elif p["code_image"]:
            if code_image != json.loads(p["code_image"]):
                raise _echec(c, cle, seuil=8)
        _reussite(c, cle)
        return _publique(p), _nouvelle_session(c, pid, gerer=False)


def verifier_pin(pid: str, pin) -> None:
    """Code d'un adulte redemandé pour une action sensible (inscrire ou retirer une empreinte, audit du 18/12) : un profil
    resté ouvert ne suffit pas. Même compteur d'erreurs et même blocage que la connexion."""
    with _verrou, _cx() as c:
        p = _profil(c, pid)
        if not p or p["type"] != "parent":
            raise ErreurCode("Réservé aux adultes.")
        cle = "profil:" + pid
        _controle_blocage(c, cle)
        if not _verifier_hash(p["pin_hash"], str(pin or "")):
            raise _echec(c, cle)
        _reussite(c, cle)


def connecter_reconnu(pid: str, gerer: bool = False) -> tuple[dict, str]:
    """Adulte déjà reconnu par son empreinte (passkeys.py) : session de profil, ou de Gérer."""
    with _verrou, _cx() as c:
        p = _profil(c, pid)
        if not p or not p["actif"] or p["type"] != "parent":
            raise ErreurCode("Ce profil n'est pas activé.")
        _reussite(c, "gerer" if gerer else "profil:" + pid)
        return _publique(p), _nouvelle_session(c, pid, gerer=gerer)


def ouvrir_gerer(pin) -> tuple[dict, str]:
    """Le code de n'importe quel adulte actif ouvre Gérer."""
    pin = str(pin or "")
    with _verrou, _cx() as c:
        _controle_blocage(c, "gerer")
        for p in c.execute("SELECT * FROM profils WHERE type='parent' AND actif=1 AND pin_hash IS NOT NULL").fetchall():
            if _verifier_hash(p["pin_hash"], pin):
                _reussite(c, "gerer")
                return _publique(p), _nouvelle_session(c, p["id"], gerer=True)
        raise _echec(c, "gerer")


def changer_pin(pid: str, ancien, nouveau) -> dict:
    nouveau = _pin_valide(nouveau)
    with _verrou, _cx() as c:
        p = _profil(c, pid)
        if not p or p["type"] != "parent":
            raise ValueError("Profil inconnu.")
        cle = "profil:" + pid
        _controle_blocage(c, cle)
        if not _verifier_hash(p["pin_hash"], str(ancien or "")):
            raise _echec(c, cle)
        _reussite(c, cle)
        c.execute("UPDATE profils SET pin_hash=?, pin_provisoire=0 WHERE id=?", (_ph.hash(nouveau), pid))
        return _publique(_profil(c, pid))


def pin_par_cle_secours(pid: str, cle_secours: str, nouveau) -> dict:
    nouveau = _pin_valide(nouveau)
    with _verrou, _cx() as c:
        _controle_blocage(c, "secours")
        r = c.execute("SELECT valeur FROM reglages WHERE cle='cle_secours'").fetchone()
        if not r or not _verifier_hash(r["valeur"], (cle_secours or "").strip().upper()):
            raise _echec(c, "secours", seuil=3)
        p = _profil(c, pid)
        if not p or p["type"] != "parent":
            raise ValueError("Profil inconnu.")
        _reussite(c, "secours")
        _reussite(c, "profil:" + pid)
        c.execute("UPDATE profils SET pin_hash=?, pin_provisoire=0 WHERE id=?", (_ph.hash(nouveau), pid))
        return _publique(_profil(c, pid))


def definir_pin_provisoire(pid: str, pin) -> None:
    """Depuis Gérer : code provisoire, à remplacer par l'adulte à sa première connexion."""
    pin = _pin_valide(pin)
    with _verrou, _cx() as c:
        p = _profil(c, pid)
        if not p or p["type"] != "parent":
            raise ValueError("Profil adulte inconnu.")
        c.execute("UPDATE profils SET pin_hash=?, pin_provisoire=1 WHERE id=?", (_ph.hash(pin), pid))
        _reussite(c, "profil:" + pid)


def reinitialiser_pin(nom: str, pin) -> str:
    """Commande serveur (code oublié, seul adulte) : code provisoire à remplacer à la connexion."""
    pin = _pin_valide(pin)
    with _verrou, _cx() as c:
        rows = c.execute("SELECT * FROM profils WHERE type='parent' AND lower(nom)=lower(?)", (nom.strip(),)).fetchall()
        if len(rows) != 1:
            raise ValueError(f"Aucun adulte unique nommé « {nom} ».")
        c.execute("UPDATE profils SET pin_hash=?, pin_provisoire=1, actif=1 WHERE id=?", (_ph.hash(pin), rows[0]["id"]))
        c.execute("DELETE FROM echecs")
        return rows[0]["nom"]


# ---------------------------------------------------------------- gestion (Gérer)
def enregistrer_liste(nouvelle: list[dict]) -> list[dict]:
    """Remplace la liste des profils. Les codes adultes ne passent pas par ici (routes dédiées)."""
    with _verrou, _cx() as c:
        existants = {r["id"]: r for r in c.execute("SELECT * FROM profils").fetchall()}
        gardes, a_inserer, limites = [], [], {}
        avatars = {}
        for ordre, p in enumerate(nouvelle):
            nom = (p.get("nom") or "").strip()[:30] or "Joueur"
            type_ = p.get("type") if p.get("type") in ("enfant", "parent") else "enfant"
            couleur = p.get("couleur") if p.get("couleur") in COULEURS else COULEURS[ordre % len(COULEURS)]
            minutes = max(0, min(1440, int(p.get("minutes") or 0)))
            code = _code_image_valide(p.get("code_image")) if type_ == "enfant" else None
            pid = p.get("id") if p.get("id") in existants else "p" + secrets.token_hex(4)
            gardes.append(pid)
            a_inserer.append((pid, nom, couleur, type_, minutes, int(bool(p.get("actif", True))), ordre,
                              json.dumps(code) if code else None))
            limite = p.get("hors_ligne_mo")
            avatars[pid] = p.get("avatar") if p.get("avatar") in AVATARS else None
            limites[pid] = int(limite) if isinstance(limite, (int, float)) and int(limite) in LIMITES_HORS_LIGNE else None
        for pid, nom, couleur, type_, minutes, actif, ordre, code in a_inserer:
            if pid in existants:
                ancien = existants[pid]
                pin_hash = ancien["pin_hash"] if type_ == "parent" else None
                c.execute("UPDATE profils SET nom=?, couleur=?, type=?, minutes=?, actif=?, ordre=?, code_image=?, pin_hash=?, "
                          "pin_provisoire=CASE WHEN ?='parent' THEN pin_provisoire ELSE 0 END WHERE id=?",
                          (nom, couleur, type_, minutes, actif, ordre, code, pin_hash, type_, pid))
            else:
                c.execute("INSERT INTO profils (id, nom, couleur, type, minutes, actif, ordre, code_image) VALUES (?,?,?,?,?,?,?,?)",
                          (pid, nom, couleur, type_, minutes, actif, ordre, code))
        for pid, limite in limites.items():
            if limite is not None:
                c.execute("UPDATE profils SET hors_ligne_mo=? WHERE id=?", (limite, pid))
        for pid, av in avatars.items():
            c.execute("UPDATE profils SET avatar=? WHERE id=?", (av, pid))
        for pid in set(existants) - set(gardes):
            c.execute("DELETE FROM profils WHERE id=?", (pid,))
            c.execute("DELETE FROM sessions WHERE profil_id=?", (pid,))
        if not c.execute("SELECT 1 FROM profils WHERE type='parent' AND actif=1 AND pin_hash IS NOT NULL").fetchone():
            c.rollback()
            raise ValueError("Il faut garder au moins un adulte actif avec un code.")
        rows = c.execute("SELECT * FROM profils ORDER BY ordre, rowid").fetchall()
        return [_complete(r) for r in rows]


def supprimes_depuis(avant: set[str]) -> set[str]:
    with _cx() as c:
        return avant - {r["id"] for r in c.execute("SELECT id FROM profils").fetchall()}


# ---------------------------------------------------------------- favoris
def favoris(pid: str) -> list[str]:
    with _cx() as c:
        r = _profil(c, pid)
        return json.loads(r["favoris"]) if r else []


def enregistrer_favoris(pid: str, liste_: list[str]) -> list[str]:
    liste_ = [str(x)[:300] for x in liste_][:2000]
    with _cx() as c:
        c.execute("UPDATE profils SET favoris=? WHERE id=?", (json.dumps(liste_), pid))
    return liste_


# ---------------------------------------------------------------- réglages, comptes Navidrome, préférences
def reglage(cle: str) -> str | None:
    with _cx() as c:
        r = c.execute("SELECT valeur FROM reglages WHERE cle=?", (cle,)).fetchone()
        return r["valeur"] if r else None


def definir_reglage(cle: str, valeur: str) -> None:
    with _cx() as c:
        c.execute("INSERT INTO reglages (cle, valeur) VALUES (?, ?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur", (cle, valeur))


def compte(pid: str) -> dict | None:
    with _cx() as c:
        r = _profil(c, pid)
        if not r or not r["nd_user"]:
            return None
        return {"id": r["nd_id"], "utilisateur": r["nd_user"], "mot_de_passe": r["nd_pass"]}


def lier_compte(pid: str, nd_id: str, utilisateur: str, mot_de_passe: str) -> None:
    with _cx() as c:
        c.execute("UPDATE profils SET nd_id=?, nd_user=?, nd_pass=? WHERE id=?", (nd_id, utilisateur, mot_de_passe, pid))


def sans_compte() -> list[dict]:
    with _cx() as c:
        return [{"id": r["id"], "nom": r["nom"]} for r in c.execute("SELECT id, nom FROM profils WHERE nd_user IS NULL").fetchall()]


def _egaliseur_valide(e) -> str | None:
    if not isinstance(e, dict):
        return None
    borne = lambda v: max(-12, min(12, float(v))) if isinstance(v, (int, float)) else 0
    gains = e.get("gains")
    if not (isinstance(gains, list) and len(gains) == 10):
        return None
    return json.dumps({"actif": bool(e.get("actif", True)), "preampli": borne(e.get("preampli", 0)),
                       "gains": [borne(g) for g in gains], "nom": str(e.get("nom") or "")[:30]})


def preferences(pid: str, theme: str | None = None, skin: str | None = None, egaliseur=None) -> dict:
    with _cx() as c:
        eq = _egaliseur_valide(egaliseur)
        if eq:
            c.execute("UPDATE profils SET egaliseur=? WHERE id=?", (eq, pid))
        if theme in ("clair", "sombre"):
            c.execute("UPDATE profils SET theme=? WHERE id=?", (theme, pid))
        if skin and len(skin) <= 60 and all(ch.isalnum() or ch in "-_" for ch in skin):
            c.execute("UPDATE profils SET skin=? WHERE id=?", (skin, pid))
        return _publique(_profil(c, pid))


# ---------------------------------------------------------------- reprendre sur un autre appareil (18/12)
# Chaque appareil envoie où il en est (file, titre, position) ; un autre appareil du même profil peut reprendre là.
# La file n'est renvoyée que si elle a changé (clé) ; un appareil qui joue encore alors qu'un autre a repris depuis
# reçoit « repris ailleurs » et se met en pause.
_REPETITIONS = {"non", "tout", "un"}


def reprise(pid: str) -> dict:
    with _cx() as c:
        r = c.execute("SELECT * FROM reprises WHERE profil_id=?", (pid,)).fetchone()
    if not r:
        return {}
    return {"appareil": r["appareil"], "nom": r["nom"], "le": r["le"], **json.loads(r["etat"]), "file": json.loads(r["file"])}


def garder_reprise(pid: str, d: dict) -> dict:
    appareil, nom = str(d.get("appareil") or "")[:64], str(d.get("nom") or "un appareil")[:60]
    if not appareil:
        raise ValueError("Appareil inconnu.")
    try:
        index, position, depuis = int(d.get("index", 0)), float(d.get("position", 0)), float(d.get("depuis") or 0)
    except (TypeError, ValueError):
        raise ValueError("Position invalide.")
    etat = {"index": max(0, index), "position": max(0.0, position), "enLecture": bool(d.get("enLecture")),
            "repetition": d.get("repetition") if d.get("repetition") in _REPETITIONS else "non",
            "aleatoire": bool(d.get("aleatoire")), "cle": str(d.get("cle") or "")[:64]}
    file = d.get("file")
    if file is not None:
        if not isinstance(file, list) or not file:
            raise ValueError("File invalide.")
        file_json = json.dumps(file[:300], ensure_ascii=False)
        if len(file_json) > 800_000:
            raise ValueError("File trop grande.")
    maintenant = time.time()
    with _verrou, _cx() as c:
        avant = c.execute("SELECT appareil, nom, etat, le FROM reprises WHERE profil_id=?", (pid,)).fetchone()
        if avant and avant["appareil"] != appareil:
            a = json.loads(avant["etat"])
            if depuis and avant["le"] > depuis and a.get("enLecture"):    # un autre appareil a repris depuis notre dernier envoi
                return {"reprisAilleurs": avant["nom"]}
        if file is None:
            if not avant or avant["appareil"] != appareil or json.loads(avant["etat"]).get("cle") != etat["cle"]:
                return {"besoinFile": True}
            c.execute("UPDATE reprises SET nom=?, etat=?, le=? WHERE profil_id=?", (nom, json.dumps(etat), maintenant, pid))
        else:
            c.execute("INSERT INTO reprises (profil_id, appareil, nom, etat, file, le) VALUES (?,?,?,?,?,?) "
                      "ON CONFLICT(profil_id) DO UPDATE SET appareil=excluded.appareil, nom=excluded.nom, etat=excluded.etat, "
                      "file=excluded.file, le=excluded.le", (pid, appareil, nom, json.dumps(etat), file_json, maintenant))
    return {"ok": True, "le": maintenant}
