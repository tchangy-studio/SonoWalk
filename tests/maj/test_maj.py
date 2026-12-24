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
# Navidrome : la version voulue est celle du docker-compose.yml ; on ne touche qu'à une version numérotée plus ancienne
if os.path.exists("/t/docker-compose.yml"):
    kit = open("/t/docker-compose.yml").read()
    assert maj.navidrome_ecrit(kit) == maj.NAVIDROME, (maj.navidrome_ecrit(kit), maj.NAVIDROME)
    f = os.path.join(d, "docker-compose.yml")
    def essai(image):
        open(f, "w").write(kit.replace(f"deluan/navidrome:{maj.NAVIDROME}", image))
        return maj.navidrome_a_faire()
    assert essai("deluan/navidrome:0.64.2")[2] == "0.64.2"
    for autre in (f"deluan/navidrome:{maj.NAVIDROME}", "deluan/navidrome:latest", "deluan/navidrome:99.0.0", "ghcr.io/x/navidrome:0.1.0", "deluan/navidrome:pr-12"):
        assert essai(autre) is None, autre
    essai("deluan/navidrome:0.64.2")
    neuf = maj.LIGNE_NAVIDROME.sub(lambda m: m.group(1) + maj.NAVIDROME + m.group(3), open(f).read())
    assert neuf == kit, "seule la version doit changer"
    open(os.path.join(d, f".navidrome-{maj.NAVIDROME}-echec"), "w").write("x")
    assert maj.navidrome_a_faire() is None and maj.ETAT["navidrome"]["erreur"], "un échec ne se répète pas en boucle"
print("mise à jour en un clic : OK")
