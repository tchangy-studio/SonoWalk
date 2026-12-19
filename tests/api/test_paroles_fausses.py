"""Paroles signalées fausses : masquées pour le titre, sans plus interroger LRCLIB ; réversible. Sans réseau."""
import os, sys, tempfile
from pathlib import Path

os.environ["SONOWALK_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, "/srv")
from app import paroles as pa   # noqa: E402

appels = []
pa._appel = lambda chemin, params: appels.append(chemin) or None
pa.signaler_fausses("Quench", "Dreams")
r = pa.chercher("Quench", "Dreams", "Mega Techno 2", "222")
assert r == {"trouve": False, "refuse": True}, r
assert appels == [], f"LRCLIB interrogé malgré le signalement : {appels}"
assert pa.chercher("quench", "DREAMS").get("refuse"), "la casse ne doit pas compter"
pa.signaler_fausses("Quench", "Dreams", False)
r = pa.chercher("Quench", "Dreams", "", "222")
assert not r.get("refuse") and appels, "annulation : la recherche doit reprendre"
try:
    pa.signaler_fausses("", "x")
    raise AssertionError("titre vide accepté")
except ValueError:
    pass
print("paroles fausses : OK")
