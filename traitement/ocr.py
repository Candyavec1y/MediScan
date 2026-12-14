"""Étape 3 : lecture du texte avec PaddleOCR.

PaddleOCR est lourd à charger : on crée le moteur une seule fois (paresseusement)
et on le réutilise pour toutes les images. Le code accepte les API 2.x et 3.x.
"""
import logging

import cv2

log = logging.getLogger(__name__)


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

    def lire(self, image) -> list[tuple[str, float]]:
        """Renvoie les lignes lues : [(texte, score entre 0 et 1), ...]."""
        self._charger()
        if not self.disponible:
            return []
        hauteur, largeur = image.shape[:2]
        echelle = self.taille_max / max(hauteur, largeur)
        if echelle < 1:
            image = cv2.resize(image, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_AREA)
        if self._version == 3:
            lignes = []
            for res in self._ocr.predict(image):
                lignes += list(zip(res["rec_texts"], (float(s) for s in res["rec_scores"])))
            return lignes
        resultat = self._ocr.ocr(image, cls=True) or []
        return [(texte, float(score)) for page in resultat if page for _, (texte, score) in page]
