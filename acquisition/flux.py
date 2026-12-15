"""Réception du flux vidéo en direct.

Chaîne réelle : iPhone (Blackmagic Camera) -> SRT -> MediaMTX sur le Mac -> RTSP local -> OpenCV.
La capture tourne dans son propre fil d'exécution : elle lit les images en continu,
même pendant l'analyse, pour ne jamais en perdre et pour ne pas accumuler de retard
dans le tampon de FFmpeg.

Chaque image reçue devient un `Cadre` (image + heure d'arrivée + numéro) transmis aux
abonnés (le tri des images d'un lancement, l'aperçu de l'interface).
"""
import logging
import os
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

import config

log = logging.getLogger(__name__)

# Lecture RTSP à faible latence : TCP (pas de perte de paquets en local), pas de tampon.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay")


@dataclass
class Cadre:
    image: np.ndarray
    t: float          # heure d'arrivée sur le Mac (time.monotonic)
    numero: int       # numéro d'ordre depuis l'ouverture du flux


class Flux:
    """Base commune : diffusion des cadres aux abonnés et état du flux (voyant, E10)."""

    def __init__(self):
        self._abonnes = []
        self._verrou = threading.Lock()
        self._fil = None
        self._actif = threading.Event()
        self.dernier: Cadre | None = None
        self.numero = 0
        self.coupures: list[list[float]] = []    # [début, fin] de chaque coupure (fin = None si en cours)
        self._arrivees: list[float] = []         # heures des dernières images, pour la cadence

    # --- Abonnements ------------------------------------------------------
    def abonner(self, fonction):
        with self._verrou:
            self._abonnes.append(fonction)

    def desabonner(self, fonction):
        with self._verrou:
            if fonction in self._abonnes:
                self._abonnes.remove(fonction)

    def _publier(self, image: np.ndarray):
        maintenant = time.monotonic()
        self.numero += 1
        cadre = Cadre(image, maintenant, self.numero)
        self.dernier = cadre
        self._arrivees = [t for t in self._arrivees[-60:] if maintenant - t < 2.0] + [maintenant]
        if self.coupures and self.coupures[-1][1] is None:
            self.coupures[-1][1] = maintenant
            log.warning("Flux rétabli après %.1f s", maintenant - self.coupures[-1][0])
        with self._verrou:
            abonnes = list(self._abonnes)
        for fonction in abonnes:
            fonction(cadre)

    def _signaler_coupure(self):
        if not self.coupures or self.coupures[-1][1] is not None:
            self.coupures.append([time.monotonic(), None])
            log.warning("Flux vidéo coupé")

    # --- État -------------------------------------------------------------
    @property
    def recu(self) -> bool:
        return bool(self.dernier and time.monotonic() - self.dernier.t < config.DELAI_COUPURE_S)

    def etat(self) -> dict:
        if self.dernier and not self.recu:
            self._signaler_coupure()
        hauteur, largeur = self.dernier.image.shape[:2] if self.dernier else (0, 0)
        fps = (len(self._arrivees) - 1) / (self._arrivees[-1] - self._arrivees[0]) if len(self._arrivees) > 2 else 0.0
        return {"recu": self.recu, "largeur": largeur, "hauteur": hauteur, "fps": round(fps, 1),
                "coupures": len(self.coupures), "source": self.nom}

    def coupe_entre(self, debut: float, fin: float) -> bool:
        """Le flux a-t-il été coupé entre ces deux instants ? (objet à vérifier)"""
        return any(c_debut < fin and (c_fin or time.monotonic()) > debut for c_debut, c_fin in self.coupures)

    # --- Fil de capture ---------------------------------------------------
    def demarrer(self):
        if self._fil and self._fil.is_alive():
            return
        self._actif.set()
        self._fil = threading.Thread(target=self._boucle, name=f"flux-{self.nom}", daemon=True)
        self._fil.start()

    def arreter(self):
        self._actif.clear()

    def _boucle(self):
        raise NotImplementedError

    nom = "flux"


class FluxVideo(Flux):
    """Lit un flux réseau (RTSP republié par MediaMTX, ou SRT direct si OpenCV le permet)
    et se reconnecte tout seul après une coupure."""

    nom = "srt"

    def __init__(self, url: str):
        super().__init__()
        self.url = url

    def _boucle(self):
        while self._actif.is_set():
            capture = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
            if not capture.isOpened():
                self._signaler_coupure()
                time.sleep(config.DELAI_RECONNEXION_S)
                continue
            log.info("Flux ouvert : %s", self.url)
            while self._actif.is_set():
                ok, image = capture.read()
                if not ok:
                    self._signaler_coupure()
                    break
                self._publier(image)
            capture.release()
            time.sleep(config.DELAI_RECONNEXION_S)
