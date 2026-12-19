"""Titres d'une playlist importée qui ne sont pas (encore) dans la bibliothèque (19/12/2026, demande de Tchangy Studio).

Navidrome ne peut ranger dans une playlist que des titres qu'il connaît : les absents sont gardés ici, avec leur place
(« apres » = nombre de vrais titres de la playlist avant eux). Le lecteur les montre en rouge à cette place, avec des liens
pour les acheter. Quand le titre arrive dans la bibliothèque (acheté, rippé), il est retrouvé à la prochaine ouverture
de la playlist, avec le même rapprochement strict que l'import, et prend sa place dans la playlist Navidrome.
"""
from __future__ import annotations

import threading
import time

from . import import_playlists as ip
from . import profils as pf

_verrou = threading.Lock()
REESSAI = 10 * 60          # un même absent n'est recherché qu'une fois toutes les 10 min
PAR_OUVERTURE = 60         # au plus 60 recherches à chaque ouverture (les plus anciennes d'abord)


def initialiser() -> None:
    with _verrou, pf._cx() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS playlist_manquants (
            id INTEGER PRIMARY KEY, playlist TEXT NOT NULL, profil_id TEXT NOT NULL, apres INTEGER NOT NULL,
            artiste TEXT, titre TEXT NOT NULL, album TEXT, duree INTEGER, essai REAL NOT NULL DEFAULT 0, cree REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS playlist_manquants_pl ON playlist_manquants (playlist, profil_id);
        """)


def ajouter(playlist: str, pid: str, absents: list[tuple[int, dict]]) -> None:
    maint = time.time()
    with _verrou, pf._cx() as c:
        c.executemany("INSERT INTO playlist_manquants (playlist, profil_id, apres, artiste, titre, album, duree, essai, cree) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      [(playlist, pid, int(a), t.get("artiste") or "", t.get("titre") or "", t.get("album") or "",
                        int(t.get("duree") or 0), maint, maint) for a, t in absents])


def lister(playlist: str, pid: str) -> list[dict]:
    with pf._cx() as c:
        l = c.execute("SELECT id, apres, artiste, titre, album, duree, essai FROM playlist_manquants WHERE playlist = ? AND profil_id = ? "
                      "ORDER BY apres, id", (playlist, pid)).fetchall()
    return [dict(x) for x in l]


def retirer(mid: int, pid: str) -> bool:
    with _verrou, pf._cx() as c:
        return c.execute("DELETE FROM playlist_manquants WHERE id = ? AND profil_id = ?", (int(mid), pid)).rowcount > 0


def oublier_playlist(playlist: str, pid: str) -> int:
    with _verrou, pf._cx() as c:
        return c.execute("DELETE FROM playlist_manquants WHERE playlist = ? AND profil_id = ?", (playlist, pid)).rowcount


def placer(ids: list[str], manquants: list[dict], resolu: dict, song_id: str) -> int:
    """Insère song_id à la place de l'absent « resolu » dans ids, et décale les absents qui étaient après lui.
    Rend l'index d'insertion. (Fonction pure : testée sans Navidrome.)"""
    k = min(max(0, resolu["apres"]), len(ids))
    ids.insert(k, song_id)
    for m in manquants:
        if m is resolu:
            continue
        if m["apres"] > resolu["apres"] or (m["apres"] == resolu["apres"] and m["id"] > resolu["id"]):
            m["apres"] += 1
    return k


def reessayer(playlist: str, pid: str, ids: list[str], chercher, remplacer, force: bool = False) -> int:
    """Cherche à nouveau les absents ; ceux qui sont maintenant dans la bibliothèque entrent dans la playlist
    (remplacer(ids) réécrit la playlist Navidrome dans le bon ordre). Rend le nombre de titres ajoutés."""
    manquants = lister(playlist, pid)
    maint = time.time()
    a_tester = sorted((m for m in manquants if force or maint - m["essai"] >= REESSAI), key=lambda m: m["essai"])[:PAR_OUVERTURE]
    if not a_tester:
        return 0
    ids = list(ids)
    resolus = []
    for m in a_tester:
        try:
            c = ip.trouver({"artiste": m["artiste"], "titre": m["titre"], "album": m["album"], "duree": m["duree"]}, chercher)
        except Exception:      # noqa: BLE001 — Navidrome indisponible : on réessaiera plus tard
            c = None
        if c and c.get("id"):
            placer(ids, manquants, m, c["id"])
            resolus.append(m)
    if resolus:
        remplacer(ids)
    garde = {m["id"]: m for m in manquants if m not in resolus}
    with _verrou, pf._cx() as c:
        if resolus:
            c.executemany("DELETE FROM playlist_manquants WHERE id = ?", [(m["id"],) for m in resolus])
        c.executemany("UPDATE playlist_manquants SET apres = ?, essai = ? WHERE id = ?",
                      [(m["apres"], maint if m in a_tester else m["essai"], m["id"]) for m in garde.values()])
    return len(resolus)
