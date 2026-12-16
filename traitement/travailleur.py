"""Analyse des objets dans un processus séparé.

L'OCR occupe le processeur plusieurs secondes par photo. S'il tournait dans le même
processus que l'interface et les prises de vue, il les ralentirait (Python n'exécute
qu'un fil à la fois). Il tourne donc dans son propre processus, qui charge la BDPM et
PaddleOCR une seule fois au démarrage.

Le processus principal lui envoie les chemins des photos d'un objet (déjà enregistrées
sur le disque) et reçoit le résultat JSON de l'objet. Il lui confie aussi l'OCR des
ordonnances PDF scannées.
"""
import logging
from pathlib import Path

import config

_traitement = None
log = logging.getLogger(__name__)


def reglages() -> dict:
    """Valeurs de config à recopier dans le processus d'analyse (tests, variables d'environnement)."""
    return {cle: valeur for cle, valeur in vars(config).items()
            if cle.isupper() and isinstance(valeur, (str, int, float, bool, Path, tuple, list))}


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


def analyser(numero: int, chemins: list[str], racine: str) -> dict:
    """Analyse complète d'un objet (tri, Datamatrix, OCR, BDPM) à partir de ses photos."""
    return _traitement.traiter_objet(numero, [Path(c) for c in chemins], Path(racine))


def lire_texte(chemin: str) -> list[tuple[str, float]]:
    """OCR d'une image (page d'ordonnance scannée), dans le bon sens de lecture."""
    from .nettete import charger

    image = charger(chemin)
    return [] if image is None else _traitement.ocr.lire_orientee(image)[0]
