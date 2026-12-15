"""Rattachement des images aux objets (E8), tri sur le tour et mesure du décalage. Sans OCR."""
import time

import cv2
import pytest

import config
from acquisition.flux import Cadre
from acquisition.pales import lire_pales
from acquisition.simulation import ArduinoSimulation, BancSimule, FluxSimulation, composer
from traitement.direct import Rattacheur, mesurer_decalage

DEMO = sorted(config.DOSSIER_DEMO.glob("objet_001/*.jpg"))


@pytest.fixture(autouse=True)
def images_demo():
    if not DEMO:
        pytest.skip("images de démo absentes : python outils/generer_demo.py")


def cadres(pales, debut=0.0, pas=1 / 30):
    """Une image par pale demandée (None = plaque vide, (a, b) = deux pales visibles)."""
    photo = cv2.imread(str(DEMO[0]))
    for i, pale in enumerate(pales):
        if isinstance(pale, tuple):
            image = composer(composer(photo, pale[0]), pale[1])
        else:
            image = composer(photo, pale)
        yield Cadre(image, debut + i * pas, i + 1)


def derouler(rattacheur, suite):
    for cadre in suite:
        rattacheur._traiter(cadre)
        rattacheur._echeances(cadre.t)
    rattacheur._clore("fin")


def test_qr_de_pale_lu():
    image = next(cadres([7])).image
    assert [p for p, _ in lire_pales(image)] == [7]


def test_images_rattachees_a_leur_objet():
    termines = []
    r = Rattacheur(termines.append, decalage=0.5, demarrer=False)
    derouler(r, cadres([1] * 10 + [None] * 3 + [2] * 10))
    assert [(o.numero, o.pale, o.nb_cadres) for o in termines] == [(1, 1, 10), (2, 2, 10)]
    assert r.ignores["sans_pale"] == 3


def test_pale_lue_une_seule_fois_ignoree():
    # Une lecture isolée d'une autre pale (reflet, transition) ne crée pas d'objet
    termines = []
    r = Rattacheur(termines.append, decalage=0.5, demarrer=False)
    derouler(r, cadres([1] * 5 + [2] + [1] * 5))
    assert [(o.pale, o.nb_cadres) for o in termines] == [(1, 10)]


def test_deux_pales_visibles_image_ecartee():
    termines = []
    r = Rattacheur(termines.append, decalage=0.5, demarrer=False)
    derouler(r, cadres([1] * 5 + [(1, 2)] * 2 + [2] * 5))
    assert r.ignores["plusieurs_pales"] == 2
    assert [o.nb_cadres for o in termines] == [5, 5]


def test_fin_arduino_clot_l_objet_et_numerote():
    termines = []
    r = Rattacheur(termines.append, decalage=0.5, demarrer=False)
    r.debut_arduino(1, -0.5)          # prévu dans le flux à 0,0 s
    r.fin_arduino(1, 0.0)             # échéance : 0,0 + 0,5 + marge
    derouler(r, cadres([1] * 30))     # 1 s d'images
    assert termines[0].arduino == 1 and termines[0].raison_fin == "FIN 1"
    assert termines[0].nb_cadres < 30


def test_images_retenues_reparties_sur_le_tour():
    termines = []
    r = Rattacheur(termines.append, decalage=0.5, demarrer=False)
    derouler(r, cadres([1] * 30, pas=config.DUREE_TOUR_S / 30))
    cases = {img.case for img in termines[0].cases.values()}
    assert cases == set(range(config.IMAGES_RETENUES))


def test_mesure_du_decalage_par_la_led():
    banc = BancSimule()
    flux, arduino = FluxSimulation(banc), ArduinoSimulation(banc)
    flux.demarrer()
    try:
        time.sleep(0.5)
        decalage = mesurer_decalage(flux, arduino, delai=3)
    finally:
        flux.arreter()
    assert decalage == pytest.approx(config.SIM_DECALAGE_S, abs=0.25)
