"""Lancement complet en mode simulation, via l'API de l'interface."""
import time

import pytest

import config
from interface.app import creer_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    if not any(config.DOSSIER_DEMO.glob("objet_*")):
        pytest.skip("images de démo absentes : python outils/generer_demo.py")
    monkeypatch.setattr(config, "SOURCE", "simulation")
    monkeypatch.setattr(config, "DOSSIER_RESULTATS", tmp_path / "resultats")
    monkeypatch.setattr(config, "DOSSIER_PHOTOS", tmp_path / "photos")
    monkeypatch.setattr(config, "DUREE_TOUR_S", 0.08)
    monkeypatch.setattr(config, "DOSSIER_BDPM", tmp_path / "pas_de_bdpm")  # force la mini-BDPM
    return creer_app().test_client()


def attendre_fin(client, delai=60):
    fin = time.time() + delai
    while time.time() < fin:
        etat = client.get("/api/etat").get_json()
        if not etat["en_cours"] and etat["etat"] not in ("pret", "demarrage"):
            return etat
        time.sleep(0.1)
    raise TimeoutError


def test_lancement_simulation(client):
    with open(config.RACINE / "exemples" / "ordonnance_demo.json", "rb") as f:
        assert client.post("/api/ordonnance", data={"fichier": (f, "ordonnance_demo.json")}).status_code == 200
    identifiant = client.post("/api/lancer").get_json()["id"]
    assert attendre_fin(client)["etat"] == "termine"

    page = client.get(f"/lancement/{identifiant}")
    assert page.status_code == 200
    lancement = client.application.config["gestionnaire"].charger(identifiant)
    assert len(lancement["objets"]) == 3
    codes = {p["code"] for e in lancement["rapport"]["entrees"] for p in e["problemes"]}
    # Démo : ibuprofène périmé et non prescrit, amoxicilline proche de la péremption, metformine manquante
    assert {"perime", "mauvais_medicament", "peremption_proche", "manquant"} <= codes
    assert lancement["rapport"]["validation_bloquee"]
    assert client.post(f"/api/lancement/{identifiant}/valider", json={}).status_code == 400
    assert client.get("/historique").status_code == 200


def test_arret_urgence(client, monkeypatch):
    monkeypatch.setattr(config, "DUREE_TOUR_S", 5.0)
    client.post("/api/lancer")
    time.sleep(0.3)
    client.post("/api/arret")
    assert attendre_fin(client, delai=10)["etat"] == "arrete"
