"""Acquisition des images : une série de photos par objet, à intervalles réguliers.

La caméra est sous la plaque transparente et vise vers le haut. L'objet roule,
poussé par une pale : seule une bande d'environ 60° autour de la ligne de contact
est nette. On prend donc IMAGES_PAR_TOUR photos par tour (6 à 8 minimum),
espacées de DUREE_TOUR_S / IMAGES_PAR_TOUR secondes.

Deux sources :
  - SourceSimulation : rejoue les images de acquisition/photos/demo (aucun matériel) ;
  - SourceDigicam    : pilote l'appareil via le serveur web de digiCamControl (Windows).

Choix photo / vidéo : cette version prend des photos (meilleure netteté, pas de
compression vidéo). Voir le README pour la discussion.
"""
import logging
import math
import shutil
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import config

log = logging.getLogger(__name__)

EXTENSIONS = {".jpg", ".jpeg", ".png"}


class ArretUrgence(Exception):
    """Levée quand l'arrêt d'urgence est demandé pendant l'acquisition."""


class Source:
    def __init__(self, dossier: Path, arret: threading.Event):
        self.dossier = Path(dossier)       # acquisition/photos/<id du lancement>
        self.arret = arret
        self.dossier.mkdir(parents=True, exist_ok=True)

    @property
    def nb_images_par_objet(self) -> int:
        return math.ceil(config.IMAGES_PAR_TOUR * config.NB_TOURS)

    @property
    def intervalle(self) -> float:
        return config.DUREE_TOUR_S / config.IMAGES_PAR_TOUR

    def _attendre(self, secondes: float):
        if self.arret.wait(max(0.0, secondes)):
            raise ArretUrgence()

    def objets(self):
        """Générateur : produit (numéro, [chemins des images]) pour chaque objet acquis."""
        raise NotImplementedError


class SourceSimulation(Source):
    """Rejoue les dossiers objet_XXX de config.DOSSIER_SIMULATION (la démo par défaut),
    au rythme d'une vraie acquisition (accéléré)."""

    ACCELERATION = 6.0

    def objets(self):
        dossiers = sorted(p for p in config.DOSSIER_SIMULATION.glob("objet_*") if p.is_dir())
        if not dossiers:
            log.warning("Aucun dossier objet_XXX dans %s", config.DOSSIER_SIMULATION)
        for numero, source in enumerate(dossiers[: config.NB_OBJETS_MAX], start=1):
            cible = self.dossier / f"objet_{numero:03d}"
            cible.mkdir(exist_ok=True)
            chemins = []
            for image in sorted(p for p in source.iterdir() if p.suffix.lower() in EXTENSIONS):
                self._attendre(self.intervalle / self.ACCELERATION)
                chemin = cible / image.name
                shutil.copy2(image, chemin)
                chemins.append(chemin)
            yield numero, chemins


class SourceDigicam(Source):
    """Pilote digiCamControl par son serveur web (Paramètres > Webserver > activer, port 5513).

    Pour chaque objet : on règle le dossier de session sur objet_XXX, on déclenche
    nb_images_par_objet photos à intervalle fixe, puis on renomme les fichiers reçus
    en image_001.jpg, image_002.jpg… dans l'ordre de prise de vue.
    """

    def _commande(self, slc: str, param1: str = "", param2: str = ""):
        requete = urllib.parse.urlencode({"slc": slc, "param1": param1, "param2": param2})
        with urllib.request.urlopen(f"{config.DIGICAM_URL}/?{requete}", timeout=5) as reponse:
            return reponse.read().decode("utf-8", errors="replace")

    def verifier_connexion(self):
        self._commande("get", "camera")  # lève une erreur si digiCamControl ne répond pas

    def attendre_objet_suivant(self, numero: int) -> bool:
        """À DÉFINIR AVEC LE PÔLE CONCEPTION : signal indiquant qu'un objet est en place
        (capteur, message du moteur…). Renvoie False quand il n'y a plus d'objet.
        En attendant, on laisse 2 s entre deux objets et on s'arrête à NB_OBJETS_MAX."""
        self._attendre(2.0)
        return numero <= config.NB_OBJETS_MAX

    def objets(self):
        self.verifier_connexion()
        numero = 1
        while self.attendre_objet_suivant(numero):
            cible = self.dossier / f"objet_{numero:03d}"
            cible.mkdir(exist_ok=True)
            self._commande("set", "session.folder", str(cible.resolve()))

            depart = time.monotonic()
            for k in range(self.nb_images_par_objet):
                # On vise des instants fixes pour que l'angle entre deux photos reste constant
                self._attendre(depart + k * self.intervalle - time.monotonic())
                self._commande("capture")

            yield numero, self._recuperer(cible)
            numero += 1

    def _recuperer(self, cible: Path, delai_max: float = 15.0) -> list[Path]:
        """Attend que toutes les photos soient écrites, puis les renomme dans l'ordre."""
        fin = time.monotonic() + delai_max
        while True:
            recues = sorted((p for p in cible.iterdir() if p.suffix.lower() in EXTENSIONS),
                            key=lambda p: p.stat().st_mtime)
            if len(recues) >= self.nb_images_par_objet or time.monotonic() > fin:
                break
            self._attendre(0.3)
        if len(recues) < self.nb_images_par_objet:
            log.warning("%s : %d photos reçues sur %d", cible.name, len(recues), self.nb_images_par_objet)
        chemins = []
        for i, p in enumerate(recues, start=1):
            nouveau = cible / f"image_{i:03d}{p.suffix.lower()}"
            if p != nouveau:
                p.rename(nouveau)
            chemins.append(nouveau)
        return chemins


def creer_source(dossier: Path, arret: threading.Event) -> Source:
    sources = {"simulation": SourceSimulation, "digicam": SourceDigicam}
    return sources[config.SOURCE](dossier, arret)
