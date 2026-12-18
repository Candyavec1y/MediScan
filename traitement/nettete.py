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


def dhash(image: np.ndarray, taille: int = 16) -> np.ndarray:
    """Empreinte perceptuelle (256 bits) : deux images presque identiques ont des empreintes proches.

    16 x 16 et pas 8 x 8 : en 8 x 8, le fond (plaque, table) domine l'empreinte et deux
    faces différentes d'un même flacon passaient pour des doublons."""
    gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    petit = cv2.resize(gris, (taille + 1, taille), interpolation=cv2.INTER_AREA)
    return (petit[:, 1:] > petit[:, :-1]).flatten()


def selectionner_images(chemins, seuil_nettete: float, distance_doublon: int) -> list[dict]:
    """Trie les photos d'un objet. Renvoie une entrée par photo, dans l'ordre :
    {chemin, nettete, retenue, raison} ; raison : "" (retenue), "floue", "doublon" ou "illisible".

    Deux photos presque identiques sont des doublons : on garde la plus nette.
    Si toutes sont floues, on garde quand même la moins floue (raison « floue ») :
    mieux vaut une lecture douteuse, signalée, que pas de lecture du tout.
    """
    photos = []
    for chemin in chemins:
        image = charger(chemin)
        if image is None:
            photos.append({"chemin": str(chemin), "nettete": 0.0, "retenue": False, "raison": "illisible"})
            continue
        score = score_nettete(image)
        photos.append({"chemin": str(chemin), "nettete": round(score, 1), "retenue": score >= seuil_nettete,
                       "raison": "" if score >= seuil_nettete else "floue", "_hash": dhash(image)})

    nettes = sorted((p for p in photos if p["retenue"]), key=lambda p: p["nettete"], reverse=True)
    gardees = []
    for photo in nettes:
        if all(np.count_nonzero(photo["_hash"] != g["_hash"]) > distance_doublon for g in gardees):
            gardees.append(photo)
        else:
            photo.update(retenue=False, raison="doublon")

    lisibles = [p for p in photos if "_hash" in p]
    if not gardees and lisibles:
        max(lisibles, key=lambda p: p["nettete"])["retenue"] = True
    for photo in photos:
        photo.pop("_hash", None)
    return photos
