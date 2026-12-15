"""Traitement en direct : rattachement des images aux objets et tri des images.

Chaque image du flux passe par le `Rattacheur`, dans son propre fil d'exécution :

1. lecture du QR code de la pale visible (acquisition/pales.py) : il dit à quel objet
   appartient l'image (E8). Une image sans QR lisible, ou avec deux pales différentes,
   est écartée plutôt que risquer une erreur d'attribution ;
2. score de netteté (variance du Laplacien), QR et LED masqués pour ne mesurer que l'objet ;
3. l'image est rangée dans une « case » selon sa position sur le tour : le tour est
   découpé en IMAGES_RETENUES cases et on garde la plus nette de chaque case. Les images
   retenues sont ainsi réparties sur toute la circonférence (E1) ;
4. quand une case reçoit une meilleure image, on essaie le Datamatrix tout de suite,
   sur une image réduite (rapide). S'il n'est pas lu, le processus d'analyse réessaie
   en pleine résolution sur les images retenues.

Si le tri prend du retard (plus de TRI_FILE_MAX images en attente), les nouvelles images
sont sautées : il y a une trentaine d'images par tour pour 6 à 8 utiles, et une image
sautée n'est jamais attribuée au mauvais objet.

Un objet est terminé quand une autre pale apparaît (l'objet a quitté la zone de lecture),
ou à l'échéance du message « FIN n » de l'Arduino (heure du message + décalage du flux
+ marge). Il part alors en analyse (OCR, fusion, BDPM) pendant que l'objet suivant roule.
"""
import logging
import queue
import threading
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

import config
from acquisition.pales import lire_pales

from .datamatrix import decoder_gs1, lire_datamatrix
from .nettete import dhash, score_nettete

log = logging.getLogger(__name__)

TAILLE_DM_DIRECT = 1600     # grand côté de l'image sur laquelle on cherche le Datamatrix au fil du flux


@dataclass
class ImageObjet:
    image: np.ndarray
    t: float
    nettete: float
    case: int


@dataclass
class SuiviObjet:
    numero: int
    pale: int
    debut: float
    dernier: float = 0.0
    nb_cadres: int = 0
    cases: dict = field(default_factory=dict)          # case du tour -> meilleure ImageObjet
    lectures_dm: list = field(default_factory=list)
    arduino: int | None = None                         # numéro annoncé par « DEBUT n »
    sortie: float | None = None                        # heure de fin de lecture (début du délai E9)
    raison_fin: str = ""

    def retenues(self) -> list[ImageObjet]:
        """Meilleure image de chaque case, sans doublon (objet immobile), dans l'ordre du tour."""
        gardees = []
        for img in sorted(self.cases.values(), key=lambda i: i.nettete, reverse=True):
            h = dhash(img.image)
            if all(np.count_nonzero(h != g[1]) > config.DISTANCE_DOUBLON for g in gardees):
                gardees.append((img, h))
        return sorted((g[0] for g in gardees), key=lambda i: i.t)


def masquer(image: np.ndarray, zones) -> np.ndarray:
    """Remplace les zones (QR de pale, LED) par du gris uni : elles ne comptent plus dans la netteté."""
    image = image.copy()
    for x, y, l, h in zones:
        image[y:y + h, x:x + l] = 128
    return image


def zone_led(image: np.ndarray) -> tuple[int, int, int, int]:
    H, W = image.shape[:2]
    x, y, l, h = config.ZONE_LED
    return int(x * W), int(y * H), max(1, int(l * W)), max(1, int(h * H))


def luminosite_led(image: np.ndarray) -> float:
    """Luminosité des pixels les plus brillants de la zone : la LED est petite."""
    x, y, l, h = zone_led(image)
    return float(np.percentile(image[y:y + h, x:x + l], 98))


def reduire(image: np.ndarray, taille: int) -> np.ndarray:
    echelle = taille / max(image.shape[:2])
    return cv2.resize(image, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_AREA) if echelle < 1 else image


class Rattacheur:
    """Reçoit les cadres du flux, les rattache aux objets et rend chaque objet terminé
    à la fonction `terminer(objet)`."""

    def __init__(self, terminer, decalage: float, demarrer: bool = True):
        self.terminer = terminer
        self.decalage = decalage
        self.courant: SuiviObjet | None = None
        self.nb_objets = 0
        self._candidat: tuple[int, list] | None = None    # nouvelle pale en cours de confirmation
        self._pale_close: int | None = None                # pale de l'objet clos par « FIN n »
        self._debuts: list[tuple[float, int]] = []         # (heure prévue dans le flux, n)
        self._fins: dict[int, float] = {}                   # n -> échéance de fin
        self.ignores = {"sans_pale": 0, "plusieurs_pales": 0, "sautees": 0}
        self._file: queue.Queue = queue.Queue(maxsize=config.TRI_FILE_MAX)
        self._verrou = threading.Lock()
        self._actif = demarrer
        self._fil = threading.Thread(target=self._boucle, name="tri-images", daemon=True)
        if demarrer:          # sans fil (tests) : on appelle _traiter directement
            self._fil.start()

    # --- Entrées ----------------------------------------------------------
    def recevoir(self, cadre):
        """Appelé par le fil de capture : ne fait que déposer le cadre (jamais bloquant)."""
        try:
            self._file.put_nowait(cadre)
        except queue.Full:
            self.ignores["sautees"] += 1

    def debut_arduino(self, n: int, t_message: float):
        with self._verrou:
            self._debuts.append((t_message + self.decalage, n))

    def fin_arduino(self, n: int, t_message: float):
        with self._verrou:
            self._fins[n] = t_message + self.decalage + config.MARGE_FIN_OBJET_S

    def finir(self, attendre: bool = True):
        """Fin du lancement : traite les cadres en attente puis termine l'objet en cours."""
        if attendre:
            fin = time.monotonic() + 5
            while not self._file.empty() and time.monotonic() < fin:
                time.sleep(0.05)
        self._actif = False
        if self._fil.is_alive():
            self._fil.join(timeout=5)
        with self._verrou:
            self._clore("fin du lancement")

    # --- Fil de tri -------------------------------------------------------
    def _boucle(self):
        while self._actif:
            try:
                cadre = self._file.get(timeout=0.1)
            except queue.Empty:
                with self._verrou:
                    self._echeances(time.monotonic())
                continue
            try:
                with self._verrou:
                    self._traiter(cadre)
                    self._echeances(cadre.t)
            except Exception:
                log.exception("Erreur sur le cadre %s", cadre.numero)

    def _traiter(self, cadre):
        pales = lire_pales(cadre.image)
        numeros = {p for p, _ in pales}
        if not numeros:
            self.ignores["sans_pale"] += 1
            return
        if len(numeros) > 1:          # transition entre deux pales : image ambiguë, écartée (E8)
            self.ignores["plusieurs_pales"] += 1
            return
        pale, zone = pales[0]

        if self.courant and pale == self.courant.pale:
            self._candidat = None
            self._ajouter(self.courant, cadre, zone)
            return
        if self.courant is None and pale == self._pale_close:
            return                     # images tardives d'un objet déjà clos par « FIN n »

        # Nouvelle pale : on attend de la lire sur plusieurs images de suite avant d'y croire
        if self._candidat and self._candidat[0] == pale:
            self._candidat[1].append((cadre, zone))
        else:
            self._candidat = (pale, [(cadre, zone)])
        if len(self._candidat[1]) >= config.CADRES_CONFIRMATION_PALE:
            self._clore("pale suivante")
            self.nb_objets += 1
            premier = self._candidat[1][0][0]
            objet = SuiviObjet(self.nb_objets, pale, premier.t)
            objet.arduino = self._numero_arduino(premier.t)
            for c, z in self._candidat[1]:
                self._ajouter(objet, c, z)
            self.courant, self._candidat, self._pale_close = objet, None, None

    def _numero_arduino(self, t: float) -> int | None:
        """Le dernier « DEBUT n » dont l'heure prévue dans le flux précède cette image."""
        avant = [(tp, n) for tp, n in self._debuts if tp <= t + 0.5]
        return max(avant)[1] if avant else None

    def _ajouter(self, objet: SuiviObjet, cadre, zone_qr):
        objet.nb_cadres += 1
        objet.dernier = cadre.t
        image = cadre.image
        nettete = score_nettete(masquer(image, [zone_qr, zone_led(image)]))
        if nettete < config.SEUIL_NETTETE:
            return
        position = ((cadre.t - objet.debut) / config.DUREE_TOUR_S) % 1.0
        case = int(position * config.IMAGES_RETENUES)
        actuelle = objet.cases.get(case)
        if actuelle is None or nettete > actuelle.nettete:
            objet.cases[case] = ImageObjet(image, cadre.t, nettete, case)
            if len(objet.lectures_dm) < 3:      # le Datamatrix dès l'arrivée de l'image
                for contenu in lire_datamatrix(reduire(image, TAILLE_DM_DIRECT)):
                    decode = decoder_gs1(contenu)
                    if any(decode.values()):
                        objet.lectures_dm.append(decode)

    def _echeances(self, t: float):
        objet = self.courant
        if objet and objet.arduino is not None and objet.arduino in self._fins and t >= self._fins[objet.arduino]:
            self._clore(f"FIN {objet.arduino}")

    def _clore(self, raison: str):
        objet = self.courant
        if objet is None:
            return
        self.courant = None
        self._pale_close = objet.pale
        objet.sortie = time.monotonic()
        objet.raison_fin = raison
        try:
            self.terminer(objet)
        except Exception:
            log.exception("Erreur à la fin de l'objet %s", objet.numero)


def mesurer_decalage(flux, arduino, delai: float) -> float | None:
    """Décalage du flux : écart entre l'ordre « LED » et l'apparition du flash à l'image."""
    niveaux, flash = [], []
    envoi = {}

    def observer(cadre):
        lum = luminosite_led(cadre.image)
        if "t" not in envoi:
            niveaux.append(lum)
        elif not flash and niveaux and lum > np.median(niveaux[-15:]) + config.SEUIL_LED:
            flash.append(cadre.t)

    flux.abonner(observer)
    try:
        fin_reference = time.monotonic() + 1.0
        while len(niveaux) < 5 and time.monotonic() < fin_reference:
            time.sleep(0.05)
        if not niveaux:
            return None
        envoi["t"] = time.monotonic()
        arduino.envoyer("LED")
        while not flash and time.monotonic() < envoi["t"] + delai:
            time.sleep(0.02)
        return round(flash[0] - envoi["t"], 2) if flash else None
    finally:
        flux.desabonner(observer)
