"""Journal des écoutes et bilan de l'année par profil (18/12/2026, demande de Tchangy Studio : « bilan annuel »).

Chaque écoute validée (scrobble « submission ») passe par SonoWalk avant d'aller à Navidrome (nginx : /rest/scrobble →
/api/relais/scrobble). On garde l'instant et une copie des infos du titre (titre, artiste, album, durée, genre) :
le bilan reste juste même si le fichier change ensuite (CD rippé qui remplace un MP3 → nouvel identifiant).
Rien ne sort de la maison.
"""
from __future__ import annotations

import collections
import datetime as dt
import sqlite3
import threading
import time

from . import profils as pf

_verrou = threading.Lock()
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def initialiser() -> None:
    with _verrou, pf._cx() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS ecoutes (
            id INTEGER PRIMARY KEY, profil_id TEXT NOT NULL, titre_id TEXT NOT NULL, le REAL NOT NULL,
            titre TEXT, artiste TEXT, album TEXT, album_id TEXT, pochette TEXT, duree INTEGER, genre TEXT, annee INTEGER,
            UNIQUE (profil_id, titre_id, le));
        CREATE INDEX IF NOT EXISTS ecoutes_profil_le ON ecoutes (profil_id, le);
        """)


def profil_du_compte(utilisateur: str) -> str | None:
    with pf._cx() as c:
        r = c.execute("SELECT id FROM profils WHERE nd_user = ?", (utilisateur,)).fetchone()
        return r["id"] if r else None


def enregistrer(pid: str, titre_id: str, le: float, infos: dict | None = None) -> bool:
    i = infos or {}
    with _verrou, pf._cx() as c:
        cur = c.execute(
            "INSERT OR IGNORE INTO ecoutes (profil_id, titre_id, le, titre, artiste, album, album_id, pochette, duree, genre, annee) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (pid, titre_id, float(le), i.get("title"), i.get("artist"), i.get("album"), i.get("albumId"), i.get("coverArt"),
             int(i.get("duration") or 0), i.get("genre"), int(i.get("year") or 0) or None))
        return cur.rowcount > 0


def sans_infos(limite: int = 200) -> list[sqlite3.Row]:
    with pf._cx() as c:
        return c.execute("SELECT id, profil_id, titre_id FROM ecoutes WHERE titre IS NULL ORDER BY le DESC LIMIT ?", (limite,)).fetchall()


def completer(eid: int, i: dict) -> None:
    with _verrou, pf._cx() as c:
        c.execute("UPDATE ecoutes SET titre=?, artiste=?, album=?, album_id=?, pochette=?, duree=?, genre=?, annee=? WHERE id=?",
                  (i.get("title"), i.get("artist"), i.get("album"), i.get("albumId"), i.get("coverArt"), int(i.get("duration") or 0),
                   i.get("genre"), int(i.get("year") or 0) or None, eid))


def annees(pid: str) -> list[int]:
    with pf._cx() as c:
        r = c.execute("SELECT DISTINCT CAST(strftime('%Y', le, 'unixepoch', 'localtime') AS INTEGER) a FROM ecoutes "
                      "WHERE profil_id=? ORDER BY a DESC", (pid,)).fetchall()
    return [x["a"] for x in r if x["a"]]


def _premier_artiste(a: str | None) -> str:
    a = (a or "").strip()
    for sep in (" / ", "; ", " feat. ", " Feat. ", " ft. ", " & "):
        if sep in a:
            a = a.split(sep)[0]
    return a.strip() or "Inconnu"


def bilan(pid: str, annee: int) -> dict:
    debut = dt.datetime(annee, 1, 1).timestamp()
    fin = dt.datetime(annee + 1, 1, 1).timestamp()
    with pf._cx() as c:
        lignes = c.execute("SELECT * FROM ecoutes WHERE profil_id=? AND le>=? AND le<? AND titre IS NOT NULL ORDER BY le",
                           (pid, debut, fin)).fetchall()
    if not lignes:
        return {"annee": annee, "ecoutes": 0}
    titres, artistes, albums, genres = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    infos_titre, infos_album, minutes_artiste = {}, {}, collections.Counter()
    par_mois, par_jour, par_heure, par_semaine = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    secondes = 0
    for l in lignes:
        cle = (l["titre"].strip().lower(), _premier_artiste(l["artiste"]).lower())
        titres[cle] += 1
        infos_titre.setdefault(cle, {"titre": l["titre"], "artiste": l["artiste"], "album": l["album"], "pochette": l["pochette"],
                                     "album_id": l["album_id"]})
        art = _premier_artiste(l["artiste"])
        artistes[art] += 1
        minutes_artiste[art] += (l["duree"] or 0) / 60
        if l["album"]:
            ca = (l["album"], l["album_id"] or "")
            albums[ca] += 1
            infos_album.setdefault(ca, {"album": l["album"], "artiste": l["artiste"], "pochette": l["pochette"], "id": l["album_id"]})
        for g in (l["genre"] or "").replace(";", "/").split("/"):
            if g.strip() and g.strip().lower() not in ("other", "unknown", "inconnu", "divers"):
                genres[g.strip()] += 1
        secondes += l["duree"] or 0
        quand = dt.datetime.fromtimestamp(l["le"])
        par_mois[quand.month] += 1
        par_jour[quand.date()] += 1
        par_heure[quand.hour] += 1
        par_semaine[quand.weekday()] += 1
    # plus longue série de jours d'écoute d'affilée
    jours = sorted(par_jour)
    serie = meilleure = 1
    for a, b in zip(jours, jours[1:]):
        serie = serie + 1 if (b - a).days == 1 else 1
        meilleure = max(meilleure, serie)
    jour_record, n_record = max(par_jour.items(), key=lambda x: (x[1], x[0]))
    heure = max(par_heure.items(), key=lambda x: x[1])[0]
    moment = "la nuit" if heure < 6 else "le matin" if heure < 12 else "l'après-midi" if heure < 18 else "le soir"
    premier = lignes[0]
    return {
        "annee": annee,
        "ecoutes": len(lignes),
        "minutes": round(secondes / 60),
        "titres_differents": len(titres),
        "artistes_differents": len(artistes),
        "top_titres": [{**infos_titre[k], "ecoutes": n} for k, n in titres.most_common(5)],
        "top_artistes": [{"artiste": a, "ecoutes": n, "minutes": round(minutes_artiste[a])} for a, n in artistes.most_common(5)],
        "top_albums": [{**infos_album[k], "ecoutes": n} for k, n in albums.most_common(5)],
        "top_genres": [{"genre": g, "ecoutes": n} for g, n in genres.most_common(3)],
        "mois_record": {"mois": MOIS[max(par_mois.items(), key=lambda x: x[1])[0] - 1], "ecoutes": max(par_mois.values())},
        "jour_record": {"jour": f"{JOURS[jour_record.weekday()]} {jour_record.day} {MOIS[jour_record.month - 1]}", "ecoutes": n_record},
        "jour_prefere": JOURS[max(par_semaine.items(), key=lambda x: x[1])[0]],
        "moment": moment,
        "heure": heure,
        "serie": meilleure,
        "premier": {"titre": premier["titre"], "artiste": premier["artiste"], "pochette": premier["pochette"], "album_id": premier["album_id"],
                    "le": f"{dt.datetime.fromtimestamp(premier['le']).day} {MOIS[dt.datetime.fromtimestamp(premier['le']).month - 1]}"},
        "depuis": dt.datetime.fromtimestamp(premier["le"]).strftime("%d/%m/%Y"),
    }
