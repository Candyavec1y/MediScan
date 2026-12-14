"""Étape 1 : sélection des images nettes et suppression des doublons."""
from pathlib import Path

import cv2
import numpy as np


def charger(chemin: str | Path) -> np.ndarray | None:
    return cv2.imread(str(chemin), cv2.IMREAD_COLOR)


def score_nettete(image: np.ndarray) -> float:
    """Variance du Laplacien : élevée = image nette, faible = image floue."""
    gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    return float(cv2.Laplacian(gris, cv2.CV_64F).var())


def dhash(image: np.ndarray, taille: int = 8) -> np.ndarray:
    """Empreinte perceptuelle (64 bits) : deux images presque identiques ont des empreintes proches."""
    gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    petit = cv2.resize(gris, (taille + 1, taille), interpolation=cv2.INTER_AREA)
    return (petit[:, 1:] > petit[:, :-1]).flatten()


def selectionner_images(chemins, seuil_nettete: float, distance_doublon: int):
    """Garde les images nettes et non dupliquées.

    Renvoie une liste de dicts {chemin, nettete} dans l'ordre d'acquisition.
    Quand deux images sont des doublons (l'objet n'a pas tourné entre deux prises),
    on garde la plus nette.
    """
    candidates = []
    for ordre, chemin in enumerate(chemins):
        image = charger(chemin)
        if image is None:
            continue
        score = score_nettete(image)
        if score < seuil_nettete:
            continue
        candidates.append({"ordre": ordre, "chemin": str(chemin), "nettete": score, "hash": dhash(image)})

    gardees = []
    for c in sorted(candidates, key=lambda c: c["nettete"], reverse=True):
        if all(np.count_nonzero(c["hash"] != g["hash"]) > distance_doublon for g in gardees):
            gardees.append(c)

    gardees.sort(key=lambda c: c["ordre"])
    return [{"chemin": g["chemin"], "nettete": round(g["nettete"], 1)} for g in gardees]
