"""Lancements complets sur le banc simulé (flux vidéo + Arduino simulés), via l'API de l'interface.

Le processus d'analyse (BDPM + PaddleOCR) démarre une seule fois pour tout le module.
"""
import time

import pytest

import config
from interface.app import creer_app


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    if not any(config.DOSSIER_DEMO.glob("objet_*")):
        pytest.skip("images de démo absentes : python outils/generer_demo.py")
    dossier = tmp_path_factory.mktemp("mediscan")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "SOURCE", "simulation")
        mp.setattr(config, "DOSSIER_SIMULATION", config.DOSSIER_DEMO)
        mp.setattr(config, "DOSSIER_RESULTATS", dossier / "resultats")
        mp.setattr(config, "DOSSIER_PHOTOS", dossier / "photos")
        mp.setattr(config, "DOSSIER_BDPM", dossier / "pas_de_bdpm")   # force la mini-BDPM
        app = creer_app()
        gestionnaire = app.config["gestionnaire"]
        assert gestionnaire._charge.wait(timeout=180), "chargement BDPM/OCR trop long"
        yield app.test_client()
        gestionnaire.fermer()


def importer(client, nom="ordonnance_demo.json"):
    with open(config.RACINE / "exemples" / nom, "rb") as f:
        assert client.post("/api/ordonnance", data={"fichier": (f, nom)}).status_code == 200


def attendre_fin(client, delai=240):
    fin = time.time() + delai
    while time.time() < fin:
        etat = client.get("/api/etat").get_json()
        if not etat["en_cours"] and etat["etat"] not in ("pret", "demarrage"):
            return etat
        time.sleep(0.2)
    raise TimeoutError


def codes(lancement):
    return {p["code"] for e in lancement["rapport"]["entrees"] for p in e["problemes"]}


def test_voyants(client):
    voyants = client.get("/api/etat").get_json()["voyants"]
    assert voyants["flux"]["recu"] and voyants["arduino"]["connecte"]
    assert voyants["bdpm"]["chargee"] and voyants["bdpm"]["demo"]


def test_lancement_direct_puis_correction_et_validation(client, monkeypatch):
    monkeypatch.setattr(config, "ARRET_AUTO_CRITIQUE", False)
    importer(client)
    identifiant = client.post("/api/lancer").get_json()["id"]
    etat = attendre_fin(client)
    assert etat["etat"] == "termine"
    assert etat["decalage"] == pytest.approx(config.SIM_DECALAGE_S, abs=0.3)   # mesuré avec la LED

    gestionnaire = client.application.config["gestionnaire"]
    l = gestionnaire.charger(identifiant)
    # E8 : chaque objet a sa pale et son numéro annoncé par l'Arduino
    assert [(o["objet"], o["pale"], o["arduino"]) for o in l["objets"]] == [(1, 1, 1), (2, 2, 2), (3, 3, 3)]
    assert all(o["images"] and "delai_s" in o for o in l["objets"])                  # E11, E9
    assert [o["nom"].split()[0] for o in l["objets"]] == ["PARACETAMOL", "AMOXICILLINE", "IBUPROFENE"]
    # Démo : ibuprofène périmé et non prescrit, amoxicilline proche de la péremption, metformine manquante
    assert {"perime", "mauvais_medicament", "peremption_proche", "manquant"} <= codes(l)
    assert l["rapport"]["validation_bloquee"]
    assert any(a["niveau"] == "critique" for a in l["alertes"])
    assert client.post(f"/api/lancement/{identifiant}/valider", json={}).status_code == 400
    assert client.get(f"/lancement/{identifiant}").status_code == 200

    # Correction manuelle : l'objet 3 était en fait la metformine prescrite
    reponse = client.post(f"/api/lancement/{identifiant}/corriger", json={
        "objet": 3, "commentaire": "boîte vérifiée à la main",
        "champs": {"nom": "METFORMINE DEMO 850 mg, comprimé pelliculé", "substance": "METFORMINE",
                   "dosage": "850 mg", "forme": "comprimé pelliculé", "peremption": "12/2028"}})
    assert reponse.status_code == 200
    l = gestionnaire.charger(identifiant)
    assert not l["rapport"]["validation_bloquee"]
    assert l["objets"][2]["statut"] == "corrigé" and l["corrections"][0]["modifications"]
    assert client.post(f"/api/lancement/{identifiant}/valider", json={}).status_code == 200
    assert gestionnaire.charger(identifiant)["validation"]
    assert client.get("/historique").status_code == 200


def test_arret_automatique_sur_ecart_critique(client, monkeypatch):
    monkeypatch.setattr(config, "ARRET_AUTO_CRITIQUE", True)
    # Objets plus lents que l'analyse : l'écart critique du 1er objet tombe pendant le lot
    monkeypatch.setattr(config, "SIM_DUREE_OBJET_S", 6.0)
    monkeypatch.setattr(config, "SIM_PAUSE_S", 2.0)
    client.delete("/api/ordonnance")
    importer(client, "ordonnance_essai_reel.json")      # aucun médicament de la démo n'y figure
    client.post("/api/lancer")
    etat = attendre_fin(client)
    assert etat["etat"] == "arrete" and etat["message"].startswith("Arrêt automatique")


def test_arret_urgence(client):
    client.post("/api/lancer")
    fin = time.time() + 30
    while client.get("/api/etat").get_json()["etat"] != "acquisition" and time.time() < fin:
        time.sleep(0.1)
    client.post("/api/arret")
    etat = attendre_fin(client, delai=60)
    assert etat["etat"] == "arrete"
    identifiant = etat["id"]
    assert client.post(f"/api/lancement/{identifiant}/valider", json={}).status_code == 400
