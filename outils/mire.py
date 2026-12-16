"""Génère la mire de calibration : textes de 0,5 à 3 mm et Datamatrix de plusieurs tailles.

    python outils/mire.py          # -> outils/sortie/mire.png, à imprimer à 100 % (600 ppp)

Avant chaque série : poser la mire sur le plexiglas, face imprimée vers une caméra, et
régler la mise au point (manuelle, dans digiCamControl ou sur l'appareil) jusqu'à lire le
texte de 1 mm. Puis vérifier avec outils/verifier_photos.py --digicam --champ-mm <largeur>,
qui lit les Datamatrix et donne la résolution sur l'objet (E2 : ≥ 20 px/mm) ; la règle de
50 mm sert à mesurer la largeur du champ photographié.
"""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PPP = 600
MM = PPP / 25.4
HAUTEURS_TEXTE_MM = [0.5, 0.75, 1.0, 1.5, 2.0, 3.0]
MODULES_DM_MM = [0.20, 0.25, 0.33, 0.50]       # taille d'un carré du Datamatrix
POLICE = cv2.FONT_HERSHEY_SIMPLEX


def ecrire(image, texte, x_mm, y_mm, hauteur_mm, epaisseur=None):
    """Texte dont les majuscules font hauteur_mm de haut."""
    echelle = hauteur_mm * MM / 22.0          # HERSHEY_SIMPLEX : ~22 px de majuscule à l'échelle 1
    epaisseur = epaisseur or max(1, int(echelle * 1.6))
    cv2.putText(image, texte, (int(x_mm * MM), int(y_mm * MM)), POLICE, echelle, 0, epaisseur, cv2.LINE_AA)


def datamatrix(module_mm: float) -> np.ndarray:
    import zxingcpp

    contenu = "(01)03400999000011(17)270930(10)MIRE01"
    code = zxingcpp.create_barcode(contenu, zxingcpp.BarcodeFormat.DataMatrix, options="gs1")
    image = np.array(zxingcpp.write_barcode_to_image(code, scale=1, add_quiet_zones=True))   # 1 px par module
    echelle = module_mm * MM
    return cv2.resize(image, (round(image.shape[1] * echelle), round(image.shape[0] * echelle)),
                      interpolation=cv2.INTER_NEAREST)


def main():
    image = np.full((int(120 * MM), int(180 * MM)), 255, np.uint8)
    ecrire(image, "MEDISCAN - mire de calibration (imprimer a 100 %)", 8, 10, 3, 4)

    # Règle de 50 mm : sert à mesurer la résolution réelle en px/mm
    y = int(18 * MM)
    cv2.line(image, (int(8 * MM), y), (int(58 * MM), y), 0, int(0.4 * MM))
    for k in range(6):
        x = int((8 + 10 * k) * MM)
        cv2.line(image, (x, y - int(2 * MM)), (x, y + int(2 * MM)), 0, int(0.3 * MM))
    ecrire(image, "50 mm", 62, 19.5, 2)

    # Textes de 0,5 à 3 mm
    y_mm = 30
    for h in HAUTEURS_TEXTE_MM:
        ecrire(image, f"{h} mm  LOT 15A12  EXP 09/2027  PARACETAMOL 1000 mg", 8, y_mm, h)
        y_mm += h + 4

    # Datamatrix de plusieurs tailles
    x_mm = 8
    for module in MODULES_DM_MM:
        dm = datamatrix(module)
        y0, x0 = int(80 * MM), int(x_mm * MM)
        image[y0:y0 + dm.shape[0], x0:x0 + dm.shape[1]] = dm
        ecrire(image, f"{module} mm", x_mm, 80 + dm.shape[0] / MM + 4, 2)
        x_mm += dm.shape[1] / MM + 12

    sortie = Path(__file__).resolve().parent / "sortie"
    sortie.mkdir(exist_ok=True)
    cv2.imwrite(str(sortie / "mire.png"), image)
    print(f"Mire écrite dans {sortie / 'mire.png'} (180 × 120 mm, imprimer à 100 %, {PPP} ppp)")


if __name__ == "__main__":
    main()
