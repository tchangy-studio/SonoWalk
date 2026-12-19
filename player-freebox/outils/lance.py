#!/usr/bin/env python3
"""Lance une appli QML sur le Freebox Player en mode développeur, sans Qt Creator.

Même protocole que le greffon officiel de Free (github.com/fbx/freebox-qtcreator-plugin) :
  1. on sert le dossier de l'appli en HTTP (le Player vient y chercher manifest.json, les .qml et le reste) ;
  2. on demande au Player de la lancer : JSON-RPC « debug_qml_app » sur http://<player>/pub/devel ;
  3. le Player donne deux ports où lire ce que l'appli écrit (console.log, erreurs QML) : on les recopie ici.
L'appli vit tant que ce serveur tourne : le Player relit ses fichiers chez nous.

  fbx-lance.py <dossier> [--player 192.168.1.30] [--port 8765] [--entree main] [--duree 0] [--servir-seulement]
"""
import argparse, functools, http.server, json, socket, sys, threading, time, urllib.request

p = argparse.ArgumentParser()
p.add_argument("dossier")
p.add_argument("--player", default="192.168.1.30")
p.add_argument("--port", type=int, default=8765)
p.add_argument("--entree", default="main")
p.add_argument("--duree", type=int, default=0, help="secondes avant d'arrêter (0 = jusqu'à l'interruption)")
p.add_argument("--servir-seulement", action="store_true", help="ne lance rien sur le Player, sert seulement les fichiers")
a = p.parse_args()


def dit(*t):
    print(time.strftime("%H:%M:%S"), *t, flush=True)


class Fichiers(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        dit("HTTP", self.client_address[0], fmt % args)


serveur = http.server.ThreadingHTTPServer(("0.0.0.0", a.port), functools.partial(Fichiers, directory=a.dossier))
threading.Thread(target=serveur.serve_forever, daemon=True).start()

# notre adresse vue du Player
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.connect((a.player, 80))
moi = s.getsockname()[0]
s.close()
dit(f"fichiers de {a.dossier} servis sur http://{moi}:{a.port}/")


def suit(port, nom):
    try:
        c = socket.create_connection((a.player, port), timeout=10)
        c.settimeout(None)
        reste = b""
        while True:
            d = c.recv(4096)
            if not d:
                break
            reste += d
            *lignes, reste = reste.split(b"\n")
            for l in lignes:
                dit(nom, l.decode("utf-8", "replace"))
        dit(nom, "(fermé par le Player : l'appli s'est arrêtée)")
    except OSError as e:
        dit(nom, "connexion impossible :", e)


if not a.servir_seulement:
    demande = {"jsonrpc": "2.0", "method": "debug_qml_app", "id": "1",
               "params": {"manifest_url": f"http://{moi}:{a.port}/manifest.json", "entry_point": a.entree, "wait": False}}
    req = urllib.request.Request(f"http://{a.player}/pub/devel", data=json.dumps(demande).encode(), headers={"Content-Type": "application/json"})
    try:
        rep = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:  # noqa
        dit("le Player ne répond pas :", e)
        sys.exit(2)
    dit("réponse du Player :", json.dumps(rep, ensure_ascii=False))
    if "error" in rep:
        sys.exit(3)
    r = rep.get("result") or {}
    for cle, nom in (("stdout_port", "APPLI"), ("stderr_port", "ERREUR")):
        if r.get(cle):
            threading.Thread(target=suit, args=(r[cle], nom), daemon=True).start()

try:
    if a.duree:
        time.sleep(a.duree)
    else:
        while True:
            time.sleep(3600)
except KeyboardInterrupt:
    pass
dit("arrêt du serveur de fichiers")
