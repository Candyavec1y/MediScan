"""Pilotage de digiCamControl (contre un faux serveur) et détection de présence."""
import cv2
import numpy as np
import pytest

from acquisition.digicam import DigiCamControl, ErreurDigiCam
from acquisition.presence import ecart

from .faux_digicam import FauxDigiCam


def jpeg(valeur: int, objet: bool = False) -> bytes:
    image = np.full((300, 400, 3), valeur, np.uint8)
    if objet:
        cv2.rectangle(image, (120, 80), (280, 220), (255, 255, 255), -1)
        cv2.putText(image, "LOT 123", (130, 160), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
    return cv2.imencode(".jpg", image)[1].tobytes()


@pytest.fixture
def faux():
    serveur = FauxDigiCam(lambda rang, serie: jpeg(90, objet=rang > 0))
    yield serveur
    serveur.fermer()


def test_liste_des_appareils_et_voyant(faux, tmp_path):
    cameras = DigiCamControl(faux.url, cameras=[], dossier_local=tmp_path, dossier_distant="")
    assert cameras.lister() == ["CAM-A", "CAM-B"]
    etat = cameras.etat()
    assert etat["connecte"] and not etat["erreur"]
    absente = DigiCamControl(faux.url, cameras=["CAM-A", "CAM-Z"], dossier_local=tmp_path, dossier_distant="")
    assert "CAM-Z" in absente.etat()["erreur"]


def test_une_photo_par_appareil_au_bon_chemin(faux, tmp_path):
    cameras = DigiCamControl(faux.url, cameras=[], dossier_local=tmp_path, dossier_distant="")
    chemins = cameras.photographier(tmp_path / "lot", "capture_0001")
    assert [c.name for c in chemins] == ["capture_0001_cam1.jpg", "capture_0001_cam2.jpg"]
    assert all(cv2.imread(str(c)) is not None for c in chemins)      # JPEG complet, pas la moitié
    captures = [c for c in faux.commandes if c["slc"] == "capture"]
    assert [c["camera"] for c in captures] == ["CAM-A", "CAM-B"]
    assert captures[0]["param1"] == str(tmp_path / "lot" / "capture_0001_cam1.jpg")


def test_chemin_vu_par_un_autre_pc(tmp_path):
    cameras = DigiCamControl("http://x", cameras=["A"], dossier_local=tmp_path, dossier_distant=r"D:\mediscan")
    assert cameras.chemin_distant(tmp_path / "lot" / "a.jpg") == r"D:\mediscan\lot\a.jpg"


def test_digicam_injoignable():
    cameras = DigiCamControl("http://127.0.0.1:9", cameras=[], delai_reponse=1)
    assert not cameras.etat()["connecte"]
    with pytest.raises(ErreurDigiCam):
        cameras.photographier("/tmp/inutile", "x")


def test_appareil_refuse(faux, tmp_path):
    cameras = DigiCamControl(faux.url, cameras=["CAM-Z"], dossier_local=tmp_path, dossier_distant="")
    with pytest.raises(ErreurDigiCam, match="refusé"):
        cameras.photographier(tmp_path, "x")


def test_presence_d_un_objet():
    fond = cv2.imdecode(np.frombuffer(jpeg(90), np.uint8), cv2.IMREAD_COLOR)
    vide = cv2.imdecode(np.frombuffer(jpeg(92), np.uint8), cv2.IMREAD_COLOR)        # léger changement de lumière
    objet = cv2.imdecode(np.frombuffer(jpeg(90, objet=True), np.uint8), cv2.IMREAD_COLOR)
    assert ecart(vide, fond) < 12 < ecart(objet, fond)
