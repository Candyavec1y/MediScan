"""Interface web de MediScan.

Lancer depuis la racine du dépôt :
    python -m interface.app
puis ouvrir http://127.0.0.1:5050
"""
import logging
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

import config
from comparaison.comparateur import LIBELLES
from comparaison.ordonnance import OrdonnanceInvalide

from .lancements import GestionnaireLancements

ETATS = {"pret": "Prêt", "demarrage": "Démarrage", "acquisition": "Acquisition", "traitement": "Analyse",
         "termine": "Terminé", "arrete": "Arrêté", "erreur": "Erreur", "en_cours": "En cours"}


def creer_app() -> Flask:
    app = Flask(__name__)
    gestionnaire = GestionnaireLancements()
    app.config["gestionnaire"] = gestionnaire

    @app.context_processor
    def variables():
        return {"LIBELLES": LIBELLES, "ETATS": ETATS, "SOURCE": config.SOURCE}

    # --- Pages ------------------------------------------------------------
    @app.get("/")
    def accueil():
        return render_template("index.html", page="accueil")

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
            contenu = fichier.read().decode("utf-8-sig")
            return jsonify(gestionnaire.importer_ordonnance(contenu, fichier.filename or "ordonnance.json"))
        except (OrdonnanceInvalide, UnicodeDecodeError) as e:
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

    @app.post("/api/arret")
    def arret():
        gestionnaire.arreter()
        return jsonify(ok=True)

    @app.get("/api/etat")
    def etat():
        return jsonify(**gestionnaire.etat, en_cours=gestionnaire.en_cours, ordonnance=gestionnaire.ordonnance)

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
