"""Déroulement d'un lancement (acquisition -> traitement -> comparaison) et historique.

Un lancement tourne dans un fil d'exécution séparé pour que l'interface reste réactive
et que l'arrêt d'urgence soit pris en compte entre deux photos.
"""
import json
import logging
import threading
import traceback
from datetime import datetime
from pathlib import Path

import config
from acquisition.camera import ArretUrgence, creer_source
from comparaison.comparateur import comparer
from comparaison.ordonnance import lire_ordonnance
from traitement.pipeline import Traitement, ecrire_resultat

log = logging.getLogger(__name__)


def _lire(chemin: Path) -> dict:
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}


def _ecrire(chemin: Path, donnees: dict):
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")


class GestionnaireLancements:
    def __init__(self):
        self.ordonnance: dict | None = None
        self._verrou = threading.Lock()
        self._arret = threading.Event()
        self._fil: threading.Thread | None = None
        self._traitement: Traitement | None = None   # BDPM + OCR chargés une seule fois
        self.etat = {"etat": "pret", "id": None, "objets": [], "message": ""}

    # --- Ordonnance -------------------------------------------------------
    def importer_ordonnance(self, contenu: str, nom_fichier: str) -> dict:
        self.ordonnance = lire_ordonnance(contenu, nom_fichier)
        return self.ordonnance

    def retirer_ordonnance(self):
        self.ordonnance = None

    # --- Lancement --------------------------------------------------------
    @property
    def en_cours(self) -> bool:
        return bool(self._fil and self._fil.is_alive())

    def lancer(self) -> str:
        with self._verrou:
            if self.en_cours:
                raise RuntimeError("Un lancement est déjà en cours")
            identifiant = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            self._arret.clear()
            self.etat = {"etat": "demarrage", "id": identifiant, "objets": [], "message": "Préparation…"}
            self._fil = threading.Thread(target=self._derouler, args=(identifiant, self.ordonnance), daemon=True)
            self._fil.start()
            return identifiant

    def arreter(self):
        """Arrêt d'urgence logiciel : stoppe l'acquisition entre deux photos.
        L'arrêt des moteurs relève du pôle conception (bouton matériel)."""
        self._arret.set()
        if self.en_cours:
            self.etat["message"] = "Arrêt d'urgence demandé…"

    def _derouler(self, identifiant: str, ordonnance: dict | None):
        dossier = config.DOSSIER_RESULTATS / identifiant
        dossier.mkdir(parents=True, exist_ok=True)
        fichier = dossier / "lancement.json"
        _ecrire(fichier, {
            "id": identifiant, "debut": datetime.now().isoformat(timespec="seconds"),
            "source": config.SOURCE, "etat": "en_cours", "ordonnance": ordonnance, "objets": [],
        })
        etat_final, message = "termine", "Lancement terminé"
        try:
            if self._traitement is None:
                self.etat["message"] = "Chargement de la BDPM et de l'OCR…"
                self._traitement = Traitement()
            source = creer_source(config.DOSSIER_PHOTOS / identifiant, self._arret)
            self.etat.update(etat="acquisition", message="Acquisition en cours")
            for numero, chemins in source.objets():
                self.etat.update(etat="traitement", message=f"Analyse de l'objet {numero}")
                resultat = self._traitement.traiter_objet(numero, chemins, source.dossier)
                ecrire_resultat(resultat, dossier)
                self.etat["objets"].append({k: resultat[k] for k in ("objet", "nom", "lot", "peremption", "statut")})
                self.etat.update(etat="acquisition", message="Acquisition en cours")
        except ArretUrgence:
            etat_final, message = "arrete", "Arrêt d'urgence : lancement interrompu"
        except Exception as e:  # on garde une trace et on rend la main à l'interface
            log.error(traceback.format_exc())
            etat_final, message = "erreur", f"Erreur : {e}"

        lancement = _lire(fichier)
        lancement.update(
            etat=etat_final, message=message, fin=datetime.now().isoformat(timespec="seconds"),
            rapport=comparer(lancement.get("objets", []), ordonnance, mois_proche=config.MOIS_PEREMPTION_PROCHE),
        )
        _ecrire(fichier, lancement)
        self.etat.update(etat=etat_final, message=message)

    # --- Historique -------------------------------------------------------
    def historique(self) -> list[dict]:
        lancements = []
        for fichier in sorted(config.DOSSIER_RESULTATS.glob("*/lancement.json"), reverse=True):
            l = _lire(fichier)
            lancements.append({
                "id": l.get("id"), "debut": l.get("debut", ""), "etat": l.get("etat", ""),
                "patient": (l.get("ordonnance") or {}).get("patient", ""),
                "nb_objets": len(l.get("objets", [])),
                "niveau": (l.get("rapport") or {}).get("niveau_global", ""),
                "valide": bool(l.get("validation")),
            })
        return lancements

    def charger(self, identifiant: str) -> dict | None:
        fichier = config.DOSSIER_RESULTATS / Path(identifiant).name / "lancement.json"
        return _lire(fichier) or None

    def valider(self, identifiant: str, controle_humain: bool) -> dict:
        fichier = config.DOSSIER_RESULTATS / Path(identifiant).name / "lancement.json"
        lancement = _lire(fichier)
        rapport = lancement.get("rapport") or {}
        if not rapport:
            raise ValueError("Lancement introuvable ou non terminé")
        if rapport.get("validation_bloquee"):
            raise ValueError("Validation impossible : au moins une anomalie critique")
        if rapport.get("compte", {}).get("a_verifier") and not controle_humain:
            raise ValueError("Confirmez le contrôle humain des éléments à vérifier")
        lancement["validation"] = {"date": datetime.now().isoformat(timespec="seconds"),
                                   "controle_humain": controle_humain}
        _ecrire(fichier, lancement)
        return lancement
