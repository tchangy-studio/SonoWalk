"""Absents d'une playlist importée : place gardée, entrée dans la playlist quand le titre arrive. Sans réseau."""
import os, sys, tempfile

os.environ["SONOWALK_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, "/srv")
from app import profils as pf, manquants as mq   # noqa: E402

pf.initialiser()
mq.initialiser()
# playlist source : A, X1, B, X2, X3, C  (X = absents) -> Navidrome a [a, b, c]
mq.ajouter("pl1", "moi", [(1, {"artiste": "Daft Punk", "titre": "One More Time", "duree": 320}),
                          (2, {"artiste": "Cassius", "titre": "Feeling For You", "duree": 230}),
                          (2, {"artiste": "Air", "titre": "Sexy Boy", "duree": 298})])
l = mq.lister("pl1", "moi")
assert [m["apres"] for m in l] == [1, 2, 2] and [m["titre"] for m in l][1:] == ["Feeling For You", "Sexy Boy"], l
assert mq.lister("pl1", "autre") == [], "un autre profil ne voit pas ces absents"

# rien n'arrive : aucune réécriture
ecrit = []
n = mq.reessayer("pl1", "moi", ["a", "b", "c"], lambda q: [], ecrit.append, force=True)
assert n == 0 and ecrit == []

# « Feeling For You » arrive dans la bibliothèque : il va entre b et c, et Sexy Boy le suit
def chercher(q):
    if "feeling" in q.lower():
        return [{"id": "ff", "title": "Feeling for You", "artist": "Cassius", "duration": 231}]
    return []
n = mq.reessayer("pl1", "moi", ["a", "b", "c"], chercher, ecrit.append, force=True)
assert n == 1 and ecrit == [["a", "b", "ff", "c"]], ecrit
l = mq.lister("pl1", "moi")
assert [(m["titre"], m["apres"]) for m in l] == [("One More Time", 1), ("Sexy Boy", 3)], l

# rapprochement strict : un autre titre du même artiste ne compte pas
n = mq.reessayer("pl1", "moi", ["a", "b", "ff", "c"], lambda q: [{"id": "z", "title": "Around the World", "artist": "Daft Punk", "duration": 429}],
                 ecrit.append, force=True)
assert n == 0, "faux rapprochement"

# pas de nouvelle recherche avant 10 min sans force
appels = []
mq.reessayer("pl1", "moi", ["a", "b", "ff", "c"], lambda q: appels.append(q) or [], ecrit.append)
assert appels == [], "recherche trop fréquente"

# retirer, puis oublier la playlist
assert mq.retirer(l[0]["id"], "autre") is False and mq.retirer(l[0]["id"], "moi") is True
assert mq.oublier_playlist("pl1", "moi") == 1 and mq.lister("pl1", "moi") == []

# placer : absent en tête
ids, ms = ["a"], [{"id": 1, "apres": 0}, {"id": 2, "apres": 0}, {"id": 3, "apres": 1}]
assert mq.placer(ids, ms, ms[0], "x") == 0 and ids == ["x", "a"] and [m["apres"] for m in ms] == [0, 1, 2]
print("absents des playlists : OK")
