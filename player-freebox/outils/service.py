#!/usr/bin/env python3
"""Service SonoWalk pour le Freebox Player — tourne en permanence à côté du Player (ici : la VM de la Freebox).

Il fait trois choses, pour que l'appli du Player se gère toute seule :
  1. il sert les fichiers de l'appli (port 8765) : le Player vient y lire manifest.json, main.qml, les polices ;
  2. il relaie vers le serveur SonoWalk de la maison les requêtes de l'appli (port 8766) : le bac à sable de l'appli
     ne joint pas le réseau de la maison, cette machine si ;
  3. il garde une ligne ouverte vers SonoWalk (« lanceur ») : quand quelqu'un choisit le Player dans « Diffuser » alors
     que l'appli est fermée, SonoWalk le dit ici et le service la lance sur le Player (mode développeur, « debug_qml_app »).

  service.py --appli ~/sonowalk-player [--sonowalk http://192.168.1.20:8090] [--player 192.168.1.30] [--id freebox-salon] [--nom "Freebox Player (salon)"]
"""
import argparse, functools, http.server, json, signal, socket, threading, time, urllib.error, urllib.parse, urllib.request

p = argparse.ArgumentParser()
p.add_argument("--appli", required=True, help="dossier de l'appli (manifest.json, main.qml…)")
p.add_argument("--sonowalk", default="http://192.168.1.20:8090")
p.add_argument("--player", default="192.168.1.30")
p.add_argument("--id", default="freebox-salon")
p.add_argument("--nom", default="Freebox Player (salon)")
p.add_argument("--port-fichiers", type=int, default=8765)
p.add_argument("--port-relais", type=int, default=8766)
a = p.parse_args()
AUTORISES = ("/api/recepteur/", "/rest/getCoverArt")      # le relais ne laisse rien passer d'autre


def dit(*t):
    print(time.strftime("%H:%M:%S"), *t, flush=True)


# ---------------------------------------------------------------- 1. fichiers de l'appli
class Fichiers(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass


# ---------------------------------------------------------------- 2. relais vers SonoWalk
class Relais(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _passer(self):
        if not self.path.startswith(AUTORISES):
            self.send_error(404)
            return
        n = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(n) if n else None
        req = urllib.request.Request(a.sonowalk + self.path, data=corps, method=self.command)
        if self.headers.get("Content-Type"):
            req.add_header("Content-Type", self.headers["Content-Type"])
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                donnees, code, type_ = r.read(), r.status, r.headers.get("Content-Type", "application/octet-stream")
        except urllib.error.HTTPError as e:
            donnees, code, type_ = e.read(), e.code, e.headers.get("Content-Type", "text/plain")
        except Exception as e:  # noqa: BLE001
            donnees, code, type_ = str(e).encode(), 502, "text/plain"
        try:
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(donnees)))
            self.end_headers()
            self.wfile.write(donnees)
        except OSError:
            pass                       # l'appli a raccroché (fermée, ou attente abandonnée)

    do_GET = do_POST = _passer

    def log_message(self, fmt, *args):
        pass


# ---------------------------------------------------------------- 3. lancement de l'appli à la demande
def moi():
    """Notre adresse vue du Player."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((a.player, 80))
        return s.getsockname()[0]
    finally:
        s.close()


def suivre(port, nom):
    """Recopie ce que l'appli écrit (erreurs QML, console.log), sans le bruit des requêtes."""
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
                t = l.decode("utf-8", "replace")
                if "GET 200" not in t and "qmldir" not in t:
                    dit(nom, t[:300])
        dit(nom, "(fermé par le Player : l'appli s'est arrêtée)")
    except OSError as e:
        dit(nom, "suivi impossible :", e)


def lancer():
    demande = {"jsonrpc": "2.0", "method": "debug_qml_app", "id": "1",
               "params": {"manifest_url": f"http://{moi()}:{a.port_fichiers}/manifest.json", "entry_point": "main", "wait": False}}
    req = urllib.request.Request(f"http://{a.player}/pub/devel", data=json.dumps(demande).encode(), headers={"Content-Type": "application/json"})
    try:
        rep = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:  # noqa: BLE001
        dit("lancement : le Player ne répond pas :", e)
        return
    if "error" in rep:
        dit("lancement refusé par le Player :", json.dumps(rep["error"], ensure_ascii=False))
        return
    dit("appli lancée sur le Player")
    r = rep.get("result") or {}
    if r.get("stderr_port"):
        threading.Thread(target=suivre, args=(r["stderr_port"], "APPLI"), daemon=True).start()


def lanceur():
    q = urllib.parse.urlencode({"id": a.id, "nom": a.nom})
    relie = None
    while True:
        try:
            with urllib.request.urlopen(f"{a.sonowalk}/api/recepteur/lanceur?{q}", timeout=40) as r:
                ordre = json.load(r)
            if relie is not True:
                dit("relié à SonoWalk :", a.sonowalk)
                relie = True
            if ordre.get("lancer"):
                dit("SonoWalk demande l'appli")
                lancer()
        except Exception as e:  # noqa: BLE001
            if relie is not False:
                dit("SonoWalk ne répond pas :", e)
                relie = False
            time.sleep(5)


http.server.ThreadingHTTPServer.daemon_threads = True
f = http.server.ThreadingHTTPServer(("0.0.0.0", a.port_fichiers), functools.partial(Fichiers, directory=a.appli))
threading.Thread(target=f.serve_forever, daemon=True).start()
r = http.server.ThreadingHTTPServer(("0.0.0.0", a.port_relais), Relais)
threading.Thread(target=r.serve_forever, daemon=True).start()
dit(f"appli servie sur le port {a.port_fichiers}, relais sur le port {a.port_relais}, Player {a.player}")
# « kill -USR1 » : relancer l'appli tout de suite (après une mise à jour de ses fichiers)
signal.signal(signal.SIGUSR1, lambda *_: threading.Thread(target=lancer, daemon=True).start())
lanceur()
