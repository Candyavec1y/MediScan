"""Y a-t-il un objet devant la caméra ?

Au début du lot, chaque caméra photographie le plexiglas vide : c'est le « fond ».
Ensuite, une photo dont l'écart moyen avec le fond dépasse SEUIL_PRESENCE contient un
objet ; sinon elle est écartée sans analyse (gain de temps). L'écart est calculé sur une
image réduite et floutée, pour ignorer le bruit du capteur et les petits reflets.
"""
import cv2
import numpy as np

LARGEUR = 160


def empreinte(image: np.ndarray) -> np.ndarray:
    gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    hauteur = max(1, round(gris.shape[0] * LARGEUR / gris.shape[1]))
    petit = cv2.resize(gris, (LARGEUR, hauteur), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(petit, (5, 5), 0).astype(np.float32)


def ecart(image: np.ndarray, fond: np.ndarray) -> float:
    """Écart moyen (0-255) entre une photo et le fond."""
    a, b = empreinte(image), empreinte(fond)
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]))
    return float(np.mean(np.abs(a - b)))
