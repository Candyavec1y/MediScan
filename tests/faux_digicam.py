"""Faux digiCamControl : un petit serveur HTTP qui répond comme le « Single Command System ».

Il permet de tester acquisition/digicam.py et un lot complet sur la machine sans appareils.
Chaque « capture <chemin> » avec camera=<série> écrit à ce chemin l'image que donne
`scenario(rang, serie)` (rang : numéro de la prise de vue de cet appareil, à partir de 0).
"""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


class FauxDigiCam:
    def __init__(self, scenario, cameras=("CAM-A", "CAM-B")):
        self.scenario = scenario
        self.cameras = list(cameras)
        self.commandes: list[dict] = []
        self.rangs = {c: 0 for c in self.cameras}
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def do_GET(self):
                p = {k: v[0] for k, v in parse_qs(urlparse(self.path).query, keep_blank_values=True).items()}
                faux.commandes.append(p)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(faux.repondre(p).encode())

            def log_message(self, *args):
                pass

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), Gestion)
        self.url = f"http://127.0.0.1:{self.serveur.server_port}"
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()

    def repondre(self, p: dict) -> str:
        commande, param1 = p.get("slc"), p.get("param1", "")
        if commande == "list" and param1 == "cameras":
            return "\r\n".join(self.cameras)
        if commande == "get" and param1 == "lastcaptured":
            return "dernier.jpg"
        if commande == "capture":
            serie = p.get("camera") or self.cameras[0]
            if serie not in self.cameras:
                return "Error: camera not found"
            contenu = self.scenario(self.rangs[serie], serie)
            self.rangs[serie] += 1
            # Écriture en deux temps, comme un transfert USB : MediScan doit attendre la fin du JPEG
            chemin = Path(param1)
            chemin.write_bytes(contenu[: len(contenu) // 2])
            threading.Timer(0.05, chemin.write_bytes, args=(contenu,)).start()
            return "OK"
        return "OK"

    def fermer(self):
        self.serveur.shutdown()
