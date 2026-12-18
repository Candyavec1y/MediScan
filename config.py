"""Réglages communs à tout MediScan.

Les valeurs marquées « À CALER » se mesurent sur la machine (voir docs/VALIDATION.md).
Les valeurs marquées « À CONFIRMER » sont des choix d'équipe encore ouverts.
"""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent

# --- Dossiers -------------------------------------------------------------
DOSSIER_PHOTOS = RACINE / "acquisition" / "photos"      # photos archivées (E11), un dossier par lancement
DOSSIER_DEMO = DOSSIER_PHOTOS / "demo"                  # photos de démonstration (onglet Simulation, tests)
DOSSIER_RESULTATS = RACINE / "resultats"                # un dossier par lancement : lancement.json + objets/
DOSSIER_BDPM = RACINE / "data" / "bdpm"                 # BDPM complète (téléchargée)
DOSSIER_BDPM_DEMO = RACINE / "data" / "bdpm_demo"       # mini-BDPM fictive pour la démo et les tests

# --- Interface ------------------------------------------------------------
PORT = 5050                   # 5000 est pris par AirPlay sur macOS

# --- Caméras : digiCamControl (machine réelle, Windows) --------------------
# digiCamControl pilote les deux appareils photo en USB et enregistre les JPEG.
# MediScan lui parle par son serveur web (Settings > Webserver > « Use web server »).
# Voir docs/DIGICAMCONTROL.md.
DIGICAM_URL = os.environ.get("MEDISCAN_DIGICAM", "http://127.0.0.1:5513")
# Numéros de série des deux appareils, dans l'ordre (face 1, face 2), séparés par une virgule.
# Vide : MediScan prend les appareils que digiCamControl liste, dans son ordre.
DIGICAM_CAMERAS = [s.strip() for s in os.environ.get("MEDISCAN_CAMERAS", "").split(",") if s.strip()]
# Dossier où arrivent les photos, tel que MediScan le voit. Par défaut, celui des photos
# archivées : MediScan et digiCamControl tournent alors sur le même PC Windows.
DOSSIER_CAPTURES = Path(os.environ.get("MEDISCAN_CAPTURES", DOSSIER_PHOTOS))
# Le même dossier vu par digiCamControl, s'il tourne sur un autre PC (partage réseau),
# par exemple « D:\mediscan ». Vide : même chemin des deux côtés.
DIGICAM_DOSSIER_DISTANT = os.environ.get("MEDISCAN_CAPTURES_DISTANT", "")
DIGICAM_DELAI_REPONSE_S = 5.0   # délai maximal d'une commande HTTP
DIGICAM_DELAI_PHOTO_S = 15.0    # délai maximal entre l'ordre de prise de vue et le JPEG sur le disque
INTERVALLE_CAPTURE_S = 1.0      # une paire de photos par seconde au plus. À CALER avec la vitesse de chute
# Détection de présence : écart moyen (0-255) avec la photo du plexiglas vide prise au début
# du lot, au-delà duquel un objet est devant la caméra. À CALER
SEUIL_PRESENCE = 12.0
CAPTURES_VIDES_FIN = 0          # fin de lot automatique après N paires vides de suite (0 : jamais). À CONFIRMER

# --- Traitement -----------------------------------------------------------
SEUIL_NETTETE = 150.0         # score de netteté (voir nettete.py) sous lequel l'image est floue. À CALER
                              # mesuré sur photos : nettes 600 à 12000, légèrement floues ~450, floues < 100
DISTANCE_DOUBLON = 10         # distance de Hamming (dHash 16x16 = 256 bits) sous laquelle 2 images sont des doublons
LANGUE_OCR = "fr"
TAILLE_MAX_OCR = 2000         # les images plus grandes sont réduites avant l'OCR (vitesse)
MASSE_ORIENTATION = 40.0      # texte lu (caractères × confiance) pour fixer le sens de lecture d'un objet
# Modèles PaddleOCR (None = modèles par défaut, « medium », précis mais lents : 2 à 10 s par image sur CPU).
# Pour gagner du temps, essayer les modèles légers : "PP-OCRv5_mobile_det" et "latin_PP-OCRv5_mobile_rec"
# (téléchargés automatiquement au premier lancement, connexion Internet nécessaire une fois).
OCR_MODELE_DETECTION = os.environ.get("MEDISCAN_OCR_DET") or None
OCR_MODELE_RECONNAISSANCE = os.environ.get("MEDISCAN_OCR_REC") or None
IMAGES_OCR_SI_DATAMATRIX = 2  # Datamatrix complet : le texte n'est lu que sur 2 images (contrôle croisé)
SEUIL_FUZZY_NOM = 80          # score rapidfuzz minimal pour accepter un nom lu par OCR
DELAI_CIBLE_S = 3.0           # délai visé entre la photo d'un objet et l'affichage de son résultat. À CONFIRMER

# --- Ordonnance PDF -------------------------------------------------------
CARACTERES_MIN_PDF = 40       # moins de texte que cela dans le PDF : c'est un scan, on passe par l'OCR
ECHELLE_RENDU_PDF = 3.0       # rendu des pages scannées pour l'OCR (3 = environ 216 dpi)

# --- Comparaison ----------------------------------------------------------
MOIS_PEREMPTION_PROCHE = 6    # en dessous, la péremption est « proche » (niveau majeur)
ARRET_AUTO_CRITIQUE = True    # un écart critique arrête les prises de vue du lot. À CONFIRMER
