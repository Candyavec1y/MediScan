"""Génère des images de démonstration dans acquisition/photos/demo/.

Chaque objet est une étiquette « déroulée » (texte + Datamatrix GS1) qui défile
devant la caméra, comme une boîte qui roule sur la plaque. On ajoute volontairement
des images floues et un doublon pour tester la sélection des images nettes.

    python outils/generer_demo.py

Les médicaments sont fictifs (mini-BDPM de data/bdpm_demo).
"""
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

OBJETS = [
    # nom, dosage, cip13, lot, péremption AAMMJJ, péremption affichée
    ("PARACETAMOL DEMO", "1000 mg", "3400999000011", "15A12", "270930", "09/2027"),
    ("AMOXICILLINE DEMO", "500 mg", "3400999000028", "B2231", "270331", "03/2027"),
    ("IBUPROFENE DEMO", "400 mg", "3400999000035", "X7781", "261031", "10/2026"),
]

LARGEUR_VUE, HAUTEUR_VUE = 800, 600
VUES_PAR_TOUR = 8       # positions de l'étiquette sur un tour
NB_VUES = 10            # un peu plus d'un tour, pour couvrir le raccord


def datamatrix(cip13: str, lot: str, aammjj: str) -> np.ndarray:
    import zxingcpp

    contenu = f"(01)0{cip13}(17){aammjj}(10){lot}(21)DEMO{lot}"
    code = zxingcpp.create_barcode(contenu, zxingcpp.BarcodeFormat.DataMatrix, options="gs1")
    image = np.array(zxingcpp.write_barcode_to_image(code, scale=6))
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)


def etiquette(nom, dosage, cip13, lot, aammjj, exp) -> np.ndarray:
    """Étiquette « déroulée » : la circonférence de l'objet mise à plat."""
    largeur = 2400
    img = np.full((HAUTEUR_VUE, largeur, 3), 245, np.uint8)
    cv2.rectangle(img, (0, 0), (largeur, 70), (120, 124, 15), -1)
    police = cv2.FONT_HERSHEY_DUPLEX
    cv2.putText(img, nom, (60, 200), police, 2.2, (61, 33, 20), 4, cv2.LINE_AA)
    cv2.putText(img, dosage, (60, 290), police, 2.0, (61, 33, 20), 3, cv2.LINE_AA)
    cv2.putText(img, "30 comprimes - voie orale", (60, 370), police, 1.1, (90, 90, 90), 2, cv2.LINE_AA)
    cv2.putText(img, f"LOT {lot}", (1250, 240), police, 1.6, (20, 20, 20), 3, cv2.LINE_AA)
    cv2.putText(img, f"EXP {exp}", (1250, 330), police, 1.6, (20, 20, 20), 3, cv2.LINE_AA)
    dm = datamatrix(cip13, lot, aammjj)
    h, w = dm.shape[:2]
    img[150:150 + h, 1800:1800 + w] = dm
    return img


def vue(etiq: np.ndarray, decalage: int) -> np.ndarray:
    """Ce que voit la caméra quand l'étiquette a défilé de « decalage » pixels."""
    roule = np.roll(etiq, -decalage, axis=1)
    return roule[:, :LARGEUR_VUE].copy()


def main():
    nb = NB_VUES
    if config.DOSSIER_DEMO.exists():
        shutil.rmtree(config.DOSSIER_DEMO)
    for i, objet in enumerate(OBJETS, start=1):
        dossier = config.DOSSIER_DEMO / f"objet_{i:03d}"
        dossier.mkdir(parents=True)
        etiq = etiquette(*objet)
        pas = etiq.shape[1] // VUES_PAR_TOUR
        for k in range(nb):
            image = vue(etiq, k * pas)
            if k in (2, 6):                       # l'objet a glissé : image floue
                image = cv2.GaussianBlur(image, (31, 31), 12)
            if k == 4:                            # l'objet n'a pas tourné : doublon de la précédente
                image = vue(etiq, (k - 1) * pas)
            cv2.imwrite(str(dossier / f"image_{k + 1:03d}.jpg"), image, [cv2.IMWRITE_JPEG_QUALITY, 85])
        print(f"{dossier.relative_to(config.RACINE)} : {nb} images")


if __name__ == "__main__":
    main()
