#!/usr/bin/env python3
"""Relais SonoWalk sur la VM de la Freebox.

L'appli du Freebox Player tourne dans un bac à sable qui ne joint pas le réseau de la maison (10.0.0.x) pour ses
propres requêtes (ordres, pochettes) ; la VM de la Freebox, elle, le joint. Ce relais lui passe les plats :
tout ce qui arrive ici part vers le serveur SonoWalk de la maison, et la réponse revient telle quelle.
La musique elle-même ne passe pas par ici : le lecteur du Player va la chercher directement.

  relais.py [--port 8766] [--vers http://192.168.1.20:8090]
"""
import argparse, http.server, sys, time, urllib.error, urllib.request

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, default=8766)
p.add_argument("--vers", default="http://192.168.1.20:8090")
a = p.parse_args()
AUTORISES = ("/api/recepteur/", "/rest/getCoverArt")      # rien d'autre ne passe


class Relais(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _passer(self):
        if not self.path.startswith(AUTORISES):
            self.send_error(404)
            return
        n = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(n) if n else None
        req = urllib.request.Request(a.vers + self.path, data=corps, method=self.command)
        if self.headers.get("Content-Type"):
            req.add_header("Content-Type", self.headers["Content-Type"])
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                donnees, code, type_ = r.read(), r.status, r.headers.get("Content-Type", "application/octet-stream")
        except urllib.error.HTTPError as e:
            donnees, code, type_ = e.read(), e.code, e.headers.get("Content-Type", "text/plain")
        except Exception as e:  # noqa: BLE001
            donnees, code, type_ = str(e).encode(), 502, "text/plain"
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(donnees)))
        self.end_headers()
        self.wfile.write(donnees)

    do_GET = do_POST = _passer

    def log_message(self, fmt, *args):
        if "/api/recepteur/" not in (args[0] if args else ""):
            print(time.strftime("%H:%M:%S"), self.client_address[0], (fmt % args).split("?")[0], flush=True)   # sans les paramètres (jeton)


print(time.strftime("%H:%M:%S"), f"relais sur le port {a.port} vers {a.vers}", flush=True)
http.server.ThreadingHTTPServer(("0.0.0.0", a.port), Relais).serve_forever()
