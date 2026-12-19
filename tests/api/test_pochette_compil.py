"""Pochette d'une compilation : jamais celle d'un de ses morceaux (Maxi Dance 1 affichait le single d'Ice MC). Sans réseau."""
import os, sys, tempfile
os.environ["SONOWALK_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, "/srv")
from app import pochettes as po   # noqa: E402

appels = []
po._trouver = lambda artiste, album, titre: appels.append((artiste, album, titre)) or None
premier = {"artist": "Ice MC", "title": "It's a Rainy Day (Christmas remix / long mix)"}

po.chercher_album("Various Artists", "Maxi Dance 1", premier)
assert all(a == "" for a, _, _ in appels), f"une compilation a cherché par l'artiste d'un morceau : {appels}"
assert ("", "Maxi Dance 1", premier["title"]) in appels, appels

appels.clear()
po.chercher_album("Ice MC", "Dreadatour", premier)
assert ("Ice MC", "Dreadatour", premier["title"]) in appels, "album d'artiste : le premier morceau aide toujours"
print("pochettes des compilations : OK")
