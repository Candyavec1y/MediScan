"""Le poste MediScan : banc (flux + Arduino), lancements en direct, historique.

Au démarrage de l'application :
  - le flux vidéo est ouvert et tourne en continu (aperçu, voyant « flux reçu ») ;
  - l'Arduino est écouté en continu (le bouton d'arrêt physique marche à tout moment) ;
  - la BDPM est chargée en mémoire, et le processus d'analyse (BDPM + OCR) démarre
    en arrière-plan (voyant « BDPM chargée »).

Un lancement se déroule ainsi (fil `_derouler`) :
  1. mesure du décalage du flux : ordre « LED » à l'Arduino, détection du flash à l'image ;
  2. le Rattacheur s'abonne au flux : il rattache chaque image à son objet (QR de pale)
     et garde les plus nettes, réparties sur le tour (fil de tri) ;
  3. ordre « MARCHE » à l'Arduino ;
  4. chaque objet terminé part en analyse : ses images retenues sont archivées, puis
     analysées dans un processus séparé (OCR, fusion, BDPM, JSON, voir traitement/travailleur.py) ;
     il est aussitôt comparé à l'ordonnance, qui se coche ; un écart critique déclenche
     l'alerte et, si ARRET_AUTO_CRITIQUE, l'arrêt de la machine ;
  5. fin : FIN_LOT de l'Arduino ou bouton « Terminer le lot » (les lignes non trouvées
     passent en « manquant »), ou arrêt d'urgence / arrêt automatique (lot interrompu).

Après le lancement, le pharmacien corrige les lignes « à vérifier » et valide.
"""
import json
import logging
import multiprocessing
import queue
import threading
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import cv2

import config
from acquisition import creer_banc
from comparaison.comparateur import comparer
from comparaison.ordonnance import completer_avec_bdpm, lire_ordonnance
from traitement import travailleur
from traitement.bdpm import BDPM
from traitement.direct import Rattacheur, mesurer_decalage
from traitement.extraction import normaliser_date
from traitement.pipeline import ecrire_resultat

log = logging.getLogger(__name__)

CHAMPS_CORRIGEABLES = ("nom", "substance", "dosage", "forme", "lot", "peremption")
ACTIFS = ("demarrage", "mesure", "acquisition", "fin")


def _lire(chemin: Path) -> dict:
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}


def _ecrire(chemin: Path, donnees: dict):
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")


def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


class GestionnaireLancements:
    def __init__(self):
        self.ordonnance: dict | None = None
        self.flux, self.arduino = creer_banc()
        self.flux.demarrer()
        self._verrou = threading.Lock()
        self._fil: threading.Thread | None = None
        self._arret = threading.Event()        # arrêt d'urgence ou arrêt automatique
        self._fin_lot = threading.Event()      # fin normale du lot
        self._rattacheur: Rattacheur | None = None
        self._a_analyser: queue.Queue = queue.Queue()
        self.etat = {"etat": "pret", "id": None, "message": "", "objets": [], "rapport": None,
                     "alertes": [], "decalage": None}

        self.bdpm: BDPM | None = None
        self._pool: ProcessPoolExecutor | None = None
        self._charge = threading.Event()
        self.erreur_chargement = ""
        threading.Thread(target=self._charger, name="chargement", daemon=True).start()
        threading.Thread(target=self._ecouter_arduino, name="ecoute-arduino", daemon=True).start()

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

    def voyants(self) -> dict:
        bdpm = self.bdpm
        return {
            "flux": self.flux.etat(),
            "arduino": self.arduino.etat(),
            "bdpm": {"chargee": bool(bdpm and bdpm.chargee), "specialites": len(bdpm.denominations) if bdpm else 0,
                     "demo": bool(bdpm and bdpm.dossier == config.DOSSIER_BDPM_DEMO),
                     "en_cours": not self._charge.is_set(), "erreur": self.erreur_chargement},
        }

    def fermer(self):
        """Arrête les fils et le processus de fond (tests)."""
        self.arreter()
        self.flux.arreter()
        self._charge.wait(timeout=120)
        if self._pool:
            self._pool.shutdown(cancel_futures=True)

    # --- Ordonnance -----------------------------------------------------------
    def importer_ordonnance(self, contenu: str, nom_fichier: str) -> dict:
        ordonnance = lire_ordonnance(contenu, nom_fichier)
        self._charge.wait(timeout=60)
        self.ordonnance = completer_avec_bdpm(ordonnance, self.bdpm)
        return self.ordonnance

    def retirer_ordonnance(self):
        self.ordonnance = None

    # --- Lancement ------------------------------------------------------------
    @property
    def en_cours(self) -> bool:
        return bool(self._fil and self._fil.is_alive())

    def lancer(self) -> str:
        with self._verrou:
            if self.en_cours:
                raise RuntimeError("Un lancement est déjà en cours")
            identifiant = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            self._arret.clear()
            self._fin_lot.clear()
            self.arduino.vider()
            self.etat = {"etat": "demarrage", "id": identifiant, "message": "Préparation…", "objets": [],
                         "rapport": comparer([], self.ordonnance, final=False), "alertes": [], "decalage": None}
            self._fil = threading.Thread(target=self._derouler, args=(identifiant, self.ordonnance),
                                         name="lancement", daemon=True)
            self._fil.start()
            return identifiant

    def arreter(self, raison: str = "Arrêt d'urgence"):
        """Arrêt d'urgence (bouton de l'interface ou bouton physique) : coupe la machine
        et interrompt le lancement. Le bouton physique coupe aussi le moteur directement."""
        self.arduino.envoyer("ARRET")
        if self.en_cours and not self._arret.is_set():
            self.etat["message"] = f"{raison} : arrêt de la machine…"
            self._alerter("critique", raison)
        self._arret.set()

    def terminer_lot(self):
        """Fin de lot manuelle (si l'Arduino n'envoie pas FIN_LOT)."""
        self._fin_lot.set()

    def _alerter(self, niveau: str, message: str, objet: int | None = None):
        self.etat["alertes"].append({"niveau": niveau, "message": message, "objet": objet,
                                     "heure": datetime.now().strftime("%H:%M:%S")})

    def _ecouter_arduino(self):
        while True:
            t, message = self.arduino.messages.get()
            mot, _, valeur = message.partition(" ")
            r = self._rattacheur
            if mot == "DEBUT" and r and valeur.isdigit():
                r.debut_arduino(int(valeur), t)
            elif mot == "FIN" and r and valeur.isdigit():
                r.fin_arduino(int(valeur), t)
            elif mot == "FIN_LOT":
                self._fin_lot.set()
            elif mot == "ARRET_URGENCE":
                self.arreter("Arrêt d'urgence (bouton physique)")

    def _derouler(self, identifiant: str, ordonnance: dict | None):
        dossier = config.DOSSIER_RESULTATS / identifiant
        dossier.mkdir(parents=True, exist_ok=True)
        photos = config.DOSSIER_PHOTOS / identifiant
        fichier = dossier / "lancement.json"
        debut = time.monotonic()
        coupures_avant = len(self.flux.coupures)
        _ecrire(fichier, {"id": identifiant, "debut": _maintenant(), "source": config.SOURCE, "etat": "en_cours",
                          "ordonnance": ordonnance, "objets": [], "corrections": []})
        etat_final, message, final = "termine", "Lot terminé", True
        analyse = None
        try:
            if not self._charge.is_set():
                self.etat["message"] = "Chargement de la BDPM et de l'OCR…"
                self._charge.wait()
            if not self._pool or not self.bdpm:
                raise RuntimeError(f"BDPM ou OCR non chargés : {self.erreur_chargement}")
            if not self.flux.recu:
                self._alerter("majeur", "Aucune image reçue : vérifier le flux vidéo")

            # 1. Décalage du flux, mesuré avec la LED
            self.etat.update(etat="mesure", message="Mesure du décalage du flux (LED)…")
            decalage = None
            if self.arduino.connecte and self.flux.recu:
                decalage = mesurer_decalage(self.flux, self.arduino, config.DELAI_MESURE_LED_S)
            if decalage is None:
                decalage = config.DECALAGE_DEFAUT_S
                self._alerter("a_verifier", f"Décalage du flux non mesuré (LED non vue) : {decalage} s par défaut")
            self.etat["decalage"] = decalage

            # 2. Tri des images au fil du flux, analyse dans un fil séparé
            analyse = threading.Thread(target=self._analyser, args=(dossier, photos, ordonnance),
                                       name="analyse", daemon=True)
            analyse.start()
            self._rattacheur = Rattacheur(lambda objet: self._a_analyser.put((objet, photos)), decalage)
            self.flux.abonner(self._rattacheur.recevoir)

            # 3. Marche
            if not self.arduino.envoyer("MARCHE"):
                self._alerter("majeur", "Arduino non connecté : démarrer la machine à la main, "
                                        "puis « Terminer le lot » à la fin")
            self.etat.update(etat="acquisition", message="Lecture en cours")
            while not (self._arret.is_set() or self._fin_lot.is_set()):
                self._arret.wait(0.2)

            # 5. Fin
            if not self._arret.is_set():
                # Les dernières images arrivent avec le décalage du flux : on les attend
                self.etat.update(etat="fin", message="Réception des dernières images…")
                self._arret.wait(decalage + config.MARGE_FIN_OBJET_S)
            self.arduino.envoyer("ARRET")
            if self._arret.is_set():
                etat_final, final = "arrete", False
                message = self.etat.get("arret_auto") or "Arrêt d'urgence : lot interrompu"
            self.etat.update(etat="fin", message="Analyse des derniers objets…")
            self.flux.desabonner(self._rattacheur.recevoir)
            self._rattacheur.finir(attendre=not self._arret.is_set())
        except Exception as e:  # on garde une trace et on rend la main à l'interface
            log.error(traceback.format_exc())
            etat_final, message, final = "erreur", f"Erreur : {e}", False
            self.arduino.envoyer("ARRET")
        finally:
            if self._rattacheur:
                self.flux.desabonner(self._rattacheur.recevoir)
            self._a_analyser.put(None)            # fin de la file d'analyse
            if analyse:
                analyse.join()

        lancement = _lire(fichier)
        objets = lancement.get("objets", [])
        coupures = self.flux.coupures[coupures_avant:]
        rattacheur = self._rattacheur
        arduino_vus = sorted({o["arduino"] for o in objets if o.get("arduino")})
        lancement.update(
            etat=etat_final, message=message, fin=_maintenant(),
            duree_s=round(time.monotonic() - debut, 1),
            decalage_s=self.etat.get("decalage"),
            flux={"coupures": len(coupures), "duree_coupures_s": round(sum((f or time.monotonic()) - d for d, f in coupures), 1),
                  "images_ecartees": rattacheur.ignores if rattacheur else {}},
            controle_croise={"objets_camera": len(objets), "objets_arduino": len(arduino_vus)},
            alertes=self.etat["alertes"],
            rapport=comparer(objets, ordonnance, mois_proche=config.MOIS_PEREMPTION_PROCHE, final=final),
        )
        if final and arduino_vus and len(arduino_vus) != len(objets):
            self._alerter("a_verifier", f"Contrôle croisé : {len(objets)} objet(s) vus par la caméra, "
                                        f"{len(arduino_vus)} annoncés par l'Arduino")
            lancement["alertes"] = self.etat["alertes"]
        _ecrire(fichier, lancement)
        self._rattacheur = None
        self.etat.update(etat=etat_final, message=message, rapport=lancement["rapport"])

    def _analyser(self, dossier: Path, photos: Path, ordonnance: dict | None):
        """Fil d'analyse : l'objet précédent est analysé pendant que le suivant roule."""
        while (travail := self._a_analyser.get()) is not None:
            objet, photos = travail
            try:
                self._analyser_objet(objet, dossier, photos, ordonnance)
            except Exception:
                log.exception("Analyse impossible de l'objet %s", objet.numero)

    def _analyser_objet(self, objet, dossier: Path, photos: Path, ordonnance: dict | None):
        # Archivage des images retenues (E11)
        dossier_objet = photos / f"objet_{objet.numero:03d}"
        dossier_objet.mkdir(parents=True, exist_ok=True)
        images = []
        for i, img in enumerate(objet.retenues(), start=1):
            chemin = dossier_objet / f"image_{i:02d}.jpg"
            cv2.imwrite(str(chemin), img.image, [cv2.IMWRITE_JPEG_QUALITY, 95])
            images.append((chemin, None))

        resultat = self._pool.submit(travailleur.analyser, objet.numero, [str(c) for c, _ in images],
                                     objet.lectures_dm, str(photos), objet.nb_cadres).result()
        resultat["pale"] = objet.pale
        resultat["arduino"] = objet.arduino
        resultat["fin_lecture"] = objet.raison_fin
        if self.flux.coupe_entre(objet.debut, objet.dernier):
            resultat["alertes"].append("flux vidéo coupé pendant le passage de l'objet")
        if objet.arduino is not None and objet.arduino != objet.numero:
            resultat["alertes"].append(f"contrôle croisé : objet annoncé n° {objet.arduino} par l'Arduino")
        resultat["statut"] = "à vérifier" if resultat["alertes"] else "lu"
        resultat["delai_s"] = round(time.monotonic() - objet.sortie, 2)   # E9
        ecrire_resultat(resultat, dossier)

        # Comparaison en direct
        objets = self.etat["objets"] + [resultat]
        rapport = comparer(objets, ordonnance, mois_proche=config.MOIS_PEREMPTION_PROCHE, final=False)
        entree = next(e for e in rapport["entrees"] if e["objet"] == objet.numero)
        resultat["niveau"] = entree["niveau"]
        self.etat.update(objets=objets, rapport=rapport)
        if entree["niveau"] == "critique":
            texte = " · ".join(p["message"] for p in entree["problemes"] if p["niveau"] == "critique")
            self._alerter("critique", f"Objet {objet.numero} ({entree['titre']}) : {texte}", objet.numero)
            if config.ARRET_AUTO_CRITIQUE and not self._arret.is_set():
                self.etat["arret_auto"] = f"Arrêt automatique : écart critique sur l'objet {objet.numero}"
                self.arduino.envoyer("ARRET")
                self._arret.set()
        if resultat["delai_s"] > config.DELAI_CIBLE_S:
            log.info("Objet %s : résultat en %.1f s (cible %.1f s)", objet.numero, resultat["delai_s"], config.DELAI_CIBLE_S)

    def etat_direct(self) -> dict:
        r = self._rattacheur
        return {**self.etat, "en_cours": self.en_cours, "ordonnance": self.ordonnance,
                "objet_en_cours": r.courant.numero if r and r.courant else None,
                "voyants": self.voyants()}

    # --- Historique, corrections, validation -----------------------------------
    def historique(self) -> list[dict]:
        lancements = []
        for fichier in sorted(config.DOSSIER_RESULTATS.glob("*/lancement.json"), reverse=True):
            l = _lire(fichier)
            lancements.append({
                "id": l.get("id"), "debut": l.get("debut", ""), "etat": l.get("etat", ""),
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
