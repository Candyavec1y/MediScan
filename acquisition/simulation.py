"""Banc virtuel : flux vidéo et Arduino simulés, pour travailler sans matériel.

Le banc rejoue les dossiers objet_XXX de config.DOSSIER_SIMULATION comme si chaque
objet roulait devant la caméra, poussé par une pale numérotée :

- l'Arduino simulé envoie DEBUT n / FIN n / FIN_LOT au rythme de la machine ;
- le flux simulé montre les mêmes objets avec un retard de SIM_DECALAGE_S (comme le
  vrai flux SRT), le QR code de la pale à gauche de l'objet, et la LED en haut à gauche.

Le reste du logiciel ne fait pas la différence avec le vrai banc : c'est le même code
qui rattache les images aux objets, mesure le décalage et analyse les objets.
"""
import logging
import threading
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

import config

from .arduino import Arduino
from .flux import Flux
from .pales import texte_qr

log = logging.getLogger(__name__)

EXTENSIONS = {".jpg", ".jpeg", ".png"}
FOND_PLAQUE = (205, 210, 214)
DUREE_FLASH_S = 0.3


@dataclass
class Passage:
    numero: int
    pale: int
    debut: float
    fin: float
    cadres: list = field(default_factory=list)


def _qr(texte: str, cote: int) -> np.ndarray:
    import zxingcpp

    code = zxingcpp.create_barcode(texte, zxingcpp.BarcodeFormat.QRCode)
    image = np.array(zxingcpp.write_barcode_to_image(code, scale=1, add_quiet_zones=True))
    image = cv2.resize(image, (cote, cote), interpolation=cv2.INTER_NEAREST)
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)


def _bande(hauteur: int) -> int:
    return max(180, int(0.18 * hauteur))


def composer(photo: np.ndarray, pale: int | None) -> np.ndarray:
    """Image vue par la caméra : une bande à gauche (pale + LED) puis l'objet."""
    hauteur = photo.shape[0]
    bande = np.full((hauteur, _bande(hauteur), 3), 60, np.uint8)        # pale sombre
    if pale is not None:
        cote = int(bande.shape[1] * 0.7)
        y = int(hauteur * 0.3)
        x = (bande.shape[1] - cote) // 2
        bande[y:y + cote, x:x + cote] = _qr(texte_qr(pale), cote)
    return np.hstack([bande, photo])


def allumer_led(image: np.ndarray, allumee: bool) -> np.ndarray:
    x, y, l, h = config.ZONE_LED
    H, W = image.shape[:2]
    centre = (int((x + l / 2) * W), int((y + h / 2) * H))
    rayon = int(min(l * W, h * H) / 2.5)
    if allumee:
        image = image.copy()
        cv2.circle(image, centre, rayon, (255, 255, 255), -1)
    return image


class BancSimule:
    def __init__(self):
        self.passages: list[Passage] = []
        self.flashs: list[float] = []
        self._arret = threading.Event()
        self._fil = None
        self._emettre = None
        self.vide = composer(np.full((600, 800, 3), FOND_PLAQUE, np.uint8), None)

    def _charger_objets(self) -> list[list[np.ndarray]]:
        dossiers = sorted(p for p in config.DOSSIER_SIMULATION.glob("objet_*") if p.is_dir())
        if not dossiers:
            log.warning("Aucun dossier objet_XXX dans %s", config.DOSSIER_SIMULATION)
        objets = []
        for dossier in dossiers:
            photos = []
            for chemin in sorted(p for p in dossier.iterdir() if p.suffix.lower() in EXTENSIONS):
                image = cv2.imread(str(chemin))
                if image is None:
                    continue
                echelle = config.SIM_TAILLE_MAX / max(image.shape[:2])
                if echelle < 1:
                    image = cv2.resize(image, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_AREA)
                photos.append(image)
            objets.append(photos)
        return objets

    # --- Commandes reçues par l'« Arduino » --------------------------------
    def marche(self, emettre):
        if self._fil and self._fil.is_alive():
            return
        self._emettre = emettre
        self._arret.clear()
        self._fil = threading.Thread(target=self._machine, name="banc-simule", daemon=True)
        self._fil.start()

    def arret(self):
        self._arret.set()
        for p in self.passages:
            p.fin = min(p.fin, time.monotonic())

    def led(self):
        self.flashs.append(time.monotonic())

    def _machine(self):
        objets = self._charger_objets()
        for numero, photos in enumerate(objets, start=1):
            if self._arret.is_set() or not photos:
                break
            pale = (numero - 1) % config.NB_PALES + 1
            debut = time.monotonic()
            passage = Passage(numero, pale, debut, debut + config.SIM_DUREE_OBJET_S,
                              [composer(p, pale) for p in photos])
            self.passages.append(passage)
            self._emettre(f"DEBUT {numero}")
            if self._arret.wait(max(0.0, passage.fin - time.monotonic())):
                return
            self._emettre(f"FIN {numero}")
            if self._arret.wait(config.SIM_PAUSE_S):
                return
        self._emettre("FIN_LOT")

    # --- Ce que voit la caméra ----------------------------------------------
    def vue(self, maintenant: float) -> np.ndarray:
        t = maintenant - config.SIM_DECALAGE_S   # le flux est en retard sur la machine
        image = self.vide
        for p in self.passages[-3:]:
            if p.debut <= t < p.fin and p.cadres:
                indice = int((t - p.debut) / (p.fin - p.debut) * len(p.cadres))
                image = p.cadres[min(indice, len(p.cadres) - 1)]
                break
        allumee = any(f <= t < f + DUREE_FLASH_S for f in self.flashs[-3:])
        return allumer_led(image, allumee)


class FluxSimulation(Flux):
    nom = "simulation"

    def __init__(self, banc: BancSimule):
        super().__init__()
        self.banc = banc

    def _boucle(self):
        periode = 1.0 / config.SIM_FPS
        prochain = time.monotonic()
        while self._actif.is_set():
            self._publier(self.banc.vue(time.monotonic()))
            prochain += periode
            time.sleep(max(0.0, prochain - time.monotonic()))


class ArduinoSimulation(Arduino):
    nom = "simulation"

    def __init__(self, banc: BancSimule):
        super().__init__()
        self.banc = banc

    @property
    def connecte(self) -> bool:
        return True

    def envoyer(self, commande: str):
        log.info("Mac -> Arduino simulé : %s", commande)
        if commande == "MARCHE":
            self.banc.marche(self._recevoir)
        elif commande == "ARRET":
            self.banc.arret()
        elif commande == "LED":
            self.banc.led()
        return True
