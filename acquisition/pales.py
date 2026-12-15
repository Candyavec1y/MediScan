"""Lecture du QR code de la pale visible dans l'image (rattachement des images, E8).

Chaque pale de la roue porte un QR code « PALE-07 ». Le flux arrive avec environ une
seconde de retard : on ne peut pas se fier à l'heure d'arrivée des images. Le numéro
de pale lu sur l'image elle-même dit à quel objet elle appartient, quel que soit le retard.

Les QR codes à imprimer se génèrent avec outils/generer_qr_pales.py.
"""
import re

import cv2
import numpy as np

import config

TAILLE_RECHERCHE = 1280   # le QR est grand : on le cherche sur une image réduite (rapide)


def texte_qr(numero: int) -> str:
    return f"{config.PREFIXE_QR_PALE}{numero:02d}"


def lire_pales(image: np.ndarray) -> list[tuple[int, tuple[int, int, int, int]]]:
    """Renvoie [(numéro de pale, (x, y, largeur, hauteur) du QR en pleine résolution)].

    Plusieurs pales peuvent être visibles à la fois (transition) : l'appelant décide.
    """
    import zxingcpp

    hauteur, largeur = image.shape[:2]
    echelle = min(1.0, TAILLE_RECHERCHE / max(hauteur, largeur))
    petite = cv2.resize(image, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_AREA) if echelle < 1 else image
    motif = re.compile(rf"^{re.escape(config.PREFIXE_QR_PALE)}(\d+)$")
    pales = []
    for code in zxingcpp.read_barcodes(petite, formats=zxingcpp.BarcodeFormat.QRCode):
        if not (m := motif.match(code.text.strip())):
            continue
        p = code.position
        xs = [q.x / echelle for q in (p.top_left, p.top_right, p.bottom_right, p.bottom_left)]
        ys = [q.y / echelle for q in (p.top_left, p.top_right, p.bottom_right, p.bottom_left)]
        marge = 0.15 * (max(xs) - min(xs))     # on englobe la zone blanche autour du QR
        x0, y0 = max(0, int(min(xs) - marge)), max(0, int(min(ys) - marge))
        x1, y1 = min(largeur, int(max(xs) + marge)), min(hauteur, int(max(ys) + marge))
        pales.append((int(m.group(1)), (x0, y0, x1 - x0, y1 - y0)))
    return pales
