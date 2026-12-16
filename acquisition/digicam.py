"""Pilotage des deux appareils photo par digiCamControl (Windows).

digiCamControl (logiciel libre, https://digicamcontrol.com) pilote des appareils photo
(reflex, hybrides) branchés en USB et enregistre leurs photos en JPEG sur le PC.
MediScan lui envoie des ordres par son serveur web intégré, le « Single Command System » :

    http://<pc>:5513/?slc=<commande>&param1=<p1>&param2=<p2>[&camera=<numéro de série>]

Commandes utilisées (https://digicamcontrol.com/doc/userguide/singlecmd) :

    list cameras                        numéros de série des appareils branchés
    capture <chemin.jpg>  + camera=…    une photo avec cet appareil, enregistrée à ce chemin
    get lastcaptured                    dernière photo prise ; « - » tant qu'une prise est en cours

digiCamControl répond « OK », ou le résultat de la commande (list, get), ou un message
d'erreur. Réglages à faire une fois dans digiCamControl : voir docs/DIGICAMCONTROL.md.

Ce module n'a pas pu être essayé avec les vrais appareils (prototype sans caméras) :
il est testé contre un faux serveur digiCamControl (tests/faux_digicam.py).
"""
import logging
import re
import time
from pathlib import Path, PureWindowsPath
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

import config

log = logging.getLogger(__name__)


class ErreurDigiCam(RuntimeError):
    """digiCamControl injoignable, appareil absent ou photo jamais arrivée."""


class DigiCamControl:
    def __init__(self, url: str | None = None, cameras: list[str] | None = None,
                 dossier_local: Path | None = None, dossier_distant: str | None = None,
                 delai_reponse: float | None = None, delai_photo: float | None = None):
        self.url = (url or config.DIGICAM_URL).rstrip("/")
        self.cameras = list(cameras if cameras is not None else config.DIGICAM_CAMERAS)
        self.dossier_local = Path(dossier_local or config.DOSSIER_CAPTURES)
        self.dossier_distant = config.DIGICAM_DOSSIER_DISTANT if dossier_distant is None else dossier_distant
        self.delai_reponse = delai_reponse or config.DIGICAM_DELAI_REPONSE_S
        self.delai_photo = delai_photo or config.DIGICAM_DELAI_PHOTO_S

    # --- Commandes ------------------------------------------------------------
    def commande(self, slc: str, param1: str = "", param2: str = "", camera: str | None = None) -> str:
        """Envoie une commande et renvoie la réponse (texte). Lève ErreurDigiCam en cas d'échec."""
        parametres = {"slc": slc, "param1": param1, "param2": param2}
        if camera:
            parametres["camera"] = camera
        adresse = f"{self.url}/?{urlencode(parametres)}"
        try:
            with urlopen(adresse, timeout=self.delai_reponse) as reponse:
                texte = reponse.read().decode("utf-8", "replace").strip()
        except (URLError, OSError) as e:
            raise ErreurDigiCam(f"digiCamControl injoignable ({self.url}) : {e}") from e
        if re.match(r"(error|erreur|exception|unknown)", texte, re.IGNORECASE):
            raise ErreurDigiCam(f"digiCamControl a refusé « {slc} {param1} » : {texte}")
        return texte

    def lister(self) -> list[str]:
        """Numéros de série des appareils branchés."""
        texte = self.commande("list", "cameras")
        return [s.strip() for s in re.split(r"[\r\n,;]+", texte) if s.strip() and s.strip().upper() != "OK"]

    def appareils(self) -> list[str]:
        """Les appareils à utiliser : ceux de la configuration, sinon tous ceux branchés."""
        return self.cameras or self.lister()

    def etat(self) -> dict:
        """Pour le voyant de l'interface."""
        try:
            branches = self.lister()
        except ErreurDigiCam as e:
            return {"connecte": False, "cameras": [], "manquantes": self.cameras, "erreur": str(e), "url": self.url}
        manquantes = [c for c in self.cameras if c not in branches]
        return {"connecte": True, "cameras": branches, "manquantes": manquantes, "url": self.url,
                "erreur": f"appareil(s) absent(s) : {', '.join(manquantes)}" if manquantes else ""}

    # --- Prise de vue ---------------------------------------------------------
    def chemin_distant(self, chemin_local: Path) -> str:
        """Chemin d'une photo tel que digiCamControl le voit (même PC ou partage réseau)."""
        if not self.dossier_distant:
            return str(chemin_local)
        relatif = Path(chemin_local).resolve().relative_to(self.dossier_local.resolve())
        return str(PureWindowsPath(self.dossier_distant, *relatif.parts))

    def photographier(self, dossier: Path, nom: str) -> list[Path]:
        """Une photo par appareil, enregistrées sous <dossier>/<nom>_cam1.jpg, _cam2.jpg…

        Les ordres partent l'un après l'autre sans attendre, pour que les deux appareils
        voient l'objet au même endroit de sa chute ; puis on attend les deux fichiers."""
        appareils = self.appareils()
        if not appareils:
            raise ErreurDigiCam("aucun appareil photo vu par digiCamControl")
        dossier = Path(dossier)
        dossier.mkdir(parents=True, exist_ok=True)
        chemins = []
        for numero, serie in enumerate(appareils, start=1):
            chemin = dossier / f"{nom}_cam{numero}.jpg"
            chemin.unlink(missing_ok=True)
            self.commande("capture", self.chemin_distant(chemin), camera=serie)
            chemins.append(chemin)
        for chemin in chemins:
            self._attendre_fichier(chemin)
        return chemins

    def _attendre_fichier(self, chemin: Path):
        """Attend que le JPEG soit entièrement écrit (taille stable et marqueur de fin FFD9)."""
        limite = time.monotonic() + self.delai_photo
        taille = -1
        while time.monotonic() < limite:
            if chemin.exists():
                nouvelle = chemin.stat().st_size
                if nouvelle > 0 and nouvelle == taille and _jpeg_complet(chemin):
                    return
                taille = nouvelle
            time.sleep(0.1)
        raise ErreurDigiCam(f"photo jamais arrivée : {chemin.name} (vérifier le dossier et le mode JPEG)")


def _jpeg_complet(chemin: Path) -> bool:
    with open(chemin, "rb") as f:
        f.seek(-2, 2)
        return f.read(2) == b"\xff\xd9"
