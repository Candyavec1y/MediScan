"""Analyse des objets dans un processus séparé.

L'OCR occupe le processeur plusieurs secondes par objet. S'il tournait dans le même
processus que la capture, il ralentirait la réception du flux et le tri des images
(Python n'exécute qu'un fil à la fois). Il tourne donc dans son propre processus,
qui charge la BDPM et PaddleOCR une seule fois au démarrage.

Le processus principal lui envoie les chemins des images retenues (déjà archivées sur
le disque) et reçoit le résultat JSON de l'objet.
"""
import logging
from pathlib import Path

import config

_traitement = None
log = logging.getLogger(__name__)


def reglages() -> dict:
    """Valeurs de config à recopier dans le processus d'analyse (tests, variables d'environnement)."""
    return {cle: valeur for cle, valeur in vars(config).items()
            if cle.isupper() and isinstance(valeur, (str, int, float, bool, Path, tuple))}


def initialiser(valeurs: dict):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s analyse : %(message)s")
    for cle, valeur in valeurs.items():
        setattr(config, cle, valeur)
    global _traitement
    from .pipeline import Traitement

    _traitement = Traitement()
    _traitement.ocr._charger()


def pret() -> dict:
    """Appelé une fois au démarrage : attend que la BDPM et l'OCR soient chargés."""
    return {"ocr": _traitement.ocr.disponible, "bdpm": _traitement.bdpm.chargee}


def analyser(numero: int, chemins: list[str], lectures_dm: list[dict], racine: str, nb_cadres: int) -> dict:
    from .datamatrix import decoder_gs1, lire_datamatrix
    from .nettete import charger

    images = [(Path(c), charger(c)) for c in chemins]
    images = [(c, i) for c, i in images if i is not None]
    if not lectures_dm:
        # Le Datamatrix n'a pas été lu au fil du flux (image réduite) : essai en pleine résolution
        lectures_dm = [d for _, image in images for contenu in lire_datamatrix(image)
                       if any((d := decoder_gs1(contenu)).values())]
    return _traitement.analyser(numero, images, lectures_dm, Path(racine), nb_cadres)
