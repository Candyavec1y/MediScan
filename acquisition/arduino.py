"""Dialogue avec l'Arduino de la machine, par le port série USB.

Protocole (une ligne de texte par message, fin de ligne « \\n », 115 200 bauds) :

  Mac -> Arduino            Arduino -> Mac
  MARCHE  démarre le moteur  PRET            Arduino prêt (au branchement)
  ARRET   arrête le moteur   DEBUT n         l'objet n entre dans la zone de lecture
  LED     flash de la LED    FIN n           l'objet n sort de la zone de lecture
                             FIN_LOT         plus d'objet à passer
                             ARRET_URGENCE   le bouton physique a été pressé (moteur déjà coupé)

Les messages DEBUT/FIN servent de contrôle croisé avec les QR codes des pales et
déclenchent la fin d'analyse d'un objet. Un exemple de programme Arduino est dans
arduino/mediscan/mediscan.ino.
"""
import logging
import queue
import threading
import time

import config

log = logging.getLogger(__name__)


class Arduino:
    """Base commune : file des messages reçus, avec leur heure d'arrivée."""

    nom = "arduino"

    def __init__(self):
        self.messages: queue.Queue[tuple[float, str]] = queue.Queue()

    @property
    def connecte(self) -> bool:
        raise NotImplementedError

    def envoyer(self, commande: str):
        raise NotImplementedError

    def _recevoir(self, ligne: str):
        ligne = ligne.strip()
        if ligne:
            log.info("Arduino -> %s", ligne)
            self.messages.put((time.monotonic(), ligne))

    def vider(self):
        while not self.messages.empty():
            self.messages.get_nowait()

    def etat(self) -> dict:
        return {"connecte": self.connecte, "source": self.nom}


def trouver_port() -> str | None:
    """Premier port série qui ressemble à un Arduino."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return None
    for port in list_ports.comports():
        description = f"{port.device} {port.description} {port.manufacturer or ''}".lower()
        if any(mot in description for mot in ("usbmodem", "usbserial", "arduino", "wchusbserial")):
            return port.device
    return None


class ArduinoSerie(Arduino):
    nom = "usb"

    def __init__(self, port: str = "auto", vitesse: int = 115200):
        super().__init__()
        self.port_demande = port
        self.vitesse = vitesse
        self._serie = None
        self._verrou = threading.Lock()
        threading.Thread(target=self._boucle, name="arduino", daemon=True).start()

    @property
    def connecte(self) -> bool:
        return bool(self._serie and self._serie.is_open)

    def _ouvrir(self):
        import serial

        port = trouver_port() if self.port_demande == "auto" else self.port_demande
        if not port:
            return None
        return serial.Serial(port, self.vitesse, timeout=0.2)

    def _boucle(self):
        """Lit les lignes en continu ; se reconnecte si le câble est débranché."""
        tampon = b""
        while True:
            if not self.connecte:
                try:
                    self._serie = self._ouvrir()
                    if self._serie:
                        log.info("Arduino connecté sur %s", self._serie.port)
                except Exception as e:  # port occupé, pyserial absent…
                    log.debug("Arduino indisponible : %s", e)
                    self._serie = None
                if not self._serie:
                    time.sleep(2)
                    continue
            try:
                tampon += self._serie.read(256)
            except Exception:
                log.warning("Arduino déconnecté")
                self._serie = None
                continue
            while b"\n" in tampon:
                ligne, tampon = tampon.split(b"\n", 1)
                self._recevoir(ligne.decode("ascii", errors="replace"))

    def envoyer(self, commande: str):
        if not self.connecte:
            log.warning("Arduino non connecté : « %s » non envoyé", commande)
            return False
        with self._verrou:
            self._serie.write(f"{commande}\n".encode("ascii"))
        log.info("Mac -> Arduino : %s", commande)
        return True


def creer_arduino() -> Arduino:
    return ArduinoSerie(config.ARDUINO_PORT, config.ARDUINO_VITESSE)
