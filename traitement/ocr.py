"""Étape 3 : lecture du texte avec PaddleOCR.

PaddleOCR est lourd à charger : on crée le moteur une seule fois (paresseusement)
et on le réutilise pour toutes les images. Le code accepte les API 2.x et 3.x.
"""
import logging

import cv2

log = logging.getLogger(__name__)

# Le texte d'une ampoule ou d'une seringue est souvent écrit dans la longueur :
# sur la photo il est vertical, et PaddleOCR le lit très mal. On essaie donc
# l'image droite puis tournée d'un quart de tour dans chaque sens.
ROTATIONS = {0: None, 90: cv2.ROTATE_90_CLOCKWISE, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def masse_texte(lignes: list[tuple[str, float]]) -> float:
    """Quantité de texte lu avec confiance : sert à choisir la bonne orientation."""
    return sum(score * len(texte.strip()) for texte, score in lignes if score >= 0.5)


class MoteurOCR:
    def __init__(self, langue: str = "fr", taille_max: int = 2000):
        self.langue = langue
        self.taille_max = taille_max   # grand côté maximal : au-delà, l'OCR sur CPU devient très lent
        self._ocr = None
        self.disponible = True

    def _charger(self):
        if self._ocr is not None or not self.disponible:
            return
        try:
            from paddleocr import PaddleOCR
        except ImportError:
            log.warning("PaddleOCR n'est pas installé : seule la lecture du Datamatrix sera faite.")
            self.disponible = False
            return
        try:  # API 3.x
            self._ocr = PaddleOCR(
                lang=self.langue,
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=True,
            )
            self._version = 3
        except TypeError:  # API 2.x
            self._ocr = PaddleOCR(lang=self.langue, use_angle_cls=True, show_log=False)
            self._version = 2

    def lire_orientee(self, image, rotation: int | None = None) -> tuple[list[tuple[str, float]], int]:
        """Lit l'image dans l'orientation donnée (0, 90 ou 270 degrés).

        Sans orientation donnée, essaie les trois et garde celle qui lit le plus
        de texte. Renvoie (lignes, orientation retenue).
        """
        if rotation is not None:
            return self.lire(image, rotation), rotation
        essais = [(self.lire(image, r), r) for r in ROTATIONS]
        return max(essais, key=lambda e: masse_texte(e[0]))

    def lire(self, image, rotation: int = 0) -> list[tuple[str, float]]:
        """Renvoie les lignes lues : [(texte, score entre 0 et 1), ...]."""
        self._charger()
        if not self.disponible:
            return []
        hauteur, largeur = image.shape[:2]
        echelle = self.taille_max / max(hauteur, largeur)
        if echelle < 1:
            image = cv2.resize(image, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_AREA)
        if ROTATIONS.get(rotation) is not None:
            image = cv2.rotate(image, ROTATIONS[rotation])
        if self._version == 3:
            lignes = []
            for res in self._ocr.predict(image):
                lignes += list(zip(res["rec_texts"], (float(s) for s in res["rec_scores"])))
            return lignes
        resultat = self._ocr.ocr(image, cls=True) or []
        return [(texte, float(score)) for page in resultat if page for _, (texte, score) in page]
