"""Interface web de MediScan.

Lancer depuis la racine du dépôt :
    python -m interface.app
puis ouvrir http://127.0.0.1:5050

Pages : Lancement (machine, digiCamControl), Simulation (photos importées), Historique.
"""
import logging
import re
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

import config
from comparaison.comparateur import LIBELLES
from comparaison.ordonnance import OrdonnanceInvalide

from .lancements import GestionnaireLancements

ETATS = {"pret": "Prêt", "demarrage": "Démarrage", "fond": "Photo de référence", "acquisition": "Prises de vue",
         "analyse": "Analyse", "termine": "Terminé", "arrete": "Arrêté", "erreur": "Erreur", "en_cours": "En cours"}
PHOTOS_DEMO_PAR_OBJET = 2       # deux faces par objet, comme les deux caméras


def creer_app(gestionnaire: GestionnaireLancements | None = None) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024        # photos importées : 500 Mo au plus
    gestionnaire = gestionnaire or GestionnaireLancements()
    app.config["gestionnaire"] = gestionnaire

    @app.context_processor
    def variables():
        return {"LIBELLES": LIBELLES, "ETATS": ETATS}

    # --- Pages ------------------------------------------------------------
    @app.get("/")
    def accueil():
        return render_template("index.html", page="accueil")

    @app.get("/simulation")
    def simulation():
        return render_template("simulation.html", page="simulation")

    @app.get("/historique")
    def historique():
        return render_template("historique.html", page="historique", lancements=gestionnaire.historique())

    @app.get("/lancement/<identifiant>")
    def lancement(identifiant):
        donnees = gestionnaire.charger(identifiant)
        if not donnees:
            abort(404)
        return render_template("lancement.html", page="historique", l=donnees)

    @app.get("/photos/<identifiant>/<path:chemin>")
    def photo(identifiant, chemin):
        return send_from_directory(config.DOSSIER_PHOTOS / Path(identifiant).name, chemin)

    # --- API --------------------------------------------------------------
    @app.post("/api/ordonnance")
    def importer_ordonnance():
        fichier = request.files.get("fichier")
        if not fichier:
            return jsonify(erreur="Aucun fichier reçu"), 400
        try:
            return jsonify(gestionnaire.importer_ordonnance(fichier.read(), fichier.filename or "ordonnance.json"))
        except OrdonnanceInvalide as e:
            return jsonify(erreur=f"Ordonnance invalide : {e}"), 400

    @app.delete("/api/ordonnance")
    def retirer_ordonnance():
        gestionnaire.retirer_ordonnance()
        return jsonify(ok=True)

    @app.post("/api/lancer")
    def lancer():
        try:
            return jsonify(id=gestionnaire.lancer())
        except RuntimeError as e:
            return jsonify(erreur=str(e)), 409

    @app.post("/api/simulation")
    def simuler():
        """Photos envoyées sous les champs objet-1, objet-2… (une ou plusieurs par objet)."""
        cles = sorted((k for k in request.files if re.fullmatch(r"objet-\d+", k)), key=lambda k: int(k[6:]))
        objets = [[(f.filename or "photo.jpg", f.read()) for f in request.files.getlist(k)] for k in cles]
        try:
            return jsonify(id=gestionnaire.simuler(objets))
        except ValueError as e:
            return jsonify(erreur=str(e)), 400
        except RuntimeError as e:
            return jsonify(erreur=str(e)), 409

    @app.post("/api/simulation/demo")
    def simuler_demo():
        """Simulation avec les photos de démonstration (acquisition/photos/demo)."""
        objets = []
        for dossier in sorted(config.DOSSIER_DEMO.glob("objet_*")):
            photos = sorted(dossier.glob("*.jpg"))
            pas = max(1, len(photos) // PHOTOS_DEMO_PAR_OBJET)
            objets.append([(p.name, p.read_bytes()) for p in photos[::pas][:PHOTOS_DEMO_PAR_OBJET]])
        try:
            return jsonify(id=gestionnaire.simuler(objets))
        except ValueError:
            return jsonify(erreur="Photos de démo absentes : python outils/generer_demo.py"), 400
        except RuntimeError as e:
            return jsonify(erreur=str(e)), 409

    @app.post("/api/arret")
    def arret():
        gestionnaire.arreter()
        return jsonify(ok=True)

    @app.post("/api/terminer")
    def terminer():
        gestionnaire.terminer_lot()
        return jsonify(ok=True)

    @app.get("/api/etat")
    def etat():
        return jsonify(gestionnaire.etat_direct())

    @app.post("/api/lancement/<identifiant>/corriger")
    def corriger(identifiant):
        donnees = request.json or {}
        try:
            gestionnaire.corriger(identifiant, int(donnees.get("objet", 0)), donnees.get("champs") or {},
                                  donnees.get("commentaire", ""))
            return jsonify(ok=True)
        except ValueError as e:
            return jsonify(erreur=str(e)), 400

    @app.post("/api/lancement/<identifiant>/valider")
    def valider(identifiant):
        try:
            gestionnaire.valider(identifiant, bool((request.json or {}).get("controle_humain")))
            return jsonify(ok=True)
        except ValueError as e:
            return jsonify(erreur=str(e)), 400

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    creer_app().run(port=config.PORT, debug=False, threaded=True)
