"""Le poste MediScan : lancements (machine ou simulation), suivi en direct, historique.

Au démarrage de l'application :
  - la BDPM est chargée en mémoire et le processus d'analyse (BDPM + PaddleOCR) démarre
    en arrière-plan (voyant « BDPM ») ;
  - digiCamControl est interrogé toutes les quelques secondes (voyant « Caméras »).

Deux façons de produire les photos d'un lot, puis le même traitement :

  Machine (bouton « Lancer », `lancer`) — fil `_prises_de_vue` :
    1. chaque caméra photographie le plexiglas vide : c'est le fond ;
    2. toutes les INTERVALLE_CAPTURE_S, une photo par caméra (digiCamControl) ;
       une paire qui ne diffère pas du fond est vide et écartée ; sinon c'est un objet ;
    3. fin : bouton « Terminer le lot », CAPTURES_VIDES_FIN paires vides de suite,
       arrêt d'urgence, ou arrêt automatique sur écart critique.

  Simulation (onglet Simulation, `simuler`) — prototype sans caméras :
    les photos JPEG importées sont rangées par objet et passent dans le même traitement.

  Pour chaque objet (fil `_analyser`) : les photos sont analysées dans le processus séparé
  (tri, Datamatrix, OCR, BDPM, voir traitement/pipeline.py), puis l'objet est aussitôt
  comparé à l'ordonnance, qui se coche ; un écart critique déclenche l'alerte.

Après le lancement, le pharmacien corrige les lignes « à vérifier » et valide.
"""
import json
import logging
import multiprocessing
import queue
import shutil
import tempfile
import threading
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

import config
from acquisition.digicam import DigiCamControl, ErreurDigiCam
from acquisition.presence import ecart
from comparaison.comparateur import comparer
from comparaison.ordonnance import completer_avec_bdpm, lire_ordonnance
from traitement import travailleur
from traitement.bdpm import BDPM
from traitement.extraction import normaliser_date
from traitement.pipeline import ecrire_resultat

log = logging.getLogger(__name__)

CHAMPS_CORRIGEABLES = ("nom", "substance", "dosage", "forme", "lot", "peremption")
SOURCES = {"machine": "machine (digiCamControl)", "simulation": "simulation (photos importées)"}
PERIODE_VOYANT_S = 3.0


def _lire(chemin: Path) -> dict:
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}


def _ecrire(chemin: Path, donnees: dict):
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")


def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


class GestionnaireLancements:
    def __init__(self, cameras: DigiCamControl | None = None):
        self.cameras = cameras or DigiCamControl()
        self.ordonnance: dict | None = None
        self._verrou = threading.Lock()
        self._fil: threading.Thread | None = None
        self._arret = threading.Event()        # arrêt d'urgence ou arrêt automatique
        self._fin_lot = threading.Event()      # fin normale du lot (bouton « Terminer le lot »)
        self._a_analyser: queue.Queue = queue.Queue()
        self.etat = {"etat": "pret", "id": None, "source": None, "message": "", "objets": [], "rapport": None,
                     "alertes": [], "progression": {}, "dernieres_photos": []}
        self._voyant_cameras = {"connecte": False, "cameras": [], "erreur": "interrogation…", "url": self.cameras.url}

        self.bdpm: BDPM | None = None
        self._pool: ProcessPoolExecutor | None = None
        self._charge = threading.Event()
        self._ferme = threading.Event()
        self.erreur_chargement = ""
        threading.Thread(target=self._charger, name="chargement", daemon=True).start()
        threading.Thread(target=self._surveiller_cameras, name="voyant-cameras", daemon=True).start()

    # --- Démarrage ----------------------------------------------------------
    def _charger(self):
        """BDPM en mémoire dès le démarrage (import des ordonnances), et processus d'analyse
        démarré tout de suite : il charge à son tour la BDPM et PaddleOCR."""
        try:
            self.bdpm = BDPM.depuis_config()
            self._pool = ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn"),
                                             initializer=travailleur.initialiser,
                                             initargs=(travailleur.reglages(),))
            pret = self._pool.submit(travailleur.pret).result()
            if not pret["ocr"]:
                self.erreur_chargement = "PaddleOCR absent : seul le Datamatrix sera lu"
        except Exception as e:
            log.exception("Chargement impossible")
            self.erreur_chargement = str(e)
        self._charge.set()

    def _surveiller_cameras(self):
        """Interroge digiCamControl en arrière-plan : l'interface n'attend jamais le réseau."""
        while not self._ferme.is_set():
            self._voyant_cameras = self.cameras.etat()
            self._ferme.wait(PERIODE_VOYANT_S)

    def voyants(self) -> dict:
        bdpm = self.bdpm
        return {
            "cameras": self._voyant_cameras,
            "bdpm": {"chargee": bool(bdpm and bdpm.chargee), "specialites": len(bdpm.denominations) if bdpm else 0,
                     "demo": bool(bdpm and bdpm.dossier == config.DOSSIER_BDPM_DEMO),
                     "en_cours": not self._charge.is_set(), "erreur": self.erreur_chargement},
        }

    def fermer(self):
        """Arrête les fils et le processus de fond (tests)."""
        self.arreter()
        if self._fil:
            self._fil.join(timeout=60)
        self._ferme.set()
        self._charge.wait(timeout=120)
        if self._pool:
            self._pool.shutdown(cancel_futures=True)

    # --- Ordonnance -----------------------------------------------------------
    def _ocr_image(self, image: np.ndarray) -> list[str]:
        """OCR d'une page d'ordonnance scannée, dans le processus d'analyse."""
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "page.png"
            cv2.imwrite(str(chemin), image)
            return [texte for texte, _ in self._pool.submit(travailleur.lire_texte, str(chemin)).result()]

    def importer_ordonnance(self, contenu: bytes, nom_fichier: str) -> dict:
        self._charge.wait(timeout=180)
        ocr = self._ocr_image if self._pool else None
        ordonnance = lire_ordonnance(contenu, nom_fichier, ocr)
        self.ordonnance = completer_avec_bdpm(ordonnance, self.bdpm)
        return self.ordonnance

    def retirer_ordonnance(self):
        self.ordonnance = None

    # --- Lancement ------------------------------------------------------------
    @property
    def en_cours(self) -> bool:
        return bool(self._fil and self._fil.is_alive())

    def _demarrer(self, source: str, producteur, *arguments) -> str:
        with self._verrou:
            if self.en_cours:
                raise RuntimeError("Un lancement est déjà en cours")
            identifiant = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            self._arret.clear()
            self._fin_lot.clear()
            self.etat = {"etat": "demarrage", "id": identifiant, "source": source, "message": "Préparation…",
                         "objets": [], "rapport": comparer([], self.ordonnance, final=False), "alertes": [],
                         "progression": {"photos": 0, "vides": 0, "objets": 0, "analyses": 0},
                         "dernieres_photos": []}
            self._fil = threading.Thread(target=self._derouler, args=(identifiant, source, self.ordonnance,
                                                                      producteur, arguments),
                                         name="lancement", daemon=True)
            self._fil.start()
            return identifiant

    def lancer(self) -> str:
        """Lot sur la machine : prises de vue par digiCamControl."""
        return self._demarrer("machine", self._prises_de_vue)

    def simuler(self, objets: list[list[tuple[str, bytes]]]) -> str:
        """Lot simulé : `objets` = pour chaque objet, ses photos [(nom de fichier, contenu JPEG)]."""
        objets = [photos for photos in objets if photos]
        if not objets:
            raise ValueError("Aucune photo reçue")
        return self._demarrer("simulation", self._photos_importees, objets)

    def arreter(self, raison: str = "Arrêt d'urgence"):
        """Arrêt d'urgence : plus aucune prise de vue, le lot est interrompu."""
        if self.en_cours and not self._arret.is_set():
            self.etat["message"] = f"{raison} : arrêt…"
            self._alerter("critique", raison)
        self._arret.set()

    def terminer_lot(self):
        """Fin de lot : le sac est vide (les lignes non trouvées passeront en « manquant »)."""
        self._fin_lot.set()

    def _alerter(self, niveau: str, message: str, objet: int | None = None):
        self.etat["alertes"].append({"niveau": niveau, "message": message, "objet": objet,
                                     "heure": datetime.now().strftime("%H:%M:%S")})

    def _derouler(self, identifiant: str, source: str, ordonnance: dict | None, producteur, arguments):
        dossier = config.DOSSIER_RESULTATS / identifiant
        dossier.mkdir(parents=True, exist_ok=True)
        photos = config.DOSSIER_PHOTOS / identifiant
        photos.mkdir(parents=True, exist_ok=True)
        fichier = dossier / "lancement.json"
        debut = time.monotonic()
        _ecrire(fichier, {"id": identifiant, "debut": _maintenant(), "source": SOURCES[source], "etat": "en_cours",
                          "ordonnance": ordonnance, "objets": [], "corrections": []})
        etat_final, message, final = "termine", "Lot terminé", True
        analyse = None
        try:
            if not self._charge.is_set():
                self.etat["message"] = "Chargement de la BDPM et de l'OCR…"
                self._charge.wait()
            if not self._pool or not self.bdpm:
                raise RuntimeError(f"BDPM ou OCR non chargés : {self.erreur_chargement}")
            analyse = threading.Thread(target=self._analyser, args=(dossier, photos, ordonnance, source),
                                       name="analyse", daemon=True)
            analyse.start()
            producteur(photos, *arguments)
            if self._arret.is_set():
                etat_final, final = "arrete", False
                message = self.etat.get("arret_auto") or "Arrêt d'urgence : lot interrompu"
            self.etat.update(etat="analyse", message="Analyse des derniers objets…")
        except ErreurDigiCam as e:
            log.error("digiCamControl : %s", e)
            self._alerter("critique", f"Caméras : {e}")
            etat_final, message, final = "erreur", f"Caméras : {e}", False
        except Exception as e:  # on garde une trace et on rend la main à l'interface
            log.error(traceback.format_exc())
            etat_final, message, final = "erreur", f"Erreur : {e}", False
        finally:
            self._a_analyser.put(None)            # fin de la file d'analyse
            if analyse:
                analyse.join()

        lancement = _lire(fichier)
        lancement.update(
            etat=etat_final, message=message, fin=_maintenant(),
            duree_s=round(time.monotonic() - debut, 1),
            captures=self.etat["progression"],
            alertes=self.etat["alertes"],
            rapport=comparer(lancement.get("objets", []), ordonnance, mois_proche=config.MOIS_PEREMPTION_PROCHE,
                             final=final),
        )
        _ecrire(fichier, lancement)
        self.etat.update(etat=etat_final, message=message, rapport=lancement["rapport"])

    # --- Producteur 1 : machine (digiCamControl) -------------------------------
    def _prises_de_vue(self, photos: Path):
        cameras, progression = self.cameras, self.etat["progression"]
        captures = Path(config.DOSSIER_CAPTURES) / photos.name

        # 1. Fond : le plexiglas vide, vu par chaque caméra
        self.etat.update(etat="fond", message="Photo du plexiglas vide (référence)…")
        fonds = [cv2.imread(str(c)) for c in cameras.photographier(photos / "fond", "fond")]
        if any(f is None for f in fonds):
            raise ErreurDigiCam("photo du fond illisible")

        # 2. Prises de vue jusqu'à la fin du lot
        self.etat.update(etat="acquisition", message="Prises de vue en cours")
        numero, vides_de_suite, rang = 0, 0, 0
        while not (self._arret.is_set() or self._fin_lot.is_set()):
            debut = time.monotonic()
            rang += 1
            chemins = cameras.photographier(captures, f"capture_{rang:04d}")
            progression["photos"] += len(chemins)
            images = [cv2.imread(str(c)) for c in chemins]
            ecarts = [ecart(i, f) for i, f in zip(images, fonds) if i is not None]
            if not ecarts or max(ecarts) < config.SEUIL_PRESENCE:
                # Paire vide : rien devant les caméras
                progression["vides"] += 1
                vides_de_suite += 1
                for c in chemins:
                    c.unlink(missing_ok=True)
                if config.CAPTURES_VIDES_FIN and vides_de_suite >= config.CAPTURES_VIDES_FIN:
                    self._alerter("a_verifier", f"{vides_de_suite} prises vides de suite : fin du lot automatique")
                    break
            else:
                vides_de_suite = 0
                numero += 1
                dossier_objet = photos / f"objet_{numero:03d}"
                dossier_objet.mkdir(parents=True, exist_ok=True)
                ranges = [Path(shutil.move(str(c), dossier_objet / f"cam{i}.jpg")) for i, c in enumerate(chemins, 1)]
                self._nouvel_objet(numero, ranges, photos)
            self._arret.wait(max(0.0, config.INTERVALLE_CAPTURE_S - (time.monotonic() - debut)))

    # --- Producteur 2 : simulation (photos importées) ----------------------------
    def _photos_importees(self, photos: Path, objets: list[list[tuple[str, bytes]]]):
        self.etat.update(etat="acquisition", message="Import des photos…")
        for numero, fichiers in enumerate(objets, start=1):
            if self._arret.is_set():
                return
            dossier_objet = photos / f"objet_{numero:03d}"
            dossier_objet.mkdir(parents=True, exist_ok=True)
            chemins = []
            for rang, (nom, contenu) in enumerate(fichiers, start=1):
                image = cv2.imdecode(np.frombuffer(contenu, np.uint8), cv2.IMREAD_COLOR)
                if image is None:
                    self._alerter("a_verifier", f"Objet {numero} : « {nom} » n'est pas une image lisible", numero)
                    continue
                chemin = dossier_objet / f"photo_{rang:02d}.jpg"
                if Path(nom).suffix.lower() in (".jpg", ".jpeg"):
                    chemin.write_bytes(contenu)          # le JPEG d'origine, sans recompression
                else:
                    cv2.imwrite(str(chemin), image, [cv2.IMWRITE_JPEG_QUALITY, 95])
                chemins.append(chemin)
            self.etat["progression"]["photos"] += len(chemins)
            if chemins:
                self._nouvel_objet(numero, chemins, photos)
        self.etat.update(etat="analyse", message="Analyse en cours…")

    def _nouvel_objet(self, numero: int, chemins: list[Path], photos: Path):
        self.etat["progression"]["objets"] = numero
        self.etat["dernieres_photos"] = [c.relative_to(photos).as_posix() for c in chemins]
        self._a_analyser.put((numero, chemins, time.monotonic()))

    # --- Analyse et comparaison en direct --------------------------------------
    def _analyser(self, dossier: Path, photos: Path, ordonnance: dict | None, source: str):
        """Fil d'analyse : l'objet précédent est analysé pendant que le suivant est photographié."""
        while (travail := self._a_analyser.get()) is not None:
            numero, chemins, t_photo = travail
            try:
                self._analyser_objet(numero, chemins, t_photo, dossier, photos, ordonnance, source)
            except Exception:
                log.exception("Analyse impossible de l'objet %s", numero)
                self._alerter("a_verifier", f"Objet {numero} : analyse impossible (voir le journal)", numero)

    def _analyser_objet(self, numero: int, chemins: list[Path], t_photo: float, dossier: Path, photos: Path,
                        ordonnance: dict | None, source: str):
        self.etat["progression"]["en_analyse"] = numero
        resultat = self._pool.submit(travailleur.analyser, numero, [str(c) for c in chemins], str(photos)).result()
        resultat["delai_s"] = round(time.monotonic() - t_photo, 2)
        ecrire_resultat(resultat, dossier)
        self.etat["progression"]["analyses"] += 1
        self.etat["progression"].pop("en_analyse", None)

        # Comparaison en direct
        objets = self.etat["objets"] + [resultat]
        rapport = comparer(objets, ordonnance, mois_proche=config.MOIS_PEREMPTION_PROCHE, final=False)
        entree = next(e for e in rapport["entrees"] if e["objet"] == numero)
        resultat["niveau"] = entree["niveau"]
        self.etat.update(objets=objets, rapport=rapport)
        if entree["niveau"] == "critique":
            texte = " · ".join(p["message"] for p in entree["problemes"] if p["niveau"] == "critique")
            self._alerter("critique", f"Objet {numero} ({entree['titre']}) : {texte}", numero)
            # Sur la machine, un écart critique arrête les prises de vue (le tri est faussé).
            # En simulation, on va au bout pour voir tous les résultats.
            if source == "machine" and config.ARRET_AUTO_CRITIQUE and not self._arret.is_set():
                self.etat["arret_auto"] = f"Arrêt automatique : écart critique sur l'objet {numero}"
                self._arret.set()

    def etat_direct(self) -> dict:
        return {**self.etat, "en_cours": self.en_cours, "ordonnance": self.ordonnance, "voyants": self.voyants()}

    # --- Historique, corrections, validation -----------------------------------
    def historique(self) -> list[dict]:
        lancements = []
        for fichier in sorted(config.DOSSIER_RESULTATS.glob("*/lancement.json"), reverse=True):
            l = _lire(fichier)
            lancements.append({
                "id": l.get("id"), "debut": l.get("debut", ""), "etat": l.get("etat", ""),
                "source": l.get("source", ""),
                "patient": (l.get("ordonnance") or {}).get("patient", ""),
                "nb_objets": len(l.get("objets", [])),
                "niveau": (l.get("rapport") or {}).get("niveau_global", ""),
                "corrections": len(l.get("corrections", [])),
                "valide": bool(l.get("validation")),
            })
        return lancements

    def _fichier(self, identifiant: str) -> Path:
        return config.DOSSIER_RESULTATS / Path(identifiant).name / "lancement.json"

    def charger(self, identifiant: str) -> dict | None:
        return _lire(self._fichier(identifiant)) or None

    def corriger(self, identifiant: str, numero: int, champs: dict, commentaire: str = "") -> dict:
        """Correction manuelle d'un objet par le pharmacien. Sans champ modifié, l'objet
        est simplement marqué « contrôlé ». Les valeurs d'origine sont conservées."""
        fichier = self._fichier(identifiant)
        lancement = _lire(fichier)
        if not lancement.get("rapport"):
            raise ValueError("Lancement introuvable ou non terminé")
        if lancement.get("validation"):
            raise ValueError("Lancement déjà validé")
        objet = next((o for o in lancement["objets"] if o["objet"] == numero), None)
        if objet is None:
            raise ValueError(f"Objet {numero} introuvable")

        modifications = []
        for champ in CHAMPS_CORRIGEABLES:
            if champ not in champs:
                continue
            valeur = str(champs[champ] or "").strip()
            if champ == "peremption" and valeur:
                valeur = normaliser_date(valeur)
                if not valeur:
                    raise ValueError("Date de péremption invalide : format MM/AAAA attendu")
            if valeur != objet.get(champ, ""):
                modifications.append({"champ": champ, "avant": objet.get(champ, ""), "apres": valeur})
                objet[champ] = valeur
        correction = {"date": _maintenant(), "objet": numero, "modifications": modifications,
                      "commentaire": commentaire.strip(), "alertes_levees": objet.get("alertes", [])}
        objet.setdefault("corrections", []).append(correction)
        objet["alertes"] = []          # le contrôle humain lève les doutes de lecture
        objet["statut"] = "corrigé" if modifications else "contrôlé"
        lancement.setdefault("corrections", []).append(correction)

        dossier_objets = fichier.parent / "objets"
        _ecrire(dossier_objets / f"objet_{numero:03d}.json", objet)
        final = lancement["rapport"].get("final", True)
        lancement["rapport"] = comparer(lancement["objets"], lancement.get("ordonnance"),
                                        mois_proche=config.MOIS_PEREMPTION_PROCHE, final=final)
        _ecrire(fichier, lancement)
        return lancement

    def valider(self, identifiant: str, controle_humain: bool) -> dict:
        fichier = self._fichier(identifiant)
        lancement = _lire(fichier)
        rapport = lancement.get("rapport") or {}
        if not rapport:
            raise ValueError("Lancement introuvable ou non terminé")
        if lancement.get("etat") != "termine" or not rapport.get("final", True):
            raise ValueError("Lot interrompu : relancer le lot complet avant de valider")
        if rapport.get("validation_bloquee"):
            raise ValueError("Validation impossible : au moins une anomalie critique")
        if rapport.get("compte", {}).get("a_verifier") and not controle_humain:
            raise ValueError("Confirmez le contrôle humain des éléments à vérifier")
        lancement["validation"] = {"date": _maintenant(), "controle_humain": controle_humain}
        _ecrire(fichier, lancement)
        return lancement
