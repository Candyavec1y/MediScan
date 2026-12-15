"""Génère les QR codes à coller sur les pales de la roue (« PALE-01 », « PALE-02 »…).

    python outils/generer_qr_pales.py                    # NB_PALES codes de 15 mm
    python outils/generer_qr_pales.py --nombre 12 --taille-mm 20

Produit outils/sortie/qr_pales.png (planche à imprimer à 100 %, sans ajustement à la page)
et un PNG par pale. Le QR doit être visible par la caméra pendant tout le passage de l'objet
poussé par la pale. Avec ~20 px/mm, un QR de 15 mm fait 300 px : largement lisible.
"""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from acquisition.pales import texte_qr  # noqa: E402

PPP = 600                     # points par pouce de l'impression
MM = PPP / 25.4               # pixels par millimètre


def qr(texte: str, cote_px: int) -> np.ndarray:
    import zxingcpp

    code = zxingcpp.create_barcode(texte, zxingcpp.BarcodeFormat.QRCode, ec_level="H")
    image = np.array(zxingcpp.write_barcode_to_image(code, scale=1, add_quiet_zones=True))
    return cv2.resize(image, (cote_px, cote_px), interpolation=cv2.INTER_NEAREST)


def vignette(numero: int, taille_mm: float) -> np.ndarray:
    cote = int(taille_mm * MM)
    legende = int(5 * MM)
    image = np.full((cote + legende, cote), 255, np.uint8)
    image[:cote] = qr(texte_qr(numero), cote)
    cv2.putText(image, texte_qr(numero), (int(1 * MM), cote + int(3.8 * MM)), cv2.FONT_HERSHEY_SIMPLEX,
                MM * 0.12, 0, max(1, int(MM * 0.25)), cv2.LINE_AA)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--nombre", type=int, default=config.NB_PALES)
    parser.add_argument("--taille-mm", type=float, default=15.0)
    args = parser.parse_args()

    sortie = Path(__file__).resolve().parent / "sortie"
    sortie.mkdir(exist_ok=True)
    vignettes = [vignette(n, args.taille_mm) for n in range(1, args.nombre + 1)]
    for n, v in enumerate(vignettes, start=1):
        cv2.imwrite(str(sortie / f"qr_pale_{n:02d}.png"), v)

    # Planche A4 (210 × 297 mm), 10 mm de marge et d'espacement
    marge = int(10 * MM)
    planche = np.full((int(297 * MM), int(210 * MM)), 255, np.uint8)
    h, w = vignettes[0].shape
    x, y = marge, marge
    for v in vignettes:
        if x + w > planche.shape[1] - marge:
            x, y = marge, y + h + marge
        planche[y:y + h, x:x + w] = v
        x += w + marge
    cv2.imwrite(str(sortie / "qr_pales.png"), planche)
    print(f"{args.nombre} QR codes de {args.taille_mm} mm dans {sortie} (imprimer qr_pales.png à 100 %, {PPP} ppp)")


if __name__ == "__main__":
    main()
