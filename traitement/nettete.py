"""Étape 1 : sélection des images nettes et suppression des doublons."""
from pathlib import Path

import cv2
import numpy as np


def charger(chemin: str | Path) -> np.ndarray | None:
    return cv2.imread(str(chemin), cv2.IMREAD_COLOR)


def score_nettete(image: np.ndarray, taille: int = 1000, grille: int = 8) -> float:
    """Variance du Laplacien : élevée = image nette, faible = image floue.

    Pour que le score ne dépende ni de la résolution ni de la place occupée par l'objet,
    on réduit l'image (grand côté = `taille`), on la découpe en grille x grille cases et
    on garde la moyenne des 10 % de cases les plus détaillées : c'est l'étiquette qui
    compte, pas le fond uni de la plaque.
    """
    gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    echelle = taille / max(gris.shape)
    if echelle < 1:
        gris = cv2.resize(gris, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_AREA)
    laplacien = cv2.Laplacian(gris, cv2.CV_64F)
    h, w = laplacien.shape
    variances = sorted(
        (laplacien[i * h // grille:(i + 1) * h // grille, j * w // grille:(j + 1) * w // grille].var()
         for i in range(grille) for j in range(grille)),
        reverse=True,
    )
    meilleures = variances[: max(1, len(variances) // 10)]
    return float(sum(meilleures) / len(meilleures))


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
