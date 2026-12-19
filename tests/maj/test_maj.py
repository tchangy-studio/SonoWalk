"""Service de mise à jour : versions, signature des tags, .env. Dans l'image sonowalk-maj, sans réseau."""
import os, subprocess, sys, tempfile
d = tempfile.mkdtemp()
os.environ["MAJ_DOSSIER"] = d
sys.path.insert(0, "/")
import maj   # noqa: E402

assert maj.num("v0.3.10") > maj.num("0.3.9") > maj.num("0.3.3") and maj.num("latest") == () and maj.num("v1.2.x") == ()

open(os.path.join(d, ".env"), "w").write("MUSIQUE_DIR=/m\nSONOWALK_VERSION=0.3.3\nSONOWALK_PORT=8090\n")
maj.ecrire_version("0.3.4")
env = maj.lire_env()
assert env == {"MUSIQUE_DIR": "/m", "SONOWALK_PORT": "8090", "SONOWALK_VERSION": "0.3.4"}, env
assert maj.version_installee() == "0.3.4"

# vrai tag v0.3.3 du dépôt (objet tag et signature extraits par tests/lancer.sh) : accepté avec les clés figées
vrai = "/t/tag-v0.3.3.txt"
if os.path.exists(vrai):
    brut = open(vrai).read()
    i = brut.index("-----BEGIN SSH SIGNATURE-----")
    ok, detail = maj.signature_ok(brut[:i], brut[i:], "/signataires")
    assert ok, detail
    ok, _ = maj.signature_ok(brut[:i].replace("SonoWalk 0.3.3", "SonoWalk 9.9.9"), brut[i:], "/signataires")
    assert not ok, "un tag modifié doit être refusé"
    print("tag v0.3.3 : signature Tchangy Studio reconnue, version modifiée refusée")

# une autre clé (un pirate) : refusée
k = os.path.join(d, "pirate")
subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", k], check=True)
charge = "object abc\ntype commit\ntag v9.9.9\ntagger X\n\nSonoWalk 9.9.9\n"
open(k + ".txt", "w").write(charge)
subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", k, "-n", "git", k + ".txt"], check=True)
ok, detail = maj.signature_ok(charge, open(k + ".txt.sig").read(), "/signataires")
assert not ok, f"clé inconnue acceptée : {detail}"
assert maj.signature_ok("x", "", "/signataires")[0] is False, "tag non signé accepté"
print("mise à jour en un clic : OK")
