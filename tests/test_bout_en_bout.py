"""Lancements complets via l'API de l'interface : simulation (photos importées) et machine
(faux digiCamControl). Le processus d'analyse (BDPM + PaddleOCR) démarre une seule fois.
"""
import time

import cv2
import numpy as np
import pytest

import config
from acquisition.digicam import DigiCamControl
from interface.app import creer_app
from interface.lancements import GestionnaireLancements
from traitement.normalisation import normaliser

from .faux_digicam import FauxDigiCam

PHOTOS_DEMO = sorted(config.DOSSIER_DEMO.glob("objet_*"))


def fond_vide() -> bytes:
    """Le plexiglas vide : une plaque grise unie."""
    return cv2.imencode(".jpg", np.full((600, 800, 3), 170, np.uint8))[1].tobytes()


def scenario_machine(rang: int, serie: str) -> bytes:
    """Prise 0 : fond. Puis objet 1, vide, objet 2, vide, objet 3, et vide ensuite (fin du sac)."""
    objets = {1: 0, 3: 1, 5: 2}
    if rang in objets:
        photos = sorted(PHOTOS_DEMO[objets[rang]].glob("*.jpg"))
        return photos[0 if serie == "CAM-A" else len(photos) // 2].read_bytes()
    return fond_vide()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    if not PHOTOS_DEMO:
        pytest.skip("images de démo absentes : python outils/generer_demo.py")
    dossier = tmp_path_factory.mktemp("mediscan")
    faux = FauxDigiCam(scenario_machine)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "DOSSIER_RESULTATS", dossier / "resultats")
        mp.setattr(config, "DOSSIER_PHOTOS", dossier / "photos")
        mp.setattr(config, "DOSSIER_CAPTURES", dossier / "captures")
        mp.setattr(config, "DOSSIER_BDPM", dossier / "pas_de_bdpm")   # force la mini-BDPM
        mp.setattr(config, "INTERVALLE_CAPTURE_S", 0.2)
        cameras = DigiCamControl(faux.url, cameras=[], dossier_local=dossier / "captures", dossier_distant="")
        app = creer_app(GestionnaireLancements(cameras))
        gestionnaire = app.config["gestionnaire"]
        assert gestionnaire._charge.wait(timeout=180), "chargement BDPM/OCR trop long"
        app.faux = faux
        yield app.test_client()
        gestionnaire.fermer()
        faux.fermer()


def importer(client, nom="ordonnance_demo.pdf"):
    with open(config.RACINE / "exemples" / nom, "rb") as f:
        reponse = client.post("/api/ordonnance", data={"fichier": (f, nom)})
    assert reponse.status_code == 200, reponse.get_json()
    return reponse.get_json()


def attendre_fin(client, delai=300):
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
    time.sleep(0.5)
    voyants = client.get("/api/etat").get_json()["voyants"]
    assert voyants["cameras"]["connecte"] and voyants["cameras"]["cameras"] == ["CAM-A", "CAM-B"]
    assert voyants["bdpm"]["chargee"] and voyants["bdpm"]["demo"]


def test_pages(client):
    for page in ("/", "/simulation", "/historique"):
        assert client.get(page).status_code == 200


def test_ordonnance_pdf_scannee_lue_par_ocr(client):
    o = importer(client, "ordonnance_demo_scan.pdf")
    assert o["lecture"] == "OCR du PDF scanné"
    # L'OCR perd des accents (« Paractamol », « comprim ») : molécule et forme sont quand même retrouvées
    assert [normaliser(l["substance"]) for l in o["lignes"]] == ["PARACETAMOL", "AMOXICILLINE", "METFORMINE"]
    assert [l["forme"] for l in o["lignes"]] == ["comprimé", "gélule", "comprimé"]
    assert [l["dosage"] for l in o["lignes"]] == ["1000 mg", "500 mg", "850 mg"]
    client.delete("/api/ordonnance")


def test_simulation_demo_puis_correction_et_validation(client):
    o = importer(client)
    assert o["lecture"] == "texte du PDF" and len(o["lignes"]) == 3
    identifiant = client.post("/api/simulation/demo").get_json()["id"]
    etat = attendre_fin(client)
    assert etat["etat"] == "termine" and etat["source"] == "simulation"

    gestionnaire = client.application.config["gestionnaire"]
    l = gestionnaire.charger(identifiant)
    assert [o["nom"].split()[0] for o in l["objets"]] == ["PARACETAMOL", "AMOXICILLINE", "IBUPROFENE"]
    assert all(len(o["images"]) >= 1 and "delai_s" in o for o in l["objets"])
    # Détail de chaque étape, affiché dans la page du lancement
    details = l["objets"][0]["details"]
    assert details["photos"] and details["identification"]["methode"] and details["fusion"]["lot"]["valeur"]
    # Démo : ibuprofène périmé et non prescrit, amoxicilline proche de la péremption, metformine manquante
    assert {"perime", "mauvais_medicament", "peremption_proche", "manquant"} <= codes(l)
    assert l["rapport"]["validation_bloquee"]
    page = client.get(f"/lancement/{identifiant}")
    assert page.status_code == 200 and "Détail de l'analyse" in page.get_data(as_text=True)
    assert client.post(f"/api/lancement/{identifiant}/valider", json={}).status_code == 400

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


def test_simulation_photos_importees(client):
    client.delete("/api/ordonnance")
    photos = sorted(PHOTOS_DEMO[1].glob("*.jpg"))[:2]
    donnees = {"objet-1": [(open(p, "rb"), p.name) for p in photos],
               "objet-2": [(open(PHOTOS_DEMO[0] / "image_001.jpg", "rb"), "a.jpg")]}
    reponse = client.post("/api/simulation", data=donnees, content_type="multipart/form-data")
    assert reponse.status_code == 200, reponse.get_json()
    etat = attendre_fin(client)
    l = client.application.config["gestionnaire"].charger(etat["id"])
    assert [(o["objet"], o["nb_images"]) for o in l["objets"]] == [(1, 2), (2, 1)]
    assert l["objets"][0]["nom"].startswith("AMOXICILLINE")
    assert client.post("/api/simulation", data={}).status_code == 400


def test_lot_sur_la_machine(client, monkeypatch):
    """Lot complet avec digiCamControl : fond, 3 objets entre des prises vides, fin automatique."""
    monkeypatch.setattr(config, "CAPTURES_VIDES_FIN", 3)
    monkeypatch.setattr(config, "ARRET_AUTO_CRITIQUE", False)
    faux = client.application.faux
    faux.rangs = {c: 0 for c in faux.cameras}
    importer(client)
    identifiant = client.post("/api/lancer").get_json()["id"]
    etat = attendre_fin(client)
    assert etat["etat"] == "termine" and etat["source"] == "machine", etat["message"]
    l = client.application.config["gestionnaire"].charger(identifiant)
    assert [o["nom"].split()[0] for o in l["objets"]] == ["PARACETAMOL", "AMOXICILLINE", "IBUPROFENE"]
    assert all(o["images"] == [f"objet_{o['objet']:03d}/cam1.jpg", f"objet_{o['objet']:03d}/cam2.jpg"]
               for o in l["objets"])
    assert l["captures"]["objets"] == 3 and l["captures"]["vides"] >= 3


def test_arret_automatique_sur_ecart_critique(client, monkeypatch):
    monkeypatch.setattr(config, "ARRET_AUTO_CRITIQUE", True)
    faux = client.application.faux
    faux.rangs = {c: 0 for c in faux.cameras}
    client.delete("/api/ordonnance")
    importer(client, "ordonnance_essai_reel.pdf")      # aucun médicament de la démo n'y figure
    client.post("/api/lancer")
    etat = attendre_fin(client)
    assert etat["etat"] == "arrete" and etat["message"].startswith("Arrêt automatique")


def test_arret_urgence(client):
    faux = client.application.faux
    faux.rangs = {c: 0 for c in faux.cameras}
    client.post("/api/lancer")
    fin = time.time() + 30
    while client.get("/api/etat").get_json()["etat"] != "acquisition" and time.time() < fin:
        time.sleep(0.1)
    client.post("/api/arret")
    etat = attendre_fin(client, delai=120)
    assert etat["etat"] == "arrete"
    assert client.post(f"/api/lancement/{etat['id']}/valider", json={}).status_code == 400
